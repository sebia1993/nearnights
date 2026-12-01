"""Expose only verified output records belonging to completed ledger jobs."""
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class GalleryEntry:
    job_id: str
    image: Path | None
    thumbnail: Path | None
    error: str | None


def gallery_entries(store, output_store) -> list[GalleryEntry]:
    entries = []
    for job in store.list_jobs():
        if job['status'] != 'completed':
            continue
        try:
            path = Path(job['output_path'])
            manifest, _ = output_store.read(path)
            if (manifest['job_id'] != job['id'] or manifest['batch_id'] != job['batch_id'] or
                    manifest['prompt_id'] != job['prompt_id'] or manifest['created_at'] != job['created_at'] or
                    manifest['request'] != asdict(job['request']) or
                    manifest.get('observation') != job.get('observation')):
                raise ValueError('Output does not match the job ledger')
            entries.append(GalleryEntry(job['id'], path, path.with_name('thumbnail.png'), None))
        except (OSError, ValueError, KeyError, TypeError):
            entries.append(GalleryEntry(job['id'], None, None, 'Output missing, corrupted, or does not match job'))
    return entries
