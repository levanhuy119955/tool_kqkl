"""Bảng TỔNG HỢP GIỜ LÀM THÊM trong KPI tháng: python -m pytest tests/test_kpi_overtime.py -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import load_workbook

import task_bao_cao_kpi as kpi

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "template", kpi.TEMPLATE_4_WEEKS)


def _ws():
    return load_workbook(TEMPLATE).active


def test_lines_and_total():
    ws = _ws()
    weeks = kpi.calculate_weeks_for_target_month(11, 2026)      # tuần 45..48
    hours = {45: 0, 46: 0, 47: 2.5, 48: 1.5}
    problems = kpi.write_overtime(ws, weeks, lambda acc, w: hours[w["week_num"]], lambda m: None)
    assert problems == []
    assert ws["K2"].value == "Tuần 47 làm thêm 2.5 giờ\nTuần 48 làm thêm 1.5 giờ"
    assert ws["K3"].value == "4 giờ"


def test_missing_week_is_problem():
    ws = _ws()
    weeks = kpi.calculate_weeks_for_target_month(11, 2026)
    problems = kpi.write_overtime(ws, weeks, lambda acc, w: None if w["week_num"] == 45 else 0, lambda m: None)
    assert len(problems) == 1 and "Tuần 45" in problems[0]
    assert ws["K2"].value == "Không làm thêm" and ws["K2"].comment is not None
    assert ws["K3"].value == "0 giờ"
