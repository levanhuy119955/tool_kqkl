"""Thư mẫu kỹ thuật: nhóm hóa đơn (eHĐ/eQLHĐ/eCT/AIBooks) -> eHDKT (Work 418), sản phẩm khác -> HTKT (Work 59)."""
from mail_ai.thu_mau import suggest


def test_eqlhd_only_ehdkt():
    lab = suggest("Thư hỗ trợ kỹ thuật từ Trung tâm Kỹ thuật Bkav eQLHĐ")["labels"]
    assert "eHDKT" in lab and "HTKT" not in lab


def test_aibooks_ehdkt():
    lab = suggest("Thư hỗ trợ kỹ thuật từ Trung tâm Kỹ thuật Bkav AIBooks")["labels"]
    assert "eHDKT" in lab and "HTKT" not in lab


def test_cks_htkt():
    lab = suggest("Thư hỗ trợ kỹ thuật – Chữ ký số Bkav CA")["labels"]
    assert "HTKT" in lab and "eHDKT" not in lab


def test_mixed_both():
    lab = suggest("Thư hỗ trợ kỹ thuật từ Trung tâm Khách hàng Bkav",
                  ["Hướng dẫn Reset PIN token", "Hướng dẫn sử dụng Bkav eQLHĐ"])["labels"]
    assert {"HTKT", "eHDKT"} <= set(lab)


def test_subject_tags_stripped():
    from mail_ai.thu_mau import norm_subject
    want = "thu ho tro tu trung tam cham soc khach hang ca"
    assert norm_subject("Re: [SPAM] Thư hỗ trợ từ Trung tâm Chăm sóc khách hàng CA") == want
    assert norm_subject("RE: {EXTERNAL} Thư hỗ trợ từ Trung tâm Chăm sóc khách hàng CA") == want
    assert norm_subject("[External]Thư hỗ trợ từ Trung tâm Chăm sóc khách hàng CA") == want
    assert norm_subject("Spam rác: Thư hỗ trợ") == "spam rac: thu ho tro"      # chữ 'spam' thường không bị bỏ
