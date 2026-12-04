import pytest

from app.ingestion import chunk_pages, split_text, title_from_filename


def test_split_text_respects_size_and_overlap():
    text = " ".join(f"Phrase numéro {i}." for i in range(200))
    pieces = split_text(text, size=200, overlap=40)
    assert len(pieces) > 1
    assert all(len(p) <= 200 for p in pieces)
    # le chevauchement garde un bout du passage précédent
    assert pieces[0][-15:].split()[-1] in pieces[1]


def test_split_text_empty_and_short():
    assert split_text("   \n ", 100, 10) == []
    assert split_text("Court texte.", 100, 10) == ["Court texte."]


def test_split_text_rejects_bad_overlap():
    with pytest.raises(ValueError):
        split_text("abc", 10, 10)


def test_chunk_pages_keeps_page_numbers():
    chunks = chunk_pages(["Page un.", "", "Page trois."], size=100, overlap=10)
    assert [(c.page, c.index) for c in chunks] == [(1, 0), (3, 1)]


def test_title_from_filename():
    assert title_from_filename("reglement_des-etudes.pdf") == "Reglement des etudes"
