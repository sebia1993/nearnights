"""Selected completed-job preview and explicit, non-overwriting image export."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path

from PIL import Image
from .storage_guard import DirectoryIdentity
from .local_paths import resolve_local_path
from .export_io import write_exclusive

MAX_PNG = 32 * 1024 * 1024


@dataclass(frozen=True)
class ResultPreview:
    job_id: str
    model_id: str
    seed: int
    width: int
    height: int
    png: bytes


def _verified(store, outputs, job_id):
    row = store.get(job_id)
    if row['id'] != job_id or row['status'] != 'completed' or not row['output_path']:
        raise ValueError('Select a completed job')
    path = Path(row['output_path'])
    manifest, image = outputs.read(path)
    if (manifest['job_id'] != job_id or manifest['batch_id'] != row['batch_id'] or
            manifest['prompt_id'] != row['prompt_id'] or manifest['created_at'] != row['created_at'] or
            manifest['request'] != asdict(row['request']) or
            manifest.get('observation') != row.get('observation')):
        raise ValueError('Output does not match ledger')
    return row, path, manifest, image


def preview_result(store, outputs, job_id):
    row, _, _, image = _verified(store, outputs, job_id)
    request = row['request']
    image.thumbnail((320, 320), Image.Resampling.LANCZOS)
    stream = BytesIO()
    image.save(stream, format='PNG')
    return ResultPreview(job_id, request.model_id, request.seed, request.width, request.height, stream.getvalue())


def _write_payload(stream, payload):
    stream.write(payload)
    stream.flush()
    os.fsync(stream.fileno())


def export_result(store, outputs, job_id, dest):
    _, path, manifest, image = _verified(store, outputs, job_id)
    dest = Path(dest).expanduser().absolute()
    if dest.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
        raise ValueError('Choose PNG or JPEG')
    parent = resolve_local_path(dest.parent, strict=True)
    if str(parent.anchor).startswith(('\\\\', '//')):
        raise ValueError('Select a local export directory')
    guard = DirectoryIdentity(parent)
    dest = parent / dest.name
    if path.is_symlink() or not path.is_file():
        raise ValueError('Original image unavailable')
    with path.open('rb') as stream:
        raw = stream.read(MAX_PNG + 1)
    if len(raw) > MAX_PNG or sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('Original image checksum mismatch')
    outputs._check_root()
    if dest.suffix.lower() == '.png':
        payload = raw
    else:
        stream = BytesIO()
        image.save(stream, format='JPEG', quality=95)
        payload = stream.getvalue()
    return write_exclusive(guard, dest, payload, writer=_write_payload)


def show_preview(parent, result):
    """Display only a bounded, in-memory preview on the Tk thread."""
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageTk
    with Image.open(BytesIO(result.png)) as image:
        if image.format != 'PNG' or max(image.size) > 320:
            raise ValueError('Invalid preview image')
        image.load()
        window = tk.Toplevel(parent)
        window.title('Local AI · ' + result.job_id)
        window._preview_image = ImageTk.PhotoImage(image, master=window)
    ttk.Label(window, image=window._preview_image).pack(padx=12, pady=12)
    ttk.Label(window, text=f'{result.width} × {result.height} · Seed {result.seed}\n{result.model_id}', wraplength=400).pack(padx=12, pady=(0, 12))
    return window
