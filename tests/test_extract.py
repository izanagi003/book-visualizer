from book_visualizer.ingest.extract import SourceFile, extract_book


def test_multiple_files_are_chapters_in_natural_order():
    files = [SourceFile(n, f"nội dung {n}".encode()) for n in ["chap_10.txt", "chap_final.txt", "chap_2.txt", "chap_1.txt"]]
    book = extract_book(files, max_chapter_words=6000)
    assert [c.source_name for c in book.chapters] == ["chap_1.txt", "chap_2.txt", "chap_10.txt", "chap_final.txt"]


def test_same_content_same_hash_regardless_of_upload_order():
    a = [SourceFile("chap_1.txt", b"one"), SourceFile("chap_2.txt", b"two")]
    b = list(reversed(a))
    assert extract_book(a, 6000).content_hash == extract_book(b, 6000).content_hash
    assert extract_book(a, 6000).content_hash != extract_book([SourceFile("chap_1.txt", b"one!")], 6000).content_hash


def test_single_file_split_by_headings():
    text = "# Chương 1\n\nMở đầu câu chuyện.\n\n# Chương 2\n\nPhần tiếp theo.\n"
    book = extract_book([SourceFile("book.md", text.encode())], 6000)
    assert [c.title for c in book.chapters] == ["Chương 1", "Chương 2"]
    assert book.chapters[1].text == "Phần tiếp theo."


def test_long_chapter_is_split():
    text = "\n\n".join(["từ " * 100] * 10)
    book = extract_book([SourceFile("a.txt", text.encode())], max_chapter_words=300)
    assert len(book.chapters) == 4
