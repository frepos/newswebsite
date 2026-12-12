"""Thread-safe observation of the work performed by one collection run."""
from copy import deepcopy
from threading import Lock
from time import time


class Workflow:
    def __init__(self):
        self._lock = Lock()
        self._data = {"active": None, "stages": {}, "edges": [], "publishers": {}}

    def advance(self, stage, *, previous_state="done", previous_metrics=None, publishers=None, **metrics):
        with self._lock:
            now = time()
            previous = self._data["active"]
            if previous:
                details = self._data["stages"][previous]
                details.update(previous_metrics or {})
                details.update(state=previous_state, ended=now)
                self._data["edges"].append([previous, stage])
            self._data["active"] = stage
            self._data["stages"][stage] = {"state": "running", "started": now, **metrics}
            if publishers is not None:
                self._data["publishers"] = {key: {"name": name, "state": "queued"} for key, name in publishers}

    def note(self, **metrics):
        with self._lock:
            self._data["stages"][self._data["active"]].update(metrics)

    def publisher(self, key, name, state, *, items=None):
        with self._lock:
            row = self._data["publishers"].setdefault(key, {"name": name})
            row["state"] = state
            if state == "running":
                row["started"] = time()
            else:
                row.update(ended=time(), items=items)

    @staticmethod
    def _finish(data):
        active = data["active"]
        if active:
            data["stages"][active].update(state="done", ended=time())
            data["active"] = None

    def finish(self):
        with self._lock:
            self._finish(self._data)

    def snapshot(self, *, committing=False):
        with self._lock:
            snapshot = deepcopy(self._data)
        if committing:
            # The saved snapshot is visible only after its transaction commits.
            self._finish(snapshot)
        return snapshot
