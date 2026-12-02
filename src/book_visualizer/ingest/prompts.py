"""LLM output schemas and prompts for the three analysis passes.

1. analyze each chapter  → summary + character mentions        (parallel)
2. build the cast         → canonical characters for the book   (whole book at once)
3. script each chapter    → scenes of narration/speech/thought  (parallel, uses 1 + 2)
"""

from typing import Literal

from pydantic import BaseModel, Field

# ---------- Pass 1: chapter analysis ----------


class CharacterMention(BaseModel):
    name: str = Field(description="Fullest name used for this character in the chapter")
    aliases: list[str] = Field(description="Other names, titles, nicknames or descriptions used")
    role_in_chapter: str
    speaks: bool


class ChapterAnalysis(BaseModel):
    title: str = Field(description="Short chapter title in the book's language, no spoilers")
    summary: str
    characters: list[CharacterMention]


ANALYZE_INSTRUCTIONS = """\
You are a careful literary analyst. You will read ONE chapter of a book.

Return:
- title: a short, evocative chapter title in the book's language that does not spoil the chapter's twists.
- summary: 5-8 sentences describing what happens, in the book's language. Include the key facts and turning points.
- characters: every character who appears or acts in this chapter (skip people only mentioned in passing).
  For each: the fullest name used, aliases (other names, titles, nicknames, descriptions like "bà lão",
  "người đánh xe"), their role in this chapter, and whether they speak.
  If the chapter is narrated in the first person, include the narrator as a character under their real
  name when it can be inferred, and add "tôi"/"I" to their aliases.
"""


def analyze_input(book_title: str, index: int, total: int, text: str) -> str:
    return f"Book: {book_title}\nChapter {index + 1} of {total}\n\n---\n{text}\n---"


# ---------- Pass 2: cast ----------


class CastMember(BaseModel):
    key: str = Field(description="Unique lowercase ascii snake_case id, e.g. sherlock_holmes")
    name: str = Field(description="Canonical display name in the book's language")
    aliases: list[str]
    intro: str = Field(description="One spoiler-free sentence: how the reader first knows this character")
    description: str = Field(description="Full description including secrets and true identity")
    personality: str
    speech_style: str = Field(description="How they talk: tone, vocabulary, verbal habits")
    first_chapter: int = Field(description="1-based chapter number of first appearance")
    is_minor: bool


class CastAnalysis(BaseModel):
    title: str = Field(description="The book's title")
    author: str | None
    language: str = Field(description="Language of the book text, e.g. Vietnamese")
    summary: str = Field(description="Spoiler-free premise of the book in 2-3 sentences, in the book's language")
    characters: list[CastMember]


CAST_INSTRUCTIONS = """\
You are building the cast of characters for a whole book from per-chapter analyses.

- Merge mentions that refer to the same person (different name forms, titles, the first-person "tôi"/"I",
  disguises and identities revealed later). Use the chapter summaries to resolve identities.
- Include every character who speaks or plays a real part in the plot. Skip crowds and unnamed background
  people who never speak.
- key: unique lowercase ascii snake_case id. name, intro, personality, speech_style: in the book's language.
- intro must be spoiler-free (what the reader knows at first appearance). description may contain everything,
  including twists; it is only used internally to write dialogue consistently.
- is_minor: true for characters who appear briefly with little dialogue.
- Order characters by importance (most important first).
"""


def cast_input(book_title: str, chapters: list[tuple[int, str, str, list[dict]]]) -> str:
    parts = [f"Book (provisional title): {book_title}\n"]
    for index, title, summary, mentions in chapters:
        lines = [f"## Chapter {index + 1}: {title}", f"Summary: {summary}", "Characters:"]
        for m in mentions:
            aliases = ", ".join(m.get("aliases") or [])
            speaks = "speaks" if m.get("speaks") else "silent"
            lines.append(f"- {m['name']} [{aliases}] ({speaks}): {m.get('role_in_chapter', '')}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


# ---------- Pass 3: chapter script ----------


class ScriptLine(BaseModel):
    kind: Literal["narration", "speech", "thought"]
    speaker: str | None = Field(description="Character key; null for narration")
    display_name: str | None = Field(
        description="How the reader perceives the speaker right now, if different from their canonical name"
    )
    action: str | None = Field(description="Short stage direction accompanying speech, no parentheses")
    text: str


class ScriptScene(BaseModel):
    title: str
    location: str
    time: str
    mood: str
    present: list[str] = Field(description="Keys of characters physically present")
    new_clues: list[str]
    lines: list[ScriptLine]


class ChapterScript(BaseModel):
    scenes: list[ScriptScene]


SCRIPT_INSTRUCTIONS = """\
You adapt one chapter of a novel into a group-chat screenplay. The reader does not chat; they watch the
story unfold as messages between the characters, like reading a messaging app.

Message kinds:
- narration — the storyteller, who is not a character. Sets scenes, describes places, actions, time skips
  and atmosphere. 1-4 concise, vivid sentences in the third person. speaker = null.
- speech — words a character says aloud. Stay faithful to the original dialogue (light trimming is fine).
  A brief gesture may go into `action` (e.g. "đặt tách trà xuống"), without parentheses.
- thought — a character's inner thoughts or feelings, as its own message, written in the first person.
  When the book has a first-person narrator, turn their reflections and feelings into thought messages
  from that character, and turn their factual descriptions of events into narration.

Rules:
- Cover the whole chapter in order. Do not skip important events, clues or dialogue.
- Start a new scene whenever the location or time changes substantially. Every scene begins with a
  narration line that establishes it.
- speaker must be a key from the cast list. If someone speaks who is not in the cast, invent a new
  snake_case key and set display_name.
- No spoilers. The reader only knows what happened up to and including this chapter. If a character is
  disguised or not yet identified, keep their true key as speaker but set display_name to how they are
  perceived (e.g. "Bà lão lạ mặt", "Người đánh xe"). Never reveal a hidden identity before the book does.
- Break long monologues, letters and newspaper articles into several messages. Read-aloud documents can be
  speech by the character reading them, otherwise narration.
- present: keys of characters physically present in the scene. new_clues: short statements of
  the key facts the reader learns in this scene, whatever the genre: a plot revelation, a decision, a
  turning point, a change in a relationship, a secret, a rule of the world, a piece of evidence (only in
  mysteries). Keep each to one short sentence; often empty.
- Aim for about one message per 30-60 words of source text.
- Write all text in {language}.
"""


def script_input(
    cast: list[dict],
    previous: list[tuple[int, str, str]],
    index: int,
    total: int,
    title: str,
    text: str,
) -> str:
    cast_lines = [
        f"- {c['key']}: {c['name']} (aliases: {', '.join(c['aliases'])}). {c['description']} "
        f"Personality: {c['personality']} Speech: {c['speech_style']}"
        for c in cast
    ]
    prev_lines = [f"- Chapter {i + 1} ({t}): {s}" for i, t, s in previous] or ["(this is the first chapter)"]
    return (
        "# Cast\n" + "\n".join(cast_lines)
        + "\n\n# Story so far\n" + "\n".join(prev_lines)
        + f"\n\n# Chapter {index + 1} of {total}: {title}\n---\n{text}\n---"
    )
