"""ICD liên kết bản 2 (05/11/2026): có Work thì không cần từ khóa; NV giữ ICD phải có trong danh sách NV của Work đó.
Chạy: python -m pytest tests/test_mail_ai_link_v2.py -q"""
import pytest

qr = pytest.importorskip("mail_ai.queue_runner")


def _rows():
    return [
        {"incident_id": "100", "is_open": True, "description": "Mời GH CKS", "handler": "ThaoHTe", "work_id": "119"},
        {"incident_id": "101", "is_open": True, "description": "lỗi ký số", "handler": "KyThuatA", "work_id": "59"},
        {"incident_id": "102", "is_open": True, "description": "khách mua", "handler": "Kho_Hanxa", "work_id": "119"},
    ]


@pytest.fixture
def rules(monkeypatch):
    r = {"labels": {"CongNoCA": {"enabled": True, "keywords": [], "work_ids": ["119", "236"]},
                    "Tron": {"enabled": True, "keywords": ["gh cks"], "work_ids": []},
                    "Rong": {"enabled": True, "keywords": [], "work_ids": []}},
         "exclude_keywords": ["thu hồi"], "pool_prefix": "kho_", "mst_guard": True}
    monkeypatch.setattr(qr, "RULES", r)
    monkeypatch.setattr(qr, "EXCLUDE_DESC_KEYWORDS", r["exclude_keywords"])
    monkeypatch.setattr(qr, "POOL_HANDLER_PREFIX", "kho_")
    return r


def test_work_list_no_keyword_needed(rules):
    # mô tả "Mời GH CKS" không chứa từ khóa nào (danh sách rỗng) nhưng đúng Work 119 -> vẫn nối; Work 59 và Kho bị loại
    assert qr.find_related_open_icd(_rows(), "CongNoCA")["incident_id"] == "100"


def test_handler_must_be_staff_of_work(rules):
    staff = {"119": {"hoatrt"}, "236": {"thuypts"}}
    assert qr.find_related_open_icd(_rows(), "CongNoCA", staff_of=staff.get) is None
    staff["119"].add("thaohte")
    assert qr.find_related_open_icd(_rows(), "CongNoCA", staff_of=staff.get)["handler"] == "ThaoHTe"


def test_handler_must_be_staff_of_link_work(rules):
    # 20/11: NV _CTV có ở Work 119 nhưng không có ở Work liên kết 136 -> không chọn (trước đây lỗi rồi chuyển cả hồ sơ)
    staff = {"119": {"thaohte"}, "136": {"hoatrt"}}
    assert qr.find_related_open_icd(_rows(), "CongNoCA", staff_of=staff.get) is None
    staff["136"].add("thaohte")
    assert qr.find_related_open_icd(_rows(), "CongNoCA", staff_of=staff.get)["handler"] == "ThaoHTe"


def test_staff_list_unreadable_skips_check(rules):
    assert qr.find_related_open_icd(_rows(), "CongNoCA", staff_of=lambda w: None)["incident_id"] == "100"


def test_empty_work_list_still_needs_keyword(rules):
    assert qr.find_related_open_icd(_rows(), "Tron")["incident_id"] == "100"      # mọi Work + có từ khóa
    assert qr.find_related_open_icd(_rows(), "Rong") is None                      # mọi Work + không từ khóa -> tắt


# ---------- đợt 2: so khớp hồ sơ khác (hàm thuần, không đụng CCS)
def _plain(s):
    import task_gan_thu
    return task_gan_thu.plain(s)


def test_profile_match_rules():
    from mail_ai.ho_so_khac import pure_profile_match
    info = {"msts": [], "phones": ["0912345678"], "emails": ["ketoan@abc.vn"]}
    prof = {"cid": "1", "name": "Công ty TNHH ABC Việt Nam", "phones": [], "emails": ["ketoan@abc.vn"]}
    mail = _plain("Chào Bkav, Công ty TNHH ABC Việt Nam đã chuyển khoản")
    assert pure_profile_match(prof, {"mst"}, info, mail, _plain) == "trùng MST"
    assert pure_profile_match(prof, {"email"}, info, mail, _plain) == "trùng email + tên"
    assert pure_profile_match(prof, {"email", "phone"}, info, mail, _plain) == "trùng email + SĐT"
    assert pure_profile_match(prof, {"email"}, info, _plain("đã chuyển khoản"), _plain) == ""   # chỉ email -> chưa đủ
    other = {**prof, "emails": ["khac@xyz.vn"]}             # hồ sơ khác email -> chỉ trùng SĐT
    assert pure_profile_match(other, {"phone"}, info, mail, _plain) == ""                       # chỉ SĐT -> chưa đủ


