"""Decode user-supplied Tingye iOS book packets and library exports."""
import base64
import ctypes
import hashlib
import json
import re
from datetime import datetime, timezone

import lzfse

from .publications import MAX_EXPANDED, is_image_data

STREAM_MAGIC = b"TINGYE-BOOKS-2\n"
LZFSE_HEADERS = (b"bvx1", b"bvx2", b"bvxn", b"bvx-")
RESOURCE_IMAGE = re.compile(r"""(\bsrc\s*=\s*)(["'])(tingye-resource:[^"']+)\2""", re.I)
_decoder = ctypes.CDLL(lzfse.__file__).lzfse_decode_buffer
_decoder.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p)
_decoder.restype = ctypes.c_size_t


def _decompress(data, limit):
    # The Python wrapper grows the output buffer automatically. Use the bounded
    # buffer API exposed by the same library for untrusted backup uploads.
    capacity = min(max(4096, len(data) * 4), limit)
    while capacity:
        buffer = ctypes.create_string_buffer(capacity)
        size = _decoder(buffer, capacity, data, len(data), None)
        if 0 < size < capacity:
            return buffer.raw[:size]
        if capacity == limit:
            break
        capacity = min(capacity * 4, limit)
    raise ValueError("压缩备份已损坏或解压后过大")


def _read_stream(data):
    offset = len(STREAM_MAGIC)

    def block():
        nonlocal offset
        if offset + 8 > len(data):
            raise ValueError("备份记录不完整")
        length = int.from_bytes(data[offset:offset + 8], "little")
        offset += 8
        if not 0 < length <= len(data) - offset:
            raise ValueError("备份记录长度无效")
        value = data[offset:offset + length]
        offset += length
        return value

    header = json.loads(block())
    ids = header["bookIDs"]
    if header.get("format") != "tingye-icloud-stream" or header["version"] != 2 or not ids or len(set(ids)) != len(ids):
        raise ValueError("备份清单无效")
    items = []
    budget = MAX_EXPANDED
    for book_id in ids:
        raw = _decompress(block(), budget)
        budget -= len(raw)
        item = json.loads(raw)
        if item["packet"]["book"]["id"] != book_id:
            raise ValueError("备份清单与书籍不一致")
        items.append(item)
    if offset != len(data):
        raise ValueError("备份包含未登记的记录")
    return {"format": "tingye-icloud", "version": 1, "books": items}


def decode_backup(raw):
    if raw.startswith(STREAM_MAGIC):
        return _read_stream(raw)
    if raw.startswith(LZFSE_HEADERS):
        raw = _decompress(raw, MAX_EXPANDED)
    return json.loads(raw.decode("utf-8-sig"))


def _iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def _position(raw, chapters):
    index = raw.get("chapter", 0)
    offset = raw.get("position", 0)
    if not isinstance(index, int) or not isinstance(offset, int) or not 0 <= index < len(chapters) or offset < 0:
        raise ValueError("备份位置无效")
    return {"chapter": chapters[index]["title"], "chapterIndex": index, "sentence": offset}


def convert_native_backup(payload, parse_epub):
    fmt = payload.get("format")
    if fmt == "tingye-backup" and payload.get("version") == 2:
        items = [{"packet": payload}]
    elif fmt == "tingye-icloud" and payload.get("version") == 1:
        items = payload["books"]
    else:
        raise ValueError("不支持的备份格式")
    books, notes = [], []
    for item in items:
        packet = item["packet"]
        if packet.get("format") != "tingye-backup" or packet.get("version") != 2:
            raise ValueError("书籍备份版本无效")
        native = packet["book"]
        resources = native.get("resources") or {}

        def image(ref):
            prefix = "tingye-resource:"
            if not isinstance(ref, str):
                return ""
            value = resources.get(ref[len(prefix):], "") if ref.startswith(prefix) else ref
            return value if is_image_data(value) else ""

        chapters = []
        for ch in native["chapters"]:
            chapter = {"title": ch.get("title") or "正文", "text": ch.get("text", "")}
            original = (ch.get("document") or {}).get("html")
            if original:
                chapter["html"] = RESOURCE_IMAGE.sub(lambda match: match[1] + '"' + image(match[3]) + '"', original)
            if url := image(ch.get("image") or ch.get("imageRef") or (ch.get("nativeImages") or [None])[0]):
                chapter["image"] = url
            elif not chapter["text"] and chapter.get("html"):
                match = re.search(r'<img\b[^>]*?\ssrc=["\'](data:image/[^"\']*)', chapter["html"], re.I)
                if match and is_image_data(match[1]):
                    chapter["image"] = match[1]
            chapters.append(chapter)
        attachment = item.get("epubAttachment") or packet.get("epubAttachment")
        if attachment:
            raw = base64.b64decode(attachment["base64"], validate=True)
            if hashlib.sha256(raw).hexdigest() != attachment["sha256"]:
                raise ValueError("EPUB 附件校验失败")
            epub = parse_epub(raw)
            if len(epub) == len(chapters):
                for chapter, original in zip(chapters, epub):
                    chapter.setdefault("html", original.get("html", ""))
        reading = _position(packet["progress"], chapters)
        progress = {"percent": min(99, round(reading["chapterIndex"] / len(chapters) * 100)),
                    "chapter": reading["chapter"], "page": reading["chapterIndex"] + 1,
                    "updatedAt": _iso(packet["progress"].get("updatedAt", 0) / 1000)}
        fmt = native.get("format", "txt").lower()
        book = {**native, "format": fmt, "source": "tingye-ios",
                "type": "comic" if native.get("comic") or fmt in {"cbz", "cbt", "zip"} else "book",
                "chapters": chapters, "cover": image(native.get("cover")), "group": item.get("group") or "",
                "hidden": bool(item.get("hidden")), "progress": progress, "readingPosition": reading}
        if item.get("listeningProgress"):
            book["listeningPosition"] = _position(item["listeningProgress"], chapters)
        books.append(book)
        for kind, marks in (("bookmark", item.get("bookmarks") or []), ("highlight", item.get("highlights") or [])):
            for mark in marks:
                at = _position({"chapter": mark["chapter"], "position": mark.get("position", mark.get("start", 0))}, chapters)
                notes.append({"id": mark["id"], "kind": kind, "bookId": book["id"], "bookTitle": book["title"],
                              **at, "quote": mark.get("excerpt", mark.get("text", "")), "note": mark.get("note") or "",
                              "color": mark.get("color", "yellow"), "style": mark.get("style", "underline"),
                              "createdAt": _iso(mark.get("date", 0) + 978307200)})
    return {"format": "tingye-backup-v1", "library": {"books": books}, "notes": {"notes": notes}}
