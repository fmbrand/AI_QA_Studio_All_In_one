"""Check model citations against the real source text.

Every AI task sends its sources as `<source id="...">` blocks: document passages, requirements, design
components or gaps. A citation is kept only if it names a source that was actually sent and its quote
really appears in that source (ignoring whitespace and case). An item with no surviving citation is
discarded: the platform never stores an AI claim it cannot point back to.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

MIN_QUOTE_CHARS = 8


class _Citation(Protocol):
    source_id: str
    quote: str


class _Cited(Protocol):
    @property
    def citations(self) -> Sequence[_Citation]: ...


T = TypeVar("T", bound=_Cited)


@dataclass(frozen=True)
class Source:
    """One block sent to the model. `ref` is what gets stored when the item cites it.

    `char_start` is set for document passages: the quote's offsets are then stored relative to the
    document's extracted text, so the UI can point at the exact characters."""

    source_id: str
    text: str
    ref: dict[str, Any]
    char_start: int | None = None


@dataclass
class Grounded[T]:
    item: T
    source_refs: list[dict[str, Any]]


@dataclass
class GroundingReport[T]:
    kept: list[Grounded[T]] = field(default_factory=list)
    discarded_uncited: int = 0
    dropped_citations: int = 0


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def locate(quote: str, text: str) -> tuple[int, int] | None:
    """Character span of quote inside text, tolerant to whitespace and case differences."""
    exact = text.find(quote)
    if exact != -1:
        return exact, exact + len(quote)
    words = re.findall(r"\S+", quote)
    if not words:
        return None
    match = re.search(r"\s+".join(re.escape(w) for w in words), text, flags=re.IGNORECASE)
    return (match.start(), match.end()) if match else None


def check_citations(citations: Sequence[_Citation], sources: dict[str, Source]) -> tuple[list[dict[str, Any]], int]:
    """Return (refs for the citations that hold, number dropped)."""
    refs: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    dropped = 0
    for citation in citations:
        source = sources.get(citation.source_id.strip())
        quote = citation.quote.strip()
        span = locate(quote, source.text) if source and len(_normalise(quote)) >= MIN_QUOTE_CHARS else None
        if source is None or span is None:
            dropped += 1
            continue
        if (source.source_id, span[0]) in seen:
            continue
        seen.add((source.source_id, span[0]))
        ref = {**source.ref, "quote": source.text[span[0] : span[1]]}
        if source.char_start is not None:
            ref["char_start"], ref["char_end"] = source.char_start + span[0], source.char_start + span[1]
        refs.append(ref)
    return refs, dropped


def ground(items: Sequence[T], sources: dict[str, Source]) -> GroundingReport[T]:
    report: GroundingReport[T] = GroundingReport()
    for item in items:
        refs, dropped = check_citations(item.citations, sources)
        report.dropped_citations += dropped
        if refs:
            report.kept.append(Grounded(item=item, source_refs=refs))
        else:
            report.discarded_uncited += 1
    return report


def chunk_source(source_id: str, chunk: Any, document_title: str) -> Source:
    """A document passage (a context_chunks row) as a citable source."""
    return Source(
        source_id,
        chunk.content,
        {"type": "document", "document_id": str(chunk.document_id),
         "document_version_id": str(chunk.document_version_id), "document_title": document_title,
         "chunk_id": str(chunk.id), "page": chunk.page, "sheet": chunk.sheet},
        char_start=chunk.char_start,
    )  # fmt: skip
