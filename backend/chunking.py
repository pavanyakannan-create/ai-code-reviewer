import os

MAX_FILE_BYTES = 200_000
MAX_LINE_CHARS = 1000
CHUNK_MAX_LINES = 40
CHUNK_MAX_CHARS = 1500
CHUNK_OVERLAP_LINES = 8

INDEXED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".rb", ".php", ".kt", ".swift", ".sql", ".sh",
    ".yml", ".yaml", ".toml", ".json", ".md", ".txt", ".ini", ".cfg",
    ".html", ".css",
}
SPECIAL_FILENAMES = {"Dockerfile", "Makefile"}
SKIPPED_DIRS = {
    ".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__",
    ".idea", ".vscode", ".next", "coverage", "target",
}
SKIPPED_FILENAMES = {
    "package-lock.json", "yarn.lock", "poetry.lock", "pnpm-lock.yaml", "Pipfile.lock",
}


def should_index(path: str, size: int) -> bool:
    """Decide from the path and size alone whether a file is worth indexing."""
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    if any(part in SKIPPED_DIRS for part in parts[:-1]):
        return False
    if name in SKIPPED_FILENAMES or name.endswith(".min.js"):
        return False
    if size == 0 or size > MAX_FILE_BYTES:
        return False
    if name in SPECIAL_FILENAMES:
        return True
    return os.path.splitext(name)[1].lower() in INDEXED_EXTENSIONS


def is_probably_binary_or_minified(text: str) -> bool:
    """Catch files that slipped through by name but are not useful to search."""
    if "\x00" in text:
        return True
    return any(len(line) > MAX_LINE_CHARS for line in text.splitlines())


def chunk_file(text: str) -> list[dict]:
    """Split a file into overlapping chunks that remember their line numbers.

    Line numbers are 1-based and inclusive.
    """
    lines = text.splitlines()
    chunks = []
    start = 0
    while start < len(lines):
        end = start
        chars = 0
        while (
            end < len(lines)
            and end - start < CHUNK_MAX_LINES
            and chars + len(lines[end]) + 1 <= CHUNK_MAX_CHARS
        ):
            chars += len(lines[end]) + 1
            end += 1
        if end == start:  # a single line longer than the limit
            end = start + 1

        content = "\n".join(lines[start:end])
        if content.strip():
            chunks.append(
                {"start_line": start + 1, "end_line": end, "content": content}
            )

        if end >= len(lines):
            break
        overlap = min(CHUNK_OVERLAP_LINES, (end - start) // 4)
        start = max(end - overlap, start + 1)
    return chunks


def embedding_text(file_path: str, content: str) -> str:
    """Text that gets embedded: the path helps match questions about a file."""
    return f"File: {file_path}\n{content}"