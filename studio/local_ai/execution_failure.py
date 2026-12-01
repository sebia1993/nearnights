"""Classify definite engine failure without persisting engine text; stop unsafe batches."""

OOM = 'Engine reported out of memory; batch stopped'
DEVICE = 'Engine reported accelerator failure; batch stopped'
GENERIC = 'Engine reported unsuccessful execution'
HALTED = 'Batch stopped after engine memory or accelerator failure'


def execution_failure_reason(status, prompt_id):
    """Accept only a single structured error for the already reconciled prompt."""
    if not isinstance(status, dict) or status.get('status_str') != 'error' or status.get('completed') is not False:
        return GENERIC
    messages = status.get('messages')
    if not isinstance(messages, list):
        return GENERIC
    errors = []
    for event in messages:
        if not isinstance(event, list) or len(event) != 2 or event[0] != 'execution_error':
            continue
        data = event[1]
        if not isinstance(data, dict) or data.get('prompt_id') != prompt_id:
            continue
        errors.append(data.get('exception_type'))
    if len(errors) != 1:
        return GENERIC
    if errors[0] in ('torch.OutOfMemoryError', 'torch.cuda.OutOfMemoryError'):
        return OOM
    if errors[0] == 'torch.AcceleratorError':
        return DEVICE
    return GENERIC


def record_execution_failure(conn, job_id, reason, stamp):
    """Called inside the ledger write transaction; never submit or cancel remotely."""
    if reason not in (OOM, DEVICE, GENERIC):
        raise ValueError('Unrecognized execution failure')
    row = conn.execute('SELECT batch_id,status,cancel_requested,prompt_id FROM jobs WHERE id=?', (job_id,)).fetchone()
    if row is None or row['status'] not in ('submitted', 'running') or not row['prompt_id']:
        raise ValueError('Invalid execution failure transition')
    cancelled = bool(row['cancel_requested'])
    conn.execute('UPDATE jobs SET status=?,error=?,output_path=NULL,updated_at=? WHERE id=?',
                 ('cancelled' if cancelled else 'failed', None if cancelled else reason, stamp, job_id))
    if reason in (OOM, DEVICE):
        conn.execute("UPDATE jobs SET status='cancelled',cancel_requested=1,error=?,updated_at=? "
                     "WHERE batch_id=? AND status='queued'", (HALTED, stamp, row['batch_id']))
