"""听页·阅读知识库 API —— 暖纸设计的阅读 app 后端。

数据模型与 Vibe 插件 tingye-reader 共用（library/notes/sessions JSON，章+句位置协议，读听分离）。
部署到 Mistral Studio 后由 web 模块直接调用。
"""
import json
import os
import uuid
from datetime import datetime, timezone, date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", Path(__file__).parent / "data"))
FILES = {"library": "library.json", "notes": "notes.json", "sessions": "sessions.json"}

app = FastAPI(title="听页·阅读知识库", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(kind: str) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / FILES[kind]
    if not p.exists():
        default = {"library": {"owner": "guest", "books": []}, "notes": {"notes": []}, "sessions": {"sessions": []}}[kind]
        _save(kind, default)
        return default
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save(kind: str, data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / FILES[kind]
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(p)


def _find(lib: dict, ref: str):
    r = ref.strip().lower()
    for b in lib["books"]:
        if b["id"] == ref or b["title"].lower() == r:
            return b
    for b in lib["books"]:
        if r in b["title"].lower():
            return b
    return None


class BookIn(BaseModel):
    title: str
    author: str = ""
    source: str = "manual"
    format: str = "txt"
    type: str = "book"


class ProgressIn(BaseModel):
    percent: int | None = None
    chapter: str | None = None
    page: int | None = None


class NoteIn(BaseModel):
    chapter: str = ""
    quote: str
    note: str = ""
    kind: str = "highlight"


@app.get("/api/health")
def health():
    return {"ok": True, "app": "tingye-vibe-app", "time": _now()}


@app.get("/api/books")
def list_books(q: str = ""):
    books = _load("library")["books"]
    if q:
        ql = q.lower()
        books = [b for b in books if ql in b["title"].lower() or ql in b.get("author", "").lower()]
    books = sorted(books, key=lambda b: b["progress"].get("updatedAt", ""), reverse=True)
    return {"count": len(books), "books": books}


@app.post("/api/books")
def add_book(b: BookIn):
    lib = _load("library")
    if _find(lib, b.title):
        raise HTTPException(409, "书籍已存在")
    book = {"id": "b_" + uuid.uuid4().hex[:12], "title": b.title, "author": b.author,
            "source": b.source, "format": b.format, "type": b.type, "addedAt": _now(),
            "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": _now()},
            "readingPosition": {"chapter": "", "sentence": 0},
            "listeningPosition": {"chapter": "", "sentence": 0}, "hidden": False}
    lib["books"].append(book)
    _save("library", lib)
    return book


@app.post("/api/books/{ref}/progress")
def set_progress(ref: str, p: ProgressIn):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    if p.percent is not None:
        b["progress"]["percent"] = max(0, min(100, p.percent))
    if p.chapter is not None:
        b["progress"]["chapter"] = p.chapter
        b["readingPosition"]["chapter"] = p.chapter
    if p.page is not None:
        b["progress"]["page"] = p.page
    b["progress"]["updatedAt"] = _now()
    _save("library", lib)
    return b


@app.delete("/api/books/{ref}")
def remove_book(ref: str):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    lib["books"] = [x for x in lib["books"] if x["id"] != b["id"]]
    _save("library", lib)
    notes = _load("notes")
    notes["notes"] = [n for n in notes["notes"] if n["bookId"] != b["id"]]
    _save("notes", notes)
    return {"removed": b["title"]}


@app.get("/api/notes")
def list_notes(book: str = ""):
    ns = _load("notes")["notes"]
    if book:
        b = _find(_load("library"), book)
        if b:
            ns = [n for n in ns if n["bookId"] == b["id"]]
    ns = sorted(ns, key=lambda n: n["createdAt"], reverse=True)
    return {"count": len(ns), "notes": ns}


@app.post("/api/notes")
def add_note(book: str, n: NoteIn):
    b = _find(_load("library"), book)
    if not b:
        raise HTTPException(404, "未找到书籍，请先添加到书库")
    notes = _load("notes")
    item = {"id": "n_" + uuid.uuid4().hex[:12], "bookId": b["id"], "bookTitle": b["title"],
            "chapter": n.chapter, "quote": n.quote, "note": n.note, "kind": n.kind, "createdAt": _now()}
    notes["notes"].append(item)
    _save("notes", notes)
    return item


@app.post("/api/sessions/{ref}/start")
def session_start(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    ss = _load("sessions")
    s = {"id": "s_" + uuid.uuid4().hex[:12], "bookId": b["id"], "bookTitle": b["title"], "start": _now(), "end": None, "minutes": 0}
    ss["sessions"].append(s)
    _save("sessions", ss)
    return s


@app.post("/api/sessions/{ref}/end")
def session_end(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    ss = _load("sessions")
    open_s = [s for s in ss["sessions"] if s.get("end") is None and s["bookId"] == b["id"]]
    if not open_s:
        raise HTTPException(400, "没有进行中的会话")
    s = open_s[-1]
    end = datetime.now(timezone.utc)
    s["end"] = end.isoformat(timespec="seconds")
    s["minutes"] = max(1, round((end - datetime.fromisoformat(s["start"])).total_seconds() / 60))
    _save("sessions", ss)
    return s


@app.get("/api/stats")
def stats():
    done = [s for s in _load("sessions")["sessions"] if s.get("end")]
    today = date.today()
    pd = lambda iso: datetime.fromisoformat(iso).date()
    days = {pd(s["start"]) for s in done}
    streak, d = 0, today if today in days else today - timedelta(days=1)
    while d in days:
        streak += 1
        d -= timedelta(days=1)
    return {"todayMinutes": sum(s["minutes"] for s in done if pd(s["start"]) == today),
            "weekMinutes": sum(s["minutes"] for s in done if (today - pd(s["start"])).days < 7),
            "totalMinutes": sum(s["minutes"] for s in done),
            "streakDays": streak,
            "bookCount": len(_load("library")["books"]),
            "noteCount": len(_load("notes")["notes"]),
            "sessions": len(done)}


# 静态前端：同时伺服暖纸 Web App（index.html 放 apps/api/static/）
from fastapi.staticfiles import StaticFiles
_STATIC = Path(__file__).resolve().parents[2] / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=_STATIC, html=True), name="web")
