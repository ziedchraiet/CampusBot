import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.retrieval import Candidate


class FakeEmbedder:
    """Embeddings déterministes : aucun modèle téléchargé pendant les tests."""

    def encode(self, texts):
        vectors = []
        for text in texts:
            rng = np.random.default_rng(abs(hash(text)) % (2**32))
            v = rng.random(8, dtype=np.float32)
            vectors.append(v / np.linalg.norm(v))
        return np.asarray(vectors)


class FakeLLM:
    def __init__(self, answer="Oui, une session de rattrapage est prévue [1]."):
        self.answer = answer
        self.calls = []

    def complete(self, messages, usage=None):
        self.calls.append(messages)
        if usage is not None:
            usage.update(prompt_tokens=120, completion_tokens=30)
        return self.answer

    def stream(self, messages, usage=None):
        self.calls.append(messages)
        if usage is not None:
            usage.update(prompt_tokens=120, completion_tokens=30)
        middle = len(self.answer) // 2
        yield self.answer[:middle]
        yield self.answer[middle:]


class FakeRetriever:
    def __init__(self, passages):
        self.passages = passages

    def retrieve(self, question, top_k):
        return self.passages[:top_k]


@pytest.fixture
def passages():
    return [
        Candidate(
            1,
            "Règlement des études",
            "reglement.pdf",
            12,
            "L'étudiant absent pour raison médicale justifiée passe la session de rattrapage.",
            0.031,
        ),
        Candidate(
            2, "Calendrier", "calendrier.pdf", 2, "La session de rattrapage a lieu en juin.", 0.029
        ),
    ]


@pytest.fixture
def fake_embedder():
    return FakeEmbedder()


@pytest.fixture
def make_client():
    def _make(services):
        app = create_app(init_services=False)
        app.state.services = services
        return TestClient(app)

    return _make


def make_pdf(pages: list[str]) -> bytes:
    """Construit un petit PDF valide contenant du texte (une ligne par page)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out
