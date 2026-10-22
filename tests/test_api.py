import time
from pathlib import Path

from fastapi.testclient import TestClient

from book_visualizer.app import app
from book_visualizer.ingest.pipeline import IngestionManager
from book_visualizer.ingest.prompts import (
    CastAnalysis, CastMember, ChapterAnalysis, ChapterScript, CharacterMention, ScriptLine, ScriptScene,
)

BOOK_DIR = Path(__file__).parents[1] / "books" / "a study in scarlet"


class FakeLLM:
    def __init__(self):
        self.calls: list[str] = []

    async def parse(self, *, instructions, input, schema):
        self.calls.append(schema.__name__)
        if schema is ChapterAnalysis:
            return ChapterAnalysis(
                title="Một chương", summary="Tóm tắt.",
                characters=[CharacterMention(name="Sherlock Holmes", aliases=["Holmes"], role_in_chapter="thám tử", speaks=True)],
            )
        if schema is CastAnalysis:
            member = lambda key, name, first: CastMember(
                key=key, name=name, aliases=[], intro="giới thiệu", description="mô tả", personality="",
                speech_style="", first_chapter=first, is_minor=False)
            return CastAnalysis(title="Cuộc điều tra màu đỏ", author="Arthur Conan Doyle", language="Vietnamese",
                                summary="Tiền đề.", characters=[member("sherlock_holmes", "Sherlock Holmes", 1),
                                                                member("john_watson", "John Watson", 1)])
        if schema is ChapterScript:
            line = lambda kind, speaker, text, display=None, action=None: ScriptLine(
                kind=kind, speaker=speaker, display_name=display, action=action, text=text)
            return ChapterScript(scenes=[ScriptScene(
                title="Phố Baker", location="221B phố Baker", time="Tối", mood="Căng thẳng",
                present=["sherlock_holmes", "john_watson"], new_clues=["Chiếc nhẫn cưới"],
                lines=[
                    line("narration", None, "Đêm xuống."),
                    line("speech", "sherlock_holmes", "Watson, có khách.", action="đặt vĩ cầm xuống"),
                    line("thought", "john_watson", "Anh ta lại đoán đúng."),
                    line("speech", "old_woman", "Chiếc nhẫn của con gái tôi.", display="Bà lão lạ mặt"),
                    line("speech", None, "Không có người nói."),
                ])])
        raise AssertionError(schema)

    async def close(self):
        pass


def _wait_ready(client, book_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        book = client.get(f"/api/books/{book_id}").json()
        if book["status"] in ("ready", "failed"):
            return book
        time.sleep(0.05)
    raise TimeoutError(book)


def _files():
    return [("files", (p.name, p.read_bytes(), "text/plain")) for p in sorted(BOOK_DIR.glob("*.txt"))]


def test_upload_ingest_and_dedupe():
    with TestClient(app) as client:
        fake = FakeLLM()
        app.state.ingestion = IngestionManager(llm_factory=lambda: fake)

        res = client.post("/api/books", files=_files(), data={"title": "a study in scarlet"})
        assert res.status_code == 201, res.text
        assert res.json()["duplicate"] is False
        book_id = res.json()["book"]["id"]

        book = _wait_ready(client, book_id)
        assert book["status"] == "ready", book["error"]
        assert book["title"] == "Cuộc điều tra màu đỏ"
        assert book["chapter_count"] == 13
        assert "description" not in book["characters"][0]  # spoilers stay server-side
        assert fake.calls.count("ChapterAnalysis") == 13 and fake.calls.count("CastAnalysis") == 1

        script = client.get(f"/api/books/{book_id}/chapters/0").json()
        msgs = script["scenes"][0]["messages"]
        assert [m["kind"] for m in msgs] == ["narration", "speech", "thought", "speech", "narration"]
        assert msgs[1]["action"] == "đặt vĩ cầm xuống"
        # A speaker missing from the cast is registered as a minor character.
        names = {c["id"]: c["name"] for c in client.get(f"/api/books/{book_id}").json()["characters"]}
        assert names[msgs[3]["character_id"]] == "Bà lão lạ mặt"
        assert msgs[3]["display_name"] is None

        # Same content again: no new analysis.
        calls_before = len(fake.calls)
        again = client.post("/api/books", files=_files())
        assert again.json() == {"book": again.json()["book"], "duplicate": True}
        assert again.json()["book"]["id"] == book_id
        assert len(fake.calls) == calls_before

        assert client.delete(f"/api/books/{book_id}").status_code == 204
        assert client.get(f"/api/books/{book_id}").status_code == 404


def test_rejects_unsupported_files():
    with TestClient(app) as client:
        res = client.post("/api/books", files=[("files", ("x.docx", b"abc", "application/octet-stream"))])
        assert res.status_code == 422


def test_static_export(tmp_path):
    from book_visualizer.export import export_site

    with TestClient(app) as client:
        fake = FakeLLM()
        app.state.ingestion = IngestionManager(llm_factory=lambda: fake)
        book_id = client.post("/api/books", files=_files()).json()["book"]["id"]
        _wait_ready(client, book_id)
        api_chapter = client.get(f"/api/books/{book_id}/chapters/2").json()

    export_site(tmp_path)
    import json
    assert "window.BV_STATIC = true" in (tmp_path / "index.html").read_text()
    books = json.loads((tmp_path / "story-data/books.json").read_text())
    assert [b["id"] for b in books] == [book_id]
    chapter = json.loads((tmp_path / f"story-data/books/{book_id}/chapters/2.json").read_text())
    assert chapter == api_chapter
