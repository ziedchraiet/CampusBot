import json

import httpx
import pytest

from app.llm import NOT_FOUND_ANSWER, CitationStream, LLMClient, LLMUnavailableError
from app.rag import RagService
from tests.conftest import FakeLLM, FakeRetriever
from tests.test_api import FakeServices


def feed_all(pieces):
    stream = CitationStream()
    return "".join(stream.feed(p) for p in pieces) + stream.flush()


@pytest.mark.parametrize(
    "pieces",
    [
        ["Oui 【", "1】."],
        ["Oui [", "^1] et [2]."],
        ["Oui ", "【1", "】", " fin"],
        ["[1", "]"],
        ["Non【1†L", "1-L3】", "【2†L4-L9】."],
    ],
)
def test_citations_split_across_chunks_are_normalized(pieces):
    assert "[1]" in feed_all(pieces)
    assert "【" not in feed_all(pieces) and "^" not in feed_all(pieces)


def test_plain_text_is_not_held_back():
    stream = CitationStream()
    assert stream.feed("Bonjour ") == "Bonjour "
    assert stream.feed("[ce n'est pas une citation mais un long texte") != ""


def sse(*chunks):
    lines = [f"data: {json.dumps(c)}\n\n" for c in chunks] + ["data: [DONE]\n\n"]
    return "".join(lines).encode()


def delta(text):
    return {"choices": [{"delta": {"content": text}}]}


def test_llm_stream_yields_content_and_usage():
    body = sse(
        {"choices": [{"delta": {"reasoning": "je réfléchis"}}]},
        delta("Bon"),
        delta("jour"),
        {"choices": [], "x_groq": {"usage": {"prompt_tokens": 50, "completion_tokens": 7}}},
    )
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    client = LLMClient("https://llm.test/v1", "cle", "m", transport=httpx.MockTransport(handler))
    usage = {}
    assert list(client.stream([], usage)) == ["Bon", "jour"]
    assert usage == {"prompt_tokens": 50, "completion_tokens": 7}
    assert seen[0]["stream"] is True


def test_llm_stream_retries_on_rate_limit_before_first_token():
    calls, waits = [], []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, content=sse(delta("ok")))

    client = LLMClient(
        "https://llm.test/v1", "k", "m", transport=httpx.MockTransport(handler), sleep=waits.append
    )
    assert list(client.stream([])) == ["ok"]
    assert waits == [1.0]


def test_rag_stream_events(passages):
    events = list(RagService(FakeRetriever(passages), FakeLLM()).ask_stream("Rattrapage ?", 5))
    names = [name for name, _ in events]
    assert names[0] == "sources" and names[-1] == "done"
    assert "token" in names
    done = events[-1][1]
    text = "".join(data["text"] for name, data in events if name == "token")
    assert done["answer"] == text.strip()
    assert done["found"] is True
    trace = done["trace"]
    assert trace["prompt_tokens"] == 120 and trace["ttft_ms"] is not None
    assert trace["total_ms"] >= trace["retrieval_ms"]


def test_rag_stream_without_passages_refuses():
    events = list(RagService(FakeRetriever([]), FakeLLM()).ask_stream("Café ?", 5))
    assert events[-1][1]["answer"] == NOT_FOUND_ANSWER
    assert events[-1][1]["found"] is False


def test_rag_stream_reports_saturation(passages):
    class Saturated:
        def stream(self, messages, usage=None):
            raise LLMUnavailableError("quota")
            yield  # pragma: no cover

    events = list(RagService(FakeRetriever(passages), Saturated()).ask_stream("Q ?", 5))
    assert events[-1][0] == "error"
    assert "saturé" in events[-1][1]["detail"]


def test_ask_includes_trace(passages):
    result = RagService(FakeRetriever(passages), FakeLLM()).ask("Rattrapage ?", 5)
    assert result.trace.completion_tokens == 30


def test_stream_endpoint_sends_server_sent_events(make_client, passages):
    client = make_client(FakeServices(passages))
    with client.stream("POST", "/ask/stream", json={"question": "Rattrapage ?"}) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())
    assert body.startswith("event: sources\n")
    assert "event: token" in body
    assert body.rstrip().split("\n")[-2] == "event: done"


def test_llm_stream_reads_to_the_end_so_the_connection_is_reused():
    """Arrêter la lecture à [DONE] ferme la connexion : chaque réponse repayait le TLS."""
    finished = []

    class Body(httpx.SyncByteStream):
        def __iter__(self):
            yield sse(delta("ok"))
            yield b"\n"
            finished.append(True)

    def handler(request):
        return httpx.Response(200, stream=Body())

    client = LLMClient("https://llm.test/v1", "k", "m", transport=httpx.MockTransport(handler))
    assert list(client.stream([])) == ["ok"]
    assert finished == [True]


def test_llm_clients_can_share_one_connection_pool():
    from app.llm import KEEPALIVE_SECONDS, http_client

    shared = http_client()
    a = LLMClient("https://llm.test/v1", "k", "big", http=shared)
    b = LLMClient("https://llm.test/v1", "k", "small", timeout=10.0, http=shared)
    assert a._http is b._http
    assert shared._transport._pool._keepalive_expiry == KEEPALIVE_SECONDS
