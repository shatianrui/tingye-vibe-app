"""听页·阅读知识库 API v1.3 —— 对照 tingye-ios 修复完善。

新增（v1.3）：
- API 云听书：兼容 OpenAI `/audio/speech` 的自定义 TTS 服务（tingye-ios 同口径），
  用户自己的服务地址 + 密钥；密钥仅存本机 meta，不进备份快照、不回显

新增（v1.2）：
- 12 套应用主题（tingye-ios Theme.swift 色板，前端呈现）
- 逐次阅读记录：GET /api/sessions、GET /api/stats/export

新增（v1.1）：
- 导入：TXT/Markdown 直读，EPUB 用 zipfile+XML 解析章节（纯标准库）
- 正文阅读：章节列表 / 章正文（按句切分，位置协议「章+句」沿用 tingye）
- 书内搜索：全文搜索，上限 200 命中（沿用 tingye 口径），含上下文
- 听书位置独立保存（读听分离）
- 备份：整库导出 JSON / 导入校验合并（只替换同名书，其余保留 —— 沿用 tingye 快照语义）
- 阅读目标（每日分钟）、统计日历（月格数据）、隐藏书籍
- 统计口径沿用 tingye：首页只取纯阅读会话
"""
import io
import json
import os
import re
import uuid
import zipfile
import urllib.request
import urllib.error
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import FastAPI, HTTPException, UploadFile, File, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", Path(__file__).parent / "data"))
FILES = {"library": "library.json", "notes": "notes.json", "sessions": "sessions.json", "meta": "meta.json"}
BACKUP_FORMAT = "tingye-backup-v1"
SEARCH_LIMIT = 200  # tingye 口径：全书前 200 处命中

app = FastAPI(title="听页·阅读知识库", version="1.3.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(kind: str) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = DATA_DIR / FILES[kind]
    defaults = {"library": {"owner": "guest", "books": []}, "notes": {"notes": []},
                "sessions": {"sessions": []}, "meta": {"goalMinutes": 30}}
    if not p.exists():
        _save(kind, defaults[kind])
        return defaults[kind]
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


def _split_sentences(text: str) -> list[str]:
    """按中文/英文句末标点切句（tingye 位置协议的「句」）。"""
    parts = re.split(r"(?<=[。！？；….!?:;])\s*", text)
    return [p for p in (s.strip() for s in parts) if p]


# ---------- 导入解析 ----------

def parse_txt(data: bytes) -> list[dict]:
    text = data.decode("utf-8", errors="replace")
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


def parse_epub(data: bytes) -> list[dict]:
    """纯标准库解析 EPUB：container.xml → OPF → spine 顺序读章节，剥离 HTML 标签。"""
    zf = zipfile.ZipFile(io.BytesIO(data))
    container = ET.fromstring(zf.read("META-INF/container.xml"))
    ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
    opf_path = container.find(".//c:rootfile", ns).get("full-path")
    opf = ET.fromstring(zf.read(opf_path))
    base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
    nsopf = {"opf": "http://www.idpf.org/2007/opf"}
    manifest = {i.get("id"): i.get("href") for i in opf.findall(".//opf:manifest/opf:item", nsopf)}
    spine = [i.get("idref") for i in opf.findall(".//opf:spine/opf:itemref", nsopf)]
    chapters = []
    for idref in spine:
        href = manifest.get(idref)
        if not href or not href.lower().endswith((".html", ".xhtml", ".htm")):
            continue
        raw = zf.read(base + href).decode("utf-8", errors="replace")
        text = re.sub(r"<[^>]+>", "", raw)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text:
            title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S)
            chapters.append({"title": (title.group(1).strip() if title else href), "text": text})
    return chapters


# ---------- 模型 ----------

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


class GoalIn(BaseModel):
    minutes: int


class HideIn(BaseModel):
    hidden: bool


class ListenPosIn(BaseModel):
    chapter: str
    sentence: int


