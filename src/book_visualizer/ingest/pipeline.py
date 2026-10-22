"""Ingestion: store an extracted book, then run the three LLM passes.

Every pass persists its results per chapter, so an interrupted or failed run resumes where it
stopped instead of paying for the finished chapters again.
"""

import asyncio
import logging
import re
import unicodedata
from collections.abc import Callable, Coroutine
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..models import Book, BookStatus, Chapter, Character, Message, MessageKind, Scene
from .extract import ExtractedBook
from .llm import LLMClient
from .prompts import (
    ANALYZE_INSTRUCTIONS,
    CAST_INSTRUCTIONS,
    SCRIPT_INSTRUCTIONS,
    CastAnalysis,
    ChapterAnalysis,
    ChapterScript,
    analyze_input,
    cast_input,
    script_input,
)

logger = logging.getLogger(__name__)

CHARACTER_COLORS = [
    "#2f4b6e", "#4f6b3a", "#8c4a3a", "#7a5a8c", "#9a7a2c", "#2c7a78",
    "#a0456e", "#5c6670", "#6b4f2f", "#3f5fa0", "#7a3f3f", "#4a7a52",
]

# Share of the progress bar given to each pass.
_W_ANALYZE, _W_CAST, _W_SCRIPT = 0.3, 0.1, 0.6


# ---------- storage helpers ----------


def get_or_create_book(session: Session, extracted: ExtractedBook) -> tuple[Book, bool]:
    """Return (book, duplicate). Identical content maps to the already stored book."""
    existing = session.scalar(select(Book).where(Book.content_hash == extracted.content_hash))
    if existing:
        return existing, True

    book = Book(
        content_hash=extracted.content_hash,
        title=extracted.title,
        source_name=extracted.source_name,
        status=BookStatus.PENDING,
        current_step="Đang chờ phân tích",
    )
    for i, ch in enumerate(extracted.chapters):
        book.chapters.append(
            Chapter(index=i, source_name=ch.source_name, title=ch.title, text=ch.text, word_count=ch.word_count)
        )
    session.add(book)
    session.commit()
    return book, False


def slugify(value: str) -> str:
    value = value.replace("đ", "d").replace("Đ", "D")
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "character"


def _unique_key(base: str, taken: set[str]) -> str:
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    taken.add(key)
    return key


def _update_progress(book: Book, step: str | None = None) -> None:
    chapters = book.chapters
    total = max(len(chapters), 1)
    analyzed = sum(c.summary is not None for c in chapters)
    scripted = sum(c.script_ready for c in chapters)
    book.progress = round(
        _W_ANALYZE * analyzed / total + (_W_CAST if book.cast_ready else 0) + _W_SCRIPT * scripted / total, 4
    )
    if step:
        book.current_step = step


def _set_book(book_id: int, **fields: Any) -> None:
    with SessionLocal() as session:
        book = session.get(Book, book_id)
        if book:
            for name, value in fields.items():
                setattr(book, name, value)
            session.commit()


async def _run_all(coros: list[Coroutine]) -> None:
    """Run concurrently; on the first failure cancel the rest and re-raise that error."""
    try:
        async with asyncio.TaskGroup() as group:
            for coro in coros:
                group.create_task(coro)
    except BaseExceptionGroup as eg:
        raise eg.exceptions[0] from None


# ---------- pass 1: analyse chapters ----------


async def _analyze_chapters(book_id: int, llm: LLMClient) -> None:
    with SessionLocal() as session:
        book = session.get(Book, book_id)
        title, total = book.title, len(book.chapters)
        todo = [(c.id, c.index, c.text) for c in book.chapters if c.summary is None]
    if not todo:
        return
    _set_book(book_id, current_step=f"Đọc và tóm tắt {total} chương")

    async def analyze(chapter_id: int, index: int, text: str) -> None:
        result = await llm.parse(
            instructions=ANALYZE_INSTRUCTIONS,
            input=analyze_input(title, index, total, text),
            schema=ChapterAnalysis,
        )
        with SessionLocal() as session:
            chapter = session.get(Chapter, chapter_id)
            chapter.title = result.title
            chapter.summary = result.summary
            chapter.mentions = [m.model_dump() for m in result.characters]
            done = sum(c.summary is not None for c in chapter.book.chapters)
            _update_progress(chapter.book, f"Đọc và tóm tắt chương ({done}/{total})")
            session.commit()

    await _run_all([analyze(*item) for item in todo])


