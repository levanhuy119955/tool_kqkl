"""Điều khiển trang quản trị tổng đài FreePBX (voipca.bkav.com, voipcg.bkav.com) bằng Playwright – theo code click 23/10/2026.

- Đăng nhập: /admin/config.php -> #login_admin -> username / password -> Continue.
- Hàng đợi (Queues): config.php?display=queues&extdisplay=<số hàng đợi> -> ô danh sách thành viên (mỗi dòng 1 SML, tổng đài tự đổi
  thành 'SML,0') -> Submit Changes -> Apply Config.
- Nhóm giờ (Time Groups): config.php?display=timegroups&extdisplay=<id> -> các ô chọn times[<id dòng>][hour_start|minute_start|
  hour_finish|minute_finish|wday_start|wday_finish] -> Submit -> Apply Config.
- Apply Config: bấm nút đỏ -> tổng đài hiện hộp "Reloading" -> tắt = xong; tải lại trang, nút đỏ không còn = đã áp dụng.
KHÔNG ghi mật khẩu vào log. dry_run=True: chỉ đọc + ghi log sẽ đổi gì, không bấm lưu (dry_timegroup riêng cho nhóm giờ).
"""

import re
import time

from app_config import save_result_screenshot

APPLY_TIMEOUT = 60          # giây chờ hộp "Reloading" của Apply Config tắt (anh HuyLV chốt 26/10)
LINE_RE = re.compile(r"^\s*(\d{2,6})\s*(?:,\s*\d+\s*)?$")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_VN = {"mon": "Thứ 2", "tue": "Thứ 3", "wed": "Thứ 4", "thu": "Thứ 5", "fri": "Thứ 6", "sat": "Thứ 7", "sun": "Chủ nhật"}

_QUEUE_BOX_JS = """
() => {
  // Ô danh sách thành viên tĩnh của hàng đợi: textarea mà mọi dòng có dạng 'SML' hoặc 'SML,ưu tiên'
  const boxes = Array.from(document.querySelectorAll('textarea'));
  const ok = (t) => t.value.split(/\\r?\\n/).map(x => x.trim()).filter(Boolean).every(x => /^\\d{2,6}(\\s*,\\s*\\d+)?$/.test(x));
  let best = boxes.find(t => /member|agent/i.test((t.name || '') + ' ' + (t.id || '')) && ok(t))
          || boxes.find(t => ok(t) && t.value.trim());
  if (!best) return null;
  best.setAttribute('data-ppc-queue-box', '1');
  return {name: best.name || '', id: best.id || '', value: best.value};
}
"""

_TIMEGROUP_JS = """
() => {
  const rows = {};
  document.querySelectorAll('select[name^="times["]').forEach(s => {
    const m = s.name.match(/^times\\[(\\d+)\\]\\[(\\w+)\\]$/);
    if (!m) return;
    rows[m[1]] = rows[m[1]] || {};
    rows[m[1]][m[2]] = s.value;
  });
  return rows;
}
"""


def _wd_index(value) -> int | None:
    key = str(value or "").strip().lower()[:3]
    return WEEKDAYS.index(key) if key in WEEKDAYS else None


def row_covers(row, weekday: int) -> bool:
    """Dòng nhóm giờ có phủ thứ 'weekday' (0 = Thứ 2) không; wday_start..wday_finish (cho phép vòng qua Chủ nhật)"""
    a, b = _wd_index(row.get("wday_start")), _wd_index(row.get("wday_finish"))
    if a is None:
        return False
    if b is None:
        b = a
    return a <= weekday <= b if a <= b else (weekday >= a or weekday <= b)


_SIG_KEYS = ("wday_start", "wday_finish", "mday_start", "mday_finish", "month_start", "month_finish")


def row_sig(row) -> tuple:
    """Nhận dạng 1 dòng nhóm giờ theo NGÀY áp dụng (thứ / ngày / tháng). Không dùng mã dòng: FreePBX xóa + tạo lại mọi dòng
    (mã mới) mỗi lần Submit nhóm giờ, và mã khác nhau giữa voipca / voipcg. 'Mọi ngày / mọi tháng' có nhiều cách ghi:
    tổng đài trả '-' / '*' hoặc cả khoảng (ngày 1–31, tháng jan–dec), cấu hình đã lưu có thể không có khóa đó -> coi như nhau"""
    def norm(v):
        v = str(v or "").strip().lower()
        return "" if v in ("-", "*") else v
    sig = [norm(row.get(k)) for k in _SIG_KEYS]
    for i, full in ((2, ("1", "31")), (4, ("jan", "dec"))):
        if (sig[i].lstrip("0") or "0", sig[i + 1].lstrip("0") or "0") == full or (sig[i][:3], sig[i + 1][:3]) == full:
            sig[i] = sig[i + 1] = ""
    return tuple(sig)


