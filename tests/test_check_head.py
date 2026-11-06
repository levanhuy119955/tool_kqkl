"""Tóm tắt lượt Rà soát cho tab 📅 Hôm nay (06/11).
Chạy: python -m pytest tests/test_check_head.py -q  (tại thư mục tool_kqkl). Không mở trình duyệt / tổng đài / CCS."""
from web.tasks import cau_hinh_truc as t


def test_khong_co_gi_moi():
    assert t._check_head([], [], [], [], [], [], []) == []


def test_lech_va_loi_dem_rieng():
    head = t._check_head(["a"], [], ["[voipca] lệch x", "[LỖI] mạng", "[voipcg] lệch y"], [], [], [], ["mạng"])
    assert head == ["lịch trực đổi 1 chỗ", "tổng đài lệch lịch 2 chỗ", "1 lỗi"]


def test_du_cac_muc_theo_thu_tu():
    head = t._check_head([1], [1], ["x"], [1, 2], [1], [1], [])
    assert head == ["lịch trực đổi 1 chỗ", "có người sửa tay tổng đài (1)", "tổng đài lệch lịch 1 chỗ",
                    "đã tự sửa 2 chỗ", "hết lệch 1 chỗ", "kế hoạch đổi 1 mốc"]
