import httpx
import pytest

from app.llm import LLMClient, LLMNotConfiguredError, LLMUnavailableError, retry_delay

OK = {"choices": [{"message": {"content": "Réponse【1】"}}]}


def make_client(responses, **kwargs):
    calls, waits = [], []

    def handler(request):
        calls.append(request)
        status, headers = responses[min(len(calls), len(responses)) - 1]
        return httpx.Response(status, json=OK if status == 200 else {}, headers=headers)

    client = LLMClient(
        "https://llm.test/v1",
        "cle",
        "openai/gpt-oss-120b",
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )
    return client, calls, waits


def test_sends_low_reasoning_effort_and_token_limit():
    client, calls, _ = make_client([(200, {})])
    assert client.complete([{"role": "user", "content": "q"}]) == "Réponse[1]"
    body = calls[0].read().decode()
    assert '"reasoning_effort":"low"' in body
    assert '"max_tokens":1024' in body


def test_retries_after_rate_limit_using_retry_after():
    client, calls, waits = make_client([(429, {"retry-after": "3"}), (200, {})])
    assert client.complete([]) == "Réponse[1]"
    assert len(calls) == 2
    assert waits == [3.0]


def test_gives_up_after_max_attempts():
    client, calls, waits = make_client([(429, {})], max_attempts=3)
    with pytest.raises(LLMUnavailableError):
        client.complete([])
    assert len(calls) == 3
    assert len(waits) == 2


def test_client_errors_are_not_retried():
    client, calls, _ = make_client([(401, {})])
    with pytest.raises(httpx.HTTPStatusError):
        client.complete([])
    assert len(calls) == 1


def test_missing_key():
    with pytest.raises(LLMNotConfiguredError):
        LLMClient("https://llm.test/v1", "", "m").complete([])


def test_retry_delay_is_capped():
    assert retry_delay(httpx.Response(429, headers={"retry-after": "600"}), 0) == 20.0
    assert retry_delay(httpx.Response(429), 1) == 4.0


def test_connect_opens_the_connection_and_ignores_failures():
    import httpx

    from app.llm import LLMClient

    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers["authorization"]))
        return httpx.Response(200, json={"data": []})

    LLMClient("https://llm.test/v1", "k", "m", transport=httpx.MockTransport(handler)).connect()
    assert seen == [("GET", "/v1/models", "Bearer k")]

    def down(request):
        raise httpx.ConnectError("injoignable")

    LLMClient("https://llm.test/v1", "k", "m", transport=httpx.MockTransport(down)).connect()
    LLMClient("https://llm.test/v1", "", "m", transport=httpx.MockTransport(down)).connect()
