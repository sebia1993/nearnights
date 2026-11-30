"""Reject conflicting engine records before adopting, deleting or finishing a prompt."""


def collect_matches(queue, history, job, match):
    """Return matching records, or None on conflicting identity/queue evidence.

    Queue is read before history; a single matching queue entry followed by
    matching terminal history is a normal transition between snapshots.
    """
    found = {}
    queue_counts = {}
    conflicts = set()
    for state, entries in (('pending', queue['queue_pending']), ('running', queue['queue_running'])):
        for entry in entries:
            # An unidentified queue row makes the snapshot ambiguous. Do not
            # adopt history or issue a deletion on incomplete identity evidence.
            if not isinstance(entry, (list, tuple)) or len(entry) < 2 or not isinstance(entry[1], str) or not entry[1]:
                return None
            key = entry[1]
            queue_counts[key] = queue_counts.get(key, 0) + 1
            pid = match(entry, job)
            if pid == key:
                found[pid] = (state, None)
            else:
                conflicts.add(key)
    for key, record in history.items():
        pid = match(record.get('prompt'), job) if isinstance(record, dict) else None
        if pid is not None and pid != key:
            return None
        if pid == key:
            found[pid] = ('history', record)
        else:
            conflicts.add(key)
    relevant = set(found)
    if job['prompt_id'] is not None:
        relevant.add(job['prompt_id'])
    if relevant & conflicts or any(queue_counts.get(pid, 0) > 1 for pid in relevant):
        return None
    return found