# ---------- pass 2: build cast ----------


async def _build_cast(book_id: int, llm: LLMClient) -> None:
    with SessionLocal() as session:
        book = session.get(Book, book_id)
        if book.cast_ready:
            return
        title = book.title
        chapters = [(c.index, c.title or "", c.summary or "", c.mentions or []) for c in book.chapters]
    _set_book(book_id, current_step="Nhận diện và hợp nhất nhân vật")

    result = await llm.parse(instructions=CAST_INSTRUCTIONS, input=cast_input(title, chapters), schema=CastAnalysis)

    with SessionLocal() as session:
        book = session.get(Book, book_id)
        # Scripts reference characters, so a rebuilt cast invalidates them.
        for chapter in book.chapters:
            chapter.scenes.clear()
            chapter.script_ready = False
        book.characters.clear()
        session.flush()

        book.title = result.title.strip() or book.title
        book.author = result.author
        book.language = result.language
        book.summary = result.summary
        last = len(book.chapters) - 1
        taken: set[str] = set()
        for i, member in enumerate(result.characters):
            book.characters.append(
                Character(
                    key=_unique_key(slugify(member.key or member.name), taken),
                    name=member.name,
                    aliases=member.aliases,
                    intro=member.intro,
                    description=member.description,
                    personality=member.personality,
                    speech_style=member.speech_style,
                    color=CHARACTER_COLORS[i % len(CHARACTER_COLORS)],
                    first_chapter_index=min(max(member.first_chapter - 1, 0), last),
                    is_minor=member.is_minor,
                )
            )
        book.cast_ready = True
        _update_progress(book, f"Đã xác định {len(result.characters)} nhân vật")
        session.commit()


# ---------- pass 3: script chapters ----------


def _save_script(session: Session, chapter: Chapter, script: ChapterScript) -> None:
    book = chapter.book
    by_key = {c.key: c for c in book.characters}
    by_name: dict[str, Character] = {}
    for c in book.characters:
        for name in (c.name, *c.aliases):
            by_name.setdefault(name.casefold(), c)

    def resolve(ref: str | None, display_name: str | None) -> Character | None:
        if not ref or not ref.strip():
            return None
        ref = ref.strip()
        found = by_key.get(ref) or by_name.get(ref.casefold()) or by_key.get(slugify(ref))
        if found:
            return found
        # A speaker the cast pass missed: register as a minor character.
        character = Character(
            key=_unique_key(slugify(ref), set(by_key)),
            name=display_name or ref.replace("_", " ").title(),
            aliases=[],
            color=CHARACTER_COLORS[len(by_key) % len(CHARACTER_COLORS)],
            first_chapter_index=chapter.index,
            is_minor=True,
        )
        book.characters.append(character)
        by_key[character.key] = character
        return character

    chapter.scenes.clear()
    session.flush()  # delete old scenes before inserting new ones with the same indexes

    for scene_index, item in enumerate(script.scenes):
        scene = Scene(
            index=scene_index,
            title=item.title,
            location=item.location,
            time=item.time,
            mood=item.mood,
            new_clues=item.new_clues,
        )
        present: list[Character] = []
        for ref in item.present:
            character = resolve(ref, None)
            if character and character not in present:
                present.append(character)

        for seq, line in enumerate(item.lines):
            kind = MessageKind(line.kind)
            character = None if kind is MessageKind.NARRATION else resolve(line.speaker, line.display_name)
            if character is None:
                kind = MessageKind.NARRATION
            elif kind is MessageKind.SPEECH and character not in present:
                present.append(character)
            display_name = line.display_name if character and line.display_name != character.name else None
            scene.messages.append(
                Message(
                    seq=seq,
                    kind=kind,
                    character=character,
                    display_name=display_name or None,
                    action=(line.action or None) if kind is MessageKind.SPEECH else None,
                    content=line.text.strip(),
                )
            )
        scene.characters = present
        chapter.scenes.append(scene)
    chapter.script_ready = True


