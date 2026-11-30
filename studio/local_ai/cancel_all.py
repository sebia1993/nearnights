"""Ledger-only shutdown cancellation; the controller still reconciles active work."""


def request_cancel_all(conn, stamp):
    """Update only unfinished jobs inside the caller's write transaction."""
    return conn.execute("""UPDATE jobs SET
        status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
        cancel_requested=1, updated_at=?
        WHERE status IN ('queued','unknown','submitted','running')
          AND (status='queued' OR cancel_requested=0)""", (stamp,)).rowcount
