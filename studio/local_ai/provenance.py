"""Publisher reference for SDXL Base 1.0; not runtime or inference approval."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelReference:
    filename: str
    revision: str
    sha256: str
    size_bytes: int
    license_id: str
    source_url: str
    license_url: str


_REVISION = 'f298da3c058bd8f1f1c62f3ecfa775244a243897'
_REPO = 'https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0'
SDXL_BASE_REFERENCE = ModelReference(
    filename='sd_xl_base_1.0.safetensors',
    revision=_REVISION,
    sha256='31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b',
    size_bytes=6938078334,
    license_id='CreativeML Open RAIL++-M',
    source_url=f'{_REPO}/commit/{_REVISION}',
    license_url=f'{_REPO}/blob/{_REVISION}/LICENSE.md',
)


def match_official_sdxl(proof) -> ModelReference:
    """Compare existing local-file evidence; do not infer engine loading or consent."""
    ref = SDXL_BASE_REFERENCE
    if (getattr(proof, 'status', None) != 'local_file_matched'
            or getattr(proof, 'sha256', None) != ref.sha256
            or type(getattr(proof, 'size_bytes', None)) is not int
            or proof.size_bytes != ref.size_bytes):
        raise ValueError('Local file evidence does not match the official SDXL Base reference')
    return ref


def verify_official_sdxl(info):
    """Explicit read-only verification of a unique inventory candidate, no downloads."""
    from .models import verify_checkpoint

    ref = SDXL_BASE_REFERENCE
    if (type(info.size_bytes) is not int or info.size_bytes != ref.size_bytes):
        raise ValueError('Checkpoint size does not match official SDXL Base')
    proof = verify_checkpoint(info, ref.sha256)
    match_official_sdxl(proof)
    return proof
