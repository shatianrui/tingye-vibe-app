"""听页书库、阅读位置、摘记和统计 API。"""
import asyncio
import base64
from contextlib import asynccontextmanager
import hmac
import html
import io
import json
import os
import posixpath
import re
import secrets
import time
import uuid
import zipfile
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from fastapi import FastAPI, HTTPException, UploadFile, File, Header, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .native_backup import convert_native_backup, decode_backup
from .publications import (
    IMAGE_TYPES, MAX_UPLOAD, SUPPORTED_FORMATS, check_archive, image_data, is_image_data,
    markdown_html, mobi_html, parse_comic, parse_docx, parse_pdf, render_pdf_page, safe_document,
)

_DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", _DEFAULT_DATA_DIR))
FILES = {"library": "library.json", "notes": "notes.json", "sessions": "sessions.json", "meta": "meta.json"}
BACKUP_FORMAT = "tingye-backup-v1"
SEARCH_LIMIT = 200  # tingye 口径：全书前 200 处命中

@asynccontextmanager
async def lifespan(app):
    app.state.write_lock = asyncio.Lock()
    app.state.transfer_tokens = {}
    app.state.unlock_sessions = {}
    app.state.unlock_attempts = {}
    yield


app = FastAPI(title="听页·阅读知识库", version="1.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


LOCK_COOKIE = "tingye_unlock"
LOCK_EXEMPT = {"/api/health", "/api/privacy", "/api/privacy/unlock", "/api/transfer/import"}


def _app_password():
    return os.environ.get("TINGYE_APP_PASSWORD", "")


def _unlocked(request):
    if not _app_password():
        return True
    token = request.cookies.get(LOCK_COOKIE, "")
    return request.app.state.unlock_sessions.get(token, 0) > time.monotonic()


@app.middleware("http")
async def serialize_updates(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        async with request.app.state.write_lock:
            if request.url.path not in LOCK_EXEMPT and not _unlocked(request):
                return JSONResponse({"detail": "书库已锁定"}, status_code=401)
            if _app_password() and request.method in {"POST", "PATCH", "DELETE"}:
                origin = request.headers.get("origin")
                if origin and urlsplit(origin).netloc != request.headers.get("host"):
                    return JSONResponse({"detail": "仅允许从本站操作书库"}, status_code=403)
            return await call_next(request)
    return await call_next(request)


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
    out = {k: v for k, v in book.items() if k not in {"chapters", "pdf"}}
    if not is_image_data(out.get("cover")):
        out.pop("cover", None)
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


def parse_epub(data: bytes, metadata: dict | None = None) -> list[dict]:
    """纯标准库解析 EPUB：container.xml → OPF → spine 顺序读章节，剥离 HTML 标签。"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        check_archive(zf)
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

        if metadata is not None:
            for el in opf.iter():
                tag = _local_tag(el)
                if tag in {"title", "creator"} and (el.text or "").strip():
                    metadata.setdefault(tag, el.text.strip())
        cover_id = next((el.get("content") for el in opf.iter()
                         if _local_tag(el) == "meta" and el.get("name") == "cover"), None)
        manifest = {}
        spine = []
        for el in opf.iter():
            tag = _local_tag(el)
            if tag == "item" and el.get("id") and el.get("href"):
                manifest[el.get("id")] = el.get("href")
                if "cover-image" in el.get("properties", "").split():
                    cover_id = el.get("id")
            elif tag == "itemref" and el.get("idref"):
                spine.append(el.get("idref"))

        def resolve_image(src, directory):
            if urlsplit(src).scheme or urlsplit(src).netloc:
                return ""
            path = posixpath.normpath(posixpath.join(directory, unquote(urlsplit(src).path))).lstrip("/")
            suffix = Path(path).suffix.lower()
            return image_data(zf.read(path), suffix) if path in names and suffix in IMAGE_TYPES else ""

        if metadata is not None and cover_id in manifest:
            metadata["cover"] = resolve_image(manifest[cover_id], base)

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
            def embed_image(match):
                src = resolve_image(html.unescape(match[3]), posixpath.dirname(entry_path))
                return match[1] + '"' + src + '"'

            markup = re.sub(r"""(<img\b[^>]*?\s+src\s*=\s*)(["'])(.*?)\2""", embed_image, raw, flags=re.I | re.S)
            original = safe_document(markup)
            if text or "<img" in original:
                chapters.append({"title": title or Path(href_clean).stem, "text": text, "html": original})
    return chapters


# ---------- 模型 ----------

class BookIn(BaseModel):
    title: str
    author: str = ""
    source: str = "manual"
    format: str = "txt"
    type: Literal["book", "comic"] = "book"


class ProgressIn(BaseModel):
    sentence: int | None = None
    chapterIndex: int | None = None
    percent: int | None = None
    chapter: str | None = None
    page: int | None = None


class NoteIn(BaseModel):
    chapterIndex: int | None = Field(default=None, ge=0)
    sentence: int | None = Field(default=None, ge=0)
    color: Literal["yellow", "clay", "blue", "pink", "purple"] = "yellow"
    style: Literal["background", "underline", "wavy"] = "underline"
    chapter: str = ""
    quote: str
    note: str = ""
    kind: Literal["highlight", "bookmark"] = "highlight"


class BookUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    author: str | None = Field(default=None, max_length=300)
    group: str | None = Field(default=None, max_length=120)
    finished: bool | None = None


class ActivityIn(BaseModel):
    kind: Literal["reading", "listening"]
    seconds: int = Field(ge=1, le=15)
    tick: str = Field(min_length=1, max_length=80)


class GoalIn(BaseModel):
    minutes: int


class HideIn(BaseModel):
    hidden: bool


class ListenPosIn(BaseModel):
    chapterIndex: int | None = None
    chapter: str
    sentence: int


# ---------- 基础 ----------

class UnlockIn(BaseModel):
    password: str = Field(max_length=256)


@app.get("/api/privacy")
def privacy_state(request: Request):
    return JSONResponse({"enabled": bool(_app_password()), "unlocked": _unlocked(request)},
                        headers={"Cache-Control": "no-store"})


@app.post("/api/privacy/unlock")
def unlock_app(request: Request, response: Response, attempt: UnlockIn):
    password = _app_password()
    if not password:
        return {"unlocked": True}
    now = time.monotonic()
    attempts = request.app.state.unlock_attempts
    for host in [host for host, (_, expiry) in attempts.items() if expiry <= now]:
        del attempts[host]
    host = request.client.host if request.client else "unknown"
    count, expiry = attempts.get(host, (0, now + 60))
    if count >= 8:
        raise HTTPException(429, "尝试次数过多，请稍后重试")
    if not hmac.compare_digest(password.encode(), attempt.password.encode()):
        attempts[host] = (count + 1, expiry)
        raise HTTPException(401, "口令错误")
    attempts.pop(host, None)
    sessions = request.app.state.unlock_sessions
    for token in [token for token, expiry in sessions.items() if expiry <= now]:
        del sessions[token]
    sessions.pop(request.cookies.get(LOCK_COOKIE, ""), None)
    session = secrets.token_urlsafe(32)
    sessions[session] = now + 12 * 3600
    response.set_cookie(LOCK_COOKIE, session, max_age=12 * 3600, httponly=True,
                        secure=request.url.scheme == "https", samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"unlocked": True}


@app.post("/api/privacy/lock")
def lock_app(request: Request, response: Response):
    request.app.state.unlock_sessions.pop(request.cookies.get(LOCK_COOKIE, ""), None)
    response.delete_cookie(LOCK_COOKIE)
    return {"unlocked": False}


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
    result = {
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
    for key in ("group", "lastReadAt", "finished", "pdf", "cover"):
        if key in nb:
            result[key] = nb[key]
    for name in ("readingPosition", "listeningPosition"):
        raw = nb.get(name)
        if isinstance(raw, dict) and isinstance(raw.get("chapterIndex"), int):
            result[name]["chapterIndex"] = max(0, raw["chapterIndex"])
    for chapter in result["chapters"]:
        if not isinstance(chapter, dict) or not isinstance(chapter.get("title"), str) or not isinstance(chapter.get("text"), str):
            raise ValueError("章节格式无效")
        if "html" in chapter:
            chapter["html"] = safe_document(chapter["html"])
        if "image" in chapter and not is_image_data(chapter["image"]):
            raise ValueError("图片格式无效")
    return result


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


def _import_publication(ext, data, title):
    metadata = {}
    if ext == "epub":
        return parse_epub(data, metadata), metadata
    if ext == "txt":
        return parse_txt(data), metadata
    if ext in {"md", "markdown", "htm", "html", "docx", "mobi", "azw", "azw3"}:
        if ext == "docx":
            raw = parse_docx(data)
        elif ext in {"mobi", "azw", "azw3"}:
            raw = mobi_html(data)
        else:
            raw = _decode_text(data)
            if ext in {"md", "markdown"}:
                raw = markdown_html(raw)
        parts = re.split(r"<mbp:pagebreak[^>]*>|</html>", raw, flags=re.I)
        chapters = []
        for part in parts:
            heading, text = _extract_html_text(part)
            document = safe_document(part)
            if text or "<img" in document:
                chapters.append({"title": heading or (title if not chapters else f"第 {len(chapters) + 1} 章"),
                                 "text": text, "html": document})
        return chapters, metadata
    if ext == "pdf":
        return parse_pdf(data), {"pdf": base64.b64encode(data).decode("ascii")}
    if ext in {"cbz", "cbt", "zip"}:
        chapters = parse_comic(data, tar=ext == "cbt")
        return chapters, {"cover": chapters[0]["image"]} if chapters else {}
    raise ValueError(f"不支持的格式：{ext}")


@app.post("/api/import")
async def import_book(file: UploadFile = File(...), author: str = ""):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "单文件大小不得超过 64 MiB")
    name = Path((file.filename or "").replace(chr(92), "/")).name
    title, dot, ext = name.rpartition(".")
    title = title.strip() or "未命名"
    ext = ext.lower()
    if not dot or ext not in SUPPORTED_FORMATS:
        raise HTTPException(400, "支持 TXT、Markdown、EPUB、MOBI / AZW / AZW3、HTML、DOCX、PDF、CBZ / CBT / 图片 ZIP")
    try:
        chapters, metadata = await run_in_threadpool(_import_publication, ext, data, title)
    except Exception as exc:
        raise HTTPException(422, f"解析失败：{exc}") from exc
    if not chapters:
        raise HTTPException(422, "未解析到正文或图片")
    book_title = metadata.get("title", title)
    lib = _load("library")
    if _find_exact_title(lib, book_title):
        raise HTTPException(409, "同名书籍已存在")
    book = _new_book(book_title, author.strip() or metadata.get("creator", ""), f"import:{name}", ext,
                     "comic" if ext in {"zip", "cbz", "cbt"} else "book", chapters)
    book.update({key: metadata[key] for key in ("pdf", "cover") if metadata.get(key)})
    lib["books"].append(book)
    _save("library", lib)
    return {
        "book": _book_summary(book),
        "chapterCount": len(chapters),
        "sentenceCount": sum(len(_split_sentences(c["text"])) for c in chapters),
    }


@app.post("/api/transfer")
def create_transfer(request: Request):
    now = time.monotonic()
    tokens = request.app.state.transfer_tokens
    for key in [key for key, expiry in tokens.items() if expiry < now]:
        del tokens[key]
    if len(tokens) >= 32:
        raise HTTPException(429, "传书链接过多，请等已有链接过期")
    token = secrets.token_urlsafe(24)
    tokens[token] = now + 15 * 60
    return {"token": token, "expiresIn": 900}


@app.post("/api/transfer/import")
async def transfer_import(request: Request, file: UploadFile = File(...), x_tingye_transfer: str = Header(default="")):
    if request.app.state.transfer_tokens.get(x_tingye_transfer, 0) < time.monotonic():
        raise HTTPException(403, "传书链接无效或已过期")
    return await import_book(file)


@app.patch("/api/books/{ref}")
def update_book(ref: str, update: BookUpdate):
    lib = _load("library")
    book = _find(lib, ref)
    if not book:
        raise HTTPException(404, "未找到书籍")
    for key, value in update.model_dump(exclude_none=True).items():
        if key == "title":
            value = value.strip()
            duplicate = _find_exact_title(lib, value)
            if not value or (duplicate and duplicate["id"] != book["id"]):
                raise HTTPException(409, "书名为空或已存在")
        book[key] = value.strip() if isinstance(value, str) else value
    if update.finished:
        book["progress"]["percent"] = 100
    elif update.finished is False and book["progress"]["percent"] == 100:
        book["progress"]["percent"] = min(99, round((book["progress"].get("page", 0) or 0) * 100 / max(1, len(book.get("chapters", [])))))
    _save("library", lib)
    return _book_summary(book)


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
    if p.chapterIndex is not None:
        b["readingPosition"]["chapterIndex"] = max(0, p.chapterIndex)
    if p.sentence is not None:
        b["readingPosition"]["sentence"] = max(0, p.sentence)
    if p.page is not None:
        b["progress"]["page"] = max(0, p.page)
    b["progress"]["updatedAt"] = _now()
    b["lastReadAt"] = b["progress"]["updatedAt"]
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
    if pos.chapterIndex is not None:
        b["listeningPosition"]["chapterIndex"] = max(0, pos.chapterIndex)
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
    result = {"index": index, "title": c["title"], "sentences": _split_sentences(c["text"])}
    if c.get("html"):
        result["html"] = safe_document(c["html"])
    if is_image_data(c.get("image")):
        result["image"] = c["image"]
    if b.get("pdf"):
        result["pdfPage"] = True
    return result


@app.get("/api/books/{ref}/comic-page/{index}")
def get_comic_page(ref: str, index: int):
    book = _find(_load("library"), ref)
    chapters = book.get("chapters", []) if book else []
    if not 0 <= index < len(chapters):
        raise HTTPException(404, "漫画页面不存在")
    image = chapters[index].get("image")
    if not is_image_data(image):
        raise HTTPException(404, "漫画图片不存在")
    descriptor, encoded = image.split(",", 1)
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise HTTPException(422, "漫画图片无效") from exc
    return Response(data, media_type=descriptor[5:].split(";", 1)[0],
                    headers={"Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"})


@app.get("/api/books/{ref}/pdf-page/{index}")
def get_pdf_page(ref: str, index: int):
    b = _find(_load("library"), ref)
    if not b or not b.get("pdf") or not 0 <= index < len(b.get("chapters", [])):
        raise HTTPException(404, "PDF 页面不存在")
    try:
        content = render_pdf_page(base64.b64decode(b["pdf"], validate=True), index)
    except (ValueError, RuntimeError, IndexError) as exc:
        raise HTTPException(422, "无法打开 PDF 页面") from exc
    return Response(content, media_type="image/png", headers={"Cache-Control": "private, no-cache"})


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
    library = _load("library")
    if book.strip():
        b = _find(library, book)
        if not b:
            return {"count": 0, "notes": []}
        ns = [n for n in ns if n.get("bookId") == b["id"]]
    else:
        visible = {b["id"] for b in library["books"] if not b.get("hidden")}
        ns = [n for n in ns if n.get("bookId") in visible]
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
        "color": n.color,
        "style": n.style,
        "chapterIndex": n.chapterIndex,
        "sentence": n.sentence,
        "createdAt": _now(),
    }
    notes["notes"].append(item)
    _save("notes", notes)
    return item


@app.patch("/api/notes/{note_id}")
def update_note(note_id: str, note: NoteIn):
    store = _load("notes")
    existing = next((item for item in store["notes"] if item.get("id") == note_id), None)
    if existing is None:
        raise HTTPException(404, "未找到摘记")
    if not note.quote.strip():
        raise HTTPException(400, "引文不能为空")
    existing.update(note.model_dump(exclude_none=True), updatedAt=_now())
    _save("notes", store)
    return existing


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


@app.post("/api/activity/{ref}")
def record_activity(ref: str, activity: ActivityIn):
    book = _find(_load("library"), ref)
    if not book:
        raise HTTPException(404, "未找到书籍")
    store = _load("sessions")
    if activity.tick in store.setdefault("ticks", []):
        return {"ok": True}
    active = any(not item.get("end") and item.get("bookId") == book["id"] for item in store["sessions"])
    if active:
        return {"ok": True}
    now = _now()
    record = next((item for item in reversed(store["sessions"])
                   if item.get("tracked") and item.get("bookId") == book["id"]
                   and item.get("kind") == activity.kind and item["start"][:10] == now[:10]), None)
    if record is None:
        record = {"id": "s_" + uuid.uuid4().hex[:12], "bookId": book["id"], "bookTitle": book["title"],
                  "tracked": True, "kind": activity.kind, "start": now, "seconds": 0, "minutes": 0}
        store["sessions"].append(record)
    record["end"] = now
    record["seconds"] += activity.seconds
    record["minutes"] = round(record["seconds"] / 60, 2)
    store["ticks"] = (store["ticks"] + [activity.tick])[-500:]
    _save("sessions", store)
    return {"ok": True}


@app.get("/api/activity")
def reading_activity(period: Literal["day", "week", "month", "year", "all"] = "week",
                     kind: Literal["reading", "listening", "all"] = "all"):
    today = datetime.now(timezone.utc).date()
    start = {"day": today, "week": today - timedelta(days=6), "month": today.replace(day=1),
             "year": today.replace(month=1, day=1), "all": date.min}[period]
    visible = {b["id"] for b in _load("library")["books"] if not b.get("hidden")}
    records = sorted((item for item in _load("sessions")["sessions"]
                      if item.get("end") and item.get("bookId") in visible
                      and (kind == "all" or item.get("kind", "reading") == kind)
                      and _utc_day(item["start"]) >= start), key=lambda item: item["start"], reverse=True)
    return {"sessions": records, "minutes": round(sum(item["minutes"] for item in records), 2)}


def _utc_day(iso: str) -> date:
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date()


def _stats_core():
    visible = {b["id"] for b in _load("library")["books"] if not b.get("hidden")}
    done = [s for s in _load("sessions")["sessions"]
            if s.get("end") and s.get("bookId") in visible and s.get("kind", "reading") == "reading"]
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


def _backup_rows(payload, key, field):
    section = payload.get(key, {})
    if not isinstance(section, dict) or not isinstance(section.get(field, []), list):
        raise ValueError("备份字段格式无效")
    return section.get(field, [])


def _stage_restore(payload):
    incoming = _backup_rows(payload, "library", "books")
    lib = _load("library")
    notes = _load("notes")
    sessions = _load("sessions")
    meta = _load("meta")
    goal = payload.get("meta", {})
    if not isinstance(goal, dict):
        raise ValueError("备份设置格式无效")
    if "goalMinutes" in goal:
        meta["goalMinutes"] = max(1, min(1440, int(goal["goalMinutes"])))
    by_title = {b["title"].strip().casefold(): b for b in lib["books"]}
    used_ids = {b["id"] for b in lib["books"]}
    replaced = []
    id_map = {}
    imported_ids = set()
    for raw in incoming:
        if not isinstance(raw, dict) or not isinstance(raw.get("title"), str) or not raw["title"].strip():
            raise ValueError("备份包含缺少书名的条目")
        book = _normalize_book(raw)
        source_id = book["id"]
        if source_id in imported_ids:
            raise ValueError("备份包含重复书籍标识")
        imported_ids.add(source_id)
        key = book["title"].casefold()
        old = by_title.get(key)
        if old:
            book["id"] = old["id"]
            lib["books"][lib["books"].index(old)] = book
        else:
            if source_id in used_ids or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", source_id):
                book["id"] = "b_" + uuid.uuid4().hex[:12]
            lib["books"].append(book)
        id_map[source_id] = book["id"]
        by_title[key] = book
        used_ids.add(book["id"])
        replaced.append(book["title"] if old else book["title"] + "（新增）")

    for kind, target, prefix in (("notes", notes, "n_"), ("sessions", sessions, "s_")):
        by_id = {row["id"]: row for row in target[kind] if isinstance(row, dict) and row.get("id")}
        for row in _backup_rows(payload, kind, kind):
            if not isinstance(row, dict) or not isinstance(row.get("bookId"), str):
                raise ValueError("摘记或会话的书籍标识无效")
            item = dict(row, bookId=id_map.get(row["bookId"], row["bookId"]))
            if item["bookId"] not in used_ids:
                continue
            if kind == "notes":
                if not isinstance(item.get("quote"), str):
                    raise ValueError("摘记引文格式无效")
                for field in ("chapter", "note", "bookTitle", "createdAt"):
                    item[field] = str(item.get(field) or "")
                item["kind"] = "bookmark" if item.get("kind") == "bookmark" else "highlight"
            else:
                datetime.fromisoformat(item["start"])
                if item.get("end"):
                    datetime.fromisoformat(item["end"])
                item["minutes"] = max(0, min(float(item.get("minutes", 0)), 1440))
                if item.get("tracked"):
                    item["seconds"] = max(0, int(item.get("seconds", 0)))
            item["id"] = str(row.get("id") or (prefix + uuid.uuid4().hex[:12]))
            if item["id"] in by_id and by_id[item["id"]]["bookId"] != item["bookId"]:
                item["id"] = prefix + uuid.uuid4().hex[:12]
            by_id[item["id"]] = item
        target[kind] = list(by_id.values())
    return {"library": lib, "notes": notes, "sessions": sessions, "meta": meta}, replaced


def _commit_restore(changes):
    # Serialize every replacement before publishing changes. Readers and other
    # writers share the backup gate for the duration of a restore.
    directory = _data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    staged = {}
    published = []
    previous = {}
    try:
        for kind, value in changes.items():
            path = directory / FILES[kind]
            previous[path] = path.read_bytes() if path.exists() else None
            temp = directory / f".{path.name}.{uuid.uuid4().hex}.tmp"
            staged[path] = temp
            with temp.open("w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        for path, temp in staged.items():
            temp.replace(path)
            published.append(path)
    except Exception:
        for path in reversed(published):
            if previous[path] is None:
                path.unlink(missing_ok=True)
            else:
                rollback = staged[path]
                rollback.write_bytes(previous[path])
                rollback.replace(path)
        raise
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)


@app.post("/api/backup/import")
async def backup_import(file: UploadFile = File(...)):
    raw = await file.read(MAX_UPLOAD * 4 + 1)
    if len(raw) > MAX_UPLOAD * 4:
        raise HTTPException(413, "备份文件不得超过 256 MiB")
    try:
        payload = await run_in_threadpool(decode_backup, raw)
        if not isinstance(payload, dict):
            raise ValueError("备份顶层格式无效")
        if payload.get("format") != BACKUP_FORMAT:
            payload = await run_in_threadpool(convert_native_backup, payload, parse_epub)
        changes, replaced = await run_in_threadpool(_stage_restore, payload)
        await run_in_threadpool(_commit_restore, changes)
    except (TypeError, ValueError, KeyError, IndexError, OverflowError, AttributeError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise HTTPException(422, f"无法读取备份：{exc}") from exc
    return {"ok": True, "replaced": replaced, "count": len(replaced)}


# ---------- 静态前端 ----------

_STATIC_CANDIDATES = (
    Path(__file__).resolve().parent / "static",
    Path(__file__).resolve().parents[2] / "static",
)
for _STATIC in _STATIC_CANDIDATES:
    if _STATIC.exists():
        app.mount("/", StaticFiles(directory=_STATIC, html=True), name="web")
        break
