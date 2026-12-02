"""Kiểm tra quy tắc xưng hô trong DB (xem CLAUDE.md). Thoát mã 1 nếu có vi phạm.

Chạy:  uv run python tools/book_loader/check.py            (mọi sách)
       uv run python tools/book_loader/check.py 3          (sách #3)
"""

import re
import sys

from sqlalchemy import text

from book_visualizer.db import SessionLocal

QUOTE = re.compile(r'(“[^”]*”|"[^"]*")')
FIRST = re.compile(r"(?<![\wÀ-ỹ])(chúng tôi|bạn tôi|tôi)(?![\wÀ-ỹ])", re.I)
# Chương có thư/nhật ký Watson gửi Holmes: suy nghĩ trong chương đó được giữ "tôi" (xem CLAUDE.md).
LETTER = re.compile(r"thân mến|Anh Holmes|Anh cũng thấy|lý thuyết của anh|ngày \d+ tháng \d+", re.I)

SQL = """
select b.id, c.[index] + 1, m.id, m.kind, m.content, m.scene_id
from messages m join scenes s on m.scene_id = s.id join chapters c on s.chapter_id = c.id
join books b on c.book_id = b.id
where m.kind in ('narration', 'thought') {where} order by b.id, c.[index], s.[index], m.seq
"""


def main() -> int:
    book = int(sys.argv[1]) if len(sys.argv) > 1 else None
    where = "and b.id = :b" if book else ""
    bad = 0
    with SessionLocal() as s:
        rows = list(s.execute(text(SQL.format(where=where)), {"b": book}))
        letter_scenes = {(r[0], r[1]) for r in rows if r[3] == "thought" and LETTER.search(r[4])}
        for bid, ch, mid, kind, content, scene_id in rows:
            plain = QUOTE.sub("", content)
            if not FIRST.search(plain):
                continue
            if kind == "thought" and (bid, ch) in letter_scenes:
                continue
            bad += 1
            why = "dẫn truyện còn ngôi 'tôi' (phải là 'Watson')" if kind == "narration" else "suy nghĩ còn 'tôi' (phải là 'mình')"
            print(f"sách {bid} ch{ch} msg {mid}: {why}: {content[:90]}")
    print(f"{bad} vi phạm" if bad else "OK: không có vi phạm xưng hô")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
