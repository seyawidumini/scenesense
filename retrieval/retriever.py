"""Lexical BM25 retrieval for boundary-authorized character memories."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cases.boundaries import KnowledgeBoundaryService
    from cases.schemas import CaseDefinition, EventDefinition, EvidenceDefinition


class MemorySourceType(str, Enum):
    EVENT = "event"
    EVIDENCE = "evidence"


@dataclass(frozen=True)
class AuthorizedMemoryDocument:
    """A single boundary-authorized memory document indexed for retrieval."""

    doc_id: str
    character_id: str
    source_type: MemorySourceType
    source_ref_id: str
    content: str
    in_world_time: str | None = None
    location: str | None = None


@dataclass(frozen=True)
class RetrievalResult:
    """Ranked retrieval result with score and traceable document metadata."""

    doc_id: str
    character_id: str
    source_type: MemorySourceType
    source_ref_id: str
    content: str
    score: float
    in_world_time: str | None = None
    location: str | None = None


def tokenize(text: str) -> list[str]:
    """Simple alphanumeric tokenization and lowercase normalization."""
    return re.findall(r"\b[a-z0-9]+\b", text.lower())


class BM25Retriever:
    """Deterministic, lightweight BM25 lexical retriever for boundary-filtered documents.

    Note on limitations: BM25 matches lexical terms and exact keyword frequencies.
    It does not capture semantic paraphrases or neural embedding similarities.
    """

    def __init__(
        self,
        documents: list[AuthorizedMemoryDocument],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.documents = documents
        self.doc_len = [len(tokenize(doc.content)) for doc in documents]
        self.avg_doc_len = sum(self.doc_len) / len(self.doc_len) if self.doc_len else 0.0
        self.corpus_size = len(documents)

        # Inverted index: term -> list of (doc_index, term_frequency)
        self.inverted_index: dict[str, list[tuple[int, int]]] = {}
        self.doc_frequencies: dict[str, int] = {}
        self._build_index()

    def _build_index(self) -> None:
        for idx, doc in enumerate(self.documents):
            tokens = tokenize(doc.content)
            tf_map: dict[str, int] = {}
            for t in tokens:
                tf_map[t] = tf_map.get(t, 0) + 1

            for term, count in tf_map.items():
                if term not in self.inverted_index:
                    self.inverted_index[term] = []
                    self.doc_frequencies[term] = 0
                self.inverted_index[term].append((idx, count))
                self.doc_frequencies[term] += 1

    def _idf(self, term: str) -> float:
        n = self.doc_frequencies.get(term, 0)
        # Standard Lucene/BM25 IDF with smoothing
        return math.log(1.0 + (self.corpus_size - n + 0.5) / (n + 0.5))

    def retrieve(self, query: str, top_k: int = 3) -> list[RetrievalResult]:
        """Rank documents for query and return top_k results.

        Stable tie-breaking order by score descending, then doc_id ascending.
        Returns empty list if query is empty or corpus is empty.
        """
        if not self.documents or not query.strip():
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        scores = [0.0] * self.corpus_size

        for term in query_tokens:
            if term not in self.inverted_index:
                continue
            idf = self._idf(term)
            for doc_idx, tf in self.inverted_index[term]:
                dl = self.doc_len[doc_idx]
                numerator = tf * (self.k1 + 1.0)
                denominator = tf + self.k1 * (1.0 - self.b + self.b * (dl / self.avg_doc_len if self.avg_doc_len else 1.0))
                scores[doc_idx] += idf * (numerator / denominator)

        ranked = []
        for idx, score in enumerate(scores):
            if score > 0.0:
                doc = self.documents[idx]
                ranked.append(
                    RetrievalResult(
                        doc_id=doc.doc_id,
                        character_id=doc.character_id,
                        source_type=doc.source_type,
                        source_ref_id=doc.source_ref_id,
                        content=doc.content,
                        score=round(score, 4),
                        in_world_time=doc.in_world_time,
                        location=doc.location,
                    )
                )

        # Sort: score DESC, doc_id ASC (deterministic tie-breaking)
        ranked.sort(key=lambda r: (-r.score, r.doc_id))
        return ranked[:top_k]


class KnowledgeRetriever:
    """Enforces authorization before retrieval by compiling character-specific corpora."""

    def __init__(self, case: CaseDefinition, boundary: KnowledgeBoundaryService) -> None:
        self.case = case
        self.boundary = boundary

    def build_character_corpus(
        self,
        character_id: str,
        confronted_evidence_ids: set[str] | None = None,
    ) -> list[AuthorizedMemoryDocument]:
        """Compile strictly authorized memory documents for the character.

        Includes:
        1. Events witnessed or participated in by the character.
        2. Evidence pieces known to the character.
        3. Currently confronted player evidence (presented across the table).
        """
        known_events: list[EventDefinition] = self.boundary.get_character_events(character_id)
        known_evidence: list[EvidenceDefinition] = self.boundary.get_character_evidence(character_id)
        confronted = confronted_evidence_ids or set()

        corpus: list[AuthorizedMemoryDocument] = []

        # 1. Events
        for e in sorted(known_events, key=lambda x: x.chronological_order):
            content = f"At {e.in_world_time} ({e.location}): {e.action}"
            corpus.append(
                AuthorizedMemoryDocument(
                    doc_id=f"mem_evt_{e.event_id}",
                    character_id=character_id,
                    source_type=MemorySourceType.EVENT,
                    source_ref_id=e.event_id,
                    content=content,
                    in_world_time=e.in_world_time,
                    location=e.location,
                )
            )

        # 2. Known Evidence
        for ev in sorted(known_evidence, key=lambda x: x.evidence_id):
            content = f"Evidence [{ev.title}]: {ev.description}"
            corpus.append(
                AuthorizedMemoryDocument(
                    doc_id=f"mem_ev_{ev.evidence_id}",
                    character_id=character_id,
                    source_type=MemorySourceType.EVIDENCE,
                    source_ref_id=ev.evidence_id,
                    content=content,
                    location=ev.source_location,
                )
            )

        # 3. Confronted Evidence (if legally discovered by player and presented)
        for ev_id in sorted(confronted):
            # Check if evidence exists in case definition
            ev_obj = next((ev for ev in self.case.evidence if ev.evidence_id == ev_id), None)
            if ev_obj and ev_obj not in known_evidence:
                content = f"Presented Evidence [{ev_obj.title}]: {ev_obj.description}"
                corpus.append(
                    AuthorizedMemoryDocument(
                        doc_id=f"mem_confronted_{ev_obj.evidence_id}",
                        character_id=character_id,
                        source_type=MemorySourceType.EVIDENCE,
                        source_ref_id=ev_obj.evidence_id,
                        content=content,
                        location=ev_obj.source_location,
                    )
                )

        return corpus

    def retrieve(
        self,
        character_id: str,
        query: str,
        confronted_evidence_ids: set[str] | None = None,
        top_k: int = 3,
    ) -> list[RetrievalResult]:
        """Authorize first, then rank. Guarantees unauthorized events are never in scope."""
        corpus = self.build_character_corpus(character_id, confronted_evidence_ids)
        if not corpus:
            return []
        retriever = BM25Retriever(corpus)
        return retriever.retrieve(query, top_k=top_k)