def test_icd_must_mention_mail_identifier():
    from mail_ai.ho_so_khac import icd_mentions
    info = {"msts": ["0101234567"], "phones": ["0912345678"], "emails": ["ketoan@abc.vn"]}
    assert icd_mentions("Mời GH CKS MST 0101234567", info, _plain).startswith("MST")
    assert icd_mentions("KH gọi 0912 345 678", info, _plain).startswith("SĐT")
    assert icd_mentions("gửi báo giá tới KETOAN@abc.vn", info, _plain).startswith("email")
    assert icd_mentions("Mời GH CKS MST 0109999999", info, _plain) == ""


def test_outcome_shows_other_profile_trial():
    from web.tasks.xu_ly_mail_ai import outcome
    rows = [{"category": "CongNoCA", "confidence": 0.9, "applied": "WOULD_LINK_OTHER_PROFILE",
             "linked_to_handler": "ThaoHTe", "reasoning": "hồ sơ 123: trùng MST; ICD nhắc MST 0101234567"},
            {"category": "CongNoCA", "confidence": 0.9, "applied": "CAP_NHAT_THU_OK",
             "reasoning": "cập nhật 1 thư, chuyển sang Work 236 – Công nợ CA (trạng thái CongNoCA)"}]
    kind, text, _ = outcome(rows, dry=False)
    assert kind == "done" and "sẽ nối cho ThaoHTe" in text


# ---------- NKXL gọn: bỏ dòng trống, dài quá thì cắt (không chuyển NV vì độ dài)
def test_nkxl_no_blank_lines():
    from mail_ai.cap_nhat_thu import shorten_nkxl
    out = shorten_nkxl("Gửi từ: A [a@x.vn]\nTiêu đề: Re: báo giá\nNgày gửi: 05/11\n\n\nChào em,\n\n\n\nChị gửi UNC\n\n")
    assert "\n\n" not in out and "Chào em,\nChị gửi UNC" in out


def test_fit_nkxl_cuts_instead_of_failing():
    from mail_ai.cap_nhat_thu import fit_nkxl, NKXL_TOTAL_MAX
    assert fit_nkxl("ngắn", "1000") == "ngắn"
    long = "x" * 5000
    assert len(fit_nkxl(long, "1000")) <= 1000 and fit_nkxl(long, "1000").endswith("xem đầy đủ trong thư]")
    assert len(fit_nkxl(long, None)) <= NKXL_TOTAL_MAX
    assert len(fit_nkxl(long, "9999")) <= NKXL_TOTAL_MAX          # ô cho dài hơn vẫn giữ mức an toàn của CCS


def test_cut_note_has_mail_link():
    from mail_ai.cap_nhat_thu import fit_nkxl, shorten_nkxl, mail_link
    link = mail_link("https://ccs3.bkav.com", 111, 222)
    out = fit_nkxl("y" * 5000, "1000", link)
    assert len(out) <= 1000 and out.endswith(f"xem đầy đủ trong thư: {link}]")
    assert shorten_nkxl("Tiêu đề: a\n" + "z" * 3000, 100, link=link).endswith(f"{link}]")


def test_ambiguous_number_searched_as_mst_first(monkeypatch):
    """log 870: 'Công ty X (0301939611)' – số 10 chữ số đầu 03 bị coi là SĐT -> vẫn tra kiểu MST (trước SĐT) và khớp hồ sơ"""
    from unittest.mock import MagicMock
    import task_gan_thu as tg
    from mail_ai import ho_so_khac
    calls = []

    class FakeCcs:
        def __init__(self, page, log):
            pass

        def _on_dialog(self, d):
            pass

        def search_product(self, prod, v):
            calls.append(("mst", prod, v))
            return [{"cid": "1674011", "name": "Cty Triệu Du Bổn"}] if prod == "CA" else []

        def search_customer(self, kind, v):
            calls.append((kind, v))
            return []

    monkeypatch.setattr(tg, "Ccs", FakeCcs)
    monkeypatch.setattr(ho_so_khac, "read_profile_icds", lambda *a, **k: [{"incident_id": "155730746"}])
    monkeypatch.setattr(ho_so_khac, "read_icd_text", lambda *a, **k: "GH CKS MST 0301939611")
    icd = {"incident_id": "155730746", "handler": "NhanNTe", "description": ""}
    mail = {"subject": "Gia hạn CKS - Công ty Triệu Du Bổn (0301939611)", "body": "Gửi hồ sơ gia hạn", "sender": "kh@abc.vn"}
    res = ho_so_khac.find_other_profile_icd(MagicMock(), "https://ccs", mail, "4533312", "GHPS", lambda rows: icd,
                                            log=lambda *a: None)
    assert ("mst", "CA", "0301939611") in calls
    assert calls.index(("mst", "CA", "0301939611")) < calls.index(("phone", "0301939611"))
    assert res["status"] == "one" and res["icd"]["handler"] == "NhanNTe" and "trùng MST" in res["why"]
