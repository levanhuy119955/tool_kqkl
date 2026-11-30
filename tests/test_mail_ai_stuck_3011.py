"""30/11: hồ sơ kẹt AI xử lý tiếp – nhận ra ICD liên kết / phụ đã tạo ở lần làm dở để không tạo trùng.
Chạy: python -m pytest tests/test_mail_ai_stuck_3011.py -q"""
from mail_ai import queue_runner as q


def row(iid, work, handler="", desc="", is_open=True):
    return {"incident_id": iid, "work_id": work, "handler": handler, "description": desc, "is_open": is_open}


def use_tmp_state(monkeypatch, tmp_path):
    monkeypatch.setattr(q, "HANDLED_PATH", tmp_path / "handled.json")


def test_found_by_description(monkeypatch, tmp_path):
    use_tmp_state(monkeypatch, tmp_path)
    rows = [row("1", "136", "PhuongDM", "Link thư: https://x/MailContent.aspx?Mail_Id=7458&Incident_Id=9\nabc")]
    assert q.find_created_icd(rows, "7458", "136", "phuongdm")[0] == "1"


def test_mail_id_prefix_and_other_nv_not_match(monkeypatch, tmp_path):
    use_tmp_state(monkeypatch, tmp_path)
    rows = [row("1", "136", "PhuongDM", "Mail_Id=74581&x"),          # mã thư khác (dài hơn)
            row("2", "136", "AnhPTL", "Mail_Id=7458&x"),             # NV khác
            row("3", "60", "PhuongDM", "Mail_Id=7458&x"),            # Work khác
            row("4", "136", "PhuongDM", "Mail_Id=7458&x", False)]    # đã đóng
    assert q.find_created_icd(rows, "7458", "136", "PhuongDM")[0] is None


def test_icd_phu_any_handler(monkeypatch, tmp_path):
    use_tmp_state(monkeypatch, tmp_path)
    rows = [row("5", "314", "", "Link thư: …Mail_Id=7458&…\n[AI] MuaeHD: …")]
    assert q.find_created_icd(rows, "7458", "314")[0] == "5"


def test_found_by_tool_record(monkeypatch, tmp_path):
    use_tmp_state(monkeypatch, tmp_path)
    q._remember("created", q._created_key("7458", "136", "GHPS"), "8")
    assert q.find_created_icd([row("8", "136", "PhuongDM", "mô tả cũ")], "7458", "136", "PhuongDM", "GHPS")[0] == "8"
    # lần làm lại chọn NV khác cho cùng yêu cầu -> vẫn coi là đã tạo (sổ theo thư + Work + nhãn, không theo NV)
    assert q.find_created_icd([row("8", "136", "PhuongDM", "mô tả cũ")], "7458", "136", "AnhPTL", "GHPS")[0] == "8"
    # sổ ghi đã tạo nhưng ICD không còn mở -> "" (đã có, không tạo lại, không gán trạng thái)
    assert q.find_created_icd([], "7458", "136", "PhuongDM", "GHPS")[0] == ""
    # nhãn khác (yêu cầu phụ khác của cùng thư) -> chưa tạo
    assert q.find_created_icd([], "7458", "136", "PhuongDM", "MuaeHD")[0] is None


def test_no_mail_id_never_matches(monkeypatch, tmp_path):
    use_tmp_state(monkeypatch, tmp_path)
    assert q.find_created_icd([row("1", "136", "X", "Mail_Id=1")], None, "136", "X")[0] is None
