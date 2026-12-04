"""Нарезка корпуса урока 25 по структуре документа."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .corpus import Document

HEADING_RE = re.compile(r"(?m)^(#{1,6})\s+(.+)$")
CODE_DEF_RE = re.compile(r"(?m)^(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")
LIST_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
TABLE_LINE_RE = re.compile(r"^\s*\|")


@dataclass
class Chunk:
    strategy: str
    chunk_id: str
    source: str
    title: str
    section: str
    text: str
    start: int
    end: int
    kind: str
    has_heading: bool

    @property
    def size(self) -> int:
        return len(self.text)

    def metadata(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "source": self.source,
            "title": self.title,
            "section": self.section,
            "start": self.start,
            "end": self.end,
            "size": self.size,
            "kind": self.kind,
            "has_heading": self.has_heading,
        }


def _heading_at(text: str, position: int) -> str:
    section = ""
    for match in HEADING_RE.finditer(text):
        if match.start() > position:
            break
        section = match.group(2).strip()
    return section


def _has_heading(text: str) -> bool:
    return bool(HEADING_RE.search(text))


def _has_code_context(text: str) -> bool:
    return bool(
        re.search(r"(?m)^(?:async\s+)?(?:def|class)\s+", text)
        or re.search(r"(?m)^#\s*file:", text)
        or text.lstrip().startswith(('"""', "'''"))
    )


def _fixed_chunks(documents: list[Document], size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    step = max(1, size - overlap)
    for doc_index, document in enumerate(documents):
        text = document.text
        start = 0
        index = 0
        while start < len(text):
            end = min(len(text), start + size)
            piece = text[start:end].strip()
            if piece:
                section = _heading_at(text, start) or document.title
                chunks.append(
                    Chunk(
                        strategy="fixed",
                        chunk_id=f"fixed:{doc_index}:{index}",
                        source=document.source,
                        title=document.title,
                        section=section,
                        text=piece,
                        start=start,
                        end=end,
                        kind=document.kind,
                        has_heading=(
                            _has_heading(piece)
                            or (document.kind == "code" and _has_code_context(piece))
                        ),
                    )
                )
                index += 1
            if end >= len(text):
                break
            start += step
    return chunks


def _split_long_text(text: str, max_chars: int) -> list[str]:
    """Разбить длинный блок по абзацам/предложениям, не по середине слова."""
    pieces: list[str] = []
    remaining = text.strip()
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("! "), window.rfind("? "))
        if cut < max_chars // 3:
            cut = window.rfind("\n")
        if cut < max_chars // 3:
            cut = max_chars
        piece = remaining[:cut].strip()
        if piece:
            pieces.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        pieces.append(remaining)
    return pieces


def _markdown_sections(document: Document) -> list[tuple[str, int, int, str]]:
    matches = list(HEADING_RE.finditer(document.text))
    if not matches:
        return [(document.title, 0, len(document.text), "")]
    sections: list[tuple[str, int, int, str]] = []
    if matches[0].start() > 0:
        preamble = document.text[: matches[0].start()].strip()
        if preamble:
            sections.append((document.title, 0, matches[0].start(), ""))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(document.text)
        heading_line = match.group(0).strip()
        sections.append((match.group(2).strip(), match.start(), end, heading_line))
    return sections


