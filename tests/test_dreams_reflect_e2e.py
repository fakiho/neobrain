"""Live E2E test for the weekly soul reflection (real LiteLLM gateway).

Skipped unless ``NEOBRAIN_E2E=1``. Runs against a temp copy of the real
workspace persona/dream files — never touches the live SOUL.md. Asserts the
structural guards hold against a real model: growth budget, section/routing
preservation, idempotence of the once-per-day marker.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from neobrain import config, dreams, runtime

REPO = Path(__file__).resolve().parents[1]
WORKSPACE = Path(os.environ.get("NEOBRAIN_E2E_WORKSPACE") or Path.home())
SUNDAY = datetime(2026, 12, 20, 4, 0)  # reflect weekday, fresh marker date

pytestmark = pytest.mark.skipif(
    os.environ.get("NEOBRAIN_E2E") != "1",
    reason="live gateway E2E; set NEOBRAIN_E2E=1",
)


def _load_real_llm_settings(monkeypatch):
    env_file = REPO / ".env"
    if not env_file.exists():
        pytest.skip("no repo .env with gateway settings")
    values: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    if not values.get("NEOBRAIN_LLM_BASE_URL"):
        pytest.skip("no NEOBRAIN_LLM_BASE_URL in .env")
    for key, attr in (
        ("NEOBRAIN_LLM_BASE_URL", "llm_base_url"),
        ("NEOBRAIN_LLM_API_KEY", "llm_api_key"),
        ("NEOBRAIN_LLM_MODEL_STRONG", "llm_model_strong"),
        ("NEOBRAIN_LLM_MODEL_CHEAP", "llm_model_cheap"),
    ):
        if key in values:
            monkeypatch.setattr(config.settings, attr, values[key])
    # The daemon applies UI/DB settings over .env — mirror that so the test
    # hits the same models the live reflect pass would use.
    import sqlite3
    db_path = REPO / "data" / "neobrain.db"
    if db_path.exists():
        try:
            c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            rows = dict(c.execute("SELECT key, value FROM app_settings").fetchall())
            c.close()
        except Exception:
            rows = {}
        for attr in ("llm_model_strong", "llm_model_cheap", "llm_base_url"):
            if attr in rows and rows[attr]:
                try:
                    monkeypatch.setattr(config.settings, attr, json.loads(rows[attr]))
                except Exception:
                    pass


@pytest.fixture
def live_workspace(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "memory" / "dreaming" / "rem").mkdir(parents=True)
    for name in ("IDENTITY.md", "SOUL.md", "USER.md"):
        src = WORKSPACE / name
        if not src.exists():
            pytest.skip(f"missing {src}")
        shutil.copy2(src, ws / name)
    shutil.copy2(WORKSPACE / "DREAMS.md", ws / "DREAMS.md")
    for src in sorted((WORKSPACE / "memory" / "dreaming" / "rem").glob("*.md"))[-14:]:
        shutil.copy2(src, ws / "memory" / "dreaming" / "rem" / src.name)
    for src in (WORKSPACE / "memory").glob("*.md"):
        shutil.copy2(src, ws / "memory" / src.name)
    monkeypatch.setattr(config, "WORKSPACE", ws)
    monkeypatch.setattr(config.settings, "reflect_weekdays", "6")
    return ws


def test_live_reflect_respects_soul_guards(conn, live_workspace, monkeypatch):
    _load_real_llm_settings(monkeypatch)
    soul_before = (live_workspace / "SOUL.md").read_text(encoding="utf-8")
    words_before = len(soul_before.split())
    limit = int(config.settings.reflect_soul_growth_words)

    result = dreams.reflect(conn, runtime, now=SUNDAY)

    assert result["status"] == "ok", json.dumps(result, default=str)
    soul_after = (live_workspace / "SOUL.md").read_text(encoding="utf-8")
    if "SOUL.md" in (result.get("rejected") or []):
        assert soul_after == soul_before
    else:
        assert "## Boundaries" in soul_after
        assert "Critical Routing Rule" in soul_after
        assert len(soul_after.split()) <= words_before + limit

    # Once-per-day marker: a second call same day must skip without an LLM call.
    second = dreams.reflect(conn, runtime, now=SUNDAY)
    assert second["status"] == "skipped"
    assert second["reason"] == "already-ran-today"
