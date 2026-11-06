import datetime
import unittest

import task_xep_lich
from duty_auto import session_plan


class DutyAutoSessionPlanTests(unittest.TestCase):
    def test_pm_shift_keeps_assigned_staff_in_ccs_even_when_role_is_goi(self):
        day = datetime.date(2026, 10, 31)
        roster_cfg = {
            "shifts": [
                {
                    "id": "t7_chieu",
                    "name": "Chiều Thứ 7 (13h-17h)",
                    "days": "sat",
                    "kind": "pm",
                    "ccs_row": "Ca trực 13h - 17h",
                    "ccs_dist": "Ca trực 13h - 17h",
                    "count": 1,
                    "push": True,
                }
            ]
        }
        staff = [{"acc": "AnhNHv", "dept": "p1", "sml": "1234"}]
        work = {
            task_xep_lich.work_key("AnhNHv", day.isoformat(), "t7_chieu"): {
                "primary": "goi",
                "extras": [],
            }
        }
        cells = {(day.isoformat(), "t7_chieu"): ["AnhNHv"]}

        plan = session_plan(roster_cfg, cells, work, day, staff)

        self.assertIn("m1300", plan)
        self.assertTrue(
            any(
                row["row"] == "Ca trực 13h - 17h" and row["accs"] == ["AnhNHv"]
                for row in plan["m1300"]["pm_rows"]
            )
        )

    def test_morning_goi_staff_can_open_work59_in_morning_shift(self):
        day = datetime.date(2026, 10, 31)
        roster_cfg = {
            "shifts": [
                {
                    "id": "t7_early",
                    "name": "Trực sớm Thứ 7 (7h30-11h30)",
                    "days": "sat",
                    "kind": "early",
                    "ccs_row": "AC (Thứ 7: 7h30-11h30)",
                    "ccs_dist": "AC (Thứ 7: 7h30-11h30)",
                    "count": 1,
                    "push": True,
                },
                {
                    "id": "t7_sang",
                    "name": "Sáng Thứ 7 (8h-12h)",
                    "days": "sat",
                    "kind": "am",
                    "ccs_row": "Sáng Thứ 7 (8h-12h)",
                    "ccs_dist": "Sáng Thứ 7 (8h-12h)",
                    "count": 1,
                    "push": True,
                },
            ]
        }
        staff = [
            {"acc": "AnhNHv", "dept": "p1", "sml": "1234"},
            {"acc": "DungNGTp", "dept": "p1", "sml": "5678"},
            {"acc": "TuanTT", "dept": "p1", "sml": "9999"},
        ]
        work = {
            task_xep_lich.work_key("AnhNHv", day.isoformat(), "t7_sang"): {
                "primary": "goi",
                "extras": [],
            },
            task_xep_lich.work_key("DungNGTp", day.isoformat(), "t7_sang"): {
                "primary": "goi",
                "extras": [],
            },
            task_xep_lich.work_key("TuanTT", day.isoformat(), "t7_early"): {
                "primary": "nghe",
                "extras": [],
            },
        }
        cells = {
            (day.isoformat(), "t7_early"): ["TuanTT"],
            (day.isoformat(), "t7_sang"): ["AnhNHv", "DungNGTp"],
        }

        plan = session_plan(roster_cfg, cells, work, day, staff)

        self.assertIn("m0730", plan)
        self.assertIn("m0800", plan)
        self.assertEqual(plan["m0800"]["w59"], ["AnhNHv", "DungNGTp"])
        self.assertIn("TuanTT", plan["m0800"]["w59_close"])

    def test_pm_shift_does_not_close_goi_people_when_goi_present(self):
        day = datetime.date(2026, 10, 31)
        roster_cfg = {
            "shifts": [
                {
                    "id": "t7_early",
                    "name": "Trực sớm Thứ 7 (7h30-11h30)",
                    "days": "sat",
                    "kind": "early",
                    "ccs_row": "AC (Thứ 7: 7h30-11h30)",
                    "ccs_dist": "AC (Thứ 7: 7h30-11h30)",
                    "count": 1,
                    "push": True,
                },
                {
                    "id": "t7_chieu",
                    "name": "Chiều Thứ 7 (13h-17h)",
                    "days": "sat",
                    "kind": "pm",
                    "ccs_row": "Ca trực 13h - 17h",
                    "ccs_dist": "Ca trực 13h - 17h",
                    "count": 1,
                    "push": True,
                },
            ]
        }
        staff = [
            {"acc": "AnhNHv", "dept": "p1", "sml": "1234"},
            {"acc": "TuanTT", "dept": "p1", "sml": "9999"},
        ]
        work = {
            task_xep_lich.work_key("TuanTT", day.isoformat(), "t7_early"): {
                "primary": "nghe",
                "extras": [],
            },
            task_xep_lich.work_key("AnhNHv", day.isoformat(), "t7_chieu"): {
                "primary": "goi",
                "extras": [],
            },
            task_xep_lich.work_key("TuanTT", day.isoformat(), "t7_chieu"): {
                "primary": "nghe",
                "extras": [],
            },
        }
        cells = {
            (day.isoformat(), "t7_early"): ["TuanTT"],
            (day.isoformat(), "t7_chieu"): ["AnhNHv", "TuanTT"],
        }

        plan = session_plan(roster_cfg, cells, work, day, staff)

        self.assertIn("m0730", plan)
        self.assertIn("m1300", plan)
        # quy tắc 03/11: hết ca giữa ngày -> ngắt ngay ở mốc hết ca (11:30), không đợi tới 13:00
        self.assertIn("TuanTT", plan["m1130"]["w59_close"])
        self.assertNotIn("AnhNHv", plan["m1300"]["w59_close"])
        self.assertEqual(plan["m1300"]["w59"], ["AnhNHv"])        # chiều có Gọi đi -> chỉ nhóm Gọi nhận 59


if __name__ == "__main__":
    unittest.main()
