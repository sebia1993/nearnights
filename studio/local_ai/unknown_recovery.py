"""Explicit selected-job reconciliation and bounded operator guidance.

An unknown job is not eligible for a new submission or a forced terminal
transition. The session worker calls this under its existing ledger lease.
"""


def recheck_unknown(controller, job_id):
    row = controller.store.get(job_id)
    active = controller._active()
    if row['status'] != 'unknown' or active is None or active['id'] != job_id:
        raise ValueError('Select the current unknown job for reconciliation')
    controller.reconcile()
    return controller.store.get(job_id)


def recovery_guidance(row):
    if not row:
        return ''
    if row.get('status') == 'retired_unknown':
        return '결과 미확인 보존 · 관리형 엔진 재시작 후 기존 대기 작업 재개 허용 · 이 작업의 성공/실패/취소는 미확정 · 재시도 금지.'
    reason = row.get('error')
    if row.get('status') in ('failed', 'cancelled'):
        from .execution_failure import OOM, DEVICE, HALTED
        if reason == OOM:
            return '엔진 메모리 부족 · 해당 배치 중단 · VRAM/RAM과 생성 설정 확인 후 수동 재시도 · 자동 CPU 전환 없음.'
        if reason == DEVICE:
            return '가속기 오류 · 해당 배치 중단 · 장치와 드라이버 확인 후 수동 재시도 · 자동 CPU 전환 없음.'
        if reason == HALTED:
            return '동일 배치의 메모리/가속기 오류로 미실행 작업 취소 · 수동 재시도만 가능.'
        return ''
    if row.get('status') != 'unknown':
        return ''
    messages = {
        'Submission uncertain; reconcile before retry': '전송 결과 미확인: 기존 엔진과 작업 이력을 확인하세요.',
        'Prompt binding conflict; reconcile before retry': '작업 식별자 충돌: 기존 엔진의 작업 이력을 확인하세요.',
        'Engine connection lost; awaiting reconciliation': '연결 끊김: 기존 엔진과 연결 상태를 복구하세요.',
        'No unique matching engine record; do not resubmit': '일치하는 이력 없음 또는 충돌: 기존 엔진의 큐와 이력을 확인하세요.',
        'Managed cancellation outcome uncertain; reconcile history': '관리형 취소 결과 미확인: 엔진 작업 이력을 확인하세요.',
        'Queue deletion outcome uncertain': '대기 작업 취소 결과 미확인: 기존 엔진의 큐와 이력을 확인하세요.',
        'Missing terminal engine evidence': '종료 이력 미확인: 기존 엔진의 이력을 확인하세요.',
        'Output retrieval or storage failed; recover without regeneration': '출력 저장 실패: 기존 엔진과 원래 저장 경로를 복구하세요.',
    }
    message = messages.get(reason, '작업 결과 미확인: 기존 엔진과 저장 경로를 확인하세요.') if isinstance(reason, str) else '작업 결과 미확인: 기존 엔진과 저장 경로를 확인하세요.'
    if row.get('cancel_requested'):
        message += ' 취소 요청은 아직 최종 확인되지 않았습니다.'
    return message + ' 상태 재확인 가능 · 자동 재전송 금지.'
