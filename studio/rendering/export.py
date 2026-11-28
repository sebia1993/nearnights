from PIL import Image

def inspect_output(path, width, height, image_format):
    if image_format not in ("PNG", "JPEG") or type(width) is not int or type(height) is not int or not (0 < width * height <= 32_000_000):
        raise ValueError("Invalid expected image properties")
    try:
        with Image.open(path) as image:
            if image.format != image_format or image.size != (width, height):
                raise ValueError("Image format or resolution mismatch")
            image.verify()
        with Image.open(path) as image:
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid or incomplete image") from exc
