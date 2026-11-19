"""OTP chỉ hiệu lực 180s: hộp hỏi đóng khi mã hết hạn, lần sau xin mã mới (19/11)."""
import task_bao_cao_ngay as t


class FakePage:
    def wait_for_timeout(self, ms):
        pass


def _setup(monkeypatch, answers):
    state = {"done": False, "new_code": 0, "timeouts": []}
    monkeypatch.setattr(t, "_web_prompt_available", lambda: True)
    monkeypatch.setattr(t, "check_pause_and_stop", lambda *a: None)
    monkeypatch.setattr(t, "otp_wait_box", lambda *a: True)
    monkeypatch.setattr(t, "_vala_otp_diag", lambda page: "")

    def new_code(*a):
        state["new_code"] += 1
        return True
    monkeypatch.setattr(t, "otp_new_code", new_code)

    def ask(message, timeout):
        state["timeouts"].append(timeout)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(t, "_ask_web_otp", ask)

    def type_otp(page, code, done):
        state["done"] = code == "123456"
    monkeypatch.setattr(t, "_vala_type_otp", type_otp)
    return state


def test_timeout_asks_new_code(monkeypatch):
    state = _setup(monkeypatch, [TimeoutError(), "123456"])
    assert t._vala_web_otp(FakePage(), print, None, None, done=lambda: state["done"]) is True
    assert state["new_code"] == 1                         # hết hạn -> xin mã mới đúng 1 lần
    assert all(x <= t.OTP_VALID_SEC for x in state["timeouts"])   # không chờ quá hạn mã


def test_wrong_code_reuses_same_code_while_valid(monkeypatch):
    state = _setup(monkeypatch, ["000000", "123456"])
    assert t._vala_web_otp(FakePage(), print, None, None, done=lambda: state["done"]) is True
    assert state["new_code"] == 0                         # còn hạn -> không xin mã mới


def test_no_way_to_get_new_code_fails(monkeypatch):
    state = _setup(monkeypatch, [TimeoutError()])
    monkeypatch.setattr(t, "otp_new_code", lambda *a: False)
    try:
        t._vala_web_otp(FakePage(), print, None, None, done=lambda: state["done"])
    except RuntimeError as e:
        assert "hết hạn" in str(e)
    else:
        raise AssertionError("phải báo lỗi")
