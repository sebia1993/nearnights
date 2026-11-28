from pathlib import Path
import uuid
from PIL import Image

def make_thumbnail(path, destination, max_size=512):
    path, destination = Path(path), Path(destination)
    if path.resolve() == destination.resolve() or (destination.exists() and path.samefile(destination)):
        raise ValueError("Thumbnail must not overwrite source")
    if type(max_size) is not int or not 1 <= max_size <= 1024:
        raise ValueError("Invalid thumbnail size")
    temp = destination.with_name("." + destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with Image.open(path) as image:
            if image.format not in ("PNG", "JPEG") or image.width * image.height > 32_000_000:
                raise ValueError("Unsupported thumbnail source")
            # Preserve original aspect ratio, even if JPEG decoder subsamples.
            scale = min(1, max_size / max(image.size))
            size = tuple(max(1, round(v * scale)) for v in image.size)
            if image.format == "JPEG":
                image.draft("RGB", size)
            image.convert("RGB").resize(size, Image.Resampling.LANCZOS).save(temp, format="PNG")
        temp.replace(destination)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Could not create thumbnail") from exc
    finally:
        temp.unlink(missing_ok=True)
    return destination
