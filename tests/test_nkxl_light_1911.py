"""Đọc NKXL qua trang CopyIncidentProcess.aspx (19/11) – thay cho mở lại hồ sơ ~30s sau Ghi lại."""
import datetime

from mail_ai.cap_nhat_thu import parse_copy_nkxl

ROW = """<span id="grvShowIncidentProcess_ctl0{n}_lblIndex">{i}</span>&nbsp;|&nbsp;
<span id="grvShowIncidentProcess_ctl0{n}_lblUserName">{u}</span>&nbsp;|&nbsp;
<span id="grvShowIncidentProcess_ctl0{n}_lblProcessDate">{d}</span>&nbsp;|&nbsp;
<span id="grvShowIncidentProcess_ctl0{n}_lblProcessMethod"></span></td></tr><tr><td>
<span id="grvShowIncidentProcess_ctl0{n}_lblProcessContent">{c}</span>"""


def test_parse_newest_first_unescape():
    page = (ROW.format(n=2, i=2, u="System", d="19/11/2026 15:09:44", c="Chia: ThaoHTe/AC1/Gọi")
            + ROW.format(n=3, i=1, u="AI_XL_Mail", d="19/11/2026 15:09:43",
                         c="[CongNo] Nội dung thư<br/>Tiêu đề: Re: B&amp;C. CongNo"))
    rows = parse_copy_nkxl(page)
    assert [r[0] for r in rows] == ["System", "AI_XL_Mail"]
    assert rows[1][1] == datetime.datetime(2026, 11, 19, 15, 9, 43)
    assert "Tiêu đề: Re: B&C" in rows[1][2] and rows[1][2].endswith("CongNo")


def test_new_rows_only():
    before = parse_copy_nkxl(ROW.format(n=2, i=1, u="AI_XL_Mail", d="19/11/2026 15:09:30", c="Cập nhật thư: Re: X"))
    after = parse_copy_nkxl(ROW.format(n=2, i=2, u="AI_XL_Mail", d="19/11/2026 15:09:43", c="[KXL] thư. KXL")
                            + ROW.format(n=3, i=1, u="AI_XL_Mail", d="19/11/2026 15:09:30", c="Cập nhật thư: Re: X"))
    fresh = [r[2] for r in after if r not in set(before)]
    assert fresh == ["[KXL] thư. KXL"]


def test_empty_or_garbage():
    assert parse_copy_nkxl("") == [] and parse_copy_nkxl("<html>login</html>") == []
