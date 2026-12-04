from app.rag import RagService
from app.schemas import DocumentOut
from tests.conftest import FakeLLM, FakeRetriever


class FakeServices:
    def __init__(self, passages):
        self.rag = RagService(FakeRetriever(passages), FakeLLM())
        self.repository = self

    def ping(self):
        return True

    def list_documents(self):
        return [DocumentOut(id=1, title="Règlement", filename="reglement.pdf", pages=20, chunks=42)]


def test_health(make_client, passages):
    assert make_client(FakeServices(passages)).get("/health").json() == {"status": "ok"}


def test_ask_returns_answer_and_sources(make_client, passages):
    response = make_client(FakeServices(passages)).post("/ask", json={"question": "Rattrapage ?"})
    assert response.status_code == 200
    body = response.json()
    assert body["found"] is True
    assert body["sources"][0]["page"] == 12


def test_ask_rejects_empty_question(make_client, passages):
    client = make_client(FakeServices(passages))
    assert client.post("/ask", json={"question": "   "}).status_code == 422
    assert client.post("/ask", json={"question": "x" * 1001}).status_code == 422
    assert client.post("/ask", json={"question": "Valide ?", "top_k": 50}).status_code == 422


def test_documents(make_client, passages):
    body = make_client(FakeServices(passages)).get("/documents").json()
    assert body[0]["chunks"] == 42
