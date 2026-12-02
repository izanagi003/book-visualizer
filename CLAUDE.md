# Book Visualizer — quy tắc nạp truyện mới

Dự án: FastAPI + SQLAlchemy (SQLite `data/book_visualizer.db`), xuất web tĩnh vào `docs/` cho GitHub Pages.
Truyện mới (Sherlock Holmes, v.v.) được **Claude phân tích bằng tay, không dùng OpenAI/LLM API**, rồi nạp thẳng vào DB theo cùng schema với "A Study in Scarlet".

## Quy trình nạp một truyện

1. **Lấy nội dung**: crawl từng chương về `books/<tên>/chap_1.txt … chap_N.txt` (UTF-8, tiếng Việt). `books/` và `data/` bị `.gitignore`, chỉ lưu local.
2. **Viết kịch bản** trong `books/<tên>/script/`:
   - `cast.py`: `TITLE`, `AUTHOR`, `LANGUAGE`, `SUMMARY`, `CHAPTER_SUMMARIES` (đủ N chương), `CAST` (dùng `C(key, name, aliases, intro, description, personality, speech_style, first, minor=False)`).
   - `titles.json`: `{"1": "...", ...}`. Soát lỗi chính tả tiêu đề.
   - `ch1.py … chN.py`: mỗi file có `SCENES = [scene(title, location, time, mood, present, clues, *lines)]` (tham số `clues` = "những điều đã biết": điểm cốt truyện, quyết định, bước ngoặt, bí mật… tùy thể loại, mỗi mục một câu ngắn; chỉ trinh thám mới là manh mối), `lines` gồm `N()` dẫn truyện, `S(speaker, text, action=None, name=None)` lời thoại, `T(speaker, text)` suy nghĩ. Đầu file: `from dsl import *`.
   - Mẫu để sao chép: `tools/book_loader/` (`dsl.py`, `load.py`, `check.py`).
3. **Nạp**: `uv run python tools/book_loader/load.py "books/<tên>"`. Script tự thay bản cũ cùng nội dung (định danh sách = SHA-256 của text các chương), validate bằng `ChapterScript`, lưu bằng `_save_script`, rồi **tự chạy `check.py`**. Phải ra `OK` mới xong.
4. **Xuất & kiểm**: `uv run book-visualizer export`, `uv run pytest -q`.
5. **Push**: chỉ khi người dùng yêu cầu. Chỉ đẩy `docs/story-data` bằng `git add -f docs/story-data` (đúng như "A Study in Scarlet"). Không đẩy `data/`, `books/`, script. Trailer commit: theo system reminder hiện hành.

Không sửa `src/` cho một truyện riêng. Nạp lại một sách sẽ xóa và tạo lại nó, nên id sách thay đổi (ảnh hưởng tên file export). Chỉ nạp lại khi script đã đồng bộ với DB.

## Quy tắc xưng hô (bắt buộc)

Truyện gốc kể ngôi thứ nhất qua Watson, nhưng web hiển thị theo từng nhân vật nên phải đặt đúng vai vế:

1. **Dẫn truyện `N()` luôn ngôi thứ ba.** Không dùng "tôi", "chúng tôi", "bạn tôi" ngoài dấu ngoặc kép. Viết "Watson" (lần đầu trong truyện: "bác sĩ Watson"), "Watson và Holmes", "Watson và ngài Henry", "ba người", "Holmes" thay cho "bạn tôi". Câu có hai lần "Watson" thì lần sau đổi "anh" hoặc "mình", nhưng không dùng "anh" khi dễ nhầm với Holmes. Cách người kể gọi mỗi nhân vật phải nhất quán trong cả truyện.
2. **Suy nghĩ `T()` xưng "mình"**, không "tôi" (số nhiều: "bọn mình", "hai đứa mình"). Áp dụng cho mọi nhân vật, không riêng Watson. Gọi người khác theo quan hệ ("anh", "ông", "cô"…).
3. **Ngoại lệ duy nhất**: thư hoặc nhật ký Watson viết cho Holmes ("Holmes thân mến…"). Giữ "tôi" vì đang xưng với người nhận. Vẫn nhập dưới dạng `T(W, ...)`. Câu dẫn tiêu đề ngày ("Lâu đài Baskerville, ngày 13 tháng 10…") cũng thuộc `T`, không để trong `N`.
4. **Lời thoại `S()` giữ giọng bản dịch** nhưng phải đúng vai vế và nhất quán giữa các chương: người hầu → chủ ("thưa ngài", "tôi"), trẻ → người lớn ("cháu/con", "ạ"), vợ chồng, anh em, cấp trên → cấp dưới. Cùng một người bị gọi bằng nhiều cách khác nhau thì thống nhất (ví dụ Selden: Barrymore gọi "cậu ấy", bà Barrymore gọi "em ấy/nó"). Trong `CAST[*].speech_style` ghi cách mỗi nhân vật xưng và gọi người khác để các chương sau theo.
5. **Trích nguyên văn trong ngoặc kép** (điện tín, thư gửi đi, lời được nhắc lại) giữ nguyên ngôi gốc.
6. Người dẫn chuyện không phải nhân vật. Nó không có "tôi" của riêng mình. Đừng viết câu kiểu tác giả tự bình luận ("tôi coi việc… là cần thiết") trong `N()`.

## Cách giữ quy tắc khi nạp truyện mới

- Viết `N()` và `T()` theo các quy tắc trên **ngay từ đầu**, đừng chép nguyên câu "tôi" từ bản dịch rồi sửa sau.
- `tools/book_loader/check.py` quét DB và báo mọi `N()` còn ngôi "tôi", mọi `T()` còn "tôi" (trừ chương có thư/nhật ký gửi Holmes). `load.py` tự gọi nó và thoát mã 1 nếu vi phạm. Có thể chạy riêng: `uv run python tools/book_loader/check.py [id_sách]`. Nếu thêm quy tắc mới, thêm kiểm tra vào `check.py` luôn.
- Sau khi nạp, nếu sửa nội dung trực tiếp trong DB thì **đồng bộ ngược vào script** để lần nạp lại không mất chỉnh sửa: `uv run python tools/book_loader/sync_scripts.py <id_sách> "books/<tên>"` (ghi text/kind/speaker của DB vào `chN.py`; số cảnh và số dòng phải khớp). Script của truyện 2 và 3 đã được đồng bộ với DB.
- Truyện 1 ("A Study in Scarlet") được sinh bằng pipeline LLM và không có script; khi cần sửa thì sửa trực tiếp trong DB rồi export.
- Sao lưu `data/book_visualizer.db` trước mọi sửa hàng loạt.

## Dữ liệu hiện có

| # | Truyện | Chương | Ghi chú |
|---|--------|--------|---------|
| 1 | A Study in Scarlet | 13 | pipeline LLM, không có script |
| 2 | The Sign of the Four | 12 | `books/dau bo tu` |
| 3 | The Hound of the Baskervilles | 15 | `books/hound` |

Repo GitHub: `izanagi003/a-study-in-scarlet` (dự kiến đổi tên `book-visualizer`; Pages: https://izanagi003.github.io/book-visualizer/ sau khi đổi).
