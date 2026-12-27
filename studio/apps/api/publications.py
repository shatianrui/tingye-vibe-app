"""Publication parsing and rendering for the web reader."""
import base64
import io
import posixpath
import re
import threading
import tarfile
import zipfile
from contextlib import closing
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

import bleach
import markdown
import pypdfium2 as pdfium

SUPPORTED_FORMATS = ("txt", "md", "markdown", "epub", "html", "htm", "docx", "pdf", "cbz", "cbt", "zip", "mobi", "azw", "azw3")
MAX_UPLOAD = 64 * 1024 * 1024
MAX_EXPANDED = 160 * 1024 * 1024
PDF_LOCK = threading.Lock()
IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif",
}
IMAGE_DATA = re.compile(r"data:image/(?:png|jpeg|gif|webp|avif);base64,[A-Za-z0-9+/]+={0,2}\Z")
DOCUMENT_TAGS = {
    "p", "div", "span", "section", "article", "aside", "header", "footer", "nav",
    "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "b", "i", "em", "strong",
    "u", "s", "small", "sub", "sup", "ul", "ol", "li", "dl", "dt", "dd",
    "blockquote", "pre", "code", "img", "figure", "figcaption", "a", "ruby",
    "rt", "rp", "table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td",
    "details", "summary",
}


def image_data(content, extension):
    return f"data:{IMAGE_TYPES[extension]};base64," + base64.b64encode(content).decode("ascii")


def is_image_data(value):
    return isinstance(value, str) and IMAGE_DATA.fullmatch(value) is not None


def _document_attribute(tag, name, value):
    if name in {"id", "lang", "dir", "title"}:
        return True
    if tag == "a" and name == "href":
        return value.startswith("#")
    if tag == "img":
        return name == "alt" or (name == "src" and is_image_data(value))
    return name in {"rowspan", "colspan"} and tag in {"th", "td"}


def safe_document(raw):
    content = re.search(r"<body\b[^>]*>(.*?)</body\s*>", raw, flags=re.I | re.S)
    body = content.group(1) if content else raw
    body = re.sub(r"<(head|script|style|iframe|object)\b[^>]*>.*?</\1\s*>", "", body, flags=re.I | re.S)
    return bleach.clean(body, tags=DOCUMENT_TAGS, attributes=_document_attribute, protocols={"data"}, strip=True)


def check_archive(archive):
    members = archive.infolist()
    if len(members) > 20000 or sum(entry.file_size for entry in members) > MAX_EXPANDED:
        raise ValueError("压缩文件解包后过大")
    if any(entry.flag_bits & 1 for entry in members):
        raise ValueError("不支持加密压缩文件")


def _natural_name(name):
    return [(0, int(part)) if part.isdigit() else (1, part.casefold()) for part in re.split(r"(\d+)", name)]


def _comic_pages(names, read):
    entries = sorted(
        (name for name in names if Path(name).suffix.lower() in IMAGE_TYPES
         and not any(part.startswith((".", "__MACOSX")) for part in name.split("/"))),
        key=_natural_name,
    )
    return [
        {"title": f"第 {i} 页", "text": "", "image": image_data(read(name), Path(name).suffix.lower())}
        for i, name in enumerate(entries, 1)
    ]


