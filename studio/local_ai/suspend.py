"""Explicitly suspend a session with unresolved engine evidence, not its jobs."""


def suspend_unknown(store, runtime, expected_job_id):
    """Called under the worker lease after explicit operator confirmation.

    The managed process may be stopped by its owner; external processes are
    never stopped. Keep all ledger states, cancellation requests and outputs
    unchanged. Reconnection must reconcile the original unknown before dispatch.
    """
    rows = store.list_jobs()
    unresolved = [row['id'] for row in rows if row['status'] == 'unknown']
    if (unresolved != [expected_job_id] or any(
            row['status'] not in ('unknown', 'queued', 'completed', 'failed', 'cancelled', 'retired_unknown')
            for row in rows)):
        raise RuntimeError('Unresolved job changed; refresh before suspending')
    if runtime.owns_process():
        runtime.stop()