def _structure_chunks(documents: list[Document], max_chars: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc_index, document in enumerate(documents):
        index = 0
        if document.kind == "code":
            sections = _code_sections(document)
        else:
            sections = _markdown_sections(document)
        for section, start, end, heading_line in sections:
            body = document.text[start:end].strip()
            if not body:
                continue
            blocks = [
                block.strip()
                for block in re.split(r"\n\s*\n", body)
                if block.strip()
            ] or [body]
            current = ""
            for block in blocks:
                for piece in _split_long_text(block, max_chars):
                    candidate = f"{current}\n\n{piece}".strip() if current else piece
                    if len(candidate) <= max_chars:
                        current = candidate
                        continue
                    if current:
                        chunks.append(
                            _make_structure_chunk(
                                document, doc_index, index, section, current, start, start + len(current), heading_line
                            )
                        )
                        index += 1
                    prefix = f"{heading_line}\n\n" if heading_line and not piece.startswith(heading_line) else ""
                    current = f"{prefix}{piece}".strip()
            if current:
                chunks.append(
                    _make_structure_chunk(
                        document, doc_index, index, section, current, start, end, heading_line
                    )
                )
                index += 1
    return chunks


def _code_sections(document: Document) -> list[tuple[str, int, int, str]]:
    matches = list(CODE_DEF_RE.finditer(document.text))
    if not matches:
        return [(document.title, 0, len(document.text), f"# file: {document.source}")]
    sections: list[tuple[str, int, int, str]] = []
    if matches[0].start() > 0:
        preamble = document.text[: matches[0].start()].strip()
        if preamble:
            sections.append(
                (document.title, 0, matches[0].start(), f"# file: {document.source}")
            )
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(document.text)
        sections.append(
            (
                match.group(1),
                match.start(),
                end,
                f"# file: {document.source}\n# section: {match.group(1)}",
            )
        )
    return sections


def _make_structure_chunk(
    document: Document,
    doc_index: int,
    index: int,
    section: str,
    text: str,
    start: int,
    end: int,
    heading_line: str,
) -> Chunk:
    value = text.strip()
    if heading_line and not value.startswith(heading_line):
        value = f"{heading_line}\n\n{value}"
    return Chunk(
        strategy="structure",
        chunk_id=f"structure:{doc_index}:{index}",
        source=document.source,
        title=document.title,
        section=section,
        text=value,
        start=start,
        end=end,
        kind=document.kind,
        has_heading=(
            _has_heading(value)
            or (document.kind == "code" and _has_code_context(value))
        ),
    )


def _sentence_break(chunk: Chunk) -> bool:
    if chunk.kind == "code":
        return False
    value = chunk.text.rstrip()
    return bool(value) and value[-1] not in ".!?;:»)\"'"


def _function_break(chunk: Chunk) -> bool:
    if chunk.kind != "code":
        return False
    value = chunk.text.strip()
    first = next((line.strip() for line in value.splitlines() if line.strip()), "")
    if not first:
        return False
    return not first.startswith(
        ("def ", "async def ", "class ", "#", '"""', "'''", "from ", "import ")
    )


def _table_list_break(chunk: Chunk) -> bool:
    lines = [line for line in chunk.text.splitlines() if line.strip()]
    if not lines:
        return False
    has_list = any(LIST_LINE_RE.match(line) or TABLE_LINE_RE.match(line) for line in lines)
    if not has_list:
        return False
    first = lines[0]
    return bool(LIST_LINE_RE.match(first) or TABLE_LINE_RE.match(first))


def chunk_stats(chunks: list[Chunk], strategy: str) -> dict[str, Any]:
    sizes = sorted(chunk.size for chunk in chunks)
    count = len(sizes)
    reasons = {
        "sentence": [chunk for chunk in chunks if _sentence_break(chunk)],
        "function": [chunk for chunk in chunks if _function_break(chunk)],
        "table_list": [chunk for chunk in chunks if _table_list_break(chunk)],
        "contextless": [chunk for chunk in chunks if not chunk.has_heading],
    }
    examples = []
    for reason, items in reasons.items():
        for chunk in items[:2]:
            examples.append(
                {
                    "reason": reason,
                    "chunk_id": chunk.chunk_id,
                    "source": chunk.source,
                    "section": chunk.section,
                    "size": chunk.size,
                    "preview": chunk.text[:160].replace("\n", " "),
                }
            )
    return {
        "strategy": strategy,
        "chunks": count,
        "chars": sum(sizes),
        "size_min": sizes[0] if sizes else 0,
        "size_max": sizes[-1] if sizes else 0,
        "size_avg": round(sum(sizes) / count, 1) if count else 0,
        "size_median": sizes[count // 2] if count else 0,
        "sentence_breaks": len(reasons["sentence"]),
        "function_breaks": len(reasons["function"]),
        "table_list_breaks": len(reasons["table_list"]),
        "contextless": len(reasons["contextless"]),
        "examples": examples,
    }


def compare_strategies(
    documents: list[Document],
    fixed: list[Chunk],
    structure: list[Chunk],
) -> dict[str, Any]:
    fixed_stats = chunk_stats(fixed, "fixed")
    structure_stats = chunk_stats(structure, "structure")
    return {
        "documents": len(documents),
        "chars": sum(len(document.text) for document in documents),
        "strategies": {
            "fixed": fixed_stats,
            "structure": structure_stats,
        },
        "delta": {
            "chunks": structure_stats["chunks"] - fixed_stats["chunks"],
            "contextless": structure_stats["contextless"] - fixed_stats["contextless"],
            "sentence_breaks": structure_stats["sentence_breaks"] - fixed_stats["sentence_breaks"],
            "function_breaks": structure_stats["function_breaks"] - fixed_stats["function_breaks"],
            "table_list_breaks": structure_stats["table_list_breaks"] - fixed_stats["table_list_breaks"],
        },
    }


def build_chunks(
    documents: list[Document],
    fixed_size: int = 800,
    overlap: int = 100,
    structure_max: int = 1200,
) -> tuple[list[Chunk], list[Chunk], dict[str, Any]]:
    fixed = _fixed_chunks(documents, fixed_size, overlap)
    structure = _structure_chunks(documents, structure_max)
    return fixed, structure, compare_strategies(documents, fixed, structure)