async def _script_chapters(book_id: int, llm: LLMClient) -> None:
    with SessionLocal() as session:
        book = session.get(Book, book_id)
        total = len(book.chapters)
        language = book.language or "the same language as the book"
        cast = [
            {
                "key": c.key, "name": c.name, "aliases": c.aliases, "description": c.description,
                "personality": c.personality, "speech_style": c.speech_style,
            }
            for c in book.characters
        ]
        summaries = [(c.index, c.title or "", c.summary or "") for c in book.chapters]
        todo = [(c.id, c.index, c.title or "", c.text) for c in book.chapters if not c.script_ready]
    if not todo:
        return
    _set_book(book_id, current_step=f"Chuyển thể {total} chương thành hội thoại")
    instructions = SCRIPT_INSTRUCTIONS.format(language=language)

    async def script(chapter_id: int, index: int, title: str, text: str) -> None:
        result = await llm.parse(
            instructions=instructions,
            input=script_input(cast, summaries[:index], index, total, title, text),
            schema=ChapterScript,
        )
        with SessionLocal() as session:
            chapter = session.get(Chapter, chapter_id)
            _save_script(session, chapter, result)
            done = sum(c.script_ready for c in chapter.book.chapters)
            _update_progress(chapter.book, f"Chuyển thể chương thành hội thoại ({done}/{total})")
            session.commit()

    await _run_all([script(*item) for item in todo])


# ---------- orchestration ----------


async def run_ingestion(book_id: int, llm: LLMClient) -> None:
    _set_book(book_id, status=BookStatus.PROCESSING, error=None)
    try:
        await _analyze_chapters(book_id, llm)
        await _build_cast(book_id, llm)
        await _script_chapters(book_id, llm)
    except asyncio.CancelledError:
        _set_book(book_id, status=BookStatus.PENDING, current_step="Bị gián đoạn, sẽ tiếp tục khi khởi động lại")
        raise
    except Exception as exc:
        logger.exception("Ingestion of book %s failed", book_id)
        _set_book(book_id, status=BookStatus.FAILED, error=f"{type(exc).__name__}: {exc}")
        return
    _set_book(book_id, status=BookStatus.READY, progress=1.0, current_step="Hoàn tất")


class IngestionManager:
    """Runs at most one ingestion task per book in the current event loop."""

    def __init__(self, llm_factory: Callable[[], LLMClient] | None = None) -> None:
        self._tasks: dict[int, asyncio.Task] = {}
        self._llm_factory = llm_factory or (lambda: LLMClient(get_settings()))

    def is_running(self, book_id: int) -> bool:
        return book_id in self._tasks

    def start(self, book_id: int) -> bool:
        if self.is_running(book_id):
            return False
        task = asyncio.create_task(self._run(book_id))
        self._tasks[book_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(book_id, None))
        return True

    async def _run(self, book_id: int) -> None:
        try:
            llm = self._llm_factory()
        except Exception as exc:
            _set_book(book_id, status=BookStatus.FAILED, error=str(exc))
            return
        try:
            await run_ingestion(book_id, llm)
        finally:
            await llm.close()

    def resume_unfinished(self) -> None:
        with SessionLocal() as session:
            ids = session.scalars(
                select(Book.id).where(Book.status.in_([BookStatus.PENDING, BookStatus.PROCESSING]))
            ).all()
        for book_id in ids:
            self.start(book_id)

    async def wait(self, book_id: int) -> None:
        if task := self._tasks.get(book_id):
            await task

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

