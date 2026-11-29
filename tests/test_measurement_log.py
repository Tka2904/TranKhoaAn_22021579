from src.measurement_log import append_row, filter_rows, read_rows, session_label, session_summary


def test_new_trials_preserve_legacy_history_and_count_review_separately(tmp_path):
    path = tmp_path / "measurements.csv"
    path.write_text("sample_id,length_mm,width_mm,legacy_field\nold,80,60,keep\n", encoding="utf-8")

    trial = {"session_id": "2026-11-27 20:00:00_test", "session_name": "Bàn A", "object_code": "V06"}
    append_row(path, {**trial, "sample_id": "new-1", "status": "accepted", "target_review": "wrong"})
    append_row(path, {**trial, "sample_id": "new-2", "status": "rejected", "reason": "Không thấy vật"})
    append_row(path, {**trial, "sample_id": "new-3", "status": "pending"})

    fields, rows = read_rows(path)
    assert "legacy_field" in fields
    assert rows[0]["legacy_field"] == "keep"
    assert filter_rows(rows, "", "old", "accepted") == [rows[0]]
    assert filter_rows(rows, session_label(rows[1]), "v06", "rejected") == [rows[2]]
    assert session_summary(rows, trial["session_id"]) == {
        "total": 3, "accepted": 1, "rejected": 1, "pending": 1, "wrong": 1,
    }
