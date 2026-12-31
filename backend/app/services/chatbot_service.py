"""Retrieve evidence, generate a short answer, and fail closed before publishing."""
import logging
from collections.abc import Sequence
from time import perf_counter

from sqlalchemy.orm import Session

from app.config import settings
from app.schemas.chat import ChatMode, ChatResponse, ChatTurn, SourceReference, VerificationResult
from app.services.generator_service import GenerationError, get_generator_service
from app.services.overview_service import overview_sources
from app.services.retriever_service import RetrieverService, SearchResult
from app.services.sentence_service import ends_with_abbreviation, first_sentence
from app.services.verifier_service import get_verifier_service

logger = logging.getLogger(__name__)
NO_INFORMATION = "Dazu finde ich keine Information in meinen Portfolio-Daten."
# Said before every excerpt list, so an unverified answer is never mistaken for
# a confirmed one. The excerpts are quoted portfolio rows, not a claim that they
# answer the question.
UNVERIFIED_INTRO = ("Dafür habe ich keine geprüfte Antwort. Das kommt deiner Frage "
                    "am nächsten:")
# Presentation gate for those excerpts, measured over the 24 labelled questions
# with scripts/calibrate_excerpts.py. "Right" counts questions whose excerpt
# list contains a row labelled as answering it, "clean" those whose list
# contains nothing else. Re-measured on 2026-09-13 after the corpus was
# re-embedded from the richer row text, which moved every score:
#   floor 0.45, gap 0.07  -> right 15, clean 13, unrelated 3, nothing shown 6
#   floor 0.42, gap 0.03  -> right 18, clean 17, unrelated 3, nothing shown 3
#   floor 0.40, gap 0.03  -> right 19, clean 17, unrelated 4, nothing shown 1
# Re-checked on 2026-09-13 after the languages table was added (27 labelled
# questions): 0.40/0.03 gives right 21, clean 19, unrelated 5, nothing shown 1,
# still the best of the grid, so the values stand.
# 0.40/0.03 recovers the most questions for one more imperfect list. Keeping the
# candidates in the best row's own section is worth +2 clean lists at no cost on
# these vectors (15 -> 17); it was measured as costing recall on the previous
# ones, so it is re-checked whenever the corpus is re-embedded.
# Re-checked on 2026-12-31 for the search that returns twelve rows without MMR
# (32 labelled questions): right 28, clean 26, unrelated 4, nothing shown 0. The
# eight rows with MMR gave 27, 25, 5 and 0. In English 26, 24, 4 and 2 instead of
# 25, 24, 5 and 2. A floor of 0.36 would find two more there, but also quote rows
# for all ten questions the portfolio cannot answer instead of eight.
EXCERPT_FLOOR = 0.40
EXCERPT_GAP = 0.03
EXCERPT_LIMIT = 2
EXCERPT_CHARS = 170
# Up to this many statements read as text, more as a list.
MAX_FLOWING_STATEMENTS = 3
NO_INFORMATION_EN = "I cannot find that information in my portfolio data."
UNVERIFIED_INTRO_EN = "I do not have a verified answer. These are the closest portfolio excerpts:"
# Said while OpenAI does not answer. Both sentences above would be wrong then:
# nothing was checked, and nothing is known to be missing.
OUTAGE = "Der KI-Dienst antwortet gerade nicht. Bitte versuche es später noch einmal."
OUTAGE_INTRO = "Der KI-Dienst antwortet gerade nicht. Das kommt deiner Frage am nächsten:"
OUTAGE_EN = "The AI service is not responding right now. Please try again later."
OUTAGE_INTRO_EN = "The AI service is not responding right now. These are the closest portfolio excerpts:"


