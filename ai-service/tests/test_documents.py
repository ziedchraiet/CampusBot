from types import SimpleNamespace

import pytest

from app.documents import DocumentRejectedError, check_pdf, resolve_inside, safe_pdf_name
from app.main import Services
from app.schemas import UploadResponse
from tests.conftest import FakeEmbedder, make_pdf


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Règlement des études 2026.pdf", "Reglement_des_etudes_2026.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\x\\calendrier.PDF", "calendrier.pdf"),
    ],
)
def test_safe_pdf_name(raw, expected):
    assert safe_pdf_name(raw) == expected


def test_safe_pdf_name_rejects_empty():
    with pytest.raises(DocumentRejectedError):
        safe_pdf_name("....pdf")


def test_check_pdf_rejects_non_pdf():
    check_pdf("ok.pdf", b"%PDF-1.4 ...")
    with pytest.raises(DocumentRejectedError):
        check_pdf("image.png", b"%PDF-1.4")
    with pytest.raises(DocumentRejectedError):
        check_pdf("faux.pdf", b"<html>")


def test_resolve_inside_blocks_path_traversal(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "a.pdf").write_bytes(b"x")
    (tmp_path / "secret.pdf").write_bytes(b"x")
    assert resolve_inside(tmp_path / "data", "a.pdf") is not None
    assert resolve_inside(tmp_path / "data", "../secret.pdf") is None
    assert resolve_inside(tmp_path / "data", "absent.pdf") is None


class MemoryRepository:
    def __init__(self):
        self.docs = {}

    def get_checksum(self, filename):
        return self.docs.get(filename, {}).get("checksum")

    def replace_document(self, filename, title, pages, checksum, chunks, embeddings):
        self.docs[filename] = {"checksum": checksum, "pages": pages, "chunks": len(chunks)}
        return 1

    def lexical_corpus(self):
        return [(i, name) for i, name in enumerate(self.docs)]

    def delete_document(self, document_id):
        return "a.pdf" if self.docs.pop("a.pdf", None) else None

    def get_filename(self, document_id):
        return "a.pdf" if document_id == 1 else None


@pytest.fixture
def services(tmp_path):
    svc = Services.__new__(Services)  # sans connexion à PostgreSQL
    svc.settings = SimpleNamespace(data_dir=str(tmp_path), chunk_size=800, chunk_overlap=150)
    svc.repository = MemoryRepository()
    svc.embedder = FakeEmbedder()
    svc.retriever = SimpleNamespace(lexical=None)
    svc.cache = InvalidationCounter()
    return svc


class InvalidationCounter:
    def __init__(self):
        self.invalidations = 0

    def invalidate(self):
        self.invalidations += 1


def test_upload_indexes_and_saves_the_pdf(services, tmp_path):
    result = services.add_document("a.pdf", make_pdf(["Article 27 rattrapage", "Article 40"]))
    assert result == UploadResponse(filename="a.pdf", status="indexed", chunks=2)
    assert (tmp_path / "a.pdf").exists()
    assert services.repository.docs["a.pdf"]["pages"] == 2
    assert services.retriever.lexical is not None  # index BM25 reconstruit
    assert services.cache.invalidations == 1  # réponses en cache périmées


def test_same_upload_twice_is_unchanged(services):
    pdf = make_pdf(["Article 27"])
    services.add_document("a.pdf", pdf)
    assert services.add_document("a.pdf", pdf).status == "unchanged"
    assert services.cache.invalidations == 1


def test_pdf_without_text_is_rejected_and_not_kept(services, tmp_path):
    with pytest.raises(DocumentRejectedError, match="aucun texte"):
        services.add_document("vide.pdf", make_pdf([""]))
    assert not (tmp_path / "vide.pdf").exists()


def test_delete_removes_file(services, tmp_path):
    services.add_document("a.pdf", make_pdf(["Article 27"]))
    assert services.delete_document(1) is True
    assert services.cache.invalidations == 2
    assert not (tmp_path / "a.pdf").exists()
    assert services.document_path(1) is None
