"""Sheet 'Cham cong' trong file KPI tháng (02/12). Chạy: python -m pytest tests/test_kpi_cham_cong_sheet.py -q"""
from openpyxl import Workbook

import task_xep_lich as xl
from web import cham_cong_store as cc, config_store

W47, W48 = "2026-W47", "2026-W48"          # 13/11 – 19/11, 20/11 – 26/11


def _roster(monkeypatch, done):
    cfg = xl.default_cfg()
    monkeypatch.setattr(config_store, "_entry", lambda *a: {"data": {xl.CFG_KEY: cfg, xl.DONE_KEY: done}})


def test_roster_duty_counts_weekdays_once_per_day(monkeypatch):
    _roster(monkeypatch, {
        "2026-11-13": {"t26_ca4": ["TuanTT"], "t26_ca5": ["LongLQ"]},           # Thứ 6
        "2026-11-14": {"t7_ca4": ["TuanTT"]},                                  # Thứ 7: không tính
        "2026-11-16": {"t26_ca4": ["tuantt"], "t26_ca5": ["LongLQ"], "t26_ca6": ["LongLQ"]},   # Ca 5 + Ca 6 cùng ngày = 1
        "2026-11-19": {"t26_ca6": ["AnNV"]},
    })
    duty = cc.roster_duty(1, [W47, W48])
    assert duty[W47] == {"tuantt": (2, 0), "longlq": (0, 2), "annv": (0, 1)}
    assert duty[W48] is None                                                   # chưa chốt


def test_month_sheet_layout_and_totals():
    week = cc.empty_week(W47, [{"acc": "TuanTT", "group": "Nghe"}, {"acc": "LongLQ", "group": "Gọi"}])
    week["cells"]["att"]["TuanTT"] = {"t6S": 1, "t6C": 1, "t2S": 1}
    week["cells"]["ot"]["TuanTT"] = {"t7": 2, "t2": 0.5, "cn": 4, "le": 8}
    week["cells"]["err"]["TuanTT"] = {"n": 1}
    week["notes"]["err"]["TuanTT"] = "Để tồn KH quá hạn"
    week["cells"]["chat"]["LongLQ"] = {"t2": 1, "t3": 3}
    ws = Workbook().active
    problems = cc.month_sheet(ws, [W47, W48], {W47: week}, {W47: {"tuantt": (2, 0), "longlq": (0, 3)}, W48: None})
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    assert rows[0][2] == cc.week_title(W47) and rows[0][15] == "Số ca giảm trừ"
    assert rows[3][:2] == [1, "TuanTT"] and rows[3][14] == 3 and rows[3][15] == 2          # Tổng buổi, ca giảm trừ
    head = rows[6]
    t1, t2 = rows[7], rows[8]
    col = {h: i for i, h in enumerate(head) if h}
    assert t1[col["Tổng số giờ\nlàm thêm"]] == 2.5                       # T6→T5 gồm Thứ 7, không gồm CN + lễ
    assert t1[col["CN"]] == 4 and t1[col["Số tiền phạt"]] == cc.FINE and t1[col["Lý do"]] == "Để tồn KH quá hạn"
    assert t2[col["Trực Ca 5-6"]] == 600000 and t2[col["Số giờ care\nchat"]] == 4
    assert t2[col["Thưởng KDOL/\nCông nợ"]] is None and t2[col["Số ngày nghỉ\ntrong tháng"]] is None
    assert len(problems) == 1 and "chưa có tuần" in problems[0]            # W48 thiếu trên tab Chấm công
