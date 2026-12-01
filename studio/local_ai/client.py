"""Bounded direct loopback ComfyUI HTTP client; never retries submissions."""
from http.client import HTTPConnection, HTTPException
import json
import re
from urllib.parse import urlencode
import uuid

from .config import HOST
from .engine_json import decode_engine_object
from .models import checkpoint_names, relative_name
from .runtime import REQUIRED_NODES
from .workflow import validate_workflow

MAX_JSON = 16 * 1024 * 1024
MAX_IMAGE = 32 * 1024 * 1024


class EngineError(RuntimeError):
    pass


class SubmissionUnknown(EngineError):
    """The server may have accepted the job. Reconcile; never blindly resubmit."""


def prompt_uuid(value):
    if not isinstance(value, str):
        raise ValueError('Invalid prompt identifier')
    try:
        if str(uuid.UUID(value)) != value:
            raise ValueError('Invalid prompt identifier')
    except (ValueError, AttributeError) as exc:
        raise ValueError('Invalid prompt identifier') from exc
    return value


class ComfyClient:
    def __init__(self, port: int = 8188, *, timeout: float = 10, endpoint_owner=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Invalid local port')
        if type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError('Invalid timeout')
        self.port = port
        self.timeout = timeout
        if endpoint_owner is not None and not callable(endpoint_owner):
            raise ValueError('Invalid endpoint ownership check')
        self._endpoint_owner = endpoint_owner

    def _check_owner(self, *, submitting=False):
        if self._endpoint_owner is not None and self._endpoint_owner() is not True:
            if submitting:
                raise SubmissionUnknown('Managed endpoint ownership lost after submission; reconcile before retry')
            raise EngineError('Managed endpoint ownership is not confirmed')

    def _request(self, method, path, payload=None, *, image=False, submitting=False, empty_ok=False):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        headers = {'Accept': 'image/png' if image else 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json; charset=utf-8'
        self._check_owner()  # No request sent: failure here is definite.
        conn = HTTPConnection(HOST, self.port, timeout=self.timeout)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            self._check_owner(submitting=submitting)
            if response.status != 200:
                if submitting and response.status not in (400, 422):
                    raise SubmissionUnknown(f'Uncertain prompt submission (HTTP {response.status})')
                raise EngineError(f'ComfyUI request rejected (HTTP {response.status})')
            limit = MAX_IMAGE if image else MAX_JSON
            raw = response.read(limit + 1)
            self._check_owner(submitting=submitting)
            if len(raw) > limit:
                raise ValueError('Response exceeds size limit')
            if image:
                if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
                    raise ValueError('Expected PNG data')
                return raw
            if empty_ok and not raw:
                return {}
            return decode_engine_object(raw)
        except (OSError, HTTPException, ValueError) as exc:
            if submitting:
                raise SubmissionUnknown('Prompt submission result is unknown; reconcile before retry') from exc
            raise EngineError('Local ComfyUI connection or response failed') from exc
        finally:
            conn.close()

    def system_stats(self) -> dict:
        return self._request('GET', '/system_stats')

    def object_info(self) -> dict:
        info = self._request('GET', '/object_info')
        if not REQUIRED_NODES.issubset(info):
            raise EngineError('Required SDXL core nodes are missing')
        return info

    def available_models(self) -> list[str]:
        try:
            return checkpoint_names(self.object_info())
        except ValueError as exc:
            raise EngineError('Unable to read checkpoint inventory') from exc

    def submit(self, workflow: dict, client_id: str) -> str:
        model = validate_workflow(workflow)
        client_id = prompt_uuid(client_id)
        if model not in self.available_models():
            raise EngineError('Selected checkpoint is not available')
        data = self._request('POST', '/prompt', {'prompt': workflow, 'client_id': client_id}, submitting=True)
        try:
            if data.get('node_errors') or data.get('error'):
                raise ValueError('Unexpected prompt response')
            return prompt_uuid(data['prompt_id'])
        except (KeyError, ValueError, TypeError) as exc:
            raise SubmissionUnknown('Prompt identifier unavailable; reconcile before retry') from exc

    def history(self, prompt_id: str) -> dict:
        return self._request('GET', '/history/' + prompt_uuid(prompt_id))

    def history_recent(self) -> dict:
        return self._request('GET', '/history?max_items=100')

    def delete_pending(self, prompt_id: str) -> None:
        self._request('POST', '/queue', {'delete': [prompt_uuid(prompt_id)]}, empty_ok=True)

    def cancel_managed(self, prompt_id: str) -> bool:
        """Official atomic single-job route; caller must prove managed capability."""
        data = self._request('POST', '/api/jobs/' + prompt_uuid(prompt_id) + '/cancel', {})
        if set(data) != {'cancelled'} or type(data['cancelled']) is not bool:
            raise EngineError('Invalid managed cancellation acknowledgement')
        return data['cancelled']

    def queue(self) -> dict:
        data = self._request('GET', '/queue')
        if not all(isinstance(data.get(key), list) for key in ('queue_running', 'queue_pending')):
            raise EngineError('Invalid engine queue')
        return data

    def fetch_image(self, image_ref: dict) -> bytes:
        if not isinstance(image_ref, dict) or image_ref.get('type') != 'output':
            raise ValueError('Expected an output image reference')
        filename = relative_name(image_ref.get('filename'))
        folder = relative_name(image_ref.get('subfolder')).replace('\\', '/')
        if not re.fullmatch(r'nearnights/[0-9a-f]{32}', folder) or not re.fullmatch(r'image_\d+_?\.png', filename):
            raise ValueError('Image is outside the app-generated output namespace')
        query = urlencode({'filename': filename, 'subfolder': image_ref['subfolder'], 'type': 'output'})
        return self._request('GET', '/view?' + query, image=True)
