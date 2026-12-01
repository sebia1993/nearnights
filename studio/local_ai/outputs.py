"""Bounded image decoding and immutable, recoverable per-job output folders."""
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import zlib

from PIL import Image
from .storage_guard import DirectoryIdentity, StagedOutput
from .observations import canonical_observation
from .client import MAX_IMAGE, prompt_uuid
from .workflow import GenerationRequest, job_hex, validate_request

MAX_METADATA = 256 * 1024
MAX_THUMBNAIL = 2 * 1024 * 1024
THUMBNAIL_EDGE = 320
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
SOURCE_FIELDS = {'job_id', 'batch_id', 'prompt_id', 'request', 'created_at'}


def _bounded_read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing or unsafe output file')
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Output file exceeds limit')
    return raw


def _decode_png(raw, expected):
    if not isinstance(raw, bytes) or not 33 <= len(raw) <= MAX_IMAGE or not raw.startswith(PNG_SIGNATURE):
        raise ValueError('Invalid PNG size or signature')
    if raw[8:16] != b'\x00\x00\x00\rIHDR' or tuple(int.from_bytes(raw[i:i+4], 'big') for i in (16, 20)) != expected:
        raise ValueError('Unexpected PNG dimensions')
    pos = 8
    while pos + 12 <= len(raw):
        length = int.from_bytes(raw[pos:pos+4], 'big')
        end = pos + 12 + length
        if end > len(raw):
            raise ValueError('Truncated PNG chunk')
        chunk = raw[pos+4:end-4]
        if zlib.crc32(chunk) != int.from_bytes(raw[end-4:end], 'big'):
            raise ValueError('PNG CRC mismatch')
        pos = end
        if chunk[:4] == b'IEND':
            if length or pos != len(raw):
                raise ValueError('Invalid PNG end')
            break
    else:
        raise ValueError('Missing PNG end')
    try:
        with Image.open(BytesIO(raw)) as img:
            if img.format != 'PNG' or img.size != expected or getattr(img, 'n_frames', 1) != 1:
                raise ValueError('Unexpected image format, dimensions, or frame count')
            img.verify()
        with Image.open(BytesIO(raw)) as img:
            img.load()
            return img.convert('RGB')
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('PNG decoding failed') from exc


def _thumbnail_size(expected):
    """Canonical aspect-preserving size for the validated SDXL resolution grid."""
    width, height = expected
    if width >= height:
        return THUMBNAIL_EDGE, round(THUMBNAIL_EDGE * height / width)
    return round(THUMBNAIL_EDGE * width / height), THUMBNAIL_EDGE


def _canonical_metadata(job_id, metadata):
    if not isinstance(metadata, dict) or set(metadata) not in (SOURCE_FIELDS, SOURCE_FIELDS | {'observation'}):
        raise ValueError('Unexpected output metadata fields')
    if job_hex(job_id) != job_id or metadata['job_id'] != job_id or job_hex(metadata['batch_id']) != metadata['batch_id']:
        raise ValueError('Invalid output identity')
    prompt_uuid(metadata['prompt_id'])
    if not isinstance(metadata['created_at'], str) or not 1 <= len(metadata['created_at']) <= 100:
        raise ValueError('Invalid output timestamp')
    try:
        request = validate_request(GenerationRequest(**metadata['request']))
    except (TypeError, ValueError) as exc:
        raise ValueError('Invalid output generation parameters') from exc
    if request.count != 1:
        raise ValueError('Expected a single image job')
    normalized = dict(metadata, request=asdict(request))
    if 'observation' in normalized:
        normalized['observation'] = canonical_observation(normalized['observation'], request.model_id)
    return normalized, (request.width, request.height)


def _json_bytes(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2).encode('utf-8')
    if len(raw) > MAX_METADATA:
        raise ValueError('Output metadata exceeds limit')
    return raw


