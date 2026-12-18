"""FastAPI server: uploads, config, SSE streaming, download."""
from __future__ import annotations

import asyncio
import io
import json
import os
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

import adk_optimizer as opt

MAX_TOTAL = 10 * 1024 * 1024
MAX_FILE = 1 * 1024 * 1024
MAX_FILES = 50
MAX_ROUNDS = 50
SESSION_TTL = 3600
TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".py", ".js", ".ts", ".tsx", ".jsx",
            ".sh", ".toml", ".csv", ".html", ".css", ".xml", ".ini", ".cfg", ""}
EXAMPLES_DIR = Path(os.environ.get("EXAMPLES_DIR", Path(__file__).resolve().parent.parent / "examples"))

app = FastAPI(title="Self-Improving Agent Skills")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

sessions: dict[str, dict] = {}


def optimizer_factory(model: str | None):
    return opt.SkillOptimizer(model)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _purge() -> None:
    now = time.time()
    for sid in [s for s, v in sessions.items() if now - v["created"] > SESSION_TTL]:
        sessions.pop(sid, None)


def _get(sid: str) -> dict:
    _purge()
    s = sessions.get(sid)
    if not s:
        raise HTTPException(404, "Session not found or expired")
    return s


def _safe_path(raw: str) -> str | None:
    p = PurePosixPath(raw.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or "__MACOSX" in p.parts or p.name.startswith("."):
        return None
    return str(p)


def _new_session(files: dict[str, str]) -> dict:
    if len(files) > MAX_FILES:
        raise HTTPException(400, f"Too many files (max {MAX_FILES})")
    if sum(len(v.encode()) for v in files.values()) > MAX_TOTAL:
        raise HTTPException(400, "Upload exceeds 10MB")
    # Strip a single shared top-level folder
    tops = {p.split("/")[0] for p in files if "/" in p}
    if len(tops) == 1 and all("/" in p for p in files):
        files = {p.split("/", 1)[1]: v for p, v in files.items()}
    if "SKILL.md" not in files:
        raise HTTPException(400, "SKILL.md not found at the skill root")
    sid = uuid.uuid4().hex
    sessions[sid] = {
        "id": sid, "created": time.time(), "files": files, "api_key": None,
        "scenarios": [], "evals": [], "events": [], "task": None, "stop": False,
        "finished": False, "result": None, "name": _skill_name(files["SKILL.md"]),
    }
    return sessions[sid]


def _skill_name(md: str) -> str:
    for line in md.splitlines()[:15]:
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return "skill"


def _read_entry(name: str, data: bytes) -> tuple[str, str]:
    path = _safe_path(name)
    if not path:
        raise HTTPException(400, f"Unsafe path: {name}")
    if len(data) > MAX_FILE:
        raise HTTPException(400, f"{name} exceeds 1MB")
    if Path(path).suffix.lower() not in TEXT_EXT:
        raise HTTPException(400, f"{name}: only text files are supported")
    try:
        return path, data.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, f"{name} is not valid UTF-8 text")


def _prepare(s: dict, api_key: str | None, model: str | None) -> str:
    if api_key:
        s["api_key"] = api_key
    key = s.get("api_key") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise HTTPException(400, "A Gemini API key is required")
    os.environ["GOOGLE_API_KEY"] = key
    try:
        return opt.validate_model(model)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _summary(s: dict) -> dict:
    return {"session_id": s["id"], "name": s["name"], "files": sorted(s["files"])}


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class AnalyzeReq(BaseModel):
    session_id: str
    api_key: str | None = None
    model: str | None = None


class ConfigReq(BaseModel):
    session_id: str
    scenarios: list[opt.Scenario]
    evals: list[opt.Criterion]


class StartReq(BaseModel):
    max_rounds: int = 20
    target_pass_rate: float = 0.95
    model: str | None = None
    api_key: str | None = None


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/models")
def models():
    return {"default": opt.get_default_model(), "suggested": opt.SUGGESTED_MODELS}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > MAX_TOTAL:
        raise HTTPException(400, "Upload exceeds 10MB")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(400, "Not a valid zip file")
    files: dict[str, str] = {}
    for info in zf.infolist():
        if info.is_dir() or not _safe_path(info.filename):
            continue
        if info.file_size > MAX_FILE:
            raise HTTPException(400, f"{info.filename} exceeds 1MB")
        path, text = _read_entry(info.filename, zf.read(info))
        files[path] = text
    return _summary(_new_session(files))


@app.post("/api/upload-files")
async def upload_files(files: list[UploadFile] = File(...)):
    out: dict[str, str] = {}
    for f in files:
        path, text = _read_entry(f.filename or "", await f.read())
        out[path] = text
    return _summary(_new_session(out))


