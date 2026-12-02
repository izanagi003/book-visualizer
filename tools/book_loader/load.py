"""Nạp một truyện từ kịch bản viết tay (không dùng LLM) vào database, rồi kiểm tra xưng hô.

Chạy từ thư mục gốc:  uv run python tools/book_loader/load.py "books/<tên>"
Thư mục sách cần có:  chap_1.txt ... chap_N.txt và script/{cast.py, titles.json, ch1.py ... chN.py}
(cast.py và chN.py dùng `from dsl import *`; dsl.py nằm cạnh file này.)
Chạy lại sẽ thay thế bản cũ cùng nội dung.
"""

import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
BOOK_DIR = Path(sys.argv[1]).resolve()
SCRIPT = BOOK_DIR / "script"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(SCRIPT))

import cast as cast_data  # noqa: E402
from book_visualizer.db import SessionLocal, init_db  # noqa: E402
from book_visualizer.ingest.pipeline import CHARACTER_COLORS, _save_script  # noqa: E402
from book_visualizer.ingest.prompts import ChapterScript  # noqa: E402
from book_visualizer.models import Book, BookStatus, Chapter, Character  # noqa: E402
from sqlalchemy import select  # noqa: E402

N = len(list(BOOK_DIR.glob("chap_*.txt")))


def main() -> int:
    titles = json.loads((SCRIPT / "titles.json").read_text(encoding="utf-8"))
    texts = [(BOOK_DIR / f"chap_{i}.txt").read_text(encoding="utf-8").strip() for i in range(1, N + 1)]
    digest = hashlib.sha256("\n\n".join(texts).encode("utf-8")).hexdigest()
    init_db()
    with SessionLocal() as session:
        old = session.scalar(select(Book).where(Book.content_hash == digest))
        if old:
            session.delete(old)
            session.commit()
        book = Book(
            content_hash=digest, title=cast_data.TITLE, author=cast_data.AUTHOR, language=cast_data.LANGUAGE,
            source_name=f"{N} files", summary=cast_data.SUMMARY, status=BookStatus.READY,
            progress=1.0, current_step="Hoàn tất", cast_ready=True,
        )
        for i, t in enumerate(texts):
            book.chapters.append(Chapter(
                index=i, source_name=f"chap_{i + 1}.txt", title=titles[str(i + 1)], text=t,
                word_count=len(t.split()), summary=cast_data.CHAPTER_SUMMARIES[i], mentions=[],
            ))
        for i, m in enumerate(cast_data.CAST):
            book.characters.append(Character(
                key=m["key"], name=m["name"], aliases=m["aliases"], intro=m["intro"], description=m["description"],
                personality=m["personality"], speech_style=m["speech_style"],
                color=CHARACTER_COLORS[i % len(CHARACTER_COLORS)],
                first_chapter_index=m["first_chapter"] - 1, is_minor=m["is_minor"],
            ))
        session.add(book)
        session.flush()
        for i, chapter in enumerate(book.chapters):
            module = importlib.import_module(f"ch{i + 1}")
            _save_script(session, chapter, ChapterScript.model_validate({"scenes": module.SCENES}))
        session.commit()
        extra = [c.key for c in book.characters if c.key not in {m["key"] for m in cast_data.CAST}]
        print(f"Sách #{book.id}: {book.title} — {len(book.chapters)} chương, {len(book.characters)} nhân vật")
        if extra:
            print("Nhân vật phát sinh ngoài cast:", extra)
        book_id = book.id
    return subprocess.call([sys.executable, str(TOOLS / "check.py"), str(book_id)])


if __name__ == "__main__":
    sys.exit(main())
