import io
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import adk_optimizer as opt  # noqa: E402
import app as app_module  # noqa: E402

SKILL = "---\nname: demo\ndescription: d\n---\n# Demo\n"


class FakeOptimizer:
    async def analyze(self, md):
        return opt.AnalysisOutput(
            scenarios=[opt.Scenario(id="s1", name="One", prompt="hi")],
            evals=[opt.Criterion(id="e1", question="Is it polite?")],
        )

    async def optimize(self, md, scenarios, evals, max_rounds, target, should_stop):
        yield {"type": "baseline", "score": 0.5, "passed": 1, "total": 2}
        yield {"type": "done", "stopped": False, "baseline_score": 0.5, "final_score": 1.0,
               "final_skill_md": md + "\nBe polite.\n", "history": [],
               "changelog": [{"round": 1, "strategy": "add_constraint", "change": "polite",
                              "root_cause": "x", "score": 1.0, "kept": True}]}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "optimizer_factory", lambda model: FakeOptimizer())
    app_module.sessions.clear()
    return TestClient(app_module.app)


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def upload(client, files=None):
    data = make_zip(files or {"demo/SKILL.md": SKILL})
    r = client.post("/api/upload", files={"file": ("s.zip", data, "application/zip")})
    return r


def test_full_flow(client):
    sid = upload(client).json()["session_id"]
    r = client.post("/api/analyze", json={"session_id": sid, "api_key": "k"})
    assert r.status_code == 200 and r.json()["scenarios"][0]["id"] == "s1"
    assert client.post(f"/api/start/{sid}", json={"max_rounds": 3}).status_code == 200
    body = client.get(f"/api/stream/{sid}").text
    assert '"type": "done"' in body
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/download/{sid}").content))
    assert "Be polite." in z.read("demo/SKILL.md").decode()
    assert "CHANGELOG.md" in "".join(z.namelist())


def test_missing_skill_md(client):
    assert upload(client, {"a/readme.txt": "x"}).status_code == 400


def test_bad_model_rejected(client):
    sid = upload(client).json()["session_id"]
    r = client.post("/api/analyze", json={"session_id": sid, "api_key": "k", "model": "gpt-4"})
    assert r.status_code == 400


def test_requires_key(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    sid = upload(client).json()["session_id"]
    assert client.post("/api/analyze", json={"session_id": sid}).status_code == 400


def test_models_and_health(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "default" in client.get("/api/models").json()
