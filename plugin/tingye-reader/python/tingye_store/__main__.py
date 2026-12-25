"""CLI: python -m tingye_store <command> [args] —— 全部输出 JSON 到 stdout。"""
import argparse
import json
import sys

from . import (init, add_book, list_books, get_book, set_progress, set_position,
               remove_book, add_note, list_notes, export_notes, session_start,
               session_end, stats)


def main() -> int:
    ap = argparse.ArgumentParser(prog="tingye_store")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")

    p = sub.add_parser("add-book")
    p.add_argument("--title", required=True)
    p.add_argument("--author", default="")
    p.add_argument("--source", default="manual")
    p.add_argument("--format", default="txt")
    p.add_argument("--type", default="book", choices=["book", "comic"])

    p = sub.add_parser("list-books")
    p.add_argument("--query", default="")

    p = sub.add_parser("get-book")
    p.add_argument("ref")

    p = sub.add_parser("progress")
    p.add_argument("ref")
    p.add_argument("--percent", type=int, default=None)
    p.add_argument("--chapter", default=None)
    p.add_argument("--page", type=int, default=None)

    p = sub.add_parser("position")
    p.add_argument("ref")
    p.add_argument("--mode", choices=["read", "listen"], default="read")
    p.add_argument("--chapter", default=None)
    p.add_argument("--sentence", type=int, default=None)

    p = sub.add_parser("remove-book")
    p.add_argument("ref")

    p = sub.add_parser("add-note")
    p.add_argument("--book", required=True)
    p.add_argument("--chapter", default="")
    p.add_argument("--quote", required=True)
    p.add_argument("--note", default="")
    p.add_argument("--kind", default="highlight", choices=["highlight", "bookmark"])

    p = sub.add_parser("list-notes")
    p.add_argument("--book", default=None)

    p = sub.add_parser("export-notes")
    p.add_argument("--book", default=None)

    p = sub.add_parser("session-start")
    p.add_argument("--book", required=True)

    p = sub.add_parser("session-end")
    p.add_argument("--book", required=True)

    sub.add_parser("stats")

    args = ap.parse_args()
    c = args.cmd
    if c == "init":
        out = init()
    elif c == "add-book":
        out = add_book(args.title, args.author, args.source, args.format, args.type)
    elif c == "list-books":
        out = list_books(args.query)
    elif c == "get-book":
        out = get_book(args.ref)
    elif c == "progress":
        out = set_progress(args.ref, args.percent, args.chapter, args.page)
    elif c == "position":
        out = set_position(args.ref, args.mode, args.chapter, args.sentence)
    elif c == "remove-book":
        out = remove_book(args.ref)
    elif c == "add-note":
        out = add_note(args.book, args.chapter, args.quote, args.note, args.kind)
    elif c == "list-notes":
        out = list_notes(args.book)
    elif c == "export-notes":
        out = export_notes(args.book)
    elif c == "session-start":
        out = session_start(args.book)
    elif c == "session-end":
        out = session_end(args.book)
    elif c == "stats":
        out = stats()
    else:
        out = {"ok": False, "error": "unknown command"}
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