class ChatbotService:
    def __init__(self, db: Session):
        self.db = db
        self.retriever = RetrieverService(db)
        self.generator = get_generator_service()
        self.verifier = get_verifier_service()

    def process_message(self, message: str, mode: ChatMode = ChatMode.NATURAL, *, language: str = "de",
                        history: Sequence[ChatTurn] = ()) -> ChatResponse:
        start = perf_counter()
        timings = {"rewriting": 0, "retrieval": 0, "generation": 0, "verification": 0}
        # The legacy performance setting SKIP_VERIFICATION selects safe excerpts.
        generate = mode == ChatMode.NATURAL and not settings.SKIP_VERIFICATION
        question = message
        if history and generate:
            # The conversation ends here. Search, answer and check only see the question.
            question = self.generator.standalone_question(message, history, language=language)
            timings["rewriting"] = round((perf_counter() - start) * 1000)
        started = perf_counter()
        results = self._retrieve_documents(question, mode, language)
        overviews = self._overviews(language) if results and generate else []
        timings["retrieval"] = round((perf_counter() - started) * 1000)
        if not results:
            response = self._no_information(mode, language)
        elif generate:
            response = self._natural_response(question, results, overviews, timings, language)
        else:
            response = self._source_fallback(results, mode, language)
        response.metadata = {**(response.metadata or {}), "timings_ms": timings,
                             "processing_time_ms": round((perf_counter() - start) * 1000)}
        if question != message:
            response.metadata["standalone_question"] = question
        logger.info("Chat outcome=%s reason=%s timings_ms=%s", response.outcome,
                    response.metadata.get("fallback_reason"), timings)
        return response

    def _overviews(self, language="de"):
        return overview_sources(self.db, language)

    def _retrieve_documents(self, message, mode, language="de"):
        # Preserve recall but never fill an empty search with unrelated recent rows.
        natural = mode == ChatMode.NATURAL
        words = len(message.split())
        base = 0.3 if mode == ChatMode.LISTEN else 0.35
        threshold = 0.15 if words <= 3 else max(0.2, base - 0.1) if words <= 6 else base
        # The model needs every row about the topic. MMR replaced the second one with
        # something unrelated, which only makes a short list of excerpts more readable.
        results = self.retriever.search(query=message, limit=12 if natural else 5,
                                        similarity_threshold=threshold, use_mmr=not natural, language=language)
        if not results:
            return []
        top = max(result.similarity for result in results)
        return [result for result in results if top - result.similarity <= 0.25]

    def _natural_response(self, message, results, overviews, timings, language="de"):
        # The overviews were not found, so only the results are ever quoted as excerpts.
        evidence = [*results, *overviews]
        started = perf_counter()
        try:
            generated = self.generator.generate_response(message, evidence, language=language)
        except GenerationError as error:
            # Expected, and already logged by the generator.
            return self._source_fallback(results, ChatMode.NATURAL, language, error.reason)
        except Exception:
            logger.exception("Unexpected generator error; using source excerpts")
            return self._source_fallback(results, ChatMode.NATURAL, language, "generator_error")
        finally:
            timings["generation"] = round((perf_counter() - started) * 1000)

        if generated.get("found") is False:
            return self._no_information(ChatMode.NATURAL, language)
        statements = generated.get("statements")
        if not statements:
            return self._source_fallback(results, ChatMode.NATURAL, language, "invalid_answer")

        threshold = settings.VERIFICATION_THRESHOLD_EN if language == "en" else settings.VERIFICATION_THRESHOLD
        started = perf_counter()
        try:
            checked = self.verifier.verify_statements(statements, evidence, threshold=threshold, language=language,
                                                      question=message)
        except Exception:
            logger.exception("Verification unavailable; using source excerpts")
            return self._source_fallback(results, ChatMode.NATURAL, language, "verifier_error")
        finally:
            timings["verification"] = round((perf_counter() - started) * 1000)
        # The first statement answers the question, the others only add to it. One of
        # them without support is left out. If it is the first, only a computed
        # sentence can take its place, because it needs none before it.
        opening = next((place for place, detail in enumerate(checked.details) if detail.get("is_verified")
                        and (place == 0 or evidence[detail["sources"][0] - 1].listing)), None)
        if opening is None:
            return self._source_fallback(results, ChatMode.NATURAL, language, "rejected")

        supported = [detail for detail in checked.details[opening:] if detail["is_verified"]]
        confidence = min(detail["similarity"] for detail in supported)
        texts, cited = self._renumber(supported, evidence)
        return ChatResponse(answer=self._compose(texts, language), outcome="answered", mode=ChatMode.NATURAL,
                            sources=self._sources(cited),
                            confidence=confidence,
                            verification=VerificationResult(is_verified=True, confidence=confidence, threshold=threshold),
                            metadata={"model": generated.get("model"), "tokens_used": generated.get("tokens_used"),
                                      "results_count": len(results),
                                      "statements_dropped": len(statements) - len(supported)})

    @staticmethod
    def _renumber(supported, evidence) -> tuple[list[tuple[str, list[int]]], list[SearchResult]]:
        """The texts with the numbers of their sources, and these sources, counted from 1.

        The model could cite more than thirty documents, the visitor sees the few it
        did cite. All lists of an overview are one source, and two statements that
        say the same become one with the sources of both.
        """
        def entry(number: int) -> tuple[str, str]:
            return evidence[number - 1].table, evidence[number - 1].slug

        cited = {entry(number): evidence[number - 1] for detail in supported for number in detail["sources"]}
        place = {key: number for number, key in enumerate(cited, 1)}
        texts: dict[str, set[int]] = {}
        for detail in supported:
            texts.setdefault(detail["sentence"], set()).update(place[entry(number)] for number in detail["sources"])
        return [(text, sorted(numbers)) for text, numbers in texts.items()], list(cited.values())

    @staticmethod
    def _compose(statements, language) -> str:
        """The visible text: every statement ends with the numbers of its sources."""
        parts = []
        for text, numbers in statements:
            if not ends_with_abbreviation(text, language):
                text = text.rstrip(" .!?")
            parts.append(f"{text} {''.join(f'[{number}]' for number in numbers)}.")
        if len(parts) > MAX_FLOWING_STATEMENTS:
            return "\n".join(f"• {part}" for part in parts)
        return " ".join(parts)

    def _source_fallback(self, results, mode, language="de", reason=None):
        """Quote the closest rows. `reason` says why there is no answer; it is None
        where excerpts are the intended result (listen mode, SKIP_VERIFICATION)."""
        # Related entries are never presented as confirmation of the question's premise.
        relevant = self._excerpt_candidates(results, language)
        outage = reason == "llm_unavailable"
        if relevant:
            excerpts = []
            for index, result in enumerate(relevant, 1):
                summary = first_sentence(result.content or "", max_chars=EXCERPT_CHARS, language=language)
                excerpts.append(f"• {result.title}: {summary} [{index}]" if summary
                                else f"• {result.title} [{index}]")
            intro = ((OUTAGE_INTRO_EN if outage else UNVERIFIED_INTRO_EN) if language == "en"
                     else (OUTAGE_INTRO if outage else UNVERIFIED_INTRO))
            response = ChatResponse(answer=f"{intro}\n" + "\n".join(excerpts),
                                    outcome="source_fallback", sources=self._sources(relevant), mode=mode,
                                    confidence=0.0, verification=None, metadata={"results_count": len(results)})
        else:
            response = self._no_information(mode, language)
            if outage:
                response.answer = OUTAGE_EN if language == "en" else OUTAGE
        if reason:
            response.metadata["fallback_reason"] = reason
        return response

    @staticmethod
    def _excerpt_candidates(results, language="de"):
        """The few rows worth quoting: strong enough, close to the best one, and
        from the same section, so a job is never listed beside a hobby.

        Rows from a section the question did not ask about are dropped first. A
        damped row can still outscore everything else ("Heim Netzwerk" scores
        0.519 for "Kann er Docker?"), and quoting it answers with the wrong part
        of the portfolio. It remains available to the model as evidence.
        """
        ranked = sorted((result for result in results if not result.off_topic),
                        key=lambda result: result.similarity, reverse=True)
        if not ranked:
            return []
        best = ranked[0]
        return [result for result in ranked
                if result.similarity >= (settings.EXCERPT_FLOOR_EN if language == "en" else EXCERPT_FLOOR)
                and best.similarity - result.similarity <= (settings.EXCERPT_GAP_EN if language == "en" else EXCERPT_GAP)
                and result.table == best.table][:EXCERPT_LIMIT]

    @staticmethod
    def _no_information(mode, language="de"):
        return ChatResponse(answer=NO_INFORMATION_EN if language == "en" else NO_INFORMATION, outcome="no_information", sources=[], mode=mode,
                            confidence=0.0, verification=None, metadata={"results_count": 0})

    @staticmethod
    def _sources(results):
        return [SourceReference(index=i, title=r.title, table=r.table, slug=r.slug,
                                section=r.section, anchor=r.anchor, similarity=r.similarity)
                for i, r in enumerate(results, 1)]


def get_chatbot_service(db):
    return ChatbotService(db)
