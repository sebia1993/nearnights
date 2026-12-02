"""Explicit managed-engine recovery without inventing a terminal job outcome."""


def ensure_retirement_table(conn):
    # Additive schema: an older app sees the raw unknown and safely blocks.
    conn.execute('CREATE TABLE IF NOT EXISTS job_retirements ('
                 'job_id TEXT PRIMARY KEY REFERENCES jobs(id), retired_at TEXT NOT NULL)')


def retire_unknown_row(conn, job_id, stamp):
    """Caller owns the write transaction and has proven a dedicated reset."""
    active = conn.execute("SELECT id,status FROM jobs WHERE status IN ('unknown','submitted','running') "
                          "AND NOT EXISTS (SELECT 1 FROM job_retirements WHERE job_id=jobs.id)").fetchall()
    if [tuple(row) for row in active] != [(job_id, 'unknown')]:
        raise ValueError('Unresolved job changed; recovery refused')
    conn.execute('INSERT INTO job_retirements(job_id,retired_at) VALUES (?,?)', (job_id, stamp))


def restart_for_recovery(runtime, client, matches, check_binding):
    """Reset only the proven dedicated process; do not infer cancellation.

    Empty queue is a precondition for reset, not proof of any job outcome.
    Caller must have explicit operator confirmation and persist retirement
    only after this returns successfully, under the same worker lease.
    """
    def owner():
        if (getattr(getattr(runtime, 'config', None), 'managed', False) is not True
                or runtime.owns_endpoint() is not True):
            raise RuntimeError('Dedicated managed endpoint ownership is required')

    def empty_queue():
        queue = client.queue()
        if queue.get('queue_pending') != [] or queue.get('queue_running') != []:
            raise RuntimeError('Engine has unfinished or unidentified work')
        return queue

    owner()
    check_binding()
    queue = empty_queue()
    if matches(queue) != {}:
        raise RuntimeError('Existing or conflicting job evidence; reconcile instead')
    check_binding()
    owner()
    runtime.stop()
    if runtime.owns_process() is not False:
        raise RuntimeError('Dedicated process termination not established')
    runtime.start()
    owner()
    empty_queue()
    if client.history_recent() != {}:
        raise RuntimeError('Fresh engine history is not empty')
    check_binding()
    owner()