class OutputStore:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self._root_guard = DirectoryIdentity(self.root)

    def _check_root(self):
        self._root_guard.check()

    def _folder(self, job_id):
        self._check_root()
        if job_hex(job_id) != job_id:
            raise ValueError('Invalid output job ID')
        folder = self.root / job_id
        if folder.is_symlink() or getattr(folder, 'is_junction', lambda: False)() or folder.resolve() != folder:
            raise ValueError('Unsafe output folder')
        return folder

    def read(self, path: Path):
        """Validate published contents and return metadata plus decoded original."""
        path = Path(path)
        folder = self._folder(path.parent.name)
        if path != folder / 'image.png':
            raise ValueError('Image is outside the expected job folder')
        manifest = json.loads(_bounded_read(folder / 'manifest.json', MAX_METADATA))
        if not isinstance(manifest, dict) or manifest.get('schema') != 1 or manifest.get('status') != 'completed':
            raise ValueError('Invalid output manifest')
        fields = SOURCE_FIELDS | ({'observation'} if 'observation' in manifest else set())
        meta, expected = _canonical_metadata(folder.name, {k: manifest.get(k) for k in fields})
        raw = _bounded_read(path, MAX_IMAGE)
        if sha256(raw).hexdigest() != manifest.get('sha256'):
            raise ValueError('Original image checksum mismatch')
        thumb = _bounded_read(folder / 'thumbnail.png', MAX_THUMBNAIL)
        if sha256(thumb).hexdigest() != manifest.get('thumbnail_sha256'):
            raise ValueError('Thumbnail checksum mismatch')
        _decode_png(thumb, _thumbnail_size(expected)).close()
        decoded = _decode_png(raw, expected)
        self._check_root()
        return manifest, decoded

    def save(self, job_id: str, png: bytes, metadata: dict) -> Path:
        metadata, expected = _canonical_metadata(job_id, metadata)
        folder = self._folder(job_id)
        image = _decode_png(png, expected)
        digest = sha256(png).hexdigest()
        if folder.exists():
            return self._existing(folder, digest, metadata)
        image = image.resize(_thumbnail_size(expected), Image.Resampling.LANCZOS, reducing_gap=2.0)
        stream = BytesIO()
        image.save(stream, format='PNG')
        thumb = stream.getvalue()
        manifest = dict(metadata, schema=1, status='completed', sampler='euler', scheduler='normal',
                        sha256=digest, thumbnail_sha256=sha256(thumb).hexdigest(),
                        saved_at=datetime.now(timezone.utc).isoformat())
        raw_meta = _json_bytes(manifest)
        if shutil.disk_usage(self.root).free < len(png)+len(thumb)+len(raw_meta)+65536:
            raise OSError('Insufficient disk space for image output')
        with StagedOutput(self._root_guard) as stage:
            stage.write('image.png', png)
            stage.write('thumbnail.png', thumb)
            stage.write('manifest.json', raw_meta)
            if self._folder(job_id).exists() or not stage.publish(folder):
                return self._existing(folder, digest, metadata)
            return folder / 'image.png'

    def _existing(self, folder, digest, metadata):
        path = folder / 'image.png'
        manifest, _ = self.read(path)
        if (manifest['sha256'] != digest or manifest.get('observation') != metadata.get('observation')
                or any(manifest.get(k) != v for k, v in metadata.items())):
            raise FileExistsError('Existing job output differs; not overwritten')
        return path

    def thumbnail(self, path: Path) -> Path:
        self.read(path)
        return Path(path).with_name('thumbnail.png')

    def export_jpeg(self, path: Path, dest: Path, quality: int=95) -> Path:
        if type(quality) is not int or not 1 <= quality <= 100:
            raise ValueError('Invalid JPEG quality')
        _, image = self.read(path)
        dest = Path(dest).expanduser().absolute()
        if dest.suffix.lower() not in ('.jpg', '.jpeg') or not dest.parent.is_dir():
            raise ValueError('Select an existing export folder and JPEG filename')
        dest = dest.parent.resolve() / dest.name
        stream = BytesIO()
        image.save(stream, format='JPEG', quality=quality)
        # Exclusive create: never overwrite the original or an existing export.
        with dest.open('xb') as file:
            try:
                file.write(stream.getvalue())
                file.flush()
                os.fsync(file.fileno())
            except BaseException:
                file.close()
                dest.unlink(missing_ok=True)
                raise
        return dest
