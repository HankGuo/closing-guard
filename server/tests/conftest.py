import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

# Existing Hub tests talk to the API as an authenticated local client.
# Auth-specific tests override or omit this header on purpose.
os.environ.setdefault("CG_API_TOKEN", "closing-guard-test-token")


def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ['CG_API_TOKEN']}"}


def pytest_collection_modifyitems(config, items):
    if os.getenv("CG_E2E") == "1":
        return
    skip_e2e = pytest.mark.skip(reason="set CG_E2E=1 and start the local model servers to run real e2e tests")
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip_e2e)
