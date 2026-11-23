"""Chặn cứng: 1 ngày chỉ chốt 1 loại lịch – lịch lễ HOẶC lịch thường (anh HuyLV 23/11)"""
import task_xep_lich as xl

CFG = {"shifts": [{"id": "sat_am", "name": "Sáng T7", "days": "sat"},
                  {"id": xl.HOL_CA1_ID, "name": "Ca lễ 1", "days": "hol"}]}
DAY = "2026-11-28"


def test_hol_blocked_by_weekly():
    done = {DAY: {"sat_am": ["HungNHH"], "_at": "x"}}
    out = xl.roster_overlap(CFG, {(DAY, xl.HOL_CA1_ID): ["TaoDV"]}, hol=True, done=done)
    assert out == ["28/11/2026 – Sáng T7: HungNHH"]


def test_weekly_blocked_by_hol():
    done = {DAY: {xl.HOL_CA1_ID: ["TaoDV"], "_work": {}}}
    assert xl.roster_overlap(CFG, {(DAY, "sat_am"): ["HungNHH"]}, hol=False, done=done)


def test_ok_cases():
    # ngày thường đã gỡ hết người (ô rỗng) -> chốt lễ được; chốt lại cùng loại -> được; bản nháp ngày đó trống -> được
    assert not xl.roster_overlap(CFG, {(DAY, xl.HOL_CA1_ID): ["TaoDV"]}, hol=True, done={DAY: {"sat_am": []}})
    assert not xl.roster_overlap(CFG, {(DAY, "sat_am"): ["A"]}, hol=False, done={DAY: {"sat_am": ["B"]}})
    assert not xl.roster_overlap(CFG, {(DAY, "sat_am"): []}, hol=False, done={DAY: {xl.HOL_CA1_ID: ["TaoDV"]}})
