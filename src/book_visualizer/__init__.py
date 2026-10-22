"""Book Visualizer — turn a book into a chat-style story the reader can watch unfold."""

import argparse
import asyncio
import logging
from pathlib import Path


def _serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("book_visualizer.app:app", host=args.host, port=args.port, reload=args.reload)


async def _ingest(paths: list[Path], title: str | None) -> None:
    from .config import get_settings
    from .db import SessionLocal, init_db
    from .ingest.extract import SUPPORTED_EXTENSIONS, SourceFile, extract_book
    from .ingest.pipeline import IngestionManager, get_or_create_book
    from .models import Book, BookStatus

    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files += [p for p in path.iterdir() if p.suffix.lower() in SUPPORTED_EXTENSIONS]
        else:
            files.append(path)
    if not files:
        raise SystemExit("Không tìm thấy file PDF/TXT/MD nào")
    if title is None and len(paths) == 1 and paths[0].is_dir():
        title = paths[0].name

    settings = get_settings()
    init_db()
    extracted = extract_book([SourceFile(p.name, p.read_bytes()) for p in files], settings.max_chapter_words, title)
    with SessionLocal() as session:
        book, duplicate = get_or_create_book(session, extracted)
        book_id, book_status = book.id, book.status
    print(f"Sách #{book_id}: {extracted.title} — {len(extracted.chapters)} chương" + (" (đã có sẵn)" if duplicate else ""))
    if book_status == BookStatus.READY:
        print("Đã phân tích xong từ trước, không cần chạy lại.")
        return

    manager = IngestionManager()
    manager.start(book_id)
    last = None
    while manager.is_running(book_id):
        with SessionLocal() as session:
            book = session.get(Book, book_id)
            line = f"[{book.progress * 100:5.1f}%] {book.current_step}"
        if line != last:
            print(line, flush=True)
            last = line
        await asyncio.sleep(1)
    with SessionLocal() as session:
        book = session.get(Book, book_id)
        print(f"Trạng thái: {book.status}" + (f" — {book.error}" if book.error else ""))


def _export(args: argparse.Namespace) -> None:
    from .export import export_site

    books = export_site(args.out, args.book_ids)
    for book in books:
        print(f"  #{book.id} {book.title} — {len(book.chapters)} chương")
    print(f"Đã xuất {len(books)} cuốn sách vào {args.out.resolve()}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="book-visualizer")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Chạy web server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=_serve)

    ingest = sub.add_parser("ingest", help="Phân tích sách từ file hoặc thư mục")
    ingest.add_argument("paths", nargs="+", type=Path)
    ingest.add_argument("--title")
    ingest.set_defaults(func=lambda a: asyncio.run(_ingest(a.paths, a.title)))

    export = sub.add_parser("export", help="Xuất sách đã phân tích thành web tĩnh (GitHub Pages)")
    export.add_argument("--out", type=Path, default=Path("docs"))
    export.add_argument("--book", type=int, action="append", dest="book_ids", help="Chỉ xuất sách có id này")
    export.set_defaults(func=_export)

    args = parser.parse_args()
    args.func(args)
