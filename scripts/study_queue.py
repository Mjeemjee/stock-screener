"""Private retry turns for research and lab quotes, separate from formal prices."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
import json
from pathlib import Path

from screener.tracking import instant, write_json

# Worker returns None after a real failed request. It must use DEFERRED only
# when the shared deadline expired before it could start the request.
DEFERRED = object()


def _alternate(left, right):
    a, b = deque(left), deque(right)
    while a or b:
        if a:
            yield a.popleft()
        if b:
            yield b.popleft()


def order(needed, attempts):
    """Alternate exchanges, then exact pairs vs panel refreshes, then new vs retry."""
    stamps = sorted(attempts, key=lambda code: instant(attempts[code]))
    age = {code: i for i, code in enumerate(stamps)}

    def interleave(a, b):
        # Resume with the side served less recently, even across one-slot runs.
        def last(side):
            return max((age.get(code, -1) for code in side), default=-1)
        return list(_alternate(b, a) if last(b) < last(a) else _alternate(a, b))

    def lane(market, due):
        codes = [c for c in needed if c.startswith(market + ".") and bool(needed[c]) == due]
        new = deque(sorted(c for c in codes if c not in age))
        retries = deque(sorted((c for c in codes if c in age), key=age.get))
        turns = []
        while new or retries:
            # Let an unseen ticker through promptly. Keep every fourth slot
            # for retries while there is a backlog of both.
            retry = retries and (not new or len(turns) % 4 == 3)
            turns.append((retries if retry else new).popleft())
        return turns

    def market(m):
        return interleave(lane(m, True), lane(m, False))

    queue = interleave(market("HK"), market("US"))
    if len(queue) != len(needed):
        raise ValueError("Unknown study market")
    return queue


def dispatch(archive, kind, needed, now, worker, *, workers=3):
    """Run inside the existing disposable study stage. Persist only attempted names."""
    if kind not in ("research", "lab") or now.tzinfo is None:
        raise ValueError("Invalid study retry scope")
    path = Path(archive) / kind / "fetch_attempts.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Linked study attempts")
    saved = json.loads(path.read_bytes()) if path.exists() else {}
    if not isinstance(saved, dict):
        raise ValueError("Invalid study attempts")
    attempts = {c: t for c, t in saved.items() if c in needed}
    queue = order(needed, attempts)
    stamp = now.astimezone(timezone.utc).isoformat()
    issued = []
    if queue:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for code, result in zip(queue, pool.map(worker, queue)):
                if result is DEFERRED:
                    continue
                attempts.pop(code, None)
                attempts[code] = stamp
                issued.append((code, result))
    if issued or saved != attempts:
        write_json(path, attempts)
    return issued
