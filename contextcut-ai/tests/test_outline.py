# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest

from contextcut_ai import outline


def segment(id="s1", **changes):
    return {
        "id": id, "title": "Cảnh báo", "role": "hook", "style": "normal", "pov": "Nhan",
        "ranges": [{"recording": "4", "start_f": 30, "end_f": 120, "note": "Tiếng la"}],
        "reason": "Mở bằng phản ứng", "music": None, "status": "proposed", "user_note": "", "built": None,
    } | changes


def draft(*segments):
    return {"version": 1, "title": "Cả đội đi quay", "game": "content-warning", "segments": list(segments)}


def test_create_load_save(tmp_path):
    companion = tmp_path / "Bản dựng.contextcut"
    data = draft(segment())
    assert outline.load(companion) is None
    first = outline.save(companion, data, base_rev=None, by="ai")
    assert first == outline.load(companion)
    assert first["rev"] == 1 and first["updated_by"] == "ai"
    assert datetime.fromisoformat(first["updated_at"]).utcoffset() is not None
    assert "Cả đội" in (companion / "outline.json").read_text(encoding="utf-8")
    assert "rev" not in data
    second = outline.save(companion, draft(segment(status="approved")), base_rev=1, by="app")
    assert second == outline.load(companion)
    assert second["rev"] == 2 and second["updated_by"] == "app"
    assert second["segments"][0]["status"] == "approved"


def test_conflict_after_edit_and_after_delete(tmp_path):
    original = draft(segment())
    outline.save(tmp_path, original, base_rev=None, by="ai")
    revised = outline.save(tmp_path, draft(segment(status="approved")), base_rev=1, by="app")
    for stale in (None, 0, 1):
        with pytest.raises(outline.OutlineConflict) as error:
            outline.save(tmp_path, original, base_rev=stale, by="ai")
        assert error.value.current == revised == outline.load(tmp_path)

    (tmp_path / "outline.json").unlink()
    with pytest.raises(outline.OutlineConflict) as error:
        outline.save(tmp_path, original, base_rev=2, by="ai")
    assert error.value.current.get("rev") is None
    assert outline.load(tmp_path) is None


def test_concurrent_writers_from_same_rev(tmp_path):
    outline.save(tmp_path, draft(segment()), base_rev=None, by="ai")
    start = Barrier(2, timeout=5)

    def write(note):
        start.wait()
        try:
            return True, outline.save(tmp_path, draft(segment(user_note=note)), base_rev=1, by="app")
        except outline.OutlineConflict as e:
            return False, e.current

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ("Giữ đoạn này", "Đổi góc nhìn")))
    assert sorted(written for written, _ in results) == [False, True]
    assert results[0][1] == results[1][1] == outline.load(tmp_path)
    assert results[0][1]["rev"] == 2


@pytest.mark.parametrize(("raw", "reason"), [(b"{", "JSON không hợp lệ"), (b"[]", "đối tượng JSON"),
                                            (b'{"version": 2}', "version phải là 1"),
                                            (b'{"version":1,"title":"","game":"","segments":[]}', "Thiếu trường rev")])
def test_broken_outline_is_not_replaced(tmp_path, raw, reason):
    path = tmp_path / "outline.json"
    path.write_bytes(raw)
    with pytest.raises(outline.OutlineError, match=reason):
        outline.load(tmp_path)
    with pytest.raises(outline.OutlineError, match=reason):
        outline.save(tmp_path, draft(segment()), base_rev=None, by="ai")
    assert path.read_bytes() == raw


def test_validate_reports_indices_and_limits():
    bad = segment(role="intro", style="fast", status="maybe", title="x" * 121, reason="x" * 501, user_note="x" * 1001,
                  ranges=[{"recording": "", "start_f": True, "end_f": 5, "note": ""},
                          {"recording": "4", "start_f": 3, "end_f": 3, "note": ""}])
    errors = outline.validate(draft(bad, segment(), segment("", ranges=[{}] * 101)))
    for key in ("role", "style", "status", "title", "reason", "user_note"):
        assert any(f"segments[0]: {key}" in error for error in errors)
    for index in range(2):
        assert any(f"segments[0]: ranges[{index}]" in error and "start_f" in error for error in errors)
    assert any("segments[1]: id trùng" in error for error in errors)
    assert any("segments[2]: id phải là chuỗi không rỗng" in error for error in errors)
    assert any("segments[2]: ranges" in error and "100" in error for error in errors)
    assert any("200 đoạn" in error for error in outline.validate(draft(*[segment(str(i)) for i in range(201)])))


def test_ai_merge_keeps_decisions_and_requires_approval_to_build():
    old_build = {"label": "AI: đoạn 4", "batch_id": "cũ"}
    new_build = {"label": "AI: dựng xong", "batch_id": "mới"}
    current = draft(segment("approved", status="approved", user_note="Giữ góc này"),
                    segment("rejected", status="rejected"), segment("proposed"),
                    segment("built", status="built", built=old_build), segment("ready", status="approved"))
    proposed = draft(segment("approved", user_note="Ghi đè ghi chú"),
                     segment("rejected", status="approved"), segment("proposed", status="built", built=new_build),
                     segment("built"), segment("ready", status="built", built=new_build),
                     segment("new-approved", status="approved"), segment("new-built", status="built", built=new_build))
    merged, warnings = outline.merge_ai_save(current, proposed)
    rows = merged["segments"]
    assert [row["status"] for row in rows] == ["approved", "rejected", "proposed", "built", "built", "proposed", "proposed"]
    assert rows[0]["user_note"] == "Giữ góc này"
    assert [row["built"] for row in rows] == [None, None, None, old_build, new_build, None, None]
    assert all(any(f"({id})" in warning for warning in warnings)
               for id in ("approved", "rejected", "proposed", "built", "new-approved", "new-built"))
    assert proposed["segments"][0]["status"] == "proposed"
    assert proposed["segments"][2]["built"] == new_build


def test_ai_merge_can_update_built_metadata():
    current = draft(segment(status="built", built={"label": "AI: dựng lần đầu", "batch_id": "1"}))
    build = {"label": "AI: dựng lại", "batch_id": "2"}
    merged, warnings = outline.merge_ai_save(current, draft(segment(status="built", built=build)))
    assert merged["segments"][0]["built"] == build
    assert warnings == []


def test_ai_change_to_approved_content_needs_new_approval():
    current = draft(segment("a", status="approved"), segment("b", status="built", built={"label": "AI: x", "batch_id": "1"}),
                    segment("c", status="approved"))
    moved = [{"recording": "4", "start_f": 300, "end_f": 420, "note": "khác"}]
    proposed = draft(segment("a", status="approved", ranges=moved), segment("b", status="built", style="beat_montage"),
                     segment("c", status="approved", reason="lý do viết lại", title="Tên mới"))
    merged, warnings = outline.merge_ai_save(current, proposed)
    assert [row["status"] for row in merged["segments"]] == ["proposed", "proposed", "approved"]
    assert merged["segments"][1]["built"] is None
    assert sum("duyệt lại" in w for w in warnings) == 2


def test_ai_merge_ignores_timecodes_in_ranges():
    base = segment(status="approved")
    echoed = segment(status="approved", ranges=[base["ranges"][0] | {"tc": "00:00–00:02"}])
    for old, new in ((base, echoed), (echoed, base)):
        merged, warnings = outline.merge_ai_save(draft(old), draft(new))
        assert merged == draft(base)
        assert warnings == []