def parse_comic(data, *, tar=False):
    if tar:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            total = 0
            members = {}
            for number, entry in enumerate(archive, 1):
                total += entry.size
                if number > 20000 or total > MAX_EXPANDED:
                    raise ValueError("漫画压缩包解包后过大")
                if entry.isfile():
                    members.setdefault(entry.name, entry)

            def read(name):
                with archive.extractfile(members[name]) as file:
                    return file.read()

            return _comic_pages(members, read)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check_archive(archive)
        return _comic_pages(archive.namelist(), archive.read)


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def parse_docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check_archive(archive)
        root = ET.fromstring(archive.read("word/document.xml"))
        rels = {}
        if "word/_rels/document.xml.rels" in archive.namelist():
            for item in ET.fromstring(archive.read("word/_rels/document.xml.rels")):
                if item.get("TargetMode") != "External" and (item.get("Type") or "").endswith("/image"):
                    rels[item.get("Id")] = posixpath.normpath(posixpath.join("word", item.get("Target", "")))
        paragraphs = []
        for p in root.iter(WORD + "p"):
            pieces = []
            for node in p.iter():
                if node.tag == WORD + "t":
                    pieces.append(escape(node.text or ""))
                elif node.tag == WORD + "tab":
                    pieces.append("　")
                elif node.tag == WORD + "br":
                    pieces.append("<br>")
                elif node.tag.endswith("}blip"):
                    name = rels.get(node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"), "")
                    suffix = Path(name).suffix.lower()
                    if suffix in IMAGE_TYPES and name in archive.namelist():
                        pieces.append(f'<img src="{image_data(archive.read(name), suffix)}" alt="">')
            style = p.find(f"{WORD}pPr/{WORD}pStyle")
            value = style.get(WORD + "val", "") if style is not None else ""
            level = re.fullmatch(r"Heading([1-6])", value, flags=re.I)
            tag = "h" + level[1] if level else "p"
            if pieces:
                paragraphs.append(f"<{tag}>{''.join(pieces)}</{tag}>")
        return "\n".join(paragraphs)


def markdown_html(text):
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def parse_pdf(data):
    with PDF_LOCK, pdfium.PdfDocument(data) as doc:
        chapters = []
        for index in range(len(doc)):
            with closing(doc[index]) as page, closing(page.get_textpage()) as textpage:
                chapters.append({"title": f"第 {index + 1} 页", "text": textpage.get_text_bounded().strip()})
        return chapters


def render_pdf_page(data, index):
    with PDF_LOCK, pdfium.PdfDocument(data) as doc:
        with closing(doc[index]) as page:
            width, height = page.get_size()
            scale = min(2.4, 1800 / max(width, height))
            with closing(page.render(scale=scale)) as bitmap:
                output = io.BytesIO()
                bitmap.to_pil().save(output, "PNG")
                return output.getvalue()


def _palmdoc(data):
    result = bytearray()
    offset = 0
    while offset < len(data):
        value = data[offset]
        offset += 1
        if 1 <= value <= 8:
            result.extend(data[offset:offset + value])
            offset += value
        elif value < 128:
            result.append(value)
        elif value >= 192:
            result.extend((32, value ^ 128))
        else:
            if offset >= len(data):
                raise ValueError("MOBI 正文记录不完整")
            pair = (value << 8) | data[offset]
            offset += 1
            distance = (pair >> 3) & 0x7ff
            if not 0 < distance <= len(result):
                raise ValueError("MOBI 压缩记录无效")
            for _ in range((pair & 7) + 3):
                result.append(result[-distance])
    return result


def _mobi_trim(record, flags):
    tail = 0
    extra = flags >> 1
    while extra:
        if extra & 1:
            value = 0
            for shift in range(0, 28, 7):
                position = len(record) - tail - 1 - shift // 7
                if position < 0:
                    break
                byte = record[position]
                value |= (byte & 127) << shift
                if byte & 128:
                    break
            tail += value
        extra >>= 1
    if flags & 1 and tail < len(record):
        tail += (record[-tail - 1] & 3) + 1
    return record[:max(0, len(record) - tail)]


def _uint(raw, offset, size):
    return int.from_bytes(raw[offset:offset + size], "big")


class _HuffCDIC:
    """Decode the bounded Huffman phrase dictionary in an unencrypted MOBI."""
    def __init__(self, records):
        header, *tables = records
        first, second = _uint(header, 8, 4), _uint(header, 12, 4)
        if (not header.startswith(b"HUFF") or first < 16 or second < 16
                or first + 1024 > len(header) or second + 256 > len(header)):
            raise ValueError("MOBI 的 HUFF 压缩表损坏")
        self.prefixes = []
        for index in range(256):
            packed = _uint(header, first + 4 * index, 4)
            length = packed & 31
            maximum = (((packed >> 8) + 1) << (32 - length)) - 1 if length else 0
            self.prefixes.append((length, bool(packed & 128), maximum))
        self.minimum, self.maximum = [0], [0]
        for length in range(1, 33):
            offset = second + (length - 1) * 8
            self.minimum.append(_uint(header, offset, 4) << (32 - length))
            self.maximum.append(((_uint(header, offset + 4, 4) + 1) << (32 - length)) - 1)

        self.phrases = []
        self.cache_size = 0
        total = None
        for table in tables:
            count, bits = _uint(table, 8, 4), _uint(table, 12, 4)
            if (not table.startswith(b"CDIC") or len(table) < 16 or bits > 31
                    or count <= len(self.phrases) or (total is not None and total != count)):
                raise ValueError("MOBI 的 CDIC 压缩表损坏")
            total = count
            entries = min(1 << bits, count - len(self.phrases))
            if 16 + 2 * entries > len(table):
                raise ValueError("MOBI 的 CDIC 压缩表不完整")
            for index in range(entries):
                start = 16 + _uint(table, 16 + index * 2, 2)
                flags = _uint(table, start, 2)
                end = start + 2 + (flags & 32767)
                if start < 16 + entries * 2 or end > len(table):
                    raise ValueError("MOBI 字典偏移无效")
                self.phrases.append((table[start + 2:end], bool(flags & 32768)))
        if not self.phrases or len(self.phrases) != total:
            raise ValueError("MOBI 压缩字典不完整")

    def unpack(self, data, limit, active=frozenset()):
        if len(active) >= 32 or limit < 0:
            raise ValueError("MOBI 字典嵌套过深")
        output = bytearray()
        pos = 0
        padded = data + bytes(4)
        bits = len(data) * 8
        while pos < bits:
            byte, shift = divmod(pos, 8)
            code = (_uint(padded, byte, 5) >> (8 - shift)) & 0xffffffff
            length, terminal, maximum = self.prefixes[code >> 24]
            if not terminal:
                length = max(1, length)
                while length < 32 and code < self.minimum[length]:
                    length += 1
                if code < self.minimum[length]:
                    raise ValueError("MOBI 压缩码无效")
                maximum = self.maximum[length]
            if length < 1 or code > maximum:
                raise ValueError("MOBI 压缩码无效")
            pos += length
            if pos > bits:
                break
            index = (maximum - code) >> (32 - length)
            if index >= len(self.phrases) or index in active:
                raise ValueError("MOBI 压缩字典无效")
            phrase, plain = self.phrases[index]
            if not plain:
                phrase = self.unpack(phrase, limit - len(output), active | {index})
                self.cache_size += len(phrase)
                if self.cache_size > MAX_EXPANDED:
                    raise ValueError("MOBI 字典解压后过大")
                self.phrases[index] = (phrase, True)
            if len(phrase) > limit - len(output):
                raise ValueError("MOBI 正文解压后过大")
            output.extend(phrase)
        return bytes(output)


def mobi_html(data):
    if len(data) < 86 or data[60:68] not in {b"BOOKMOBI", b"TEXtREAd"}:
        raise ValueError("MOBI 文件头无效")
    count = _uint(data, 76, 2)
    table_end = 78 + count * 8
    offsets = [_uint(data, 78 + i * 8, 4) for i in range(count)] + [len(data)]
    if count < 2 or offsets[0] < table_end or offsets != sorted(offsets):
        raise ValueError("MOBI 记录表无效")
    header = data[offsets[0]:offsets[1]]
    text_count = _uint(header, 8, 2)
    if len(header) < 16 or not 0 < text_count < count:
        raise ValueError("MOBI 正文记录无效")
    if _uint(header, 12, 2):
        raise ValueError("不支持 DRM 加密书籍")
    compression = _uint(header, 0, 2)
    if compression not in {1, 2, 17480}:
        raise ValueError("不支持此 MOBI 压缩方式")
    huff = None
    if compression == 17480:
        start, tables = _uint(header, 0x70, 4), _uint(header, 0x74, 4)
        if not text_count < start < count or not 0 < tables <= count - start:
            raise ValueError("MOBI 压缩表位置无效")
        huff = _HuffCDIC([data[offsets[i]:offsets[i + 1]] for i in range(start, start + tables)])
    flags = _uint(header, 0xf2, 2) if header[16:20] == b"MOBI" and _uint(header, 20, 4) >= 0xe4 else 0
    encoding = {65001: "utf-8", 936: "gb18030"}.get(_uint(header, 28, 4), "cp1252")
    text = bytearray()
    for index in range(1, text_count + 1):
        record = _mobi_trim(data[offsets[index]:offsets[index + 1]], flags)
        if huff:
            record = huff.unpack(record, MAX_EXPANDED - len(text))
        elif compression == 2:
            record = _palmdoc(record)
        text.extend(record)
        if len(text) > MAX_EXPANDED:
            raise ValueError("MOBI 解压后过大")
    return text.decode(encoding, errors="replace")
