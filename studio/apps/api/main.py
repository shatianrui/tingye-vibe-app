"""听页·阅读知识库 API v1.1 —— 对照 tingye-ios 修复完善。

新增（v1.1）：
- 导入：TXT/Markdown 直读，EPUB 用 zipfile+XML 解析章节（纯标准库）
- 正文阅读：章节列表 / 章正文（按句切分，位置协议「章+句」沿用 tingye）
- 书内搜索：全文搜索，上限 200 命中（沿用 tingye 口径），含上下文
- 听书位置独立保存（读听分离）
- 备份：整库导出 JSON / 导入校验合并（只替换同名书，其余保留 —— 沿用 tingye 快照语义）
- 阅读目标（每日分钟）、统计日历（月格数据）、隐藏书籍
- 统计口径沿用 tingye：首页只取纯阅读会话
"""
import html
import io
import json
import os
import posixpath
import re
import uuid
import zipfile
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

_DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", _DEFAULT_DATA_DIR))
FILES = {"library": "library.json", "notes": "notes.json", "sessions": "sessions.json", "meta": "meta.json"}
BACKUP_FORMAT = "tingye-backup-v1"
SEARCH_LIMIT = 200  # tingye 口径：全书前 200 处命中

app = FastAPI(title="听页·阅读知识库", version="1.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _data_dir() -> Path:
    if DATA_DIR != _DEFAULT_DATA_DIR:
        return Path(DATA_DIR)
    env = os.environ.get("TINGYE_DATA_DIR")
    return Path(env) if env else _DEFAULT_DATA_DIR


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(kind: str) -> dict:
    d = _data_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / FILES[kind]
    defaults = {
        "library": {"owner": "guest", "books": []},
        "notes": {"notes": []},
        "sessions": {"sessions": []},
        "meta": {"goalMinutes": 30},
    }
    if not p.exists():
        _save(kind, defaults[kind])
        return defaults[kind]
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save(kind: str, data: dict) -> None:
    d = _data_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / FILES[kind]
    tmp = d / f".{p.name}.{uuid.uuid4().hex}.tmp"
    try:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(p)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise


def _find_exact_title(lib: dict, title: str):
    t = title.strip().lower()
    if not t:
        return None
    for b in lib["books"]:
        if b["title"].strip().lower() == t:
            return b
    return None


def _find(lib: dict, ref: str):
    r = ref.strip().lower()
    if not r:
        return None
    for b in lib["books"]:
        if b["id"] == ref or b["title"].strip().lower() == r:
            return b
    for b in lib["books"]:
        if r in b["title"].lower():
            return b
    return None


def _book_summary(book: dict) -> dict:
    out = {k: v for k, v in book.items() if k != "chapters"}
    out["chapterCount"] = len(book.get("chapters") or [])
    return out


def _split_sentences(text: str) -> list[str]:
    """按中文/英文句末标点切句（tingye 位置协议的「句」）。"""
    parts = re.split(r"(?<=[。！？；….!?:;])\s*", text)
    return [p for p in (s.strip() for s in parts) if p]


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ---------- 导入解析 ----------

def parse_txt(data: bytes) -> list[dict]:
    text = _decode_text(data)
    lines = [l.strip() for l in text.splitlines()]
    chapters, cur_title, cur = [], None, []
    for l in lines:
        if re.match(r"^(第[\d零一二三四五六七八九十百千万]+[章回节集卷部]\s*.*|Chapter\s+\d+.*|【.+】)$", l) and len(l) < 60:
            if cur_title is not None or cur:
                chapters.append({"title": cur_title or "正文", "text": "\n".join(cur).strip()})
            cur_title, cur = l, []
        else:
            cur.append(l)
    chapters.append({"title": cur_title or "正文", "text": "\n".join(cur).strip()})
    return [c for c in chapters if c["text"]]


def _local_tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def _extract_html_text(raw: str) -> tuple[str, str]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    heading_match = re.search(r"<h[12][^>]*>(.*?)</h[12]>", raw, re.S | re.I)
    title_raw = (heading_match.group(1) if heading_match else "") or (title_match.group(1) if title_match else "")
    title = html.unescape(re.sub(r"<[^>]+>", "", title_raw)).strip()

    body_match = re.search(r"<body[^>]*>(.*?)</body>", raw, re.S | re.I)
    content = body_match.group(1) if body_match else raw
    content = re.sub(r"<(head|script|style)[^>]*>.*?</\1>", "", content, flags=re.S | re.I)
    content = re.sub(r"<br\s*/?>", "\n", content, flags=re.I)
    content = re.sub(r"</(?:p|div|h[1-6]|li|tr|blockquote|section|article)>", "\n", content, flags=re.I)
    text = re.sub(r"<[^>]+>", "", content)
    text = html.unescape(text).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return title, text


def parse_epub(data: bytes) -> list[dict]:
    """纯标准库解析 EPUB：container.xml → OPF → spine 顺序读章节，剥离 HTML 标签。"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        if "META-INF/container.xml" not in names:
            raise ValueError("缺少 META-INF/container.xml")
        container = ET.fromstring(zf.read("META-INF/container.xml"))
        rootfile = next((el for el in container.iter() if _local_tag(el) == "rootfile" and el.get("full-path")), None)
        if rootfile is None:
            raise ValueError("container.xml 缺少 rootfile")
        opf_path = unquote(rootfile.get("full-path", "").lstrip("/"))
        if opf_path not in names:
            raise ValueError(f"OPF 文件不存在：{opf_path}")
        opf = ET.fromstring(zf.read(opf_path))
        base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""

        manifest = {}
        spine = []
        for el in opf.iter():
            tag = _local_tag(el)
            if tag == "item" and el.get("id") and el.get("href"):
                manifest[el.get("id")] = el.get("href")
            elif tag == "itemref" and el.get("idref"):
                spine.append(el.get("idref"))

        chapters = []
        for idref in spine:
            href = manifest.get(idref)
            if not href:
                continue
            href_clean = unquote(href.split("#", 1)[0])
            if not href_clean.lower().endswith((".html", ".xhtml", ".htm")):
                continue
            entry_path = posixpath.normpath(posixpath.join(base, href_clean)).lstrip("/")
            if entry_path.startswith("..") or entry_path not in names:
                continue
            raw = _decode_text(zf.read(entry_path))
            title, text = _extract_html_text(raw)
            if text:
                chapters.append({"title": title or Path(href_clean).stem, "text": text})
    return chapters


# ---------- 模型 ----------

class BookIn(BaseModel):
    title: str
    author: str = ""
    source: str = "manual"
    format: str = "txt"
    type: Literal["book", "comic"] = "book"


class ProgressIn(BaseModel):
    percent: int | None = None
    chapter: str | None = None
    page: int | None = None


class NoteIn(BaseModel):
    chapter: str = ""
    quote: str
    note: str = ""
    kind: Literal["highlight", "bookmark"] = "highlight"


class GoalIn(BaseModel):
    minutes: int


class HideIn(BaseModel):
    hidden: bool


class ListenPosIn(BaseModel):
    chapter: str
    sentence: int


# ---------- 基础 ----------

@app.get("/api/health")
def health():
    return {"ok": True, "app": "tingye-vibe-app", "version": "1.1.0", "time": _now()}


@app.get("/api/books")
def list_books(q: str = "", includeHidden: bool = False):
    books = _load("library")["books"]
    if not includeHidden:
        books = [b for b in books if not b.get("hidden")]
    if q:
        ql = q.strip().lower()
        if ql:
            books = [b for b in books if ql in b["title"].lower() or ql in b.get("author", "").lower()]
    books = sorted(books, key=lambda b: b.get("progress", {}).get("updatedAt", ""), reverse=True)
    return {"count": len(books), "books": [_book_summary(b) for b in books]}


@app.get("/api/books/{ref}")
def get_book(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    return _book_summary(b)


def _new_book(title, author, source, fmt, btype, chapters=None):
    now = _now()
    return {
        "id": "b_" + uuid.uuid4().hex[:12],
        "title": title,
        "author": author,
        "source": source,
        "format": fmt,
        "type": btype,
        "addedAt": now,
        "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": now},
        "readingPosition": {"chapter": "", "sentence": 0},
        "listeningPosition": {"chapter": "", "sentence": 0},
        "chapters": chapters or [],
        "hidden": False,
    }


def _normalize_book(nb: dict) -> dict:
    now = _now()
    prog = nb.get("progress") if isinstance(nb.get("progress"), dict) else {}
    rpos = nb.get("readingPosition") if isinstance(nb.get("readingPosition"), dict) else {}
    lpos = nb.get("listeningPosition") if isinstance(nb.get("listeningPosition"), dict) else {}
    return {
        "id": str(nb.get("id") or ("b_" + uuid.uuid4().hex[:12])),
        "title": str(nb["title"]).strip(),
        "author": str(nb.get("author") or ""),
        "source": str(nb.get("source") or "manual"),
        "format": str(nb.get("format") or "txt"),
        "type": nb.get("type") if nb.get("type") in ("book", "comic") else "book",
        "addedAt": str(nb.get("addedAt") or now),
        "progress": {
            "percent": max(0, min(100, int(prog.get("percent") or 0))),
            "chapter": str(prog.get("chapter") or ""),
            "page": max(0, int(prog.get("page") or 0)),
            "updatedAt": str(prog.get("updatedAt") or now),
        },
        "readingPosition": {
            "chapter": str(rpos.get("chapter") or ""),
            "sentence": max(0, int(rpos.get("sentence") or 0)),
        },
        "listeningPosition": {
            "chapter": str(lpos.get("chapter") or ""),
            "sentence": max(0, int(lpos.get("sentence") or 0)),
        },
        "chapters": nb.get("chapters") if isinstance(nb.get("chapters"), list) else [],
        "hidden": bool(nb.get("hidden", False)),
    }


@app.post("/api/books")
def add_book(b: BookIn):
    title = b.title.strip()
    if not title:
        raise HTTPException(400, "书名不能为空")
    lib = _load("library")
    if _find_exact_title(lib, title):
        raise HTTPException(409, "书籍已存在")
    book = _new_book(title, b.author.strip(), b.source.strip() or "manual", b.format.strip() or "txt", b.type)
    lib["books"].append(book)
    _save("library", lib)
    return _book_summary(book)


@app.post("/api/import")
async def import_book(file: UploadFile = File(...), author: str = ""):
    """上传 TXT/MD/EPUB，服务端解析章节后入库。"""
    data = await file.read()
    name = Path(file.filename or "未命名").name
    if "." not in name:
        raise HTTPException(400, "缺少文件扩展名（支持 txt/md/epub）")
    title, ext = name.rsplit(".", 1)
    title = title.strip() or "未命名"
    ext = ext.lower()
    try:
        if ext == "epub":
            chapters = parse_epub(data)
            fmt = "epub"
        elif ext in ("txt", "md", "markdown"):
            chapters = parse_txt(data)
            fmt = ext
        else:
            raise HTTPException(400, f"不支持的格式：{ext}（支持 txt/md/epub）")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(422, f"解析失败：{e}")
    if not chapters:
        raise HTTPException(422, "未解析到正文内容")
    lib = _load("library")
    if _find_exact_title(lib, title):
        raise HTTPException(409, "同名书籍已存在")
    book = _new_book(title, author.strip(), f"import:{name}", fmt, "book", chapters)
    lib["books"].append(book)
    _save("library", lib)
    return {
        "book": _book_summary(book),
        "chapterCount": len(chapters),
        "sentenceCount": sum(len(_split_sentences(c["text"])) for c in chapters),
    }


@app.post("/api/books/{ref}/progress")
def set_progress(ref: str, p: ProgressIn):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    b.setdefault("progress", {"percent": 0, "chapter": "", "page": 0, "updatedAt": _now()})
    b.setdefault("readingPosition", {"chapter": "", "sentence": 0})
    if p.percent is not None:
        b["progress"]["percent"] = max(0, min(100, p.percent))
    if p.chapter is not None:
        b["progress"]["chapter"] = p.chapter
        b["readingPosition"]["chapter"] = p.chapter
    if p.page is not None:
        b["progress"]["page"] = max(0, p.page)
    b["progress"]["updatedAt"] = _now()
    _save("library", lib)
    return _book_summary(b)


@app.post("/api/books/{ref}/listen-position")
def set_listen_position(ref: str, pos: ListenPosIn):
    """听书位置独立保存（读听分离，沿用 tingye）。"""
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    b["listeningPosition"] = {"chapter": pos.chapter, "sentence": max(0, pos.sentence)}
    _save("library", lib)
    return b["listeningPosition"]


@app.post("/api/books/{ref}/hide")
def hide_book(ref: str, h: HideIn):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    b["hidden"] = h.hidden
    _save("library", lib)
    return {"title": b["title"], "hidden": b["hidden"]}


@app.delete("/api/books/{ref}")
def remove_book(ref: str):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    lib["books"] = [x for x in lib["books"] if x["id"] != b["id"]]
    _save("library", lib)
    notes = _load("notes")
    notes["notes"] = [n for n in notes["notes"] if n.get("bookId") != b["id"]]
    _save("notes", notes)
    ss = _load("sessions")
    cleaned = [s for s in ss["sessions"] if not (s.get("bookId") == b["id"] and s.get("end") is None)]
    if len(cleaned) != len(ss["sessions"]):
        ss["sessions"] = cleaned
        _save("sessions", ss)
    return {"removed": b["title"]}


# ---------- 正文阅读 ----------

@app.get("/api/books/{ref}/chapters")
def list_chapters(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    chs = b.get("chapters") or []
    return {
        "title": b["title"],
        "count": len(chs),
        "chapters": [
            {"index": i, "title": c["title"], "sentences": len(_split_sentences(c["text"]))}
            for i, c in enumerate(chs)
        ],
    }


@app.get("/api/books/{ref}/chapter/{index}")
def get_chapter(ref: str, index: int):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    chs = b.get("chapters") or []
    if not chs:
        raise HTTPException(404, "本书没有正文（未导入文件）")
    if index < 0 or index >= len(chs):
        raise HTTPException(404, "章节不存在")
    c = chs[index]
    return {"index": index, "title": c["title"], "sentences": _split_sentences(c["text"])}


@app.get("/api/books/{ref}/search")
def search_book(ref: str, q: str):
    """书内搜索：全文 + 章名，上限 200 命中（tingye 口径），忽略大小写。"""
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    ql = q.strip().lower()
    if not ql:
        return {"q": q, "count": 0, "limit": SEARCH_LIMIT, "truncated": False, "hits": []}
    hits = []
    truncated = False
    for i, c in enumerate(b.get("chapters") or []):
        if ql in c["title"].lower():
            if len(hits) >= SEARCH_LIMIT:
                truncated = True
                break
            hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": 0, "context": c["title"]})
        for si, s in enumerate(_split_sentences(c["text"])):
            if ql in s.lower():
                if len(hits) >= SEARCH_LIMIT:
                    truncated = True
                    break
                hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": si, "context": s})
        if truncated:
            break
    return {"q": q, "count": len(hits), "limit": SEARCH_LIMIT, "truncated": truncated, "hits": hits}


# ---------- 摘记 ----------

@app.get("/api/notes")
def list_notes(book: str = "", kind: str = ""):
    ns = _load("notes")["notes"]
    if book.strip():
        b = _find(_load("library"), book)
        if not b:
            return {"count": 0, "notes": []}
        ns = [n for n in ns if n.get("bookId") == b["id"]]
    if kind:
        ns = [n for n in ns if n.get("kind") == kind]
    ns = sorted(ns, key=lambda n: n.get("createdAt", ""), reverse=True)
    return {"count": len(ns), "notes": ns}


@app.post("/api/notes")
def add_note(book: str, n: NoteIn):
    quote = n.quote.strip()
    if not quote:
        raise HTTPException(400, "引文不能为空")
    b = _find(_load("library"), book)
    if not b:
        raise HTTPException(404, "未找到书籍，请先添加到书库")
    notes = _load("notes")
    item = {
        "id": "n_" + uuid.uuid4().hex[:12],
        "bookId": b["id"],
        "bookTitle": b["title"],
        "chapter": n.chapter.strip(),
        "quote": quote,
        "note": n.note.strip(),
        "kind": n.kind,
        "createdAt": _now(),
    }
    notes["notes"].append(item)
    _save("notes", notes)
    return item


@app.delete("/api/notes/{note_id}")
def delete_note(note_id: str):
    notes = _load("notes")
    before = len(notes["notes"])
    notes["notes"] = [n for n in notes["notes"] if n.get("id") != note_id]
    if len(notes["notes"]) == before:
        raise HTTPException(404, "未找到摘记")
    _save("notes", notes)
    return {"removed": note_id}


@app.get("/api/notes/export")
def export_notes(book: str = ""):
    res = list_notes(book)
    lines = ["# 摘记导出", ""]
    by_book = {}
    for n in res["notes"]:
        by_book.setdefault(n.get("bookTitle", n["bookId"]), []).append(n)
    for title, ns in by_book.items():
        lines += [f"## {title}", ""]
        for n in ns:
            lines.append(f"> {n['quote']}")
            if n.get("note"):
                lines.append(f"> 笔记：{n['note']}")
            lines.append(f"> —— {n.get('chapter', '')} · {n.get('createdAt', '')[:10]}")
            lines.append("")
    return {"markdown": "\n".join(lines).strip() + "\n", "count": res["count"]}


# ---------- 会话 / 统计 / 日历 / 目标 ----------

@app.get("/api/sessions/active")
def active_sessions():
    ss = _load("sessions")["sessions"]
    open_s = [s for s in ss if s.get("end") is None]
    return {"count": len(open_s), "sessions": open_s}


@app.post("/api/sessions/{ref}/start")
def session_start(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    ss = _load("sessions")
    open_s = [s for s in ss["sessions"] if s.get("end") is None and s.get("bookId") == b["id"]]
    if open_s:
        return {**open_s[-1], "alreadyOpen": True}
    s = {
        "id": "s_" + uuid.uuid4().hex[:12],
        "bookId": b["id"],
        "bookTitle": b["title"],
        "start": _now(),
        "end": None,
        "minutes": 0,
    }
    ss["sessions"].append(s)
    _save("sessions", ss)
    return s


@app.post("/api/sessions/{ref}/end")
def session_end(ref: str):
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    ss = _load("sessions")
    open_s = [s for s in ss["sessions"] if s.get("end") is None and s.get("bookId") == b["id"]]
    if not open_s:
        raise HTTPException(400, "没有进行中的会话")
    s = open_s[-1]
    end = datetime.now(timezone.utc)
    start = datetime.fromisoformat(s["start"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    end_iso = end.isoformat(timespec="seconds")
    s["end"] = end_iso
    s["minutes"] = max(1, round((end - start).total_seconds() / 60))
    _save("sessions", ss)
    b.setdefault("progress", {"percent": 0, "chapter": "", "page": 0, "updatedAt": end_iso})
    b["progress"]["updatedAt"] = end_iso
    _save("library", lib)
    return s


def _utc_day(iso: str) -> date:
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date()


def _stats_core():
    done = [s for s in _load("sessions")["sessions"] if s.get("end")]
    today = datetime.now(timezone.utc).date()
    days = {_utc_day(s["start"]) for s in done if s.get("start")}
    streak, d = 0, today if today in days else today - timedelta(days=1)
    while d in days:
        streak += 1
        d -= timedelta(days=1)
    return done, today, _utc_day, streak


@app.get("/api/stats")
def stats():
    done, today, pd, streak = _stats_core()
    lib = _load("library")
    return {
        "todayMinutes": sum(s["minutes"] for s in done if pd(s["start"]) == today),
        "weekMinutes": sum(s["minutes"] for s in done if 0 <= (today - pd(s["start"])).days < 7),
        "totalMinutes": sum(s["minutes"] for s in done),
        "streakDays": streak,
        "bookCount": len([b for b in lib["books"] if not b.get("hidden")]),
        "noteCount": len(_load("notes")["notes"]),
        "sessions": len(done),
        "goalMinutes": _load("meta").get("goalMinutes", 30),
    }


@app.get("/api/stats/calendar")
def stats_calendar(year: int = 0, month: int = 0):
    """月历：每日阅读分钟（陶土淡底块渲染用），沿用纯阅读口径。"""
    done, today, pd, _ = _stats_core()
    if year or month:
        if not (1 <= year <= 9999 and 1 <= month <= 12):
            raise HTTPException(400, "无效的年份或月份")
        y, m = year, month
    else:
        y, m = today.year, today.month
    per_day = {}
    for s in done:
        d = pd(s["start"])
        if d.year == y and d.month == m:
            per_day[d.day] = per_day.get(d.day, 0) + s["minutes"]
    return {
        "year": y,
        "month": m,
        "today": today.day if (today.year, today.month) == (y, m) else None,
        "days": [{"day": d, "minutes": v} for d, v in sorted(per_day.items())],
    }


@app.post("/api/goal")
def set_goal(g: GoalIn):
    meta = _load("meta")
    meta["goalMinutes"] = max(1, min(1440, g.minutes))
    _save("meta", meta)
    return meta


# ---------- 备份（沿用 tingye 手动快照语义） ----------

@app.get("/api/backup/export")
def backup_export():
    return {
        "format": BACKUP_FORMAT,
        "exportedAt": _now(),
        "library": _load("library"),
        "notes": _load("notes"),
        "sessions": _load("sessions"),
        "meta": _load("meta"),
    }


@app.post("/api/backup/import")
async def backup_import(file: UploadFile = File(...)):
    """恢复前校验 format；只替换同名书籍，其余保留（tingye 快照语义）。"""
    try:
        payload = json.loads((await file.read()).decode("utf-8"))
    except Exception:
        raise HTTPException(422, "备份文件不是合法 JSON")
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        raise HTTPException(422, f"备份格式不匹配（需要 {BACKUP_FORMAT}）")

    lib_in = payload.get("library")
    if lib_in is not None and not isinstance(lib_in, dict):
        raise HTTPException(422, "备份中 library 字段格式无效")
    incoming = (lib_in or {}).get("books", [])
    if not isinstance(incoming, list):
        raise HTTPException(422, "备份中 books 字段必须为列表")

    lib = _load("library")
    replaced = []
    by_title = {b["title"].strip().lower(): b for b in lib["books"]}
    id_map: dict[str, str] = {}

    for raw_nb in incoming:
        if not isinstance(raw_nb, dict) or not str(raw_nb.get("title", "")).strip():
            raise HTTPException(422, "备份中包含缺少书名的无效条目")
        nb = _normalize_book(raw_nb)
        old_incoming_id = nb["id"]
        key = nb["title"].lower()
        old = by_title.get(key)
        if old:
            nb["id"] = old["id"]  # 保留原 id，笔记仍挂得住
            id_map[old_incoming_id] = old["id"]
            lib["books"] = [nb if x["id"] == old["id"] else x for x in lib["books"]]
            by_title[key] = nb
            replaced.append(nb["title"])
        else:
            lib["books"].append(nb)
            by_title[key] = nb
            replaced.append(nb["title"] + "（新增）")
    _save("library", lib)

    if isinstance(payload.get("notes"), dict) and isinstance(payload["notes"].get("notes"), list):
        cur_notes = _load("notes")
        by_nid = {n["id"]: n for n in cur_notes["notes"] if isinstance(n, dict) and n.get("id")}
        for n in payload["notes"]["notes"]:
            if not isinstance(n, dict):
                continue
            item = dict(n)
            if item.get("bookId") in id_map:
                item["bookId"] = id_map[item["bookId"]]
            nid = item.get("id") or ("n_" + uuid.uuid4().hex[:12])
            item["id"] = nid
            by_nid[nid] = item
        cur_notes["notes"] = list(by_nid.values())
        _save("notes", cur_notes)

    if isinstance(payload.get("sessions"), dict) and isinstance(payload["sessions"].get("sessions"), list):
        cur_ss = _load("sessions")
        by_sid = {s["id"]: s for s in cur_ss["sessions"] if isinstance(s, dict) and s.get("id")}
        for s in payload["sessions"]["sessions"]:
            if not isinstance(s, dict):
                continue
            item = dict(s)
            if item.get("bookId") in id_map:
                item["bookId"] = id_map[item["bookId"]]
            sid = item.get("id") or ("s_" + uuid.uuid4().hex[:12])
            item["id"] = sid
            by_sid[sid] = item
        cur_ss["sessions"] = list(by_sid.values())
        _save("sessions", cur_ss)

    if isinstance(payload.get("meta"), dict):
        cur_meta = _load("meta")
        cur_meta.update(payload["meta"])
        if "goalMinutes" in cur_meta:
            cur_meta["goalMinutes"] = max(1, min(1440, int(cur_meta["goalMinutes"])))
        _save("meta", cur_meta)

    return {"ok": True, "replaced": replaced, "count": len(incoming)}


# ---------- 静态前端 ----------

_STATIC_CANDIDATES = (
    Path(__file__).resolve().parent / "static",
    Path(__file__).resolve().parents[2] / "static",
)
for _STATIC in _STATIC_CANDIDATES:
    if _STATIC.exists():
        app.mount("/", StaticFiles(directory=_STATIC, html=True), name="web")
        break
