"""Загрузка локального корпуса урока 24."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

SUFFIXES = {".md", ".markdown", ".txt", ".py", ".pdf"}
PAGE_CHARS = 1_800
SOURCE_URLS = {
    "aipdlc_whitepaper.md": "https://aipdlc.ru/documents/ru/whitepaper_full_ru.pdf",
    "diasoft_sdlc.md": (
        "https://q.diasoft.ru/mediacenter/knowledge/"
        "sovremennye-tsikly-razrabotki-po-sdlc-pdlc-ai-sdlc-ai-pdlc-"
        "i-ai-disrupt-pdlc/"
    ),
    "qa_bible_intro.md": "https://vladislaveremeev.gitbook.io/qa_bible",
}


@dataclass(frozen=True)
class Document:
    source: str
    title: str
    text: str
    kind: str


def corpus_dir() -> Path:
    return Path(os.getenv("LESSON24_CORPUS_DIR", "/srv/corpus"))


def _title(path: Path, text: str) -> str:
    match = re.search(r"(?m)^#\s+(.+)$", text)
    if match:
        return match.group(1).strip()
    return path.stem.replace("_", " ").replace("-", " ").strip() or path.name


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    reader = PdfReader(str(path))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages)


def load_documents(root: Path | None = None) -> list[Document]:
    root = root or corpus_dir()
    documents: list[Document] = []
    if not root.exists():
        return documents
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        kind = "code" if path.suffix.lower() == ".py" else (
            "pdf" if path.suffix.lower() == ".pdf" else "text"
        )
        if kind == "pdf":
            text = _read_pdf(path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
        text = text.strip()
        if not text:
            continue
        documents.append(
            Document(
                source=str(path.relative_to(root)),
                title=_title(path, text),
                text=text,
                kind=kind,
            )
        )
    return documents


def corpus_stats(documents: list[Document]) -> dict[str, object]:
    chars = sum(len(document.text) for document in documents)
    return {
        "documents": len(documents),
        "chars": chars,
        "pages_estimate": round(chars / PAGE_CHARS, 1),
        "sources": [document.source for document in documents],
        "source_urls": [
            {
                "source": document.source,
                "url": SOURCE_URLS.get(document.source, ""),
            }
            for document in documents
        ],
    }
