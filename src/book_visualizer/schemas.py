"""API response models. Spoiler-bearing fields (full character descriptions) are never exposed."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from .models import Book, BookStatus, Chapter, MessageKind


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BookSummaryOut(_ORM):
    id: int
    title: str
    author: str | None
    source_name: str
    status: BookStatus
    progress: float
    current_step: str | None
    error: str | None
    chapter_count: int
    created_at: datetime


class ChapterOut(_ORM):
    index: int
    title: str | None
    word_count: int
    script_ready: bool


class CharacterOut(_ORM):
    id: int
    key: str
    name: str
    aliases: list[str]
    intro: str
    color: str
    first_chapter_index: int | None
    is_minor: bool


class BookDetailOut(BookSummaryOut):
    summary: str | None
    language: str | None
    chapters: list[ChapterOut]
    characters: list[CharacterOut]


class UploadOut(BaseModel):
    book: BookSummaryOut
    duplicate: bool


class MessageOut(_ORM):
    id: int
    seq: int
    kind: MessageKind
    character_id: int | None
    display_name: str | None
    action: str | None
    content: str


class SceneOut(BaseModel):
    id: int
    index: int
    title: str
    location: str
    time: str
    mood: str
    new_clues: list[str]
    character_ids: list[int]
    messages: list[MessageOut]


class ChapterScriptOut(BaseModel):
    index: int
    title: str | None
    scenes: list[SceneOut]


class HealthOut(BaseModel):
    ok: bool
    llm_configured: bool
    model: str


# ---------- serializers (shared by the API and the static export) ----------


def book_summary(book: Book) -> BookSummaryOut:
    return BookSummaryOut(
        id=book.id,
        title=book.title,
        author=book.author,
        source_name=book.source_name,
        status=book.status,
        progress=book.progress,
        current_step=book.current_step,
        error=book.error,
        chapter_count=len(book.chapters),
        created_at=book.created_at,
    )


def book_detail(book: Book) -> BookDetailOut:
    return BookDetailOut(
        **book_summary(book).model_dump(),
        summary=book.summary,
        language=book.language,
        chapters=[ChapterOut.model_validate(c) for c in book.chapters],
        characters=[CharacterOut.model_validate(c) for c in book.characters],
    )


def chapter_script(chapter: Chapter) -> ChapterScriptOut:
    return ChapterScriptOut(
        index=chapter.index,
        title=chapter.title,
        scenes=[
            SceneOut(
                id=s.id,
                index=s.index,
                title=s.title,
                location=s.location,
                time=s.time,
                mood=s.mood,
                new_clues=s.new_clues,
                character_ids=[c.id for c in s.characters],
                messages=[MessageOut.model_validate(m) for m in s.messages],
            )
            for s in chapter.scenes
        ],
    )
