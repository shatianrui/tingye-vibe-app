"""tingye_store — 听页·阅读知识库的本地 JSON 存储。

数据目录默认 ~/.vibe/plugins/tingye-reader/data/，可用环境变量 TINGYE_DATA_DIR 覆盖。
数据模型见 ai.mistral.vibe/knowledge/reader-data-model/KNOWLEDGE.md。
"""
import json
import os
import re
import uuid
from datetime import datetime, timezone, date, timedelta
from pathlib import Path

DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", Path.home() / ".vibe" / "plugins" / "tingye-reader" / "data"))
FILES = {"library": "library.json", "notes": "notes.json", "sessions": "sessions.json"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(kind: str) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / FILES[kind]
    if not p.exists():
        default = {"owner": "guest", "books": []} if kind == "library" else {kind + "s" if kind != "library" else "books": []}
        if kind == "library":
            default = {"owner": "guest", "books": []}
        elif kind == "notes":
            default = {"notes": []}
        else:
            default = {"sessions": []}
        _save(kind, default)
        return default
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save(kind: str, data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / FILES[kind]
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(p)


def _bid() -> str:
    return "b_" + uuid.uuid4().hex[:12]


def _nid() -> str:
    return "n_" + uuid.uuid4().hex[:12]


def _sid() -> str:
    return "s_" + uuid.uuid4().hex[:12]


def _find_book(lib: dict, ref: str):
    ref_l = ref.strip().lower()
    for b in lib["books"]:
        if b["id"] == ref or b["title"].lower() == ref_l:
            return b
    for b in lib["books"]:
        if ref_l in b["title"].lower():
            return b
    return None


# ---------- library ----------

def init() -> dict:
    for kind in FILES:
        _load(kind)
    return {"ok": True, "dataDir": str(DATA_DIR)}


def add_book(title, author="", source="manual", format="txt", type="book") -> dict:
    lib = _load("library")
    if _find_book(lib, title):
        return {"ok": False, "error": f"书籍已存在：{title}"}
    book = {
        "id": _bid(), "title": title, "author": author, "source": source,
        "format": format, "type": type, "addedAt": _now(),
        "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": _now()},
        "readingPosition": {"chapter": "", "sentence": 0},
        "listeningPosition": {"chapter": "", "sentence": 0},
        "hidden": False,
    }
    lib["books"].append(book)
    _save("library", lib)
    return {"ok": True, "book": book}


def list_books(query="") -> dict:
    lib = _load("library")
    books = lib["books"]
    if query:
        q = query.lower()
        books = [b for b in books if q in b["title"].lower() or q in b.get("author", "").lower()]
    books = sorted(books, key=lambda b: b["progress"].get("updatedAt", ""), reverse=True)
    return {"ok": True, "count": len(books), "books": books}


def get_book(ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    return {"ok": b is not None, "book": b} if b else {"ok": False, "error": f"未找到：{ref}"}


def set_progress(ref, percent=None, chapter=None, page=None) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    p = b["progress"]
    if percent is not None:
        p["percent"] = max(0, min(100, int(percent)))
    if chapter is not None:
        p["chapter"] = chapter
        b["readingPosition"]["chapter"] = chapter
    if page is not None:
        p["page"] = int(page)
    p["updatedAt"] = _now()
    _save("library", lib)
    return {"ok": True, "book": b}


def set_position(ref, mode="read", chapter=None, sentence=None) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    key = "readingPosition" if mode == "read" else "listeningPosition"
    if chapter is not None:
        b[key]["chapter"] = chapter
    if sentence is not None:
        b[key]["sentence"] = int(sentence)
    _save("library", lib)
    return {"ok": True, "book": b}


def remove_book(ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    lib["books"] = [x for x in lib["books"] if x["id"] != b["id"]]
    _save("library", lib)
    notes = _load("notes")
    notes["notes"] = [n for n in notes["notes"] if n["bookId"] != b["id"]]
    _save("notes", notes)
    return {"ok": True, "removed": b["title"]}


# ---------- notes ----------

def add_note(book_ref, chapter, quote, note="", kind="highlight") -> dict:
    lib = _load("library")
    b = _find_book(lib, book_ref)
    if not b:
        return {"ok": False, "error": f"未找到书籍：{book_ref}"}
    notes = _load("notes")
    n = {"id": _nid(), "bookId": b["id"], "bookTitle": b["title"], "chapter": chapter,
         "quote": quote, "note": note, "kind": kind, "createdAt": _now()}
    notes["notes"].append(n)
    _save("notes", notes)
    return {"ok": True, "note": n}


def list_notes(book=None) -> dict:
    notes = _load("notes")["notes"]
    if book:
        lib = _load("library")
        b = _find_book(lib, book)
        if b:
            notes = [n for n in notes if n["bookId"] == b["id"]]
    notes = sorted(notes, key=lambda n: n["createdAt"], reverse=True)
    return {"ok": True, "count": len(notes), "notes": notes}


def export_notes(book=None) -> dict:
    res = list_notes(book)
    lines = ["# 摘记导出", ""]
    by_book = {}
    for n in res["notes"]:
        by_book.setdefault(n.get("bookTitle", n["bookId"]), []).append(n)
    for title, ns in by_book.items():
        lines.append(f"## {title}")
        lines.append("")
        for n in ns:
            lines.append(f"> {n['quote']}")
            if n.get("note"):
                lines.append(f"> 笔记：{n['note']}")
            lines.append(f"> —— {n['chapter']} · {n['createdAt'][:10]}")
            lines.append("")
    md = "\n".join(lines).strip() + "\n"
    return {"ok": True, "markdown": md, "count": res["count"]}


# ---------- sessions & stats ----------

def session_start(book_ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, book_ref)
    if not b:
        return {"ok": False, "error": f"未找到书籍：{book_ref}"}
    sessions = _load("sessions")
    open_s = [s for s in sessions["sessions"] if s.get("end") is None and s["bookId"] == b["id"]]
    if open_s:
        return {"ok": True, "alreadyOpen": True, "session": open_s[0]}
    s = {"id": _sid(), "bookId": b["id"], "bookTitle": b["title"], "start": _now(), "end": None, "minutes": 0}
    sessions["sessions"].append(s)
    _save("sessions", sessions)
    return {"ok": True, "session": s}


def session_end(book_ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, book_ref)
    if not b:
        return {"ok": False, "error": f"未找到书籍：{book_ref}"}
    sessions = _load("sessions")
    open_s = [s for s in sessions["sessions"] if s.get("end") is None and s["bookId"] == b["id"]]
    if not open_s:
        return {"ok": False, "error": "没有进行中的阅读会话"}
    s = open_s[-1]
    start = datetime.fromisoformat(s["start"])
    end = datetime.now(timezone.utc)
    s["end"] = end.isoformat(timespec="seconds")
    s["minutes"] = max(1, round((end - start).total_seconds() / 60))
    _save("sessions", sessions)
    return {"ok": True, "session": s}


def _parse_day(iso: str) -> date:
    return datetime.fromisoformat(iso).date()


def stats() -> dict:
    sessions = _load("sessions")["sessions"]
    done = [s for s in sessions if s.get("end")]
    today = date.today()
    today_min = sum(s["minutes"] for s in done if _parse_day(s["start"]) == today)
    week_min = sum(s["minutes"] for s in done if (today - _parse_day(s["start"])).days < 7)
    total_min = sum(s["minutes"] for s in done)
    days = {_parse_day(s["start"]) for s in done}
    streak = 0
    d = today
    if d not in days:
        d = d - timedelta(days=1)
    while d in days:
        streak += 1
        d = d - timedelta(days=1)
    lib = _load("library")
    return {
        "ok": True,
        "stats": {
            "todayMinutes": today_min, "weekMinutes": week_min, "totalMinutes": total_min,
            "streakDays": streak, "bookCount": len(lib["books"]),
            "noteCount": len(_load("notes")["notes"]),
            "sessions": len(done),
        },
    }
