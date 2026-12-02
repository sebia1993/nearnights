"""Ledger-only shutdown cancellation; the controller still reconciles active work."""


def request_cancel_all(conn, stamp, *, exclude_retired=False):
    """Update only unfinished jobs inside the caller's write transaction."""
    retired_guard = ' AND NOT EXISTS (SELECT 1 FROM job_retirements WHERE job_id=jobs.id)' if exclude_retired else ''
    return conn.execute("""UPDATE jobs SET
        status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
        cancel_requested=1, updated_at=?
        WHERE status IN ('queued','unknown','submitted','running')
          AND (status='queued' OR cancel_requested=0)""" + retired_guard, (stamp,)).rowcount
