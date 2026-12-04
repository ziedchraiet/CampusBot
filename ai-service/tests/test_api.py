from app.documents import DocumentRejectedError
from app.rag import RagService
from app.schemas import DocumentOut, UploadResponse
from tests.conftest import FakeLLM, FakeRetriever, make_pdf


class FakeServices:
    def __init__(self, passages):
        self.rag = RagService(FakeRetriever(passages), FakeLLM())
        self.repository = self

    def ping(self):
        return True

    def list_documents(self):
        return [DocumentOut(id=1, title="Règlement", filename="reglement.pdf", pages=20, chunks=42)]

    def add_document(self, filename, content):
        if b"VIDE" in content:
            raise DocumentRejectedError("Document refusé : aucun texte (PDF scanné ?)")
        return UploadResponse(filename=filename, status="indexed", chunks=3)

    def delete_document(self, document_id):
        return document_id == 1

    def document_path(self, document_id):
        return self.pdf_path if document_id == 1 else None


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


def upload(client, name, content):
    return client.post("/documents", files={"file": (name, content, "application/pdf")})


def test_upload_pdf(make_client, passages):
    response = upload(make_client(FakeServices(passages)), "Règlement 2026.pdf", make_pdf(["x"]))
    assert response.status_code == 201
    assert response.json() == {"filename": "Reglement_2026.pdf", "status": "indexed", "chunks": 3}


def test_upload_rejects_non_pdf_and_empty_pdf(make_client, passages):
    client = make_client(FakeServices(passages))
    assert upload(client, "photo.png", b"\x89PNG").status_code == 422
    assert upload(client, "faux.pdf", b"bonjour").status_code == 422
    rejected = upload(client, "scan.pdf", b"%PDF-1.4 VIDE")
    assert rejected.status_code == 422
    assert "aucun texte" in rejected.json()["detail"]


def test_upload_too_large(make_client, passages, monkeypatch):
    monkeypatch.setattr("app.main.MAX_UPLOAD_BYTES", 10)
    response = upload(make_client(FakeServices(passages)), "gros.pdf", b"%PDF-" + b"0" * 20)
    assert response.status_code == 413


def test_delete_and_download(make_client, passages, tmp_path):
    services = FakeServices(passages)
    services.pdf_path = tmp_path / "reglement.pdf"
    services.pdf_path.write_bytes(make_pdf(["x"]))
    client = make_client(services)

    file = client.get("/documents/1/file")
    assert file.status_code == 200
    assert file.headers["content-type"] == "application/pdf"
    assert file.content.startswith(b"%PDF")
    assert client.get("/documents/9/file").status_code == 404

    assert client.delete("/documents/1").status_code == 204
    assert client.delete("/documents/9").status_code == 404


def test_ask_returns_503_when_llm_is_saturated(make_client, passages):
    from app.llm import LLMUnavailableError

    class SaturatedLLM:
        def complete(self, messages, usage=None):
            raise LLMUnavailableError("quota")

    services = FakeServices(passages)
    services.rag = RagService(FakeRetriever(passages), SaturatedLLM())
    response = make_client(services).post("/ask", json={"question": "Rattrapage ?"})
    assert response.status_code == 503
    assert "saturé" in response.json()["detail"]