def match_row(rows: dict, ref: dict) -> list:
    """Mã các dòng trong rows (đọc từ tổng đài) cùng ngày áp dụng với dòng ref (vd dòng bình thường đã lưu)"""
    return [rid for rid, row in rows.items() if row_sig(row) == row_sig(ref)]


def row_time(row, which) -> str:
    """'start' / 'finish' -> 'HH:MM'"""
    return f"{int(row.get(f'hour_{which}') or 0):02d}:{int(row.get(f'minute_{which}') or 0):02d}"


def fmt_smls(smls, names=None) -> str:
    """'GiangNTLb (3018), HungNHH (4263)' – tên trước, SML trong ngoặc (SML chưa có trong Nhân sự: chỉ số)"""
    names = names or {}
    return ", ".join(f"{names[s]} ({s})" if names.get(s) else f"SML {s}" for s in smls) or "không có"


def row_days(row) -> str:
    """'Thứ 2–Thứ 6' / 'Thứ 7' của 1 dòng nhóm giờ"""
    a = WEEKDAY_VN.get(str(row.get("wday_start") or "").lower()[:3], row.get("wday_start") or "?")
    b = WEEKDAY_VN.get(str(row.get("wday_finish") or "").lower()[:3], "")
    return a if not b or b == a else f"{a}–{b}"


