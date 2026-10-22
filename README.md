# Book Visualizer

Upload a book (PDF / TXT / Markdown). The system reads the whole book, builds the cast of characters,
then retells the story as a group chat: characters talk to each other, the narrator describes the scene
as centered text, and the reader watches it play out.

## Setup

```bash
uv sync
cp .env.example .env   # then fill in OPENAI_API_KEY
uv run book-visualizer serve            # http://127.0.0.1:8000
```

Ingest from the command line (useful for a folder of chapter files):

```bash
uv run book-visualizer ingest "books/a study in scarlet"
```

Run tests (they use a fake LLM, no API calls):

```bash
uv run pytest
```

## Publish on GitHub Pages (read-only)

GitHub Pages only serves static files, so analysed books are exported to `docs/` as JSON and the
frontend runs in read-only mode (no upload, no API key needed by viewers).

```bash
uv run book-visualizer export          # writes docs/ from the local database
git add docs && git commit -m "Update exported books" && git push
```

One-time setup on GitHub: **Settings → Pages → Build and deployment → Source: Deploy from a branch →
Branch: `main`, folder `/docs` → Save.** The site appears at `https://<user>.github.io/<repo>/`.

## How it works

1. **Extract** — one file is split into chapters by headings (`# ...`, `Chương 3`, `Chapter IV`);
   several files become one chapter each, in natural order (`chap_2` < `chap_10` < `chap_final`).
   Text is normalised and hashed (SHA-256). Uploading identical content returns the stored book
   instead of analysing it again.
2. **Analyse chapters** (parallel) — summary + character mentions per chapter.
3. **Build cast** (whole book) — merge mentions into canonical characters (aliases, disguises,
   first-person narrator), with a spoiler-free intro, personality and speech style.
4. **Script chapters** (parallel) — each chapter becomes scenes of `narration` / `speech` / `thought`
   messages. Disguised or unidentified characters keep their real id but carry a `display_name`
   so the UI never reveals identities early.

Every pass is saved per chapter, so a failed or interrupted run resumes where it stopped (Retry in the
UI, or automatically when the server restarts).

## Layout

```
src/book_visualizer/
  app.py            FastAPI app, lifespan, static files
  api.py            REST endpoints under /api
  models.py         SQLAlchemy schema (books, chapters, characters, scenes, messages)
  schemas.py        API response models
  config.py         settings from .env
  ingest/
    extract.py      file reading, chapter splitting, content hash
    prompts.py      LLM output schemas + prompts
    llm.py          OpenAI structured-output client
    pipeline.py     ingestion passes + background task manager
  static/           frontend (vanilla HTML/CSS/JS)
```

## API

| Method | Path | |
|---|---|---|
| GET | `/api/health` | LLM configured? |
| GET | `/api/books` | list books |
| POST | `/api/books` | upload (`files`: one or many, optional `title`) |
| GET | `/api/books/{id}` | status, chapters, characters |
| POST | `/api/books/{id}/retry` | resume a failed analysis |
| DELETE | `/api/books/{id}` | delete |
| GET | `/api/books/{id}/chapters/{index}` | scenes + messages of a chapter |
