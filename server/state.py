"""Các đối tượng dùng chung của server (tạo một lần, theo cấu hình)."""
from __future__ import annotations

import threading

from .config import settings
from .db import DB
from .services import Jobs, LiveGraph, Verifier, make_agent_job, run_eval_job

_lock = threading.Lock()
_state: dict = {}


def get() -> dict:
    with _lock:
        if not _state:
            db = DB(settings.db_path)
            live = LiveGraph()
            verifier = Verifier(db, live)
            jobs = Jobs(db)
            jobs.register("eval", run_eval_job)
            jobs.register("agent", make_agent_job(verifier, live))
            _state.update(db=db, live=live, verifier=verifier, jobs=jobs)
        return _state


def db() -> DB:
    return get()["db"]


def live() -> LiveGraph:
    return get()["live"]


def verifier() -> Verifier:
    return get()["verifier"]


def jobs() -> Jobs:
    return get()["jobs"]


def reset_for_tests():
    with _lock:
        _state.clear()
