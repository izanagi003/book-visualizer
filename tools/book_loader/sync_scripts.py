"""Ghi ngược nội dung trong DB vào các file chN.py của một sách (để nạp lại không mất chỉnh sửa).

Chạy:  uv run python tools/book_loader/sync_scripts.py <id_sách> "books/<tên>"
Chỉ đổi text/kind/speaker/action của từng dòng; số cảnh và số dòng phải khớp DB.
Viết lại phần `SCENES = [...]`, giữ nguyên phần đầu file (import, bí danh như H, W).
"""

import importlib
import sys
from pathlib import Path

from sqlalchemy import text

from book_visualizer.db import SessionLocal

TOOLS = Path(__file__).resolve().parent


def emit(scenes, alias):
    sp = lambda k: alias.get(k, repr(k)) if k else "None"
    out = ["SCENES = ["]
    for sc in scenes:
        out.append(f" scene({sc['title']!r}, {sc['location']!r}, {sc['time']!r},")
        out.append(f"  {sc['mood']!r}, [{', '.join(sp(p) for p in sc['present'])}],")
        out.append("  [" + ",\n   ".join(repr(c) for c in sc["new_clues"]) + "],")
        for ln in sc["lines"]:
            if ln["kind"] == "narration":
                out.append(f"  N({ln['text']!r}),")
            elif ln["kind"] == "thought":
                out.append(f"  T({sp(ln['speaker'])}, {ln['text']!r}),")
            else:
                extra = ""
                if ln["action"]:
                    extra += f", action={ln['action']!r}"
                if ln["display_name"]:
                    extra += f", name={ln['display_name']!r}"
                out.append(f"  S({sp(ln['speaker'])}, {ln['text']!r}{extra}),")
        out[-1] = out[-1][:-1] + "),"
    out.append("]")
    return "\n".join(out) + "\n"


def main() -> None:
    book_id, book_dir = int(sys.argv[1]), Path(sys.argv[2]).resolve()
    script = book_dir / "script"
    sys.path.insert(0, str(TOOLS))
    sys.path.insert(0, str(script))
    changed = 0
    with SessionLocal() as s:
        rows = s.execute(text("""
            select c.[index], sc.[index], m.kind, ch.key, m.display_name, m.action, m.content
            from messages m join scenes sc on m.scene_id = sc.id join chapters c on sc.chapter_id = c.id
            left join characters ch on ch.id = m.character_id
            where c.book_id = :b order by c.[index], sc.[index], m.seq"""), {"b": book_id}).fetchall()
    db = {}
    for ci, si, kind, key, dn, act, content in rows:
        db.setdefault((ci, si), []).append((kind, key, dn, act, content))
    for ci in sorted({k[0] for k in db}):
        path = script / f"ch{ci + 1}.py"
        src = path.read_text(encoding="utf-8")
        head = src.split("SCENES = [", 1)[0]
        ns: dict = {}
        exec(head, ns)  # noqa: S102 - file của chính dự án
        alias = {v: k for k, v in ns.items() if isinstance(v, str) and k.isupper() and len(k) <= 4}
        scenes = importlib.import_module(f"ch{ci + 1}").SCENES
        for si, sc in enumerate(scenes):
            rows_ = db[(ci, si)]
            assert len(rows_) == len(sc["lines"]), (ci + 1, si, len(rows_), len(sc["lines"]))
            for ln, (kind, key, dn, act, content) in zip(sc["lines"], rows_):
                new = {"kind": kind, "speaker": key, "display_name": dn, "action": act, "text": content}
                if any(ln[f] != new[f] for f in new):
                    changed += 1
                    ln.update(new)
        path.write_text(head + emit(scenes, alias), encoding="utf-8")
    print(f"Đã đồng bộ {changed} dòng vào {script}")


if __name__ == "__main__":
    main()
