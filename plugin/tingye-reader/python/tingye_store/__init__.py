"""tingye_store — 听页·阅读知识库的本地 JSON 存储。

数据目录默认 ~/.vibe/plugins/tingye-reader/data/，可用环境变量 TINGYE_DATA_DIR 覆盖。
数据模型见 ai.mistral.vibe/knowledge/reader-data-model/KNOWLEDGE.md。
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
from urllib.parse import unquote
from xml.etree import ElementTree as ET

_DEFAULT_DATA_DIR = Path.home() / ".vibe" / "plugins" / "tingye-reader" / "data"
DATA_DIR = Path(os.environ.get("TINGYE_DATA_DIR", _DEFAULT_DATA_DIR))
FILES = {
    "library": "library.json",
    "notes": "notes.json",
    "sessions": "sessions.json",
    "meta": "meta.json",
}
BACKUP_FORMAT = "tingye-backup-v1"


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


def _bid() -> str:
    return "b_" + uuid.uuid4().hex[:12]


def _nid() -> str:
    return "n_" + uuid.uuid4().hex[:12]


def _sid() -> str:
    return "s_" + uuid.uuid4().hex[:12]


def _find_exact_title(lib: dict, title: str):
    t = title.strip().lower()
    if not t:
        return None
    for b in lib["books"]:
        if b["title"].strip().lower() == t:
            return b
    return None


def _find_book(lib: dict, ref: str):
    ref_l = ref.strip().lower()
    if not ref_l:
        return None
    for b in lib["books"]:
        if b["id"] == ref or b["title"].strip().lower() == ref_l:
            return b
    for b in lib["books"]:
        if ref_l in b["title"].lower():
            return b
    return None


def _book_summary(book: dict) -> dict:
    out = {k: v for k, v in book.items() if k != "chapters"}
    out["chapterCount"] = len(book.get("chapters") or [])
    return out


def _normalize_book(nb: dict) -> dict:
    now = _now()
    prog = nb.get("progress") if isinstance(nb.get("progress"), dict) else {}
    rpos = nb.get("readingPosition") if isinstance(nb.get("readingPosition"), dict) else {}
    lpos = nb.get("listeningPosition") if isinstance(nb.get("listeningPosition"), dict) else {}
    return {
        "id": str(nb.get("id") or _bid()),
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


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？；….!?:;])\s*", text)
    return [p for p in (s.strip() for s in parts) if p]


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _parse_txt(data: bytes) -> list[dict]:
    text = _decode_text(data)
    chapters, cur_title, cur = [], None, []
    for l in text.splitlines():
        l = l.strip()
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


def _parse_epub(data: bytes) -> list[dict]:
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


# ---------- library ----------

def init() -> dict:
    for kind in FILES:
        _load(kind)
    return {"ok": True, "dataDir": str(_data_dir())}


def add_book(title, author="", source="manual", format="txt", type="book") -> dict:
    title = str(title).strip()
    if not title:
        return {"ok": False, "error": "书名不能为空"}
    lib = _load("library")
    if _find_exact_title(lib, title):
        return {"ok": False, "error": f"书籍已存在：{title}"}
    now = _now()
    book = {
        "id": _bid(),
        "title": title,
        "author": str(author).strip(),
        "source": str(source).strip() or "manual",
        "format": str(format).strip() or "txt",
        "type": type if type in ("book", "comic") else "book",
        "addedAt": now,
        "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": now},
        "readingPosition": {"chapter": "", "sentence": 0},
        "listeningPosition": {"chapter": "", "sentence": 0},
        "chapters": [],
        "hidden": False,
    }
    lib["books"].append(book)
    _save("library", lib)
    return {"ok": True, "book": _book_summary(book)}


def list_books(query="", include_hidden=False) -> dict:
    lib = _load("library")
    books = lib["books"]
    if not include_hidden:
        books = [b for b in books if not b.get("hidden")]
    if query:
        q = query.strip().lower()
        if q:
            books = [b for b in books if q in b["title"].lower() or q in b.get("author", "").lower()]
    books = sorted(books, key=lambda b: b.get("progress", {}).get("updatedAt", ""), reverse=True)
    return {"ok": True, "count": len(books), "books": [_book_summary(b) for b in books]}


def get_book(ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    return {"ok": True, "book": _book_summary(b)} if b else {"ok": False, "error": f"未找到：{ref}"}


def set_progress(ref, percent=None, chapter=None, page=None) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    b.setdefault("progress", {"percent": 0, "chapter": "", "page": 0, "updatedAt": _now()})
    b.setdefault("readingPosition", {"chapter": "", "sentence": 0})
    p = b["progress"]
    if percent is not None:
        p["percent"] = max(0, min(100, int(percent)))
    if chapter is not None:
        p["chapter"] = chapter
        b["readingPosition"]["chapter"] = chapter
    if page is not None:
        p["page"] = max(0, int(page))
    p["updatedAt"] = _now()
    _save("library", lib)
    return {"ok": True, "book": _book_summary(b)}


def set_position(ref, mode="read", chapter=None, sentence=None) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    key = "readingPosition" if mode == "read" else "listeningPosition"
    b.setdefault(key, {"chapter": "", "sentence": 0})
    if chapter is not None:
        b[key]["chapter"] = chapter
    if sentence is not None:
        b[key]["sentence"] = max(0, int(sentence))
    _save("library", lib)
    return {"ok": True, "book": _book_summary(b)}


def remove_book(ref) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    lib["books"] = [x for x in lib["books"] if x["id"] != b["id"]]
    _save("library", lib)
    notes = _load("notes")
    notes["notes"] = [n for n in notes["notes"] if n.get("bookId") != b["id"]]
    _save("notes", notes)
    sessions = _load("sessions")
    cleaned = [s for s in sessions["sessions"] if not (s.get("bookId") == b["id"] and s.get("end") is None)]
    if len(cleaned) != len(sessions["sessions"]):
        sessions["sessions"] = cleaned
        _save("sessions", sessions)
    return {"ok": True, "removed": b["title"]}


# ---------- notes ----------

def add_note(book_ref, chapter, quote, note="", kind="highlight") -> dict:
    quote = str(quote).strip()
    if not quote:
        return {"ok": False, "error": "引文不能为空"}
    lib = _load("library")
    b = _find_book(lib, book_ref)
    if not b:
        return {"ok": False, "error": f"未找到书籍：{book_ref}"}
    notes = _load("notes")
    n = {
        "id": _nid(),
        "bookId": b["id"],
        "bookTitle": b["title"],
        "chapter": str(chapter).strip(),
        "quote": quote,
        "note": str(note).strip(),
        "kind": kind if kind in ("highlight", "bookmark") else "highlight",
        "createdAt": _now(),
    }
    notes["notes"].append(n)
    _save("notes", notes)
    return {"ok": True, "note": n}


def list_notes(book=None, kind=None) -> dict:
    notes = _load("notes")["notes"]
    if book and str(book).strip():
        lib = _load("library")
        b = _find_book(lib, book)
        if not b:
            return {"ok": True, "count": 0, "notes": []}
        notes = [n for n in notes if n.get("bookId") == b["id"]]
    if kind:
        notes = [n for n in notes if n.get("kind") == kind]
    notes = sorted(notes, key=lambda n: n.get("createdAt", ""), reverse=True)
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
            lines.append(f"> —— {n.get('chapter', '')} · {n.get('createdAt', '')[:10]}")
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
    open_s = [s for s in sessions["sessions"] if s.get("end") is None and s.get("bookId") == b["id"]]
    if open_s:
        return {"ok": True, "alreadyOpen": True, "session": open_s[-1]}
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
    open_s = [s for s in sessions["sessions"] if s.get("end") is None and s.get("bookId") == b["id"]]
    if not open_s:
        return {"ok": False, "error": "没有进行中的阅读会话"}
    s = open_s[-1]
    start = datetime.fromisoformat(s["start"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    end = datetime.now(timezone.utc)
    end_iso = end.isoformat(timespec="seconds")
    s["end"] = end_iso
    s["minutes"] = max(1, round((end - start).total_seconds() / 60))
    _save("sessions", sessions)
    b.setdefault("progress", {"percent": 0, "chapter": "", "page": 0, "updatedAt": end_iso})
    b["progress"]["updatedAt"] = end_iso
    _save("library", lib)
    return {"ok": True, "session": s}


def _parse_day(iso: str) -> date:
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date()


def stats() -> dict:
    sessions = _load("sessions")["sessions"]
    done = [s for s in sessions if s.get("end")]
    today = datetime.now(timezone.utc).date()
    today_min = sum(s["minutes"] for s in done if _parse_day(s["start"]) == today)
    week_min = sum(s["minutes"] for s in done if 0 <= (today - _parse_day(s["start"])).days < 7)
    total_min = sum(s["minutes"] for s in done)
    days = {_parse_day(s["start"]) for s in done if s.get("start")}
    streak = 0
    d = today if today in days else today - timedelta(days=1)
    while d in days:
        streak += 1
        d -= timedelta(days=1)
    lib = _load("library")
    return {
        "ok": True,
        "stats": {
            "todayMinutes": today_min,
            "weekMinutes": week_min,
            "totalMinutes": total_min,
            "streakDays": streak,
            "bookCount": len([b for b in lib["books"] if not b.get("hidden")]),
            "noteCount": len(_load("notes")["notes"]),
            "sessions": len(done),
            "goalMinutes": _load("meta").get("goalMinutes", 30),
        },
    }


def stats_calendar(year: int = 0, month: int = 0) -> dict:
    done = [s for s in _load("sessions")["sessions"] if s.get("end")]
    today = datetime.now(timezone.utc).date()
    if year or month:
        if not (1 <= year <= 9999 and 1 <= month <= 12):
            return {"ok": False, "error": "无效的年份或月份"}
        y, m = year, month
    else:
        y, m = today.year, today.month
    per_day = {}
    for s in done:
        d = _parse_day(s["start"])
        if d.year == y and d.month == m:
            per_day[d.day] = per_day.get(d.day, 0) + s["minutes"]
    return {
        "ok": True,
        "year": y,
        "month": m,
        "today": today.day if (today.year, today.month) == (y, m) else None,
        "days": [{"day": d, "minutes": v} for d, v in sorted(per_day.items())],
    }


# ---------- v1.1：导入 / 章节 / 搜索 / 备份 / 目标 / 隐藏 ----------

def import_book(path: str, author: str = "") -> dict:
    p = Path(path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"文件不存在：{path}"}
    try:
        data = p.read_bytes()
    except OSError as e:
        return {"ok": False, "error": f"读取文件失败：{e}"}
    ext = p.suffix.lower().lstrip(".")
    try:
        if ext == "epub":
            chapters = _parse_epub(data)
            fmt = "epub"
        elif ext in ("txt", "md", "markdown"):
            chapters = _parse_txt(data)
            fmt = ext
        else:
            return {"ok": False, "error": f"不支持的格式：{ext or '无扩展名'}（支持 txt/md/epub）"}
    except Exception as e:
        return {"ok": False, "error": f"解析失败：{e}"}
    if not chapters:
        return {"ok": False, "error": "未解析到正文"}
    lib = _load("library")
    title = p.stem.strip() or "未命名"
    if _find_exact_title(lib, title):
        return {"ok": False, "error": "同名书籍已存在"}
    now = _now()
    book = {
        "id": _bid(),
        "title": title,
        "author": str(author).strip(),
        "source": f"import:{p.name}",
        "format": fmt,
        "type": "book",
        "addedAt": now,
        "progress": {"percent": 0, "chapter": "", "page": 0, "updatedAt": now},
        "readingPosition": {"chapter": "", "sentence": 0},
        "listeningPosition": {"chapter": "", "sentence": 0},
        "chapters": chapters,
        "hidden": False,
    }
    lib["books"].append(book)
    _save("library", lib)
    return {
        "ok": True,
        "book": _book_summary(book),
        "chapterCount": len(chapters),
        "sentenceCount": sum(len(_split_sentences(c["text"])) for c in chapters),
    }


def list_chapters(ref) -> dict:
    b = _find_book(_load("library"), ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    chs = b.get("chapters") or []
    return {
        "ok": True,
        "title": b["title"],
        "count": len(chs),
        "chapters": [
            {"index": i, "title": c["title"], "sentences": len(_split_sentences(c["text"]))}
            for i, c in enumerate(chs)
        ],
    }


def get_chapter(ref, index: int) -> dict:
    b = _find_book(_load("library"), ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    chs = b.get("chapters") or []
    if not chs:
        return {"ok": False, "error": "本书没有正文（请先导入文件）"}
    if index < 0 or index >= len(chs):
        return {"ok": False, "error": "章节不存在"}
    return {"ok": True, "index": index, "title": chs[index]["title"], "sentences": _split_sentences(chs[index]["text"])}


def search_book(ref, q: str, limit: int = 200) -> dict:
    b = _find_book(_load("library"), ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    limit = max(1, int(limit))
    ql = q.strip().lower()
    if not ql:
        return {"ok": True, "q": q, "count": 0, "limit": limit, "truncated": False, "hits": []}
    hits = []
    truncated = False
    for i, c in enumerate(b.get("chapters") or []):
        if ql in c["title"].lower():
            if len(hits) >= limit:
                truncated = True
                break
            hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": 0, "context": c["title"]})
        for si, s in enumerate(_split_sentences(c["text"])):
            if ql in s.lower():
                if len(hits) >= limit:
                    truncated = True
                    break
                hits.append({"chapterIndex": i, "chapter": c["title"], "sentence": si, "context": s})
        if truncated:
            break
    return {"ok": True, "q": q, "count": len(hits), "limit": limit, "truncated": truncated, "hits": hits}


def backup_export() -> dict:
    return {
        "ok": True,
        "format": BACKUP_FORMAT,
        "exportedAt": _now(),
        "library": _load("library"),
        "notes": _load("notes"),
        "sessions": _load("sessions"),
        "meta": _load("meta"),
    }


def backup_import(path: str) -> dict:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "error": "备份文件不是合法 JSON"}
    if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT:
        return {"ok": False, "error": f"备份格式不匹配（需要 {BACKUP_FORMAT}）"}

    lib_in = payload.get("library")
    if lib_in is not None and not isinstance(lib_in, dict):
        return {"ok": False, "error": "备份中 library 字段格式无效"}
    incoming = (lib_in or {}).get("books", [])
    if not isinstance(incoming, list):
        return {"ok": False, "error": "备份中 books 字段必须为列表"}

    lib = _load("library")
    replaced = []
    by_title = {b["title"].strip().lower(): b for b in lib["books"]}
    id_map: dict[str, str] = {}

    for raw_nb in incoming:
        if not isinstance(raw_nb, dict) or not str(raw_nb.get("title", "")).strip():
            return {"ok": False, "error": "备份中包含缺少书名的无效条目"}
        nb = _normalize_book(raw_nb)
        old_incoming_id = nb["id"]
        key = nb["title"].lower()
        old = by_title.get(key)
        if old:
            nb["id"] = old["id"]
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
            nid = item.get("id") or _nid()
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
            sid = item.get("id") or _sid()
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


def set_goal(minutes: int) -> dict:
    m = _load("meta")
    m["goalMinutes"] = max(1, min(1440, int(minutes)))
    _save("meta", m)
    return {"ok": True, "goalMinutes": m["goalMinutes"]}


def hide_book(ref, hidden: bool) -> dict:
    lib = _load("library")
    b = _find_book(lib, ref)
    if not b:
        return {"ok": False, "error": f"未找到：{ref}"}
    b["hidden"] = bool(hidden)
    _save("library", lib)
    return {"ok": True, "title": b["title"], "hidden": b["hidden"]}
