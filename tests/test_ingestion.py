import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest


def sample_embeddings(texts: list[str]) -> list[list[float]]:
    """Use stable vectors so tests can exercise Chroma without downloading a model."""
    return [
        [float("cobalt" in text.lower()), float("cedar" in text.lower()), 0.1]
        for text in texts
    ]


@pytest.fixture()
def catalog(tmp_path):
    from backend.catalog import Catalog

    return Catalog(tmp_path, embedding_function=sample_embeddings)


def test_txt_search_reports_precise_lines_and_persists_across_reopen(catalog, tmp_path):
    from backend.catalog import Catalog

    document = catalog.submit(
        "staff.txt", b"# Help Desk\n\nThe cobalt escalation line opens at 8 AM.\n"
    )
    assert document["status"] == "queued"
    assert catalog.search("cobalt") == []

    catalog.process(document["id"])
    reopened = Catalog(tmp_path, embedding_function=sample_embeddings)
    assert reopened.list_documents() == [{**document, "status": "ready"}]
    [match] = reopened.search("cobalt")
    assert match["document_id"] == document["id"]
    assert match["document_name"] == "staff.txt"
    assert match["location"] == "Help Desk, Line 3"
    assert match["excerpt"] == "The cobalt escalation line opens at 8 AM."
    assert match["score"] == pytest.approx(1.0)
    assert match["chunk_id"]


def test_scopes_search_to_selected_ready_document(catalog):
    staff = catalog.submit("staff.txt", b"The cobalt on-call network.")
    other = catalog.submit("other.txt", b"The cedar escalation network.")
    waiting = catalog.submit("queue.txt", b"The cobalt team directory.")
    for document in (staff, other):
        catalog.process(document["id"])

    assert [match["document_id"] for match in catalog.search("cobalt", [other["id"]])] == [other["id"]]
    assert catalog.search("cobalt", [waiting["id"]]) == []
    assert catalog.search("cobalt", []) == []
    assert catalog.search("cobalt")[0]["document_id"] == staff["id"]


def test_duplicate_payloads_share_one_document_even_for_concurrent_uploads(catalog):
    payload = b"Cedar shift handbook."
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(catalog.submit, "staff.txt", payload)
        second = pool.submit(catalog.submit, "staff-copy.txt", payload)
        results = [first.result(), second.result()]

    assert results[0] == results[1]
    assert catalog.list_documents() == results[:1]


def test_pdf_preserves_page_number_across_blank_pages(catalog):
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.new_page().insert_text((72, 72), "The cobalt switch is in Room 42.")
        payload = pdf.tobytes()

    document = catalog.submit("rooms.PDF", payload)
    catalog.process(document["id"])
    [match] = catalog.search("cobalt")
    assert match["location"] == "Page 2"
    assert "Room 42" in match["excerpt"]


def test_docx_keeps_table_with_its_preceding_heading(catalog):
    from docx import Document

    docx = Document()
    docx.add_heading("Service Hours", level=1)
    docx.add_paragraph("The schedule is reviewed quarterly.")
    table = docx.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Cobalt desk"
    table.rows[0].cells[1].text = "08:00 to 16:00"
    docx.add_heading("Escalations", level=1)
    docx.add_paragraph("Contact the cedar shift lead.")
    blob = io.BytesIO()
    docx.save(blob)

    document = catalog.submit("handbook.docx", blob.getvalue())
    catalog.process(document["id"])
    table_match = catalog.search("Cobalt desk")[0]
    assert table_match["location"] == "Service Hours, Table 1"
    assert table_match["excerpt"] == "Cobalt desk | 08:00 to 16:00"


@pytest.mark.parametrize(
    ("name", "payload"), [("broken.pdf", b"not a PDF"), ("broken.docx", b"not a DOCX"), ("blank.txt", b"  \n"), ("broken.txt", b"\x00")]
)
def test_unreadable_documents_report_failure(catalog, name, payload):
    document = catalog.submit(name, payload)
    catalog.process(document["id"])
    [failed] = catalog.list_documents()
    assert failed["status"] == "failed"
    assert failed["error"]
    assert catalog.search("cobalt") == []


@pytest.mark.parametrize(("name", "payload"), [("invalid.csv", b"columns"), ("empty.txt", b"")])
def test_invalid_uploads_do_not_create_listed_documents(catalog, name, payload):
    with pytest.raises(ValueError):
        catalog.submit(name, payload)
    assert catalog.list_documents() == []


def test_recover_resumes_queued_and_interrupted_documents(catalog, tmp_path):
    from backend.catalog import Catalog

    interrupted = catalog.submit("staff.txt", b"Cobalt contact A.")
    queued = catalog.submit("queue.txt", b"Cedar contact B.")
    with sqlite3.connect(tmp_path / "catalog.sqlite3") as connection:
        connection.execute("UPDATE documents SET status = 'processing' WHERE id = ?", (interrupted["id"],))

    restarted = Catalog(tmp_path, embedding_function=sample_embeddings)
    for document_id in restarted.requeue_interrupted():
        restarted.process(document_id)
    assert {doc["id"]: doc["status"] for doc in restarted.list_documents()} == {
        interrupted["id"]: "ready",
        queued["id"]: "ready",
    }
    assert restarted.search("cedar")[0]["document_id"] == queued["id"]


def test_retrying_an_indexing_failure_reuses_the_document_id(tmp_path):
    from backend.catalog import Catalog

    available = False

    def load_embeddings(texts):
        if not available:
            raise RuntimeError("Model temporarily unavailable")
        return sample_embeddings(texts)

    catalog = Catalog(tmp_path, embedding_function=load_embeddings)
    uploaded = catalog.submit("handbook.txt", b"The cobalt desk is open.")
    catalog.process(uploaded["id"])
    assert catalog.list_documents()[0]["status"] == "failed"

    available = True
    retry = catalog.submit("handbook.txt", b"The cobalt desk is open.")
    assert retry == {**uploaded, "status": "queued", "error": None}
    catalog.process(retry["id"])
    assert catalog.list_documents() == [{**retry, "status": "ready"}]
    assert catalog.search("cobalt")[0]["document_id"] == uploaded["id"]


def test_reupload_accepts_the_corrected_extension_after_a_failed_parse(catalog):
    payload = b"The cedar desk signs off after the drill."
    uploaded = catalog.submit("handbook.pdf", payload)
    catalog.process(uploaded["id"])
    assert catalog.list_documents()[0]["status"] == "failed"

    corrected = catalog.submit("handbook.txt", payload)
    assert corrected["id"] == uploaded["id"]
    catalog.process(corrected["id"])
    assert catalog.list_documents() == [{**corrected, "status": "ready", "error": None}]
    assert catalog.search("cedar")[0]["document_name"] == "handbook.txt"
