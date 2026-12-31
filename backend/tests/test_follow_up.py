"""Questions that only make sense after the ones before them."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import openai
import pytest
from app.config import settings
from app.schemas.chat import MAX_MESSAGE_CHARS, ChatMode, ChatRequest, ChatTurn
from app.services import generator_service
from app.services.chatbot_service import ChatbotService
from app.services.generator_service import Statement
from app.services.retriever_service import SearchResult
from app.services.verifier_service import VerificationResult
from pydantic import ValidationError

FOLLOW_UP = "Und was hat er dort gemacht?"
STANDALONE = "Was hat Luca bei Novartis gemacht?"
HISTORY = [ChatTurn(role="user", content="Wo hat Luca seine Lehre gemacht?"),
           ChatTurn(role="assistant", content="Luca machte seine Lehre bei Novartis [1]. Sie dauerte vier Jahre [1, 2].")]


def turn(role="user", content="Was ist Paxi?"):
    return {"role": role, "content": content}


@pytest.mark.parametrize("history", [
    [turn()] * 5,
    [turn(role="system")],
    [turn(content="")],
    [turn(content="x" * (MAX_MESSAGE_CHARS + 1))],
], ids=["too-many", "unknown-role", "empty", "too-long"])
def test_a_history_is_two_short_exchanges_at_most(history):
    with pytest.raises(ValidationError):
        ChatRequest(message=FOLLOW_UP, history=history)


def test_the_history_is_optional():
    assert ChatRequest(message=STANDALONE).history == []
    assert len(ChatRequest(message=FOLLOW_UP, history=[turn(), turn("assistant")] * 2).history) == 4


@pytest.fixture
def chatbot():
    service = ChatbotService.__new__(ChatbotService)
    service.retriever, service.generator, service.verifier = Mock(), Mock(), Mock()
    service._retrieve_documents = Mock(return_value=[
        SearchResult(1, "work_experiences", "Lehre", "Luca automatisierte die Indexierung.", "lehre", "experience",
                     "lehre", 0.8, {})])
    service._overviews = Mock(return_value=[])
    service.generator.standalone_question.return_value = STANDALONE
    service.generator.generate_response.return_value = {
        "statements": [Statement(text="Luca automatisierte die Indexierung.", sources=[1])], "model": "test"}
    service.verifier.verify_statements.return_value = VerificationResult(
        True, 0.8, [{"sentence": "Luca automatisierte die Indexierung.", "is_verified": True, "similarity": 0.8,
                     "sources": [1]}])
    return service


def test_every_step_works_with_the_question_written_out(chatbot):
    result = chatbot.process_message(FOLLOW_UP, history=HISTORY)
    assert result.outcome == "answered"
    assert chatbot.generator.standalone_question.call_args.args == (FOLLOW_UP, HISTORY)
    assert chatbot._retrieve_documents.call_args.args[0] == STANDALONE
    assert chatbot.generator.generate_response.call_args.args[0] == STANDALONE
    assert chatbot.verifier.verify_statements.call_args.kwargs["question"] == STANDALONE
    assert result.metadata["standalone_question"] == STANDALONE


def test_an_earlier_answer_is_no_evidence(chatbot):
    """It may be wrong, and the browser could have sent anything."""
    chatbot.process_message(FOLLOW_UP, history=[*HISTORY, ChatTurn(role="assistant", content="Luca ist Arzt.")])
    for step in (chatbot._retrieve_documents, chatbot.generator.generate_response, chatbot.verifier.verify_statements):
        assert "Arzt" not in repr(step.call_args) and "vier Jahre" not in repr(step.call_args)


def test_a_first_question_costs_no_extra_request(chatbot):
    result = chatbot.process_message(STANDALONE)
    chatbot.generator.standalone_question.assert_not_called()
    assert "standalone_question" not in result.metadata


def test_an_unchanged_question_is_not_reported(chatbot):
    assert "standalone_question" not in chatbot.process_message(STANDALONE, history=HISTORY).metadata


def test_a_search_without_the_model_does_not_ask_it_either(chatbot, monkeypatch):
    chatbot.process_message(FOLLOW_UP, ChatMode.LISTEN, history=HISTORY)
    monkeypatch.setattr(settings, "SKIP_VERIFICATION", True)
    chatbot.process_message(FOLLOW_UP, history=HISTORY)
    chatbot.generator.standalone_question.assert_not_called()


def written_out(question, status="completed"):
    return SimpleNamespace(status=status, output_parsed=question and SimpleNamespace(question=question))


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    client.responses.parse.return_value = written_out(STANDALONE)
    monkeypatch.setattr(generator_service, "OpenAI", Mock(return_value=client))
    return client


@pytest.fixture
def generator(client):
    return generator_service.GeneratorService()


def test_the_model_sees_the_conversation_and_the_question(client, generator):
    assert generator.standalone_question(FOLLOW_UP, HISTORY) == STANDALONE
    request = client.responses.parse.call_args.kwargs
    assert request["text_format"] is generator_service.StandaloneQuestion
    assert request["input"].index("seine Lehre bei Novartis.") < request["input"].index(FOLLOW_UP)
    # The numbers belong to the sources of an earlier answer.
    assert "[1" not in request["input"]


def test_the_question_is_written_out_with_the_settings_of_the_answer(client, generator):
    """The health check asks for an answer, so it covers these parameters as well."""
    client.responses.parse.side_effect = [written_out(STANDALONE), SimpleNamespace(
        status="completed", usage=None, output_parsed=SimpleNamespace(found=False, statements=[]))]
    generator.standalone_question(FOLLOW_UP, HISTORY)
    generator.generate_response(STANDALONE, [SearchResult(1, "skills", "Python", "Python", "p", "skills", "p", 1, {})])
    rewriting, answering = (call.kwargs for call in client.responses.parse.call_args_list)
    own = {"instructions", "input", "text_format", "timeout"}
    assert {k: v for k, v in rewriting.items() if k not in own} == {k: v for k, v in answering.items() if k not in own}
    assert rewriting["store"] is False


def test_both_requests_fit_into_the_time_of_the_proxy(client, generator):
    """frontend/app/api/chat/route.ts gives up after 30 s. Search and check need some as well."""
    generator.standalone_question(FOLLOW_UP, HISTORY)
    assert client.responses.parse.call_args.kwargs["timeout"] + settings.OPENAI_TIMEOUT_SECONDS <= 25


@pytest.mark.parametrize("failure", [
    openai.APITimeoutError(request=httpx.Request("POST", "https://api.openai.com/v1/responses")),
    AttributeError("private provider page"),
    written_out(None),
    written_out(STANDALONE, status="incomplete"),
    written_out("  "),
    written_out("x" * (MAX_MESSAGE_CHARS + 1)),
], ids=["timeout", "html", "nothing", "cut-off", "blank", "too-long"])
def test_the_question_stays_as_it_is_if_writing_it_out_fails(client, generator, caplog, failure):
    client.responses.parse.side_effect = [failure]
    with caplog.at_level(logging.DEBUG):
        assert generator.standalone_question(FOLLOW_UP, HISTORY) == FOLLOW_UP
    assert client.responses.parse.call_count == 1
    assert "private provider page" not in caplog.text


@pytest.mark.parametrize("language,rule", [("de", "Beantworte sie nicht"), ("en", "Do not answer it")])
def test_the_model_is_told_to_write_a_question_not_an_answer(client, generator, language, rule):
    generator.standalone_question(FOLLOW_UP, HISTORY, language=language)
    assert rule in client.responses.parse.call_args.kwargs["instructions"]
