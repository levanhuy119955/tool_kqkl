# 12/11: thư mới đến trong lúc xử lý -> đọc lại danh sách ngay trước Ghi lại, còn thư thì KHÔNG Ghi lại
import mail_ai.cap_nhat_thu as c


class FakePage:
    def __init__(self):
        self.filled = False

    def locator(self, *_a, **_k):
        page = self

        class L:
            def fill(self, *_a, **_k):
                page.filled = True
        return L()


def _plan():
    return {"ok": True, "main": "1", "main_text": "Tiêu đề: x\nnội dung", "junk": [], "main_pending": True,
            "merged": [], "extra_requests": [], "max_len": None, "page_ready": True}


def _setup(monkeypatch, left):
    monkeypatch.setattr(c, "_on_profile", lambda *a, **k: True)
    monkeypatch.setattr(c, "_update_one_mail", lambda *a, **k: None)
    monkeypatch.setattr(c, "_unprocessed_mail_ids", lambda *a, **k: list(left))
    monkeypatch.setattr(c, "_log_entries", lambda *a, **k: [])


def test_new_mail_blocks_save(monkeypatch):
    _setup(monkeypatch, ["72421491"])
    page = FakePage()
    r = c.cap_nhat_thu(page, "https://x", "k", "i", "1", 5, "KXL", False, plan=_plan())
    assert r["applied"] == "CAP_NHAT_THU_LOI" and "72421491" in r["reasoning"]
    assert not page.filled          # chưa điền NKXL / chưa Ghi lại
