from medifact.db import repositories as repo
from medifact.db.migrations import migrate


def test_migrations_idempotent(conn):
    assert migrate(conn) == migrate(conn) >= 1


def test_queries_never_return_other_users_rows(conn, user_id, other_user_id):
    doc = repo.add_document(conn, user_id, "prescription", "a.png", "/x", "abc", "image/png")
    rx = repo.add_prescription(conn, user_id, doc, "Dr. A", None, "2026-01-01", "Dx", "ocr", "{}", "ocr", 90)
    med = repo.add_medicine(conn, user_id, rx, name="Glucophage", frequency_raw="1+0+1")
    rep = repo.add_lab_report(conn, user_id, None, "Lab", "2026-01-01")
    repo.add_lab_result(conn, user_id, rep, test_name="HbA1c", value_text="7.4", value_num=7.4)
    repo.add_timeline_event(conn, user_id, "2026-01-01", "prescription", "t", "s", "prescriptions", rx)
    repo.add_chunk(conn, user_id, "medicines", med, f"RX-{med}", "Medicine: Glucophage")

    o = other_user_id
    assert repo.list_documents(conn, o) == []
    assert repo.get_document(conn, o, doc) is None
    assert repo.list_prescriptions(conn, o) == []
    assert repo.get_prescription(conn, o, rx) is None
    assert repo.list_medicines(conn, o) == []
    assert repo.get_medicine(conn, o, med) is None
    assert repo.list_lab_reports(conn, o) == []
    assert repo.list_lab_results(conn, o) == []
    assert repo.list_timeline(conn, o) == []
    assert repo.list_chunks(conn, o) == []
    assert repo.find_document_by_sha(conn, o, "abc") is None
    # updates scoped too
    repo.set_medicine_active(conn, o, med, False)
    assert repo.get_medicine(conn, user_id, med)["is_active"] == 1


def test_sensitive_prescription_fields_encrypted(conn, user_id):
    rx = repo.add_prescription(conn, user_id, None, "Dr. A", None, None, "Secret diagnosis", "raw text", "{}", "ocr", 1)
    row = conn.execute("SELECT diagnosis_as_written_enc, raw_ocr_text_enc FROM prescriptions WHERE id=?", (rx,)).fetchone()
    assert "Secret" not in row[0] and "raw text" not in row[1]
    assert repo.get_prescription(conn, user_id, rx)["diagnosis_as_written"] == "Secret diagnosis"


def test_chunks_encrypted_at_rest(conn, user_id):
    repo.add_chunk(conn, user_id, "medicines", 1, "RX-1", "Medicine: Glucophage")
    raw = conn.execute("SELECT text FROM record_chunks").fetchone()[0]
    assert "Glucophage" not in raw
    assert repo.list_chunks(conn, user_id)[0]["text"] == "Medicine: Glucophage"


def test_delete_user_cascades(conn, user_id):
    repo.add_document(conn, user_id, "other", "a.png", "/tmp/x.bin", "h", "image/png")
    paths = repo.delete_user(conn, user_id)
    assert paths == ["/tmp/x.bin"]
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] == 0
