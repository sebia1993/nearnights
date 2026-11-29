"""Read-only, ledger-derived progress for the selected generation batch."""
from collections import Counter


def selected_batch_summary(rows, selected_id):
    batch_id = next((row.get('batch_id') for row in rows if row['id'] == selected_id), None)
    if not batch_id:
        return '작업 선택 시 배치별 진행률 표시'
    counts = Counter(row['status'] for row in rows if row.get('batch_id') == batch_id)
    total = sum(counts.values())
    completed = counts['completed']
    queued = counts['queued']
    active = counts['submitted'] + counts['running']
    failed = counts['failed']
    cancelled = counts['cancelled']
    uncertain = total - completed - queued - active - failed - cancelled
    return (f'선택 배치 {batch_id[:12]} · 완료 {completed}/{total} · 대기 {queued} · 실행 {active}'
            f' · 실패 {failed} · 취소 {cancelled} · 확인 필요 {uncertain}')
