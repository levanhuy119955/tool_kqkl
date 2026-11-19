"""
PPC Web – hỏi OTP CCS qua tin nhắn Vala gửi cho CHÍNH tài khoản người chạy (vd HuyLV -> HuyLV), song song với hộp hỏi
trên web: ngoài giờ không ngồi máy vẫn trả lời được bằng app Vala trên điện thoại (anh HuyLV 16/11).

Hỏi 2 bước để mã SMS không hết hạn trong lúc người dùng chưa cầm máy:
  1. "🔐 ... cần đăng nhập CCS. Trả lời OK để tool gửi mã" (chờ tối đa CONFIRM_WAIT_SEC) – trả lời BỎ = hủy
  2. bấm 'Xác thực bằng SMS' rồi "🔐 Nhập mã OTP vừa nhận" -> người dùng nhắn mã (tối đa 3 lần)
Kênh nào (web / Vala) trả lời trước thì dùng. Cần phiên Vala của người chạy còn sống (cookie đã lưu) – không có thì
chỉ hỏi trên web như cũ. CCS và Vala dùng chung hệ thống OTP, nhưng khi chính Vala đòi OTP thì kênh này không dùng được.
Mã OTP không ghi ra log.
"""
import datetime
import os
import re
import time

TAG = "🔐 PPC"
OK_RE = re.compile(r"^\s*(ok|oke|okay|có|co|gửi|gui|đồng ý|dong y)\W*$", re.IGNORECASE)
CANCEL_RE = re.compile(r"^\s*(bỏ|bo|hủy|huy|không|khong|thôi|thoi)\W*$", re.IGNORECASE)
CODE_RE = re.compile(r"^\s*(\d(?:\s?\d){3,7})\s*$")
CONFIRM_WAIT_SEC = 3600         # chờ câu OK (ngoài giờ có thể lâu mới đọc tin)
RESTART_AFTER_SEC = 180         # chờ OK lâu hơn mức này -> trang OTP có thể đã hết hạn: đăng nhập lại từ đầu rồi mới gửi mã
POLL_SEC = 3
RELOAD_SEC = 240                # nạp lại khung chat định kỳ (phòng mất kết nối realtime)

# Mỗi tin Vala có mã riêng data-selector="cmid..."; phần chữ người gửi gõ nằm trong .snw-cursor-text (xem task_vala_relay)
ROWS_JS = """() => [...document.querySelectorAll('[data-selector^="cmid"]')]
  .filter(r => r.getClientRects().length > 0)
  .map(r => { const own = r.querySelector('.snw-cursor-text');
              return [r.getAttribute('data-selector') || '', ((own || r).innerText || '').trim()]; })"""


def classify(text, kind):
    """Tin trả lời -> True / False (bước OK) | 'mã' / False (bước mã) | None = không phải câu trả lời"""
    text = (text or "").strip()
    if not text or text.startswith(TAG):
        return None
    if CANCEL_RE.match(text):
        return False
    if kind == "confirm":
        return True if OK_RE.match(text) else None
    m = CODE_RE.match(text)
    return re.sub(r"\s", "", m.group(1)) if m else None


class ValaSelfChat:
    """Cuộc trò chuyện Vala của người chạy với chính mình, mở bằng cookie Vala đã lưu (không dùng profile Chrome Vala
    để không tranh với lượt khác đang mở profile đó)"""

    def __init__(self, browser, acc, log_callback):
        self.browser, self.acc, self.log = browser, acc, log_callback
        self.context = self.page = None
        self.seen, self.last_reload = set(), time.monotonic()

    def open(self) -> bool:
        from app_config import chrome_profile_dir
        from ccs_common import read_cookie_file
        from task_bao_cao_ngay import _VALA_COOKIE_FILE, _vala_on_login, _vala_wait_ready

        cookies = read_cookie_file(os.path.join(chrome_profile_dir("vala"), _VALA_COOKIE_FILE))
        if not cookies:
            return False
        self.context = self.browser.new_context(viewport={"width": 1600, "height": 1000})
        self.context.add_cookies(cookies)
        self.page = self.context.new_page()
        self.page.goto("https://vala.bkav.com/messenger/", timeout=45000, wait_until="domcontentloaded")
        self.page.wait_for_timeout(3000)
        _vala_wait_ready(self.page, None, None)
        return not _vala_on_login(self.page)

    def send(self, text):
        from task_bao_cao_ngay import _send_one

        def _fail(step):
            raise RuntimeError(step)
        _send_one(self.page, self.acc, f"{TAG} {text}", self.log, None, None, _fail)
        self.page.wait_for_timeout(1500)
        self.seen.update(i for i, _t in self._rows())       # tin cũ + tin vừa gửi: không coi là câu trả lời

    def _rows(self):
        try:
            return self.page.evaluate(ROWS_JS) or []
        except Exception:
            return []

    def replies(self):
        """Các tin MỚI (sau tin hỏi gần nhất), cũ -> mới"""
        if time.monotonic() - self.last_reload > RELOAD_SEC:
            self.last_reload = time.monotonic()
            try:
                self.page.reload(wait_until="domcontentloaded", timeout=45000)
                self.page.wait_for_timeout(3000)
            except Exception:
                pass
        out = []
        for mid, text in self._rows():
            if mid and mid not in self.seen:
                self.seen.add(mid)
                out.append(text)
        return out

    def close(self):
        try:
            if self.context is not None:
                self.context.close()
        except Exception:
            pass


