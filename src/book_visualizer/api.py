from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .config import Settings, get_settings
from .db import get_session
from .ingest.extract import SourceFile, UnsupportedFileError, extract_book
from .ingest.pipeline import IngestionManager, get_or_create_book
from .models import Book, BookStatus, Chapter, Scene
from .schemas import (
    BookDetailOut,
    BookSummaryOut,
    ChapterScriptOut,
    HealthOut,
    UploadOut,
    book_detail,
    book_summary,
    chapter_script,
)

router = APIRouter(prefix="/api")

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_manager(request: Request) -> IngestionManager:
    return request.app.state.ingestion


ManagerDep = Annotated[IngestionManager, Depends(get_manager)]


def _get_book(session: Session, book_id: int) -> Book:
    book = session.get(Book, book_id)
    if not book:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy sách")
    return book


def _require_llm(settings: Settings) -> None:
    if not settings.llm_configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Chưa cấu hình OPENAI_API_KEY. Hãy điền key vào file .env rồi khởi động lại server.",
        )


@router.get("/health", response_model=HealthOut)
def health(settings: SettingsDep) -> HealthOut:
    return HealthOut(ok=True, llm_configured=settings.llm_configured, model=settings.openai_model)


@router.get("/books", response_model=list[BookSummaryOut])
def list_books(session: SessionDep) -> list[BookSummaryOut]:
    books = session.scalars(
        select(Book).options(selectinload(Book.chapters).load_only(Chapter.id)).order_by(Book.created_at.desc())
    ).all()
    return [book_summary(b) for b in books]


@router.post("/books", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
async def upload_book(
    files: Annotated[list[UploadFile], File(description="Một file sách hoặc nhiều file chương (PDF/TXT/MD)")],
    session: SessionDep,
    settings: SettingsDep,
    manager: ManagerDep,
    title: Annotated[str | None, Form()] = None,
) -> UploadOut:
    limit = settings.max_upload_mb * 1024 * 1024
    sources: list[SourceFile] = []
    total = 0
    for upload in files:
        data = await upload.read()
        total += len(data)
        if total > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Tổng dung lượng vượt quá {settings.max_upload_mb} MB")
        sources.append(SourceFile(name=upload.filename or "upload.txt", data=data))

    try:
        extracted = await run_in_threadpool(extract_book, sources, settings.max_chapter_words, title)
    except (UnsupportedFileError, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    existing = session.scalar(select(Book).where(Book.content_hash == extracted.content_hash))
    if existing is None or existing.status == BookStatus.FAILED:
        _require_llm(settings)

    book, duplicate = get_or_create_book(session, extracted)
    if book.status in (BookStatus.PENDING, BookStatus.FAILED) or (
        book.status == BookStatus.PROCESSING and not manager.is_running(book.id)
    ):
        manager.start(book.id)
    session.refresh(book)
    return UploadOut(book=book_summary(book), duplicate=duplicate)


@router.get("/books/{book_id}", response_model=BookDetailOut)
def get_book(book_id: int, session: SessionDep) -> BookDetailOut:
    return book_detail(_get_book(session, book_id))


@router.post("/books/{book_id}/retry", response_model=BookSummaryOut)
def retry_book(book_id: int, session: SessionDep, settings: SettingsDep, manager: ManagerDep) -> BookSummaryOut:
    book = _get_book(session, book_id)
    if book.status == BookStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Sách đã được phân tích xong")
    _require_llm(settings)
    manager.start(book.id)
    return book_summary(book)


@router.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, session: SessionDep, manager: ManagerDep) -> None:
    book = _get_book(session, book_id)
    if manager.is_running(book.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Sách đang được phân tích, chưa thể xoá")
    session.delete(book)
    session.commit()


@router.get("/books/{book_id}/chapters/{index}", response_model=ChapterScriptOut)
def get_chapter_script(book_id: int, index: int, session: SessionDep) -> ChapterScriptOut:
    chapter = session.scalar(
        select(Chapter)
        .where(Chapter.book_id == book_id, Chapter.index == index)
        .options(
            selectinload(Chapter.scenes).selectinload(Scene.messages),
            selectinload(Chapter.scenes).selectinload(Scene.characters),
        )
    )
    if not chapter:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy chương")
    if not chapter.script_ready:
        raise HTTPException(status.HTTP_409_CONFLICT, "Chương này chưa được phân tích xong")
    return chapter_script(chapter)
