"""09/11 tối ưu Mail AI (A/B/E): precheck dùng lại trang đang mở + nội dung thư đã đọc; dòng đo thời gian.
Chạy: python -m pytest tests/test_mail_ai_perf_0911.py -q"""
from mail_ai import cap_nhat_thu as c


class FakePage:
    def __init__(self, url):
        self.url = url
        self.goto_calls = 0
        self.context = self

    def new_page(self):              # read_mail_text mở tab mới -> KHÔNG được gọi khi đã có known_texts
        raise AssertionError("không được mở tab đọc lại thư")

    def goto(self, *a, **k):
        self.goto_calls += 1

    def wait_for_timeout(self, ms):
        pass

    def query_selector(self, sel):
        return object()              # có ô NKXL + radio trạng thái

    def get_attribute(self, sel, name):
        return "2000"

    def evaluate(self, js, arg=None):
        if "OpenICDProcessDetail" in js:
            return None
        if "rbSelectedICD" in js:
            return "AI_XL_Mail"      # chủ hồ sơ
        return ["111"]               # thư chưa xử lý


MAIL = "Gửi từ: KH [a@b.vn]\nTiêu đề: Hỏi\nNgày gửi: 09/11\nNội dung thư"


def test_plan_reuses_page_and_text():
    page = FakePage("https://ccs/Support.aspx?Customer_Id=1&Incident_Id=99&Work_Id=126")
    plan = c._plan(page, "https://ccs", "1", "99", "111", 5, "AI_XL_Mail",
                   reuse_page=True, known_texts={"111": MAIL})
    assert plan["ok"] and plan["main"] == "111"
    assert page.goto_calls == 0


def test_plan_reloads_when_other_page():
    page = FakePage("https://ccs/Support.aspx?Customer_Id=1&Incident_Id=12345&Work_Id=126")
    c._plan(page, "https://ccs", "1", "99", "111", 5, "AI_XL_Mail", reuse_page=True, known_texts={"111": MAIL})
    assert page.goto_calls == 1     # Incident khác -> mở lại đúng hồ sơ


def test_clean_mail_text_drops_close_button():
    assert c.clean_mail_text("Tiêu đề: X\r\nabc\n\nĐóng\n\n") == "Tiêu đề: X\nabc"


def test_lap_summary(capsys):
    c.lap_reset()
    c.lap("mở hồ sơ")
    c.lap_summary()
    assert "[t]" in capsys.readouterr().out and not c._LAPS
