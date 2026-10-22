"""Database schema.

books ─┬─< chapters ─< scenes ─< messages >─ characters
       └─< characters >─< scene_characters >─ scenes

A book is identified by the SHA-256 of its normalised text (`content_hash`), so uploading
identical content again reuses the stored analysis instead of re-ingesting it.
"""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class BookStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class MessageKind(StrEnum):
    NARRATION = "narration"
    SPEECH = "speech"
    THOUGHT = "thought"


scene_characters = Table(
    "scene_characters",
    Base.metadata,
    Column("scene_id", ForeignKey("scenes.id", ondelete="CASCADE"), primary_key=True),
    Column("character_id", ForeignKey("characters.id", ondelete="CASCADE"), primary_key=True),
)


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(300))
    author: Mapped[str | None] = mapped_column(String(300))
    language: Mapped[str | None] = mapped_column(String(20))
    source_name: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)

    status: Mapped[BookStatus] = mapped_column(String(20), default=BookStatus.PENDING)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    current_step: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)
    cast_ready: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    chapters: Mapped[list["Chapter"]] = relationship(
        back_populates="book", cascade="all, delete-orphan", order_by="Chapter.index"
    )
    characters: Mapped[list["Character"]] = relationship(
        back_populates="book", cascade="all, delete-orphan", order_by="Character.id"
    )


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("book_id", "index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)  # 0-based reading order
    source_name: Mapped[str] = mapped_column(String(500))
    title: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int] = mapped_column(Integer)

    # Pass 1 output: chapter summary + raw character mentions (list of dicts).
    summary: Mapped[str | None] = mapped_column(Text)
    mentions: Mapped[list | None] = mapped_column(JSON)
    # Pass 3 output stored as scenes/messages.
    script_ready: Mapped[bool] = mapped_column(Boolean, default=False)

    book: Mapped[Book] = relationship(back_populates="chapters")
    scenes: Mapped[list["Scene"]] = relationship(
        back_populates="chapter", cascade="all, delete-orphan", order_by="Scene.index"
    )


class Character(Base):
    __tablename__ = "characters"
    __table_args__ = (UniqueConstraint("book_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(300))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    intro: Mapped[str] = mapped_column(Text, default="")  # spoiler-free, shown in UI
    description: Mapped[str] = mapped_column(Text, default="")  # full, may contain spoilers
    personality: Mapped[str] = mapped_column(Text, default="")
    speech_style: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20))
    first_chapter_index: Mapped[int | None] = mapped_column(Integer)
    is_minor: Mapped[bool] = mapped_column(Boolean, default=False)

    book: Mapped[Book] = relationship(back_populates="characters")


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (UniqueConstraint("chapter_id", "index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[str] = mapped_column(String(300))
    time: Mapped[str] = mapped_column(String(300))
    mood: Mapped[str] = mapped_column(String(300))
    new_clues: Mapped[list] = mapped_column(JSON, default=list)

    chapter: Mapped[Chapter] = relationship(back_populates="scenes")
    characters: Mapped[list[Character]] = relationship(secondary=scene_characters)
    messages: Mapped[list["Message"]] = relationship(
        back_populates="scene", cascade="all, delete-orphan", order_by="Message.seq"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("scene_id", "seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scene_id: Mapped[int] = mapped_column(ForeignKey("scenes.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[MessageKind] = mapped_column(String(20))
    character_id: Mapped[int | None] = mapped_column(
        ForeignKey("characters.id", ondelete="SET NULL"), index=True
    )
    # How the reader perceives the speaker at this point (disguises, unnamed strangers).
    display_name: Mapped[str | None] = mapped_column(String(300))
    action: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)

    scene: Mapped[Scene] = relationship(back_populates="messages")
    character: Mapped[Character | None] = relationship()