class TTSConfigIn(BaseModel):
    baseUrl: str = ""
    apiKey: str = ""
    model: str = "tts-1"
    voice: str = "alloy"


class TTSSpeakIn(BaseModel):
    text: str


# ---------- 基础 ----------

@app.get("/api/health")
def health():
    return {"ok": True, "app": "tingye-vibe-app", "version": "1.3.0", "time": _now()}


@app.get("/api/books")
def list_books(q: str = "", includeHidden: bool = False):
    books = _load("library")["books"]
    if not includeHidden:
        books = [b for b in books if not b.get("hidden")]
    if q:
        ql = q.lower()
        books = [b for b in books if ql in b["title"].lower() or ql in b.get("author", "").lower()]
    books = sorted(books, key=lambda b: b["progress"].get("updatedAt", ""), reverse=True)
    return {"count": len(books), "books": books}


def _new_book(title, author, source, fmt, btype, chapters=None):
    return {"id": "b_" + uuid.uuid4().hex[:12], "title": title, "author": author,
            "source": source, "format": fmt, "type": btype, "addedAt": _now(),
            "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": _now()},
            "readingPosition": {"chapter": "", "sentence": 0},
            "listeningPosition": {"chapter": "", "sentence": 0},
            "chapters": chapters or [], "hidden": False}


@app.post("/api/books")
def add_book(b: BookIn):
    lib = _load("library")
    if _find(lib, b.title):
        raise HTTPException(409, "书籍已存在")
    book = _new_book(b.title, b.author, b.source, b.format, b.type)
    lib["books"].append(book)
    _save("library", lib)
    return book


@app.post("/api/import")
async def import_book(file: UploadFile = File(...), author: str = ""):
    """上传 TXT/MD/EPUB，服务端解析章节后入库。"""
    data = await file.read()
    name = file.filename or "未命名"
    ext = name.rsplit(".", 1)[-1].lower()
    title = name.rsplit(".", 1)[0]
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
    if _find(lib, title):
        raise HTTPException(409, "同名书籍已存在")
    book = _new_book(title, author, f"import:{name}", fmt, "book", chapters)
    lib["books"].append(book)
    _save("library", lib)
    return {"book": {k: v for k, v in book.items() if k != "chapters"},
            "chapterCount": len(chapters), "sentenceCount": sum(len(_split_sentences(c["text"])) for c in chapters)}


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


