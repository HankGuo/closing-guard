"""Measure the handover board with a synthetic, temporary 20-session store."""

import statistics
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from app import db, handovers  # noqa: E402


def benchmark():
    with tempfile.TemporaryDirectory() as folder, patch.object(db, "DB_PATH", Path(folder) / "bench.db"):
        db.init_db()
        for _ in range(20):
            db.create_session("Example", "restaurant_closing", "Test")
        select_times = []
        reads = []
        get_conn = db.get_conn
        load_checklist = handovers.load_checklist

        def trace(statement):
            if statement.strip().upper().startswith("SELECT"):
                select_times.append(1)

        def connection():
            conn = get_conn()
            conn.set_trace_callback(trace)
            return conn

        def load(key):
            reads.append(key)
            return load_checklist(key)

        durations = []
        with patch.object(db, "get_conn", connection), patch.object(handovers, "load_checklist", load):
            for index in range(12):
                reads.clear()
                select_times.clear()
                started = time.perf_counter()
                sessions = handovers.board(offset=0, limit=20).sessions
                assert len(sessions) == 20 and all(not item.configuration_missing for item in sessions)
                if index >= 2:
                    durations.append((time.perf_counter() - started) * 1000)
        print(f"SELECTs={len(select_times)}, YAML loads={len(reads)}, median={statistics.median(durations):.2f}ms")


if __name__ == "__main__":
    benchmark()
