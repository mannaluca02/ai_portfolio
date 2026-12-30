import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import openai
import pytest
from pydantic import ValidationError

from app.config import settings
from app.services import generator_service
from app.services.generator_service import GenerationError, PortfolioAnswer
from app.services.retriever_service import SearchResult

# OpenAI stops serving these on 14 January 2027 or has already stopped. A default
# pointing at one of them turns every answer into a fallback.
RETIRED_MODELS = {"gpt-3.5-turbo", "gpt-4o-mini", "gpt-4.1-mini", "gpt-5-mini", "gpt-5-nano"}
REQUEST = httpx.Request("POST", "https://api.openai.com/v1/responses")


def source(number=1, name="Python"):
    return SearchResult(number, 'skills', name, f'Luca nutzt {name}.', name.lower(), 'skills', name.lower(), .8, {})


def reply(*statements, found=True, status="completed"):
    """A parsed Responses API answer with (text, sources) statements."""
    return SimpleNamespace(
        status=status, usage=SimpleNamespace(total_tokens=32),
        output_parsed=PortfolioAnswer(found=found, statements=[
            {"text": text, "sources": sources} for text, sources in statements]))


def malformed():
    """What the SDK raises when the model returns something that is not the schema."""
    with pytest.raises(ValidationError) as error:
        PortfolioAnswer.model_validate_json("working notes, not JSON")
    return error.value


def status_error(kind, code, message="private provider message"):
    return kind(message, response=httpx.Response(code, request=REQUEST), body=None)


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    monkeypatch.setattr(generator_service, "OpenAI", Mock(return_value=client))
    return client


@pytest.fixture
def generator(client):
    return generator_service.GeneratorService()


def test_default_model_is_still_served():
    assert settings.OPENAI_MODEL not in RETIRED_MODELS


def test_natural_mode_limits_allow_a_real_visitor_session():
    assert settings.RATE_LIMIT_NATURAL_DAILY >= 50
    assert settings.RATE_LIMIT_NATURAL_MONTHLY >= 400


def test_both_attempts_share_one_time_budget(client, generator):
    """frontend/app/api/chat/route.ts gives up after 30 s, search and check included."""
    per_attempt = generator_service.OpenAI.call_args.kwargs['timeout']
    assert per_attempt * generator_service.MAX_ATTEMPTS == settings.OPENAI_TIMEOUT_SECONDS <= 20


def test_request_uses_only_parameters_the_model_accepts(client, generator):
    client.responses.parse.return_value = reply(("Luca nutzt Python.", [1]))
    evidence = source()
    result = generator.generate_response('Python?', [evidence])
    options = generator_service.OpenAI.call_args.kwargs
    assert options['api_key'] == settings.OPENAI_API_KEY and options['max_retries'] == 0
    request = client.responses.parse.call_args.kwargs
    assert request['model'] == settings.OPENAI_MODEL
    assert request['max_output_tokens'] == settings.OPENAI_MAX_TOKENS
    assert request['text_format'] is PortfolioAnswer
    assert request['reasoning'] == {'effort': 'none'}
    # The Responses API keeps every answer for 30 days unless told otherwise.
    assert request['store'] is False
    assert evidence.evidence_text() in request['input'] and 'Python?' in request['input']
    # Rejected or answered with a server error by gpt-6-luna.
    assert not {'max_tokens', 'frequency_penalty', 'presence_penalty'} & set(request)
    assert result['finish_reason'] == 'stop'
    assert result['sources'][0]['index'] == 1
    assert result['tokens_used'] == 32