@app.post("/api/books/{ref}/listen-position")
def set_listen_position(ref: str, pos: ListenPosIn):
    """听书位置独立保存（读听分离，沿用 tingye）。"""
    lib = _load("library")
    b = _find(lib, ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    b["listeningPosition"] = {"chapter": pos.chapter, "sentence": pos.sentence}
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
    notes["notes"] = [n for n in notes["notes"] if n["bookId"] != b["id"]]
    _save("notes", notes)
    return {"removed": b["title"]}


# ---------- 正文阅读 ----------

@app.get("/api/books/{ref}/chapters")
def list_chapters(ref: str):
    b = _find(_load("library"), ref)
    if not b:
        raise HTTPException(404, "未找到书籍")
    chs = b.get("chapters") or []
    return {"title": b["title"], "count": len(chs),
            "chapters": [{"index": i, "title": c["title"], "sentences": len(_split_sentences(c["text"]))} for i, c in enumerate(chs)]}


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
    ql = q.lower()
    hits = []
    for i, c in enumerate(b.get("chapters") or []):
        if ql in c["title"].lower():
            hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": 0, "context": c["title"]})
        for si, s in enumerate(_split_sentences(c["text"])):
            if ql in s.lower():
                hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": si, "context": s})
                if len(hits) >= SEARCH_LIMIT:
                    break
        if len(hits) >= SEARCH_LIMIT:
            break
    return {"q": q, "count": len(hits), "limit": SEARCH_LIMIT, "truncated": len(hits) >= SEARCH_LIMIT, "hits": hits}


# ---------- 摘记 ----------

@app.get("/api/notes")
def list_notes(book: str = "", kind: str = ""):
    ns = _load("notes")["notes"]
    if book:
        b = _find(_load("library"), book)
        if b:
            ns = [n for n in ns if n["bookId"] == b["id"]]
    if kind:
        ns = [n for n in ns if n.get("kind") == kind]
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
            lines.append(f"> —— {n['chapter']} · {n['createdAt'][:10]}")
            lines.append("")
    return {"markdown": "\n".join(lines).strip() + "\n", "count": res["count"]}


# ---------- 会话 / 统计 / 日历 / 目标 ----------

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


def _stats_core():
    done = [s for s in _load("sessions")["sessions"] if s.get("end")]
    today = date.today()
    pd = lambda iso: datetime.fromisoformat(iso).date()
    days = {pd(s["start"]) for s in done}
    streak, d = 0, today if today in days else today - timedelta(days=1)
    while d in days:
        streak += 1
        d -= timedelta(days=1)
    return done, today, pd, streak


@app.get("/api/sessions")
def list_sessions(limit: int = 30):
    """逐次阅读记录（ tingye「阅读足迹 · 逐次记录」口径）：只含已结束会话，最近在前。"""
    done = [s for s in _load("sessions")["sessions"] if s.get("end")]
    done.sort(key=lambda s: s["end"], reverse=True)
    return {"count": len(done), "sessions": done[: max(1, limit)]}


@app.get("/api/stats/export")
def stats_export():
    """导出阅读足迹逐次记录（Markdown）。"""
    done, today, pd, streak = _stats_core()
    done.sort(key=lambda s: s["end"], reverse=True)
    lines = ["# 阅读足迹 · 逐次记录", "",
             f"累计 {sum(s['minutes'] for s in done)} 分钟 · 连续 {streak} 天 · {len(done)} 次", ""]
    for s in done:
        start = s["start"][:16].replace("T", " ")
        lines.append(f"- **{s['bookTitle']}** · {start} · {s['minutes']} 分钟")
    return {"markdown": "\n".join(lines).strip() + "\n", "count": len(done)}


@app.get("/api/stats")
def stats():
    done, today, pd, streak = _stats_core()
    lib = _load("library")
    return {"todayMinutes": sum(s["minutes"] for s in done if pd(s["start"]) == today),
            "weekMinutes": sum(s["minutes"] for s in done if (today - pd(s["start"])).days < 7),
            "totalMinutes": sum(s["minutes"] for s in done),
            "streakDays": streak,
            "bookCount": len([b for b in lib["books"] if not b.get("hidden")]),
            "noteCount": len(_load("notes")["notes"]),
            "sessions": len(done),
            "goalMinutes": _load("meta").get("goalMinutes", 30)}


@app.get("/api/stats/calendar")
def stats_calendar(year: int = 0, month: int = 0):
    """月历：每日阅读分钟（陶土淡底块渲染用），沿用纯阅读口径。"""
    done, today, pd, _ = _stats_core()
    y, m = (year, month) if year and month else (today.year, today.month)
    per_day = {}
    for s in done:
        d = pd(s["start"])
        if d.year == y and d.month == m:
            per_day[d.day] = per_day.get(d.day, 0) + s["minutes"]
    return {"year": y, "month": m, "today": today.day if (today.year, today.month) == (y, m) else None,
            "days": [{"day": d, "minutes": v} for d, v in sorted(per_day.items())]}


@app.post("/api/goal")
def set_goal(g: GoalIn):
    meta = _load("meta")
    meta["goalMinutes"] = max(1, g.minutes)
    _save("meta", meta)
    return {"goalMinutes": meta["goalMinutes"]}


# ---------- 云听书（兼容 OpenAI `/audio/speech` 的自定义 TTS，tingye-ios 同口径；密钥不进快照、不回显） ----------

def _tts_cfg() -> dict:
    c = _load("meta").get("tts", {})
    return c if isinstance(c, dict) else {}


@app.get("/api/tts/config")
def tts_config():
    c = _tts_cfg()
    return {"baseUrl": c.get("baseUrl", ""), "model": c.get("model", "tts-1"),
            "voice": c.get("voice", "alloy"), "hasKey": bool(c.get("apiKey"))}


@app.post("/api/tts/config")
def set_tts_config(t: TTSConfigIn):
    meta = _load("meta")
    c = _tts_cfg()
    c.update({"baseUrl": (t.baseUrl or "").rstrip("/"), "model": t.model or "tts-1", "voice": t.voice or "alloy"})
    if t.apiKey:
        c["apiKey"] = t.apiKey
    meta["tts"] = c
    _save("meta", meta)
    return {"ok": True, "hasKey": bool(c.get("apiKey"))}


@app.post("/api/tts/synthesize")
def tts_speak(s: TTSSpeakIn):
    c = _tts_cfg()
    if not c.get("baseUrl"):
        raise HTTPException(400, "尚未配置云语音服务地址，请先在「声音设置」填写")
    req = urllib.request.Request(
        c["baseUrl"].rstrip("/") + "/audio/speech",
        data=json.dumps({"model": c.get("model", "tts-1"), "voice": c.get("voice", "alloy"),
                         "input": s.text, "response_format": "mp3"}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + c.get("apiKey", "")})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            audio = r.read()
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"云语音服务返回 {e.code}：{e.read()[:200].decode('utf-8', 'ignore')}")
    except Exception as e:
        raise HTTPException(502, f"无法连接云语音服务：{e}")
    if not audio:
        raise HTTPException(502, "云语音服务返回空音频")
    return Response(content=audio, media_type="audio/mpeg")


