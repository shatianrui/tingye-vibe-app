"""Comprehensive unit and end-to-end tests for tingye-vibe-app (API + tingye_store + assets)."""
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_PY = REPO_ROOT / "plugin" / "tingye-reader" / "python"
STUDIO_APPS = REPO_ROOT / "studio" / "apps"

sys.path.insert(0, str(PLUGIN_PY))
import tingye_store  # noqa: E402


def _make_sample_epub() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
            "<manifest>"
            '<item id="c1" href="Text/chapter%201.xhtml#top" media-type="application/xhtml+xml"/>'
            '<item id="c2" href="Text/chapter2.xhtml" media-type="application/xhtml+xml"/>'
            "</manifest>"
            "<spine><itemref idref=\"c1\"/><itemref idref=\"c2\"/></spine>"
            "</package>",
        )
        zf.writestr(
            "OEBPS/Text/chapter 1.xhtml",
            "<html><head><title>Ignored Head Title</title><style>body{color:red;}</style></head>"
            "<body><h1>第一章 &amp; 启程</h1><script>alert(1)</script>"
            "<p>第一句&nbsp;内容。</p><p>第二句包含关键词暖纸！</p></body></html>",
        )
        zf.writestr(
            "OEBPS/Text/chapter2.xhtml",
            "<html><head><title>第二章 归途</title></head>"
            "<body><p>归途安静。</p><p>再次出现暖纸。</p></body></html>",
        )
    return buf.getvalue()


def _multipart(field_name: str, filename: str, content: bytes, content_type: str = "application/octet-stream"):
    boundary = "----TingyeTestBoundary" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


class TestTingyeStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prev_env = os.environ.get("TINGYE_DATA_DIR")
        os.environ["TINGYE_DATA_DIR"] = self.tmp.name
        tingye_store.DATA_DIR = tingye_store._DEFAULT_DATA_DIR

    def tearDown(self):
        if self.prev_env is None:
            os.environ.pop("TINGYE_DATA_DIR", None)
        else:
            os.environ["TINGYE_DATA_DIR"] = self.prev_env
        tingye_store.DATA_DIR = tingye_store._DEFAULT_DATA_DIR
        self.tmp.cleanup()

    def test_books_notes_sessions_stats_and_exact_duplicate(self):
        self.assertTrue(tingye_store.init()["ok"])
        self.assertFalse(tingye_store.add_book("   ")["ok"])

        # Substring title must NOT falsely collide with existing longer title
        r1 = tingye_store.add_book("三体全集", "刘慈欣")
        self.assertTrue(r1["ok"])
        r2 = tingye_store.add_book("三体", "刘慈欣")
        self.assertTrue(r2["ok"])
        # Exact duplicate MUST fail
        self.assertFalse(tingye_store.add_book("三体", "刘慈欣")["ok"])

        # Hide one book -> stats.bookCount excludes hidden
        self.assertTrue(tingye_store.hide_book(r1["book"]["id"], True)["ok"])
        self.assertEqual(tingye_store.list_books()["count"], 1)
        self.assertEqual(tingye_store.list_books(include_hidden=True)["count"], 2)
        self.assertEqual(tingye_store.stats()["stats"]["bookCount"], 1)
        self.assertEqual(tingye_store.stats()["stats"]["goalMinutes"], 30)

        # Notes: nonexistent book filter must return 0, not all notes
        self.assertTrue(tingye_store.add_note(r2["book"]["id"], "第一章", "给岁月以文明。", "摘记")["ok"])
        self.assertEqual(tingye_store.list_notes(book="不存在的书")["count"], 0)
        self.assertEqual(tingye_store.list_notes(book=r2["book"]["id"])["count"], 1)
        self.assertEqual(tingye_store.list_notes(kind="bookmark")["count"], 0)
        self.assertEqual(tingye_store.list_notes(kind="highlight")["count"], 1)

        # Sessions: deduplicated start, end refreshes updatedAt & counts in stats
        s1 = tingye_store.session_start(r2["book"]["id"])
        self.assertTrue(s1["ok"])
        s2 = tingye_store.session_start(r2["book"]["id"])
        self.assertTrue(s2.get("alreadyOpen"))
        end = tingye_store.session_end(r2["book"]["id"])
        self.assertTrue(end["ok"])
        self.assertGreaterEqual(end["session"]["minutes"], 1)
        st = tingye_store.stats()["stats"]
        self.assertGreaterEqual(st["todayMinutes"], 1)
        self.assertGreaterEqual(st["streakDays"], 1)

        # Calendar validation
        self.assertTrue(tingye_store.stats_calendar()["ok"])
        self.assertFalse(tingye_store.stats_calendar(2026, 13)["ok"])

    def test_import_epub_txt_and_search(self):
        epub_path = Path(self.tmp.name) / "测试书.epub"
        epub_path.write_bytes(_make_sample_epub())
        res = tingye_store.import_book(str(epub_path), author="测试作者")
        self.assertTrue(res["ok"])
        self.assertEqual(res["chapterCount"], 2)
        self.assertEqual(res["book"]["chapterCount"], 2)
        self.assertNotIn("chapters", res["book"])

        ch0 = tingye_store.get_chapter(res["book"]["id"], 0)
        self.assertTrue(ch0["ok"])
        self.assertEqual(ch0["title"], "第一章 & 启程")
        joined = " ".join(ch0["sentences"])
        self.assertNotIn("alert(1)", joined)
        self.assertNotIn("color:red", joined)
        self.assertNotIn("&nbsp;", joined)
        self.assertIn("第一句 内容。", joined)

        # Empty query returns 0 hits
        self.assertEqual(tingye_store.search_book(res["book"]["id"], "   ")["count"], 0)
        # Search limit & truncated accuracy
        sr_all = tingye_store.search_book(res["book"]["id"], "暖纸", limit=2)
        self.assertEqual(sr_all["count"], 2)
        self.assertFalse(sr_all["truncated"])
        sr_lim = tingye_store.search_book(res["book"]["id"], "暖纸", limit=1)
        self.assertEqual(sr_lim["count"], 1)
        self.assertTrue(sr_lim["truncated"])

        # GB18030 txt file
        gb_path = Path(self.tmp.name) / "古卷.txt"
        gb_path.write_bytes("第一章 开端\n清风徐来，水波不兴。".encode("gb18030"))
        gb_res = tingye_store.import_book(str(gb_path))
        self.assertTrue(gb_res["ok"])
        self.assertIn("清风徐来", tingye_store.get_chapter(gb_res["book"]["id"], 0)["sentences"][0])

        # Missing file handled gracefully
        self.assertFalse(tingye_store.import_book(str(Path(self.tmp.name) / "nope.txt"))["ok"])

    def test_backup_import_remaps_ids_and_preserves_local_data(self):
        local_only = tingye_store.add_book("本地独有书", "甲")["book"]
        shared = tingye_store.add_book("共有书", "乙")["book"]
        tingye_store.add_note(local_only["id"], "第一章", "本地独有摘记。")

        backup = {
            "format": tingye_store.BACKUP_FORMAT,
            "library": {
                "owner": "guest",
                "books": [
                    {
                        "id": "b_external_999",
                        "title": "共有书",
                        "author": "乙（更新）",
                        "progress": {"percent": 80, "chapter": "第八章", "page": 100, "updatedAt": "2026-12-25T00:00:00+00:00"},
                    },
                    {"id": "b_external_new", "title": "备份新增书", "author": "丙"},
                ],
            },
            "notes": {
                "notes": [
                    {
                        "id": "n_ext_1",
                        "bookId": "b_external_999",
                        "bookTitle": "共有书",
                        "chapter": "第八章",
                        "quote": "来自备份的摘记。",
                        "note": "",
                        "kind": "highlight",
                        "createdAt": "2026-12-25T00:00:00+00:00",
                    }
                ]
            },
            "sessions": {
                "sessions": [
                    {
                        "id": "s_ext_1",
                        "bookId": "b_external_999",
                        "bookTitle": "共有书",
                        "start": "2026-12-24T08:00:00+00:00",
                        "end": "2026-12-24T08:20:00+00:00",
                        "minutes": 20,
                    }
                ]
            },
            "meta": {"goalMinutes": 45},
        }
        bp = Path(self.tmp.name) / "snap.json"
        bp.write_text(json.dumps(backup, ensure_ascii=False), encoding="utf-8")

        res = tingye_store.backup_import(str(bp))
        self.assertTrue(res["ok"])
        self.assertEqual(tingye_store.list_books()["count"], 3)
        # Local-only note preserved!
        self.assertEqual(tingye_store.list_notes(book=local_only["id"])["count"], 1)
        # Imported note for replaced book remapped to local ID!
        shared_notes = tingye_store.list_notes(book=shared["id"])
        self.assertEqual(shared_notes["count"], 1)
        self.assertEqual(shared_notes["notes"][0]["bookId"], shared["id"])
        self.assertEqual(tingye_store.stats()["stats"]["goalMinutes"], 45)

    def test_cli_roundtrip(self):
        env = {**os.environ, "PYTHONPATH": str(PLUGIN_PY), "TINGYE_DATA_DIR": self.tmp.name}
        proc = subprocess.run(
            [sys.executable, "-m", "tingye_store", "init"],
            env=env, capture_output=True, text=True, check=True,
        )
        self.assertTrue(json.loads(proc.stdout)["ok"])
        proc = subprocess.run(
            [sys.executable, "-m", "tingye_store", "add-book", "--title", "CLI 测试书"],
            env=env, capture_output=True, text=True, check=True,
        )
        self.assertTrue(json.loads(proc.stdout)["ok"])
        proc = subprocess.run(
            [sys.executable, "-m", "tingye_store", "stats"],
            env=env, capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(proc.stdout)["stats"]["bookCount"], 1)


class TestStudioAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        cls.port = sock.getsockname()[1]
        sock.close()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = {
            **os.environ,
            "PYTHONPATH": str(STUDIO_APPS),
            "TINGYE_DATA_DIR": cls.tmp.name,
        }
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(cls.port)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for _ in range(50):
            try:
                with urllib.request.urlopen(cls.base + "/api/health", timeout=0.5) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        out, err = cls.proc.communicate(timeout=2)
        raise RuntimeError(f"uvicorn failed to start: {out.decode()} {err.decode()}")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", data=None, headers=None):
        hdrs = dict(headers or {})
        body = None
        if isinstance(data, (dict, list)):
            body = json.dumps(data).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(data, bytes):
            body = data
        req = urllib.request.Request(self.base + path, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                raw = r.read()
                ct = r.headers.get("Content-Type", "")
                return r.status, (json.loads(raw) if "application/json" in ct else raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, raw.decode("utf-8", errors="replace")

    def test_static_frontend_and_full_api_flow(self):
        # 1. Static frontend served at /
        code, html_body = self._req("/")
        self.assertEqual(code, 200)
        self.assertIn("听页", html_body)

        # 2. Health
        code, h = self._req("/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(h["ok"])
        self.assertEqual(h["version"], "1.1.0")

        # 3. Book add & exact duplicate semantics
        code, _ = self._req("/api/books", "POST", {"title": "  "})
        self.assertEqual(code, 400)
        code, b1 = self._req("/api/books", "POST", {"title": "A/B 测试指南", "author": "作者甲"})
        self.assertEqual(code, 200)
        code, b2 = self._req("/api/books", "POST", {"title": "A/B", "author": "作者乙"})
        self.assertEqual(code, 200)
        code, _ = self._req("/api/books", "POST", {"title": "A/B"})
        self.assertEqual(code, 409)

        # 4. Import EPUB
        body, ct = _multipart("file", "示例书籍.epub", _make_sample_epub(), "application/epub+zip")
        code, imp = self._req("/api/import", "POST", data=body, headers={"Content-Type": ct})
        self.assertEqual(code, 200, imp)
        self.assertEqual(imp["chapterCount"], 2)
        epub_id = imp["book"]["id"]

        # 5. Chapters & search
        code, chs = self._req(f"/api/books/{epub_id}/chapters")
        self.assertEqual(code, 200)
        self.assertEqual(chs["count"], 2)
        code, ch0 = self._req(f"/api/books/{epub_id}/chapter/0")
        self.assertEqual(code, 200)
        self.assertEqual(ch0["title"], "第一章 & 启程")
        code, sr_empty = self._req(f"/api/books/{epub_id}/search?q=%20")
        self.assertEqual(sr_empty["count"], 0)
        code, sr = self._req(f"/api/books/{epub_id}/search?q=" + urllib.parse.quote("暖纸"))
        self.assertEqual(sr["count"], 2)
        self.assertFalse(sr["truncated"])

        # 6. Progress & listen position separation
        code, _ = self._req(f"/api/books/{epub_id}/progress", "POST", {"percent": 50, "chapter": "第一章 & 启程"})
        self.assertEqual(code, 200)
        code, _ = self._req(f"/api/books/{epub_id}/listen-position", "POST", {"chapter": "第二章 归途", "sentence": 1})
        self.assertEqual(code, 200)
        code, bk = self._req(f"/api/books/{epub_id}")
        self.assertEqual(bk["readingPosition"]["chapter"], "第一章 & 启程")
        self.assertEqual(bk["listeningPosition"]["chapter"], "第二章 归途")

        # 7. Notes & nonexistent book filter & delete
        code, note = self._req(f"/api/notes?book={epub_id}", "POST", {"chapter": "第一章", "quote": "暖纸一句。", "note": "好"})
        self.assertEqual(code, 200)
        code, n_none = self._req("/api/notes?book=does-not-exist")
        self.assertEqual(n_none["count"], 0)
        code, exp = self._req("/api/notes/export")
        self.assertIn("暖纸一句。", exp["markdown"])
        code, _ = self._req(f"/api/notes/{note['id']}", "DELETE")
        self.assertEqual(code, 200)

        # 8. Sessions & stats & calendar validation
        code, s_start = self._req(f"/api/sessions/{epub_id}/start", "POST")
        self.assertEqual(code, 200)
        code, s_dup = self._req(f"/api/sessions/{epub_id}/start", "POST")
        self.assertTrue(s_dup.get("alreadyOpen"))
        code, act = self._req("/api/sessions/active")
        self.assertEqual(act["count"], 1)
        code, s_end = self._req(f"/api/sessions/{epub_id}/end", "POST")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(s_end["minutes"], 1)
        code, cal_bad = self._req("/api/stats/calendar?year=2026&month=99")
        self.assertEqual(code, 400)
        code, cal_ok = self._req("/api/stats/calendar")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(cal_ok["days"]), 1)

        # 9. Backup export & import roundtrip
        code, snap = self._req("/api/backup/export")
        self.assertEqual(code, 200)
        self.assertEqual(snap["format"], "tingye-backup-v1")
        body, ct = _multipart("file", "backup.json", json.dumps(snap).encode("utf-8"), "application/json")
        code, imp_res = self._req("/api/backup/import", "POST", data=body, headers={"Content-Type": ct})
        self.assertEqual(code, 200)
        self.assertTrue(imp_res["ok"])

        # 10. Delete book cleans open sessions
        self._req(f"/api/sessions/{b1['id']}/start", "POST")
        code, _ = self._req(f"/api/books/{b1['id']}", "DELETE")
        self.assertEqual(code, 200)
        code, act2 = self._req("/api/sessions/active")
        self.assertEqual(act2["count"], 0)

    def test_native_snapshot_preserves_reading_and_listening_anchors(self):
        import lzfse

        book_id = "native_" + uuid.uuid4().hex
        title = f"原生快照 {book_id}"
        packet = {
            "format": "tingye-backup",
            "version": 2,
            "book": {"id": book_id, "title": title, "format": "TXT",
                     "chapters": [{"title": "同名章节", "text": "第一句。第二句。"},
                                  {"title": "同名章节", "text": "最后一句。"}]},
            "progress": {"chapter": 0, "position": 1, "updatedAt": 1700000000000},
        }
        entry = {
            "packet": packet,
            "listeningProgress": {"chapter": 1, "position": 0},
            "bookmarks": [{"id": "bookmark_" + book_id, "chapter": 0, "position": 1, "excerpt": "第二句。"}],
        }
        header = {"format": "tingye-icloud-stream", "version": 2, "owner": "guest", "bookIDs": [book_id]}

        def frame(data):
            return len(data).to_bytes(8, "little") + data

        stream = (b"TINGYE-BOOKS-2\n" + frame(json.dumps(header).encode())
                  + frame(lzfse.compress(json.dumps(entry).encode())))
        body, content_type = _multipart("file", "native.tybackup", stream)
        code, result = self._req("/api/backup/import", "POST", body, {"Content-Type": content_type})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["count"], 1)
        code, book = self._req(f"/api/books/{book_id}")
        self.assertEqual(code, 200)
        self.assertEqual(book["readingPosition"], {"chapter": "同名章节", "chapterIndex": 0, "sentence": 1})
        self.assertEqual(book["listeningPosition"], {"chapter": "同名章节", "chapterIndex": 1, "sentence": 0})
        _, notes = self._req(f"/api/notes?book={book_id}")
        self.assertEqual(notes["notes"][0]["quote"], "第二句。")

        invalid = {"format": "tingye-backup-v1", "library": {"books": [{"title": "无效快照书籍"}]},
                   "meta": {"goalMinutes": "无效"}}
        body, content_type = _multipart("file", "invalid.json", json.dumps(invalid).encode())
        code, _ = self._req("/api/backup/import", "POST", body, {"Content-Type": content_type})
        self.assertEqual(code, 422)
        _, books = self._req("/api/books")
        self.assertNotIn("无效快照书籍", {item["title"] for item in books["books"]})


class TestRepoConsistency(unittest.TestCase):
    def test_json_and_toml_valid_and_versions_synced(self):
        json_files = [
            REPO_ROOT / "docs" / "tokens.json",
            REPO_ROOT / "plugin" / "tingye-reader" / "ai.mistral.vibe" / "knowledge" / "warmpaper-design-system" / "tokens.json",
            REPO_ROOT / "plugin" / "tingye-reader" / "plugin.json",
            REPO_ROOT / "plugin" / "tingye-reader" / ".claude-plugin" / "plugin.json",
            REPO_ROOT / "plugin" / "tingye-reader" / "libraries.json",
            REPO_ROOT / "studio" / "mistral.json",
        ]
        parsed = {}
        for jf in json_files:
            parsed[jf] = json.loads(jf.read_text(encoding="utf-8"))

        # Tokens identical & have all 8 reader papers
        t1 = parsed[json_files[0]]
        t2 = parsed[json_files[1]]
        self.assertEqual(t1, t2)
        self.assertEqual(len(t1["readerPapers"]["papers"]), 8)

        # TOML files valid & versions match
        pyproj = tomllib.loads((REPO_ROOT / "plugin" / "tingye-reader" / "skills" / "tingye-reader" / "pyproject.toml").read_text(encoding="utf-8"))
        tomllib.loads((REPO_ROOT / "plugin" / "tingye-reader" / "ai.mistral.vibe" / "agents" / "librarian.toml").read_text(encoding="utf-8"))
        v1 = parsed[json_files[2]]["version"]
        v2 = parsed[json_files[3]]["version"]
        v3 = pyproj["project"]["version"]
        self.assertEqual(v1, v2)
        self.assertEqual(v1, v3)

        # All 4 HTML copies are identical
        html_paths = [
            REPO_ROOT / "index.html",
            REPO_ROOT / "studio" / "apps" / "api" / "static" / "index.html",
            REPO_ROOT / "studio" / "apps" / "web" / "index.html",
            REPO_ROOT / "plugin" / "tingye-reader" / "app-preview" / "index.html",
        ]
        base_html = html_paths[0].read_text(encoding="utf-8")
        for hp in html_paths[1:]:
            self.assertEqual(hp.read_text(encoding="utf-8"), base_html, f"Drift in {hp}")

        # Dockerfile referenced by studio/mistral.json exists
        df = REPO_ROOT / "studio" / parsed[REPO_ROOT / "studio" / "mistral.json"]["modules"][0]["build"]["dockerfile"]
        self.assertTrue(df.exists(), f"Missing referenced Dockerfile: {df}")


if __name__ == "__main__":
    unittest.main()
