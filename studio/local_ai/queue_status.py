"""Read-only, point-in-time diagnostics for the worker's job-list response."""


_ACTIVE = frozenset(('unknown', 'submitted', 'running'))
_WAIT = 'managed_listener_unconfirmed'


def queued_display_rows(rows, runtime):
    """Annotate display copies only; do not claim, retry or alter persisted jobs."""
    if (getattr(getattr(runtime, 'config', None), 'managed', False) is True
            and any(row['status'] == 'queued' for row in rows)
            and not any(row['status'] in _ACTIVE for row in rows)
            and runtime.owns_endpoint() is not True):
        return [dict(row, queue_wait_reason=_WAIT) if row['status'] == 'queued' else row
                for row in rows]
    return rows


def queue_wait_guidance(rows):
    if any(row.get('status') == 'queued' and row.get('queue_wait_reason') == _WAIT for row in rows):
        return '조회 시점 관리형 엔진 소유권 미확인 · 대기 작업 유지 · 기존 엔진/포트 확인 · 자동 재전송 금지'
    return ''