def wait_answer(chat, kind, web_message, timeout, stop_event):
    """Chờ câu trả lời ở hộp hỏi trên web HOẶC tin nhắn Vala. -> (kênh, giá trị); hết giờ -> TimeoutError"""
    from web.runner import bridge

    rid = bridge.open_prompt(kind, web_message, timeout)
    deadline, next_poll = time.monotonic() + timeout, 0.0
    try:
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError("Người dùng đã dừng tiến trình.")
            answer = bridge.take_answer(rid, 0.5) if rid else bridge._NO_ANSWER
            if answer is not bridge._NO_ANSWER:
                rid = None          # web đã đóng hộp khi người dùng trả lời
                return "web", answer
            if time.monotonic() >= next_poll:
                next_poll = time.monotonic() + POLL_SEC
                for text in chat.replies():
                    value = classify(text, kind)
                    if value is not None:
                        return "vala", value
        raise TimeoutError("Hết thời gian chờ trả lời (web / Vala).")
    finally:
        if rid:
            bridge.close_prompt(rid, expired=time.monotonic() >= deadline)


def otp_via_web_or_vala(page, acc, label, done, log_callback, stop_event, pause_event, restart=None) -> bool:
    """Thay _vala_web_otp cho CCS: có phiên Vala thì hỏi song song web + Vala (2 bước), không thì chỉ hỏi trên web.
    restart(): đăng nhập lại từ đầu tới trang OTP (dùng khi chờ OK quá lâu, trang OTP cũ có thể đã hết hạn).
    -> True đã đăng nhập xong, False không chạy trên web (desktop)"""
    from task_bao_cao_ngay import (OTP_MIN_LEFT_SEC, OTP_VALID_SEC, _vala_type_otp, _vala_web_otp,
                                   _web_prompt_available, otp_left, otp_new_code, otp_wait_box)

    if not _web_prompt_available():
        return False
    tag = f"[{label.upper()}]"
    browser = getattr(page.context, "browser", None)
    chat = ValaSelfChat(browser, acc, log_callback) if browser is not None else None
    try:
        ok = bool(chat and chat.open())
    except Exception as e:
        log_callback(f"{tag} [i] Không mở được Vala để hỏi OTP qua tin nhắn ({(str(e).splitlines() or ['?'])[0][:120]}).")
        ok = False
    if not ok:
        if chat:
            chat.close()
        log_callback(f"{tag} [i] Phiên Vala không còn -> chỉ hỏi OTP trên web.")
        return _vala_web_otp(page, log_callback, stop_event, pause_event, label=label, done=done, restart=restart)
    from app_config import read_config
    run = read_config().get("_ppc_run_id", "?")
    until = datetime.datetime.now() + datetime.timedelta(seconds=CONFIRM_WAIT_SEC)
    try:
        chat.send(f"Lượt #{run} cần đăng nhập {label}. Trả lời OK để tool gửi mã OTP về điện thoại, BỎ để hủy "
                  f"(chờ tới {until:%H:%M}).")
    except Exception as e:
        chat.close()
        log_callback(f"{tag} [i] Không nhắn được Vala ({(str(e).splitlines() or ['?'])[0][:120]}) -> chỉ hỏi OTP trên web.")
        return _vala_web_otp(page, log_callback, stop_event, pause_event, label=label, done=done, restart=restart)
    try:
        # Bước 1: đã hỏi OK (trước khi gửi SMS)
        log_callback(f"{tag} [⚠️ CẦN XÁC THỰC] Đã nhắn Vala cho {acc}: trả lời OK (Vala hoặc hộp hỏi trên web) để tool gửi mã OTP.")
        started = time.monotonic()
        channel, yes = wait_answer(chat, "confirm", f"Lượt cần đăng nhập {label}: đồng ý để tool gửi mã OTP về điện thoại? "
                                   "(trả lời OK qua tin nhắn Vala cũng được)", CONFIRM_WAIT_SEC, stop_event)
        if not yes:
            chat.send("Đã hủy – lượt dừng ở bước đăng nhập.")
            raise RuntimeError(f"Người dùng hủy đăng nhập {label} (trả lời qua {channel}).")
        log_callback(f"{tag} Đồng ý gửi mã (qua {channel}).")
        if restart is not None and time.monotonic() - started > RESTART_AFTER_SEC:
            log_callback(f"{tag} Chờ lâu -> đăng nhập lại từ đầu để lấy trang OTP mới.")
            restart()
            if done():
                chat.send(f"✔ Đã vào {label} (không cần mã).")
                return True
        if not otp_wait_box(page, done, log_callback, tag):
            raise RuntimeError(f"{label} chưa chuyển sang bước nhập OTP sau khi chọn SMS.")
        if done():
            chat.send(f"✔ Đã vào {label} (không cần mã).")
            return True
        # Bước 2: hỏi mã (tối đa 3 lần), mỗi lần chỉ chờ trong thời gian mã còn hiệu lực; hết hạn -> xin mã mới
        sent, note = time.monotonic(), ""
        for attempt in range(1, 4):
            if otp_left(sent) < OTP_MIN_LEFT_SEC:
                if not otp_new_code(page, restart, done, log_callback, tag):
                    raise RuntimeError(f"Mã OTP {label} đã hết hạn ({OTP_VALID_SEC // 60} phút) và không xin được mã mới "
                                       "– chạy lại lượt.")
                if done():
                    chat.send(f"✔ Đã vào {label} (không cần mã).")
                    return True
                sent, note = time.monotonic(), " (mã MỚI – mã trước đã hết hạn)"
            left = otp_left(sent)
            until = datetime.datetime.now() + datetime.timedelta(seconds=left)
            chat.send(f"Nhập mã OTP {label} vừa nhận{note} (lần {attempt}/3, mã hết hạn lúc {until:%H:%M:%S}). BỎ để hủy.")
            try:
                channel, code = wait_answer(chat, "otp", f"Nhập mã OTP {label} vừa gửi về điện thoại của bạn{note} – "
                                            f"mã chỉ còn hiệu lực {left} giây", left, stop_event)
            except TimeoutError:
                log_callback(f"{tag} [!] Hết {OTP_VALID_SEC // 60} phút chưa nhập mã – mã đã hết hạn.")
                sent = -OTP_VALID_SEC             # lần sau xin mã mới
                continue
            note = " (mã trước không đúng)"
            if code is False:
                chat.send("Đã hủy.")
                raise RuntimeError(f"Người dùng hủy nhập OTP {label}.")
            log_callback(f"{tag} Nhận mã OTP qua {channel} – đang điền.")
            try:
                _vala_type_otp(page, re.sub(r"\D", "", str(code)), done)
            except Exception as e:
                log_callback(f"{tag} [!] Không điền được mã OTP ({(str(e).splitlines() or ['?'])[0][:120]}).")
            for _ in range(20):
                page.wait_for_timeout(1000)
                if done():
                    chat.send(f"✔ Đã đăng nhập {label}, lượt #{run} chạy tiếp.")
                    log_callback(f"{tag} [+] Đã đăng nhập {label}.")
                    return True
            log_callback(f"{tag} [!] Vẫn ở trang đăng nhập sau khi nhập OTP – có thể mã sai.")
        chat.send(f"✖ Mã sai / hết hạn 3 lần – lượt #{run} dừng.")
        raise RuntimeError(f"Nhập OTP {label} sai / quá hạn 3 lần – chạy lại lượt để nhận mã mới.")
    finally:
        chat.close()