# ---------- 备份（沿用 tingye 手动快照语义） ----------

@app.get("/api/backup/export")
def backup_export():
    """快照不携带云语音密钥（tingye 同样只在设备本地保存密钥）。"""
    meta = {k: v for k, v in _load("meta").items() if k != "tts"}
    return {"format": BACKUP_FORMAT, "exportedAt": _now(),
            "library": _load("library"), "notes": _load("notes"), "sessions": _load("sessions"), "meta": meta}


@app.post("/api/backup/import")
async def backup_import(file: UploadFile = File(...)):
    """恢复前校验 format；只替换同名书籍，其余保留（tingye 快照语义）。"""
    try:
        payload = json.loads((await file.read()).decode("utf-8"))
    except Exception:
        raise HTTPException(422, "备份文件不是合法 JSON")
    if payload.get("format") != BACKUP_FORMAT:
        raise HTTPException(422, f"备份格式不匹配（需要 {BACKUP_FORMAT}）")
    lib = _load("library")
    incoming = payload.get("library", {}).get("books", [])
    replaced = []
    by_title = {b["title"].lower(): b for b in lib["books"]}
    for nb in incoming:
        old = by_title.get(nb["title"].lower())
        if old:
            nb["id"] = old["id"]  # 保留原 id，笔记仍挂得住
            lib["books"] = [nb if x["id"] == old["id"] else x for x in lib["books"]]
            replaced.append(nb["title"])
        else:
            lib["books"].append(nb)
            replaced.append(nb["title"] + "（新增）")
    _save("library", lib)
    if "notes" in payload:
        _save("notes", payload["notes"])
    if "sessions" in payload:
        _save("sessions", payload["sessions"])
    if "meta" in payload:
        meta = payload["meta"]
        local_tts = _tts_cfg()  # 快照不带密钥：恢复时保留本机云语音配置
        if local_tts:
            meta["tts"] = local_tts
        _save("meta", meta)
    return {"ok": True, "replaced": replaced, "count": len(incoming)}


# ---------- 静态前端 ----------

_STATIC = Path(__file__).resolve().parents[2] / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=_STATIC, html=True), name="web")
