"""Checks every generated sentence against the portfolio rows it cites.

A sentence is supported when one cited row does not contradict its words and
figures (claim_rules) and makes a statement that is close enough to it
(embeddings). This is a conservative check, not a proof of factual truth.
"""
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.config import settings
from app.services.claim_rules import (
    ADDRESS,
    LEVEL,
    STEM_LENGTH,
    WORD,
    WORKED_ALONE,
    Corpus,
    agrees,
    contradiction,
    figures,
    own_words,
    shares_a_figure,
    talks_about_state,
)
from app.services.document_service import (
    NAMED_TABLES,
    TITLE_FIELDS,
    document_fields,
    document_passages,
)
from app.services.embedding_service import get_embedding_service
from app.services.generator_service import Statement
from app.services.query_service import (
    cached_corpus_entities,
    cached_corpus_vocabulary,
    cached_subject_names,
)
from app.services.retriever_service import SearchResult
from app.services.sentence_service import continues_sentence, split_sentences

logger = logging.getLogger(__name__)

CITATION = re.compile(r"\[(\d+)\]")
# Words that only connect the owner with a skill or a project. "Luca nutzt Python"
# says nothing beyond the name of that row, "Luca unterrichtet Python" does.
CONNECTING_WORDS = frozenset("""
kennt kennen nutzt nutzte verwendet verwendete setzt setzte eingesetzt arbeitet arbeitete gearbeitet beherrscht
umgehen programmieren programmiert programmierte entwickelt entwickelte gebaut baute erstellt erstellte gemacht machte
umgesetzt erhalten erhielt bestanden absolviert absolvierte abgeschlossen ausgezeichnet eingestuft verfügt besitzt
bringt kommt spricht nahm teilgenommen beteiligt tätig zuständig bietet umfasst enthält basiert dient gilt stammt
befindet heisst lautet zählt gehört gehören ermöglicht erreichbar finden begann begonnen startete dauert dauerte läuft
erfahrung erfahrungen kenntnis kenntnisse fähigkeit fähigkeiten projekt projekte projekten einsatz jahr jahre jahren
technologie sprache programmiersprache werkzeug
knows know familiar uses used works worked working experienced program programming skilled develop developed built build
made created obtained received completed passed named holds speaks speak rated listed began started took part joined
participated lasted runs called serves served offers provides based include includes contains covers handles handled
find found reached available belongs experience knowledge skill skills project projects year years technology language
tool
""".split())


class VerificationResult:
    def __init__(self, is_verified: bool, confidence: float, details: list[dict[str, Any]]):
        self.is_verified = is_verified
        self.confidence = confidence
        self.details = details

    def to_dict(self):
        return vars(self)


@dataclass
class _Check:
    """One sentence against one row: what to compare, or why there is nothing to compare."""
    row: int
    reason: str = ""
    claim: str = ""
    passages: list[str] = field(default_factory=list)
    similarity: float = 0.0


