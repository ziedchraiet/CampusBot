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

    def complete(self, messages):
        self.calls.append(messages)
        return self.answer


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