class PbxSession:
    """1 phiên trình duyệt cho 1 server tổng đài"""

    def __init__(self, page, base, user, password, log, dry_run=False, names=None, dry_timegroup=None):
        self.page, self.base, self.user, self.password = page, base.rstrip("/"), user, password
        self.log, self.dry_run = log, dry_run
        self.dry_timegroup = dry_run if dry_timegroup is None else dry_timegroup
        self.names = names or {}            # SML -> acc, chỉ để log dễ đối chiếu
        self.name = re.sub(r"^https?://", "", self.base).split(".")[0]     # voipca / voipcg
        self.changed = False
        self.on_saved = None                # hàm(kind, id, thêm, gỡ) gọi sau mỗi lần LƯU THẬT – sổ ghi tool đã đổi gì

    # ---------- đăng nhập / mở trang
    def _need_login(self) -> bool:
        try:
            return self.page.locator("#login_admin").count() > 0 and self.page.locator("#login_admin").first.is_visible()
        except Exception:
            return False

    def login(self):
        self.page.goto(f"{self.base}/admin/config.php", timeout=60000, wait_until="domcontentloaded")
        self.page.wait_for_timeout(1500)
        if self._need_login():
            self.page.locator("#login_admin").first.click()
            self.page.get_by_role("textbox", name="username").fill(self.user)
            self.page.get_by_role("textbox", name="password").fill(self.password)
            self.page.get_by_role("button", name="Continue").click()
            self.page.wait_for_timeout(3000)
            if self._need_login() or self.page.get_by_role("textbox", name="password").count():
                raise RuntimeError(f"[{self.name}] Không đăng nhập được trang quản trị tổng đài – kiểm tra tài khoản ở "
                                   "tab Cấu hình → Tổng đài.")
        self.log(f"[{self.name}] Đã đăng nhập trang quản trị tổng đài.")

    def _open(self, display, ext):
        self.page.goto(f"{self.base}/admin/config.php?display={display}&extdisplay={ext}", timeout=60000,
                       wait_until="domcontentloaded")
        self.page.wait_for_timeout(1500)
        if self._need_login():
            self.login()
            self.page.goto(f"{self.base}/admin/config.php?display={display}&extdisplay={ext}", timeout=60000,
                           wait_until="domcontentloaded")
            self.page.wait_for_timeout(1500)

    def _apply_button(self):
        btn = self.page.get_by_role("button", name=re.compile(r"Apply Config", re.IGNORECASE))
        if not btn.count():
            btn = self.page.get_by_text(re.compile(r"^\s*Apply Config\s*$", re.IGNORECASE))
        return btn

    def _visible(self, locator) -> bool:
        try:
            return locator.count() > 0 and locator.first.is_visible()
        except Exception:
            return False

    def pending_apply(self) -> bool:
        """Nút đỏ 'Apply Config' đang hiện = còn thay đổi đã lưu nhưng CHƯA áp dụng"""
        return self._visible(self._apply_button())

    def apply_config(self, timeout=None) -> bool:
        """Bấm 'Apply Config', chờ hộp 'Reloading' tắt (tối đa timeout giây), tải lại trang kiểm tra nút đỏ đã mất.
        Chưa được -> bấm lại 1 lần. Trả về True nếu đã áp dụng xong"""
        timeout = timeout or APPLY_TIMEOUT
        if not self.pending_apply():
            self.page.goto(f"{self.base}/admin/config.php", timeout=60000, wait_until="domcontentloaded")
            self.page.wait_for_timeout(1500)
        reloading = self.page.get_by_text(re.compile(r"Reloading", re.IGNORECASE))
        for attempt in (1, 2):
            if not self.pending_apply():
                self.log(f"[{self.name}] Không còn thay đổi chờ Apply Config.")
                return True
            started = time.monotonic()
            self._apply_button().first.click()
            self.log(f"[{self.name}] Đã bấm Apply Config" + (" (lần 2)" if attempt == 2 else "") +
                     f" – chờ tổng đài áp dụng (hộp 'Reloading', tối đa {timeout} giây)...")
            seen = False
            while time.monotonic() - started < timeout:
                self.page.wait_for_timeout(1000)
                if self._visible(reloading):
                    seen = True
                    continue
                if seen or time.monotonic() - started > 5:
                    break               # hộp đã tắt (hoặc tổng đài áp dụng nhanh quá không kịp thấy)
            waited = int(time.monotonic() - started)
            if self._visible(reloading):
                self.log(f"[{self.name}] [!] Sau {waited} giây hộp 'Reloading' vẫn chưa tắt.")
            self.page.goto(f"{self.base}/admin/config.php", timeout=60000, wait_until="domcontentloaded")
            self.page.wait_for_timeout(1500)
            if self._need_login():
                self.login()
            if not self.pending_apply():
                self.log(f"[{self.name}] ✔ Đã Apply Config xong (mất khoảng {waited} giây) – tải lại trang không còn "
                         "nút đỏ, thay đổi đã có hiệu lực.")
                save_result_screenshot(self.page, f"{self.name}_apply_config", self.log)
                return True
            self.log(f"[{self.name}] [!] Tải lại trang vẫn còn nút đỏ Apply Config (chưa áp dụng xong).")
        save_result_screenshot(self.page, f"{self.name}_LOI_apply_config", self.log)
        return False

    # ---------- hàng đợi
    def read_queue(self, queue) -> list:
        self._open("queues", queue)
        box = self.page.evaluate(_QUEUE_BOX_JS)
        if box is None:
            raise RuntimeError(f"[{self.name}] Không thấy ô danh sách SML của hàng đợi {queue} (giao diện tổng đài đổi?).")
        return [LINE_RE.match(x).group(1) for x in box["value"].splitlines() if LINE_RE.match(x)]

    def write_queue(self, queue, smls) -> bool:
        """Ghi danh sách SML của hàng đợi (đúng thứ tự cho trước). Trả về True nếu có thay đổi"""
        current = self.read_queue(queue)
        if current == list(smls):
            self.log(f"[{self.name}] Hàng đợi {queue}: đã đúng, không cần đổi (đang có {len(current)} người).")
            return False
        added = [s for s in smls if s not in current]
        removed = [s for s in current if s not in smls]
        self.log(f"[{self.name}] Hàng đợi {queue} – đang có {len(current)} người:")
        self.log(f"      ➕ Thêm ({len(added)}): {self.fmt(added)}")
        self.log(f"      ➖ Gỡ ({len(removed)}): {self.fmt(removed)}")
        if self.dry_run:
            self.log(f"      ⇒ CHƯA LƯU (chạy thử). Nếu lưu, hàng đợi sẽ có {len(smls)} người: {self.fmt(smls)}")
            return True
        self.page.locator("textarea[data-ppc-queue-box]").fill("\n".join(smls))
        self.page.get_by_role("button", name=re.compile(r"Submit Changes", re.IGNORECASE)).click()
        self.page.wait_for_timeout(3000)
        self.changed = True
        after = self.read_queue(queue)
        if sorted(after) != sorted(smls):
            save_result_screenshot(self.page, f"{self.name}_LOI_hang_doi_{queue}", self.log)
            raise RuntimeError(f"[{self.name}] Hàng đợi {queue}: lưu xong nhưng đọc lại chưa khớp (đang có {', '.join(after)}).")
        self.log(f"      ⇒ ✔ Đã lưu, đọc lại khớp. Hàng đợi giờ có {len(after)} người: {self.fmt(after)}")
        save_result_screenshot(self.page, f"{self.name}_hang_doi_{queue}", self.log)
        if self.on_saved:
            self.on_saved("queue", queue, added, removed)
        return True

    def fmt(self, smls) -> str:
        return fmt_smls(smls, self.names)

    # ---------- nhóm giờ
    def read_timegroup(self, group_id) -> dict:
        self._open("timegroups", group_id)
        rows = self.page.evaluate(_TIMEGROUP_JS)
        if not rows:
            raise RuntimeError(f"[{self.name}] Không đọc được nhóm giờ {group_id} (giao diện tổng đài đổi?).")
        return rows

    def write_timegroup(self, group_id, changes: dict, ref_rows: dict | None = None) -> bool:
        """changes: {id dòng: {"hour_finish": "23", "minute_finish": "59", ...}} -> chọn ô rồi Submit.
        ref_rows = các dòng đã lưu (id cũ -> dòng): tìm dòng trên server này theo ngày áp dụng (row_sig), không theo id.
        Không tìm thấy đúng 1 dòng -> lỗi (trước đây bỏ qua im lặng rồi báo 'đã đúng')"""
        rows = self.read_timegroup(group_id)
        found, ref_of = {}, {}
        for rid, fields in changes.items():
            ref = (ref_rows or {}).get(rid)
            hits = match_row(rows, ref) if ref is not None else ([rid] if rid in rows else [])
            if len(hits) != 1:
                what = f"dòng {row_days(ref)}" if ref else f"dòng mã {rid}"
                have = "; ".join(f"{row_days(r)} {row_time(r, 'start')}–{row_time(r, 'finish')}" for r in rows.values())
                raise RuntimeError(f"[{self.name}] Giờ tổng đài: tìm thấy {len(hits)} {what} trong nhóm giờ {group_id} (cần đúng 1) – "
                                   f"tổng đài đang có: {have or 'không có dòng nào'}. Kiểm tra tay / bấm 'Lấy từ tổng đài hiện tại'.")
            found[hits[0]] = fields
            ref_of[hits[0]] = rid
        changes = found
        def same(a, b):
            a, b = str(a or "").strip(), str(b or "").strip()
            return int(a) == int(b) if a.isdigit() and b.isdigit() else a.lower() == b.lower()

        todo = {rid: {k: str(v) for k, v in fields.items() if not same(rows.get(rid, {}).get(k), v)}
                for rid, fields in changes.items()}
        todo = {rid: f for rid, f in todo.items() if f}
        if not todo:
            self.log(f"[{self.name}] Giờ tổng đài: đã đúng, không cần đổi.")
            return False
        for rid, fields in todo.items():
            row = rows[rid]
            new = {**row, **fields}
            self.log(f"[{self.name}] Giờ tổng đài {row_days(row)}: {row_time(row, 'start')}–{row_time(row, 'finish')} "
                     f"→ {row_time(new, 'start')}–{row_time(new, 'finish')}"
                     + ("  ⇒ CHƯA LƯU (chạy thử)" if self.dry_timegroup else ""))
        if self.dry_timegroup:
            return True
        for rid, fields in todo.items():
            for key, value in fields.items():
                # chọn option theo SỐ (tổng đài có thể dùng '07' hoặc '7')
                ok = self.page.evaluate(
                    r"""([name, value]) => {
                      const s = document.querySelector(`select[name="${name}"]`);
                      if (!s) return false;
                      const want = String(value).trim();
                      const opt = Array.from(s.options).find(o => /^\d+$/.test(o.value) && /^\d+$/.test(want)
                        ? Number(o.value) === Number(want) : o.value.toLowerCase() === want.toLowerCase());
                      if (!opt) return false;
                      s.value = opt.value;
                      s.dispatchEvent(new Event('change', {bubbles: true}));
                      return true;
                    }""", [f"times[{rid}][{key}]", value])
                if not ok:
                    save_result_screenshot(self.page, f"{self.name}_LOI_gio_tong_dai_{group_id}", self.log)
                    raise RuntimeError(f"[{self.name}] Không chọn được giá trị {value} cho ô times[{rid}][{key}].")
        self.page.get_by_role("button", name="Submit", exact=True).click()
        self.page.wait_for_timeout(3000)
        self.changed = True
        after = self.read_timegroup(group_id)   # đọc lại (mã dòng đã đổi sau Submit -> tìm theo ngày áp dụng)
        for rid, fields in todo.items():
            hit = match_row(after, rows[rid])
            if len(hit) != 1 or any(not same(after[hit[0]].get(k), v) for k, v in fields.items()):
                now = after[hit[0]] if len(hit) == 1 else {}
                save_result_screenshot(self.page, f"{self.name}_LOI_gio_tong_dai_{group_id}", self.log)
                raise RuntimeError(f"[{self.name}] Giờ tổng đài {row_days(rows[rid])}: lưu xong nhưng đọc lại chưa khớp "
                                   f"(đang {row_time(now, 'start')}–{row_time(now, 'finish')}).")
        self.log("      ⇒ ✔ Đã lưu giờ tổng đài, đọc lại khớp.")
        save_result_screenshot(self.page, f"{self.name}_gio_tong_dai_{group_id}", self.log)
        if self.on_saved:
            self.on_saved("rows", group_id, [ref_of[rid] for rid in todo], [])
        return True


def open_browser(playwright):
    from app_config import chrome_args

    browser = playwright.chromium.launch(channel="chrome", headless=True, args=chrome_args())
    context = browser.new_context(ignore_https_errors=True, viewport={"width": 1600, "height": 1000})
    return browser, context.new_page()
