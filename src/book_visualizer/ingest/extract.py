"""Turn uploaded files into normalised chapter texts and a content hash."""

import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePath

from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".markdown"}

# A line that looks like a chapter heading: markdown "#"/"##", or "Chương 3", "Chapter IV", ...
_HEADING_RE = re.compile(
    r"^[ \t]*(?:#{1,2}[ \t]+\S.*|(?:chương|chapter|phần|part|hồi)[ \t]+(?:\d+|[ivxlcdm]+)\b.{0,80})$",
    re.IGNORECASE | re.MULTILINE,
)
_PROLOGUE_MIN_WORDS = 150


class UnsupportedFileError(ValueError):
    pass


@dataclass
class SourceFile:
    name: str
    data: bytes


@dataclass
class ChapterText:
    source_name: str
    title: str | None
    text: str

    @property
    def word_count(self) -> int:
        return len(self.text.split())


@dataclass
class ExtractedBook:
    title: str
    source_name: str
    content_hash: str
    chapters: list[ChapterText]


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1258", errors="replace")


def read_file_text(file: SourceFile) -> str:
    ext = PurePath(file.name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileError(f"Định dạng không hỗ trợ: {file.name}")
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(file.data))
        raw = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        raw = _decode(file.data)
    return normalize_text(raw)


def _natural_key(name: str) -> tuple:
    """chap_2 < chap_10 < chap_final: files with a number come first, in numeric order."""
    stem = PurePath(name).stem
    numbers = re.findall(r"\d+", stem)
    if numbers:
        return (0, int(numbers[-1]), stem.lower())
    return (1, 0, stem.lower())


def _split_by_headings(source_name: str, text: str) -> list[ChapterText]:
    matches = list(_HEADING_RE.finditer(text))
    if len(matches) < 2:
        return [ChapterText(source_name, None, text)]

    chapters: list[ChapterText] = []
    prologue = text[: matches[0].start()].strip()
    if len(prologue.split()) >= _PROLOGUE_MIN_WORDS:
        chapters.append(ChapterText(source_name, None, prologue))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[match.end() : end].strip()
        if body:
            title = match.group(0).strip().lstrip("#").strip()
            chapters.append(ChapterText(source_name, title, body))
    return chapters


def _split_long(chapter: ChapterText, max_words: int) -> list[ChapterText]:
    if chapter.word_count <= max_words:
        return [chapter]
    parts: list[list[str]] = [[]]
    count = 0
    for para in chapter.text.split("\n\n"):
        words = len(para.split())
        if parts[-1] and count + words > max_words:
            parts.append([])
            count = 0
        parts[-1].append(para)
        count += words
    base = chapter.title
    return [
        ChapterText(
            chapter.source_name,
            f"{base} ({i + 1}/{len(parts)})" if base else None,
            "\n\n".join(paras),
        )
        for i, paras in enumerate(parts)
    ]


def extract_book(files: list[SourceFile], max_chapter_words: int, title: str | None = None) -> ExtractedBook:
    """One file → split by detected headings; several files → one chapter per file."""
    if not files:
        raise ValueError("Không có file nào được tải lên")

    ordered = sorted(files, key=lambda f: _natural_key(f.name))
    texts = [(f.name, read_file_text(f)) for f in ordered]
    texts = [(name, text) for name, text in texts if text]
    if not texts:
        raise ValueError("Không đọc được nội dung văn bản nào từ file")

    if len(texts) == 1:
        chapters = _split_by_headings(*texts[0])
    else:
        chapters = [ChapterText(name, None, text) for name, text in texts]
    chapters = [part for ch in chapters for part in _split_long(ch, max_chapter_words)]

    digest = hashlib.sha256("\n\n".join(text for _, text in texts).encode("utf-8")).hexdigest()
    source_name = ordered[0].name if len(ordered) == 1 else f"{len(ordered)} files"
    default_title = title or PurePath(ordered[0].name).stem.replace("_", " ")
    return ExtractedBook(
        title=default_title, source_name=source_name, content_hash=digest, chapters=chapters
    )
