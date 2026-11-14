"""14/11: Ghi chú NV tăng cường KD tách ra dòng riêng trong Báo cáo đầu ngày.
Chạy: python -m pytest tests/test_bao_cao_tang_cuong_kd.py -q (tại tool_kqkl). Không mở trình duyệt / Sheets."""
import datetime

import task_bao_cao_ngay as bc


def test_split_notes():
    leave, kd = bc.split_notes(["PhuongDM, ThanhTTb, ThuyTRT tăng cường KD", "DIepLTd"])
    assert leave == ["DIepLTd"] and kd == ["PhuongDM", "ThanhTTb", "ThuyTRT"]
    assert bc.split_notes(["AnhBTVd nghỉ phép", "HuyLV Tăng cường kinh doanh"]) == (["AnhBTVd"], ["HuyLV"])


def test_build_report_kd_line():
    text = bc.build_report(datetime.date(2026, 11, 13), "96.98%", "ok", "1 (DIepLTd)", ["PhuongDM", "ThanhTTb", "ThuyTRT"])
    assert text.splitlines()[-2:] == ["- Số NV nghỉ phép: 1 (DIepLTd)",
                                      "- Số NV tăng cường KD: 3 (PhuongDM, ThanhTTb, ThuyTRT)"]
    assert "tăng cường" not in bc.build_report(datetime.date(2026, 11, 13), "x", "y", "0")