def test_the_installed_sdk_builds_and_parses_this_request(monkeypatch):
    """The other tests replace the SDK, this one only the network. A parameter the
    installed version does not know, or a schema it cannot build, fails here."""
    sent = {}

    def openai_server(request):
        sent.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "status": "completed",
            "model": settings.OPENAI_MODEL, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "output": [{"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "content": [
                {"type": "output_text", "annotations": [],
                 "text": '{"found": true, "statements": [{"text": "Luca nutzt Python.", "sources": [1]}]}'}]}],
            "usage": {"input_tokens": 900, "output_tokens": 30, "total_tokens": 930,
                      "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}}})

    http = httpx.Client(transport=httpx.MockTransport(openai_server))
    monkeypatch.setattr(generator_service, "OpenAI", lambda **options: openai.OpenAI(http_client=http, **options))
    result = generator_service.GeneratorService().generate_response('Python?', [source()])
    assert result['answer'] == "Luca nutzt Python [1]." and result['tokens_used'] == 930
    assert sent['path'] == '/v1/responses'
    assert sent['reasoning'] == {'effort': 'none'} and sent['store'] is False
    schema = sent['text']['format']
    assert schema['type'] == 'json_schema' and schema['strict'] is True
    assert schema['schema']['required'] == ['found', 'statements']


@pytest.mark.parametrize("effort", [None, ""])
def test_effort_is_omitted_for_models_that_do_not_reason(client, generator, monkeypatch, effort):
    monkeypatch.setattr(settings, "OPENAI_REASONING_EFFORT", effort)
    client.responses.parse.return_value = reply(("Luca nutzt Python.", [1]))
    generator.generate_response('Python?', [source()])
    request = client.responses.parse.call_args.kwargs
    assert 'reasoning' not in request
    assert 'temperature' in request


def test_temperature_is_dropped_once_the_model_reasons(client, generator, monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_REASONING_EFFORT", "low")
    client.responses.parse.return_value = reply(("Luca nutzt Python.", [1]))
    generator.generate_response('Python?', [source()])
    assert 'temperature' not in client.responses.parse.call_args.kwargs


@pytest.mark.parametrize("statements,expected", [
    ([("Luca nutzt Python.", [1]), ("Luca nutzt React", [2])],
     "Luca nutzt Python [1]. Luca nutzt React [2]."),
    ([("Luca nutzt Python.", [1, 2, 1])], "Luca nutzt Python [1][2]."),
    # Two sentences in one statement: the check needs a citation on both.
    ([("Luca studiert seit 2024. Er programmiert viel.", [1])],
     "Luca studiert seit 2024 [1]. Er programmiert viel [1]."),
    # An abbreviation and an ordinal do not end a sentence.
    ([("Luca erreichte den 9. Platz, z.B. im Ranking.", [1])],
     "Luca erreichte den 9. Platz, z.B. im Ranking [1]."),
    ([("Luca hat einen B.Sc. in Informatik.", [1])], "Luca hat einen B.Sc. in Informatik [1]."),
    # Numbers the model writes into the text are not citations it was asked for.
    ([("Luca nutzt Python [7].", [1])], "Luca nutzt Python [1]."),
    ([("Luca nutzt\nPython.", [1])], "Luca nutzt Python [1]."),
])
def test_statements_become_cited_sentences(client, generator, statements, expected):
    client.responses.parse.return_value = reply(*statements)
    assert generator.generate_response('?', [source(), source(2, "React")])['answer'] == expected


def test_a_longer_enumeration_is_shown_as_a_list(client, generator):
    client.responses.parse.return_value = reply(*[(f"Luca nutzt Werkzeug {letter}.", [1]) for letter in "ABCD"])
    answer = generator.generate_response('?', [source()])['answer']
    assert answer.split("\n") == [f"• Luca nutzt Werkzeug {letter} [1]." for letter in "ABCD"]


def test_statements_without_a_usable_source_are_left_out(client, generator):
    client.responses.parse.return_value = reply(
        ("Luca nutzt Python.", [1]), ("Luca ist Arzt.", [9]), ("Luca ist reich.", []), ("  ", [1]))
    assert generator.generate_response('?', [source()])['answer'] == "Luca nutzt Python [1]."


def test_not_found_is_an_answer_of_its_own(client, generator):
    client.responses.parse.return_value = reply(("Luca kann das nicht.", [1]), found=False)
    result = generator.generate_response('COBOL?', [source()])
    assert result['found'] is False
    assert result['answer'] == ""
    assert client.responses.parse.call_count == 1


def test_no_evidence_never_reaches_the_model(client, generator):
    result = generator.generate_response('Unknown', [])
    assert result['found'] is False and not result['sources']
    client.responses.parse.assert_not_called()


@pytest.mark.parametrize("first", [
    malformed(),
    reply(("Luca nutzt Python.", [1]), status="incomplete"),
    reply(),
    reply(("Luca nutzt Python.", [9])),
    openai.APITimeoutError(request=REQUEST),
    openai.APIConnectionError(request=REQUEST),
    status_error(openai.InternalServerError, 500),
    status_error(openai.RateLimitError, 429),
    reply(("Luca nutzt Python.", [1]), status="failed"),
    # What SDK 2.3.0 raises when a proxy answers 200 with an HTML page.
    AttributeError("'str' object has no attribute 'output'"),
], ids=["not-json", "truncated", "empty", "unknown-source", "timeout", "connection", "server", "rate-limit",
        "failed", "html"])
def test_a_passing_failure_is_asked_again_once(client, generator, first):
    client.responses.parse.side_effect = [first, reply(("Luca nutzt Python.", [1]))]
    assert generator.generate_response('?', [source()])['answer'] == "Luca nutzt Python [1]."
    assert client.responses.parse.call_count == 2


@pytest.mark.parametrize("failure,reason", [
    (malformed(), "invalid_answer"),
    (reply(("Luca nutzt Python.", [1]), status="incomplete"), "invalid_answer"),
    (openai.APITimeoutError(request=REQUEST), "llm_unavailable"),
    (reply(status="failed"), "llm_unavailable"),
    (AttributeError("private provider page"), "llm_unavailable"),
])
def test_two_failures_give_up_with_a_reason(client, generator, failure, reason):
    client.responses.parse.side_effect = [failure, failure]
    with pytest.raises(GenerationError) as error:
        generator.generate_response('?', [source()])
    assert error.value.reason == reason


@pytest.mark.parametrize("failure", [
    status_error(openai.AuthenticationError, 401),
    status_error(openai.NotFoundError, 404),
    status_error(openai.BadRequestError, 400),
])
def test_a_lasting_failure_is_not_repeated(client, generator, failure):
    """A retired model or a revoked key does not recover within a second."""
    client.responses.parse.side_effect = failure
    with pytest.raises(GenerationError) as error:
        generator.generate_response('?', [source()])
    assert error.value.reason == "llm_unavailable"
    assert client.responses.parse.call_count == 1


def test_provider_messages_stay_out_of_the_log(client, generator, caplog):
    """OpenAI quotes the masked key in a 401 and parts of the request in a 400."""
    client.responses.parse.side_effect = status_error(openai.AuthenticationError, 401)
    with caplog.at_level(logging.DEBUG), pytest.raises(GenerationError) as error:
        generator.generate_response('?', [source()])
    assert "AuthenticationError 401" in caplog.text
    assert "private provider message" not in caplog.text
    assert "private provider message" not in str(error.value)


def test_model_check_asks_like_a_visitor_and_remembers_the_answer(client, generator):
    # Any answer in the agreed form will do, "not found" included.
    client.responses.parse.return_value = reply(found=False)
    assert generator.model_available() and generator.model_available()
    assert client.responses.parse.call_count == 1
    checked = client.responses.parse.call_args.kwargs
    generator.generate_response('Python?', [source()])
    asked = client.responses.parse.call_args.kwargs
    assert {**checked, "input": ""} == {**asked, "input": ""}


@pytest.mark.parametrize("failure", [
    status_error(openai.NotFoundError, 404),
    status_error(openai.AuthenticationError, 401),
    status_error(openai.BadRequestError, 400),
    status_error(openai.RateLimitError, 429),
    KeyError("a bug"),
], ids=["retired-model", "revoked-key", "rejected-parameter", "credit-used-up", "bug"])
def test_model_check_reports_a_failure_and_looks_again_soon(client, generator, monkeypatch, failure):
    """Looking the model up would notice only the first two."""
    clock = Mock(return_value=1000.0)
    monkeypatch.setattr(generator_service, "monotonic", clock)
    client.responses.parse.side_effect = failure
    assert generator.model_available() is False
    client.responses.parse.side_effect = [reply(("Luca nutzt Python.", [1]))]
    assert generator.model_available() is False
    clock.return_value += generator_service.FAILED_CHECK_SECONDS + 1
    assert generator.model_available() is True


def test_parallel_model_checks_cost_one_request(client, generator, monkeypatch):
    """/api/health is public and exempt from the rate limit."""
    clock = Mock(return_value=1000.0)
    monkeypatch.setattr(generator_service, "monotonic", clock)
    meanwhile = []

    def parse(**_):
        # A second request arrives while the check still waits for OpenAI.
        meanwhile.append(generator.model_available())
        return reply(("Luca nutzt Python.", [1]))

    client.responses.parse.side_effect = parse
    assert generator.model_available() is True
    clock.return_value += generator_service.CHECK_SECONDS + 1
    assert generator.model_available() is True
    # Nothing is claimed before the first answer, afterwards the last result holds.
    assert meanwhile == [False, True]


@pytest.mark.parametrize("language", ["de", "en"])
def test_prompt_asks_for_one_fact_per_statement(language):
    generator = generator_service.GeneratorService.__new__(generator_service.GeneratorService)
    prompt = generator._build_system_prompt(language)
    assert "found" in prompt and "statements" in prompt and "sources" in prompt
    # The old example cited two rows in one sentence, which the check always rejects.
    assert "[1] und" not in prompt and "[1] and" not in prompt


def test_english_personal_answers_identify_the_owner_without_inventing_age():
    generator = generator_service.GeneratorService.__new__(generator_service.GeneratorService)
    prompt = generator._build_system_prompt('en')
    assert 'name supplied in the context' in prompt
    assert 'Use the supplied computed age' in prompt
    assert "do not attribute the portfolio owner's age to the visitor" in prompt
