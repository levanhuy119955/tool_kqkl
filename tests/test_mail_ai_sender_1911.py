"""ICD liên kết theo NV gửi thư (19/11): đọc chữ ký, tên -> tài khoản, chọn ICD của người gửi."""
from mail_ai import nguoi_gui as ng
from mail_ai import queue_runner as q

BODY = """Dear BKAV teams,
Mình gửi lại bản đã cập nhật!
Vào Thứ 2, 9 thg 11, 2026 vào lúc 16:22 Bkav Corporation <bkavca@bkav.com> đã viết:
Chào chị Thi,
Thân mến,

____________________________________________

Nguyễn Thị Khánh Linh

Staff ID: 10393

Chuyên viên
"""
LINH = {"name": "Nguyễn Thị Khánh Linh", "staff_id": "10393"}


def test_find_sender():
    assert ng.find_sender(BODY) == LINH
    assert ng.find_sender("Cảm ơn Bkav") is None


def test_account_rule():
    assert ng.account_prefix("Lê Văn Huy") == "HuyLV"
    assert ng.account_prefix("Đỗ Minh Phương") == "PhuongDM"
    assert ng.is_sender_account("LinhNTKe", LINH)
    assert ng.is_sender_account("HuyLVa", {"name": "Lê Văn Huy"})
    assert not ng.is_sender_account("LinhNTKeb", LINH)
    assert not ng.is_sender_account("GiangNTLb", LINH)


def test_full_name_disambiguates():
    names = ng.parse_full_names(["HuyLV [Lê Văn Huy] - Ca 1", "HuyLVa [Lê Viết Huy] - Ca 1", "AnhLVb [AnhLVb] - Ca 19"])
    assert names == {"huylv": "Lê Văn Huy", "huylva": "Lê Viết Huy"}
    assert ng.is_sender_account("HuyLV", {"name": "Lê Văn Huy"}, names)
    assert not ng.is_sender_account("HuyLVa", {"name": "Lê Văn Huy"}, names)


def _row(iid, handler, work, open_=True):
    return {"incident_id": str(iid), "is_open": open_, "description": "x", "handler": handler, "work_id": str(work)}


def test_pick_sender_icd_any_work(monkeypatch):
    monkeypatch.setitem(q.RULES["labels"], "eHDKT", {"enabled": True, "work_ids": ["418"]})
    rows = [_row(1, "HungNHh", 418), _row(2, "LinhNTKe", 126), _row(3, "LinhNTKe", 418, open_=False), _row(9, "X", 1)]
    row, _ = q.find_sender_open_icd(rows, "eHDKT", LINH, {}, exclude_incident_id="9")
    assert row["incident_id"] == "2"          # Work 126 chưa cấu hình vẫn nối (log cảnh báo ở queue_runner)


def test_prefer_configured_work_then_two_accounts(monkeypatch):
    monkeypatch.setitem(q.RULES["labels"], "eHDKT", {"enabled": True, "work_ids": ["418"]})
    row, _ = q.find_sender_open_icd([_row(5, "LinhNTKe", 126), _row(4, "LinhNTKe", 418)], "eHDKT", LINH)
    assert row["incident_id"] == "4"
    row, why = q.find_sender_open_icd([_row(5, "HuyLV", 418), _row(4, "HuyLVa", 418)], "eHDKT", {"name": "Lê Văn Huy"})
    assert row is None and "nhiều tài khoản" in why


def test_label_not_enabled(monkeypatch):
    monkeypatch.setitem(q.RULES["labels"], "HTKT", {"enabled": False})
    assert q.find_sender_open_icd([_row(2, "LinhNTKe", 59)], "HTKT", LINH)[0] is None


def test_staff_id_exact(monkeypatch):
    ids = ng.parse_ids([("0", "---Chọn nhân viên---"), ("10393", "LinhNTKe - 10393"),
                        ("8523", "HuyLV [Lê Văn Huy] - Ca 1"), ("10247", "KhoGHB_DCN_DHD [HuyLV] - Ca 1")])
    assert ids == {"10393": "linhntke", "8523": "huylv"}
    assert ng.is_sender_account("LinhNTKe", LINH, ids=ids)
    assert not ng.is_sender_account("LinhNTK", LINH, ids=ids)          # đúng tên nhưng sai ID -> không phải
    huy = {"name": "Lê Văn Huy", "staff_id": "8523"}
    rows = [_row(5, "HuyLV", 418), _row(4, "HuyLVa", 418)]
    monkeypatch.setitem(q.RULES["labels"], "eHDKT", {"enabled": True, "work_ids": ["418"]})
    assert q.find_sender_open_icd(rows, "eHDKT", huy, ids=ids)[0]["incident_id"] == "5"


def test_non_numeric_staff_id_matches_by_name():
    body = "Trân trọng!\n\n______\nVũ Minh Xuân\n\nStaff ID: #HT80\nCustomer Care"
    s = ng.find_sender(body)
    assert s == {"name": "Vũ Minh Xuân", "staff_id": "HT80"}
    assert ng.find_sender("Nguyễn Văn A\nStaff ID: #AC5063")["staff_id"] == "AC5063"
    assert ng.is_sender_account("XuanVM", s, ids={"8523": "huylv"})        # không có ID trên CCS -> theo tên
    assert ng.find_sender("Lê Văn B\nStaff ID: ID") is None                  # rác trong log server
