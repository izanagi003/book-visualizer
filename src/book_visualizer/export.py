"""Export analysed books as a static, read-only site (e.g. for GitHub Pages).

Layout of the output directory:
    index.html, styles.css, app.js   frontend in static mode (window.BV_STATIC = true)
    story-data/books.json            same shape as GET /api/books
    story-data/books/{id}.json       same shape as GET /api/books/{id}
    story-data/books/{id}/chapters/{index}.json
"""

import json
import shutil
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import select

from .app import STATIC_DIR
from .config import PROJECT_ROOT
from .db import SessionLocal, init_db
from .models import Book, BookStatus
from .schemas import book_detail, book_summary, chapter_script

DATA_DIR_NAME = "story-data"
_APP_SCRIPT = '<script src="app.js"></script>'


def _write_json(path: Path, payload: BaseModel | list[BaseModel]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, list):
        data = [item.model_dump(mode="json") for item in payload]
    else:
        data = payload.model_dump(mode="json")
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export_site(out_dir: Path, book_ids: list[int] | None = None) -> list[Book]:
    out_dir = out_dir.resolve()
    if out_dir == PROJECT_ROOT or out_dir in PROJECT_ROOT.parents:
        raise ValueError(f"Không thể export thẳng vào {out_dir}, hãy chọn một thư mục con (vd: docs)")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Frontend, switched to static mode.
    for name in ("styles.css", "app.js"):
        shutil.copy2(STATIC_DIR / name, out_dir / name)
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    if _APP_SCRIPT not in html:
        raise RuntimeError("index.html không chứa thẻ script app.js")
    html = html.replace(_APP_SCRIPT, f"<script>window.BV_STATIC = true;</script>\n  {_APP_SCRIPT}")
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / ".nojekyll").touch()  # serve files as-is on GitHub Pages

    data_dir = out_dir / DATA_DIR_NAME
    if data_dir.exists():
        shutil.rmtree(data_dir)

    init_db()
    with SessionLocal() as session:
        query = select(Book).where(Book.status == BookStatus.READY).order_by(Book.created_at.desc())
        if book_ids:
            query = query.where(Book.id.in_(book_ids))
        books = session.scalars(query).all()
        for book in books:
            _write_json(data_dir / "books" / f"{book.id}.json", book_detail(book))
            for chapter in book.chapters:
                _write_json(data_dir / "books" / str(book.id) / "chapters" / f"{chapter.index}.json", chapter_script(chapter))
        _write_json(data_dir / "books.json", [book_summary(b) for b in books])
    return books
