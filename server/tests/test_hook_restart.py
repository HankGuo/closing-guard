"""Hub acceptance: two real HTTP servers and real SQLite/CV/PDF, fixed VLM reply.

This does not benchmark MiniCPM, connect to a switch, or contact a notification
service. The existing live-model test remains separate (make e2e).
"""

import io
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.name == "nt", reason="Uvicorn inherited sockets require POSIX")
CHECKLIST = """
id: local_acceptance
name: Local acceptance
checkpoints:
  - id: test_card
    name: Test card
    instruction: Upload a test image
    method: vlm
    critical: true
"""


class LocalVision(BaseHTTPRequestHandler):
    """A deterministic reply only at the model boundary."""

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "fixture-only"}')

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert payload["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        verdict = {"verdict": "pass", "confidence": 0.91, "reason": "fixture-only"}
        body = json.dumps({"choices": [{"message": {"content": json.dumps(verdict)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def local_vision():
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalVision) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join(timeout=5)


@contextmanager
def hub(tmp_path, vision_url):
    env = {
        **os.environ,
        "CG_DB_PATH": str(tmp_path / "hub.db"),
        "CG_RUNS_DIR": str(tmp_path / "runs"),
        "CG_MODELS_DIR": str(tmp_path / "models"),
        "CG_CHECKLIST_DIR": str(tmp_path),
        "CG_VLM_URL": vision_url,
        "CG_OCR_URL": vision_url,
        "CG_JEV_URL": vision_url,
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "CG_ALERT_WEBHOOK_URL": "",
        "CG_HOOK_IDEMPOTENCY_SEC": "300",
        "CG_API_TOKEN": os.environ.get("CG_API_TOKEN", "closing-guard-test-token"),
        "NO_PROXY": "127.0.0.1,localhost",
    }
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fd = listener.fileno()
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--fd", str(fd), "--log-level", "warning"],
            cwd=ROOT / "server",
            env=env,
            pass_fds=(fd,),
        )
        try:
            token = env["CG_API_TOKEN"]
            headers = {"Authorization": f"Bearer {token}"}
            with httpx.Client(base_url=base_url, timeout=30, trust_env=False, headers=headers) as client:
                deadline = time.monotonic() + 25
                while time.monotonic() < deadline and proc.poll() is None:
                    try:
                        if client.get("/api/checklists", timeout=0.5).status_code == 200:
                            break
                    except httpx.TransportError:
                        time.sleep(0.05)
                else:
                    pytest.fail("the local hub did not start")
                yield client
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def test_webhook_to_review_survives_restart(tmp_path):
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    event = {"store_id": "shop", "checklist_id": "local_acceptance", "store_name": "Test shop"}
    review = {"checkpoint_id": "test_card", "action": "confirm", "note": "fixture review"}
    with local_vision() as model_url:
        with hub(tmp_path, model_url) as client:
            first = client.post("/api/hooks/trigger", json=event).raise_for_status().json()
            assert first["session_status"] == "open" and first["capture_count"] == 0
            assert first["notification"]["delivered"] is False
            path = f"/api/sessions/{first['session_id']}"
            assert client.post(path + "/complete").status_code == 409
            assert client.get(path + "/report.html").status_code == 409
            assert client.get(path + "/report.pdf").status_code == 409
            assert client.post(path + "/confirm", json=review).status_code == 400

            bad = io.BytesIO()
            Image.new("RGB", (240, 240), "gray").save(bad, "JPEG")
            upload = {"checkpoint_id": "test_card", "source": "fixture"}
            photo = client.post(path + "/capture", data=upload, files={"file": ("blank.jpg", bad.getvalue())})
            assert photo.raise_for_status().json()["quality"]["ok"] is False
            assert client.post(path + "/confirm", json=review).status_code == 400
            assert client.post(path + "/complete").status_code == 409

            sample = (ROOT / "data/samples/door_locked.jpg").read_bytes()
            preview = client.post(path + "/capture", data=upload, files={"file": ("sample.jpg", sample)})
            assert preview.raise_for_status().json()["verdict"] == "pass"
            assert client.post(path + "/complete").status_code == 409

        with hub(tmp_path, model_url) as client:
            duplicate = client.post("/api/hooks/trigger", json=event).raise_for_status().json()
            assert duplicate["deduplicated"] and duplicate["run_id"] == first["run_id"]
            assert duplicate["session_id"] == first["session_id"]
            assert duplicate["capture_count"] == 2
            assert len(client.get("/api/sessions").json()) == 1
            assert client.get(path).json()["progress"]["pass"] == 1
            assert client.post(path + "/complete").status_code == 409
            client.post(path + "/confirm", json=review).raise_for_status()
            assert client.post(path + "/complete").raise_for_status().json()["status"] == "completed"
            assert client.post(path + "/confirm", json={**review, "action": "reject"}).status_code == 400
            assert client.get(path + "/report.pdf").raise_for_status().content.startswith(b"%PDF")
            assert "fixture review" in client.get(path + "/report.html").raise_for_status().text
            verified = client.get("/api/verify/" + first["session_id"]).json()
            assert verified["valid"] and verified["matches_session"] and verified["count"] == 2
            assert client.get("/api/hooks/runs").json()[0]["session_status"] == "completed"
