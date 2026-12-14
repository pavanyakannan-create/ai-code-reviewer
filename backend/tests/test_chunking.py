import itertools

from chunking import (
    CHUNK_MAX_CHARS,
    chunk_file,
    embedding_text,
    is_probably_binary_or_minified,
    should_index,
)


def test_should_index_accepts_source_files():
    assert should_index("backend/auth.py", 1200)
    assert should_index("Dockerfile", 300)


def test_should_index_skips_dependencies_locks_and_images():
    assert not should_index("frontend/node_modules/react/index.js", 1200)
    assert not should_index("frontend/package-lock.json", 1200)
    assert not should_index("assets/logo.png", 1200)
    assert not should_index("app.min.js", 1200)


def test_should_index_skips_huge_and_empty_files():
    assert not should_index("big.py", 5_000_000)
    assert not should_index("empty.py", 0)


def test_chunk_file_line_numbers_overlap_and_no_gaps():
    text = "\n".join(f"line {i}" for i in range(1, 101))
    chunks = chunk_file(text)

    assert chunks[0]["start_line"] == 1
    assert chunks[0]["content"].startswith("line 1")
    assert chunks[-1]["end_line"] == 100
    assert chunks[1]["start_line"] <= chunks[0]["end_line"]  # overlap

    for previous, current in itertools.pairwise(chunks):
        assert current["start_line"] > previous["start_line"]  # always moves forward
        assert current["start_line"] <= previous["end_line"] + 1  # no line is skipped


def test_chunk_file_respects_character_limit():
    text = "\n".join("x" * 400 for _ in range(30))
    chunks = chunk_file(text)
    assert chunks[-1]["end_line"] == 30
    for chunk in chunks:
        assert len(chunk["content"]) <= CHUNK_MAX_CHARS


def test_chunk_file_ignores_blank_text():
    assert chunk_file("") == []
    assert chunk_file("\n\n\n") == []


def test_minified_or_binary_detection():
    assert is_probably_binary_or_minified("a" * 2000)
    assert is_probably_binary_or_minified("abc\x00def")
    assert not is_probably_binary_or_minified("def f():\n    return 1\n")


def test_embedding_text_includes_the_file_path():
    assert embedding_text("auth.py", "x = 1") == "File: auth.py\nx = 1"