@app.get("/api/examples")
def examples():
    if not EXAMPLES_DIR.is_dir():
        return {"examples": []}
    return {"examples": sorted(d.name for d in EXAMPLES_DIR.iterdir() if (d / "SKILL.md").is_file())}


@app.post("/api/examples/{name}/load")
def load_example(name: str):
    d = EXAMPLES_DIR / name
    if "/" in name or ".." in name or not (d / "SKILL.md").is_file():
        raise HTTPException(404, "Example not found")
    files = {}
    for p in d.rglob("*"):
        if p.is_file() and p.suffix.lower() in TEXT_EXT:
            files[p.relative_to(d).as_posix()] = p.read_text(encoding="utf-8")
    return _summary(_new_session(files))


async def _analyze(req: AnalyzeReq):
    s = _get(req.session_id)
    model = _prepare(s, req.api_key, req.model)
    try:
        out = await optimizer_factory(model).analyze(s["files"]["SKILL.md"])
    except Exception as e:
        raise HTTPException(502, f"Analysis failed: {e}")
    s["scenarios"], s["evals"] = out.scenarios, out.evals
    return {"session_id": s["id"], "scenarios": out.scenarios, "evals": out.evals}


@app.post("/api/analyze")
async def analyze(req: AnalyzeReq):
    return await _analyze(req)


@app.post("/api/regenerate")
async def regenerate(req: AnalyzeReq):
    return await _analyze(req)


@app.post("/api/update-config")
def update_config(req: ConfigReq):
    s = _get(req.session_id)
    if not req.scenarios or not req.evals:
        raise HTTPException(400, "At least one scenario and one criterion are required")
    s["scenarios"], s["evals"] = req.scenarios, req.evals
    return {"ok": True}


async def _optimize(s: dict, model: str | None, max_rounds: int, target: float):
    def emit(ev: dict):
        s["events"].append(ev)

    try:
        o = optimizer_factory(model)
        async for ev in o.optimize(
            s["files"]["SKILL.md"], s["scenarios"], s["evals"], max_rounds, target, lambda: s["stop"]
        ):
            if ev["type"] == "done":
                s["result"] = ev
            emit(ev)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        emit({"type": "error", "message": str(e)})
    finally:
        s["finished"] = True


@app.post("/api/start/{session_id}")
async def start(session_id: str, req: StartReq):
    s = _get(session_id)
    if not s["scenarios"] or not s["evals"]:
        raise HTTPException(400, "Configure scenarios and evals first")
    if s["task"] and not s["finished"]:
        raise HTTPException(409, "Optimization already running")
    model = _prepare(s, req.api_key, req.model)
    rounds = max(1, min(req.max_rounds, MAX_ROUNDS))
    target = min(max(req.target_pass_rate, 0.0), 1.0)
    s.update(events=[], stop=False, finished=False, result=None)
    s["task"] = asyncio.create_task(_optimize(s, model, rounds, target))
    return {"started": True, "max_rounds": rounds}


@app.get("/api/stream/{session_id}")
async def stream(session_id: str):
    s = _get(session_id)

    async def gen():
        i = 0
        idle = 0
        while True:
            while i < len(s["events"]):
                ev = s["events"][i]
                i += 1
                idle = 0
                yield f"data: {json.dumps(ev)}\n\n"
                if ev["type"] in ("done", "error"):
                    return
            if s["finished"] and i >= len(s["events"]):
                return
            idle += 1
            if idle % 50 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.3)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/stop/{session_id}")
def stop(session_id: str):
    _get(session_id)["stop"] = True
    return {"stopping": True}


@app.get("/api/status/{session_id}")
def status(session_id: str):
    s = _get(session_id)
    return {"running": bool(s["task"]) and not s["finished"], "finished": s["finished"],
            "events": len(s["events"]), "result": s["result"]}


@app.get("/api/download/{session_id}")
def download(session_id: str):
    s = _get(session_id)
    if not s["result"]:
        raise HTTPException(400, "No result yet")
    r = s["result"]
    files = dict(s["files"])
    files["SKILL.md"] = r["final_skill_md"]
    lines = [f"# Changelog: {s['name']}", "",
             f"Baseline {r['baseline_score']:.0%} -> final {r['final_score']:.0%}", ""]
    for c in r["changelog"]:
        mark = "kept" if c["kept"] else "reverted"
        lines.append(f"- Round {c['round']} ({c['strategy']}, {mark}, {c['score']:.0%}): {c['change']}")
    files["CHANGELOG.md"] = "\n".join(lines) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, text in files.items():
            zf.writestr(f"{s['name']}/{path}", text)
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{s["name"]}-improved.zip"'})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8891, reload=True)
