"""Luật 19/11: nhiều NV khác nhau cùng có ICD phù hợp -> không lấy ICD mới nhất mà gọi bộ chọn (MST / SĐT / NKXL / AI).
Chạy: python -m pytest tests/test_link_chooser_1911.py -q"""
import pytest

qr = pytest.importorskip("mail_ai.queue_runner")


def _row(iid, handler, work="119"):
    return {"incident_id": str(iid), "is_open": True, "description": "Mời GH CKS", "handler": handler, "work_id": work}


@pytest.fixture(autouse=True)
def rules(monkeypatch):
    r = {"labels": {"GHPS": {"enabled": True, "keywords": [], "work_ids": ["119"]}},
         "exclude_keywords": ["thu hồi"], "pool_prefix": "kho_", "mst_guard": True}
    monkeypatch.setattr(qr, "RULES", r)
    monkeypatch.setattr(qr, "EXCLUDE_DESC_KEYWORDS", r["exclude_keywords"])
    monkeypatch.setattr(qr, "POOL_HANDLER_PREFIX", "kho_")


def test_two_nv_calls_chooser():
    seen = []
    pick = lambda found: seen.append([r["incident_id"] for r in found]) or found[0]
    got = qr.find_related_open_icd([_row(1, "A"), _row(2, "B")], "GHPS", chooser=pick)
    assert seen == [["1", "2"]] and got["incident_id"] == "1"        # bộ chọn quyết định, không phải ICD mới nhất


def test_one_nv_many_icd_keeps_newest_without_chooser():
    boom = lambda found: (_ for _ in ()).throw(AssertionError("không được gọi"))
    assert qr.find_related_open_icd([_row(1, "A"), _row(5, "a")], "GHPS", chooser=boom)["incident_id"] == "5"


def test_ambiguous_passed_through():
    amb = {"_ambiguous": True, "candidates": [], "why": "x"}
    assert qr.find_related_open_icd([_row(1, "A"), _row(2, "B")], "GHPS", chooser=lambda f: amb) is amb


def test_no_chooser_old_behaviour():
    assert qr.find_related_open_icd([_row(1, "A"), _row(2, "B")], "GHPS")["incident_id"] == "2"