class VerifierService:
    def __init__(self):
        self.embedding_service = get_embedding_service()
        self.verification_threshold = settings.VERIFICATION_THRESHOLD

    def verify_statements(self, statements: Sequence[Statement], sources: list[SearchResult], *,
                          threshold: float | None = None, language: str = "de") -> VerificationResult:
        """Check each statement on its own. `details` keeps their order.

        Every sentence of a statement needs a cited row that supports it alone.
        `sources` of a detail lists the rows that do, by their number.
        """
        threshold = self.verification_threshold if threshold is None else threshold
        evidence = [source.evidence_text() for source in sources]
        if not statements or not sources:
            return VerificationResult(False, 0.0, [{"error": "Missing answer or sources"}])
        if any(not text.strip() for text in evidence):
            return VerificationResult(False, 0.0, [{"error": "Missing evidence text"}])
        corpus = Corpus(cached_subject_names(), cached_corpus_entities(), cached_corpus_vocabulary())
        checks = [[[self._prepare(sentence.strip(" .!?"), row, sources[row - 1].table, evidence[row - 1], corpus, language)
                    for row in statement.sources]
                   for sentence in split_sentences(statement.text, language)]
                  for statement in statements]
        self._compare([check for sentences in checks for rows in sentences for check in rows if check.passages])
        details = []
        for number, (statement, sentences) in enumerate(zip(statements, checks), 1):
            detail = self._judge(statement, sentences, threshold)
            details.append(detail)
            if not detail["is_verified"]:
                logger.info("Statement %d of %d is not supported: %s (similarity %.2f)",
                            number, len(statements), detail["reason"], detail["similarity"])
        return VerificationResult(all(detail["is_verified"] for detail in details),
                                  min(detail["similarity"] for detail in details), details)

    def verify_response(self, response: str, sources: list[SearchResult], *, threshold: float | None = None,
                        language: str = "de") -> VerificationResult:
        """The same check for a text with [N] citations, one per sentence."""
        if not response or not sources:
            return VerificationResult(False, 0.0, [{"error": "Missing answer or sources"}])
        statements = []
        for sentence in split_sentences(response, language):
            rows = [int(number) for number in CITATION.findall(sentence)]
            claim = CITATION.sub("", sentence).strip(" .!?•*-\t")
            if not rows or not claim or any(row < 1 or row > len(sources) for row in rows) or "[" in claim or "]" in claim:
                return VerificationResult(False, 0.0, [{"error": "Invalid or missing citation"}])
            statements.append(Statement(text=claim, sources=rows))
        return self.verify_statements(statements, sources, threshold=threshold, language=language)

    @staticmethod
    def _prepare(claim: str, row: int, table: str, document: str, corpus: Corpus, language: str) -> _Check:
        reason = contradiction(claim, table, document, corpus, language)
        if reason:
            return _Check(row, reason)
        aspects = _aspects(claim)
        shared = set(corpus.names)
        # A project or a skill is called by its name in most claims about it. That
        # name is no evidence, and it would make a false claim look close.
        if table in NAMED_TABLES:
            title = document_fields(document).get(TITLE_FIELDS.get(table, "name"), "")
            title_words = [word.casefold() for word in WORD.findall(title)]
            if aspects or _says_more_than(title_words, claim, corpus):
                shared |= {word + ending for word in title_words if len(word) > 2 for ending in ("", "s")}
            else:
                aspects = aspects | {"name"}
        passages = _evidence_for(claim, table, document, aspects, language)
        return _Check(row, "" if passages else "no passage", _without(claim, shared), passages)

    def _compare(self, checks: list[_Check]) -> None:
        """The closest passage decides. One batch per side, row texts come from the cache."""
        if not checks:
            return
        claims = list(dict.fromkeys(check.claim for check in checks))
        passages = list(dict.fromkeys(text for check in checks for text in check.passages))
        claim_vectors = dict(zip(claims, map(_unit, self.embedding_service.generate_embeddings(claims)), strict=True))
        passage_vectors = dict(zip(passages, map(_unit, self.embedding_service.embed_documents(passages)), strict=True))
        for check in checks:
            closest = max(float(claim_vectors[check.claim] @ passage_vectors[text]) for text in check.passages)
            check.similarity = max(0.0, min(1.0, closest))

    @staticmethod
    def _judge(statement: Statement, sentences: list[list[_Check]], threshold: float) -> dict[str, Any]:
        supporting = [[check.row for check in rows if check.passages and check.similarity >= threshold]
                      for rows in sentences]
        is_verified = bool(supporting) and all(supporting)
        best = [max(rows, key=lambda check: check.similarity) for rows in sentences if rows]
        weakest = min(best, key=lambda check: check.similarity, default=_Check(0, "no source"))
        return {"sentence": statement.text, "similarity": weakest.similarity, "is_verified": is_verified,
                "sources": sorted({row for rows in supporting for row in rows}) if is_verified else [],
                "reason": "" if is_verified else weakest.reason or "similarity"}

    # Shared with the excerpt fallback, see sentence_service. Kept as methods
    # because tests use them.
    _continues_sentence = staticmethod(continues_sentence)
    _split_into_sentences = staticmethod(split_sentences)


def _aspects(claim: str) -> frozenset[str]:
    """What the claim is about, in the terms of Passage."""
    return frozenset(kind for kind, applies in {
        "figure": figures(claim), "address": ADDRESS.search(claim), "level": LEVEL.search(claim),
        "state": talks_about_state(claim), "alone": WORKED_ALONE.search(claim)}.items() if applies)


def _says_more_than(title_words: list[str], claim: str, corpus: Corpus) -> bool:
    stems = {word[:STEM_LENGTH] for word in title_words}
    return any(word[:STEM_LENGTH] not in stems and word not in CONNECTING_WORDS for word in own_words(claim, corpus))


def _evidence_for(claim: str, table: str, document: str, aspects: frozenset[str], language: str) -> list[str]:
    """The passages of a row that can support this claim, see Passage for the kinds."""
    said = {word.casefold() for word in WORD.findall(claim)}
    technologies, texts = [], []
    for kind, text in document_passages(table, document, language):
        if kind == "technology":
            if any(word.casefold() in said for word in WORD.findall(text)):
                technologies.append(text)
        elif kind == "statement" or kind in aspects or kind == "address" and text.casefold() in claim.casefold():
            # "läuft noch" and "nicht abgeschlossen" are the same state, the rule has compared them.
            if kind == "state" or agrees(claim, text):
                texts.append(text)
    if technologies and agrees(claim, ""):
        texts.append(", ".join(technologies))
    return [text for text in texts if shares_a_figure(claim, text)] if "figure" in aspects else texts


def _without(text: str, words: set[str]) -> str:
    if not words:
        return text
    pattern = "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))
    shorter = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", " ", text, flags=re.IGNORECASE)
    return " ".join(shorter.split()).strip(" -–,.") or text


def _unit(vector: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(vector)
    return vector / length if length else vector


_verifier_service = None


def get_verifier_service():
    global _verifier_service
    if _verifier_service is None:
        _verifier_service = VerifierService()
    return _verifier_service
