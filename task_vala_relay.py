"""
Task 8 - Tiếp nhận chat trên box Vala -> chuyển tiếp hồ sơ cho NV đang xử lý (ưu tiên):
  1. Mở từng box chat (cấu hình được), tìm tin có link hồ sơ CCS với Work_Id nằm trong danh sách (59 / 439 / 566 / 170...)
  2. Mở link trên CCS, xem bảng 'Danh sách ICD': hồ sơ đang mở hay đã đóng, NV XLC là ai
  3. Đang mở + có NV XLC -> Chuyển tiếp tin link + tin mô tả liền sau cho NV đó (nhắn riêng) rồi bấm like tin gốc
     Đang mở + chưa chia -> chuyển cho acc nhận mặc định (cấu hình)
     Đã đóng -> chỉ bấm like (NV đã xử lý xong)
     Không mở được / không nhận ra trạng thái -> chỉ ghi log để người dùng tự xử lý
  4. Ghi nhật ký CSV: Thời gian, Link hồ sơ, Acc nhận việc (+ Kết quả, Box, Ghi chú) -> tab Nhật ký / Thống kê
Chạy liên tục: quét xong nghỉ N phút rồi quét lại, tới khi bấm Dừng. Mỗi tin chỉ xử lý 1 lần (nhớ trong vala_relay_state.json).
"""
import csv
import datetime
import hashlib
import json
import os
import re
import time

from playwright.sync_api import sync_playwright

import unicodedata
from urllib.parse import urljoin

from app_config import (read_config, update_config, get_data_dir, get_persistent_data_dir, chrome_hidden, chrome_profile_dir,
                        HIDDEN_WINDOW_ARGS)
from ccs_common import open_ccs
from task_chuyen_viec_59 import check_pause_and_stop, acc_matches, BrowserClosedError, login_ccs
from task_bao_cao_ngay import _web_prompt_available, vala_restore_cookies
from task_bao_cao_ngay import (VALA_START_URL, VALA_CHAT_PANEL, VALA_MESSENGER_URL, vala_chat_search, _vala_login, _vala_on_login, _vala_match_res,
                               _send_one, save_debug_screenshot, _first_line)

CFG_KEY = "vala_relay"
# Đăng nhập Vala giống hệt task báo cáo / KPI: dùng chung profile Chrome 'User Data PPC' (đã đăng nhập + OTP 1 lần thì dùng chung),
# tự điền tài khoản CCS, hết phiên mới hiện Chrome để nhập OTP. Chrome chỉ mở trong lúc quét, nghỉ giữa các lượt thì ĐÓNG
# để các task khác (báo cáo ngày, KPI) vẫn dùng được profile này.

DEFAULT_CFG = {
    "boxes": ["VĐ HT/CS KH CA, eHD, IVAN"],     # tên box chat đúng nguyên văn như trên Vala
    "works": ["59", "439", "566", "170"],       # Work_Id trong link hồ sơ cần nhận
    "default_acc": "",                          # hồ sơ đang mở nhưng chưa chia cho ai -> chuyển cho acc này
    "interval_min": 3,                          # nghỉ giữa 2 lần quét (phút)
    "dry_run": True,                            # chạy thử: chỉ ghi log "sẽ làm gì", không chuyển, không like
    "baseline": True,                           # lần quét đầu 1 box: bỏ qua các tin có sẵn (chỉ nhận tin mới từ đó về sau)
    "do_like": True,                            # bấm like tin gốc khi đã tiếp nhận
    "like_clicks": 1,                           # số lần bấm vào biểu tượng like (codegen của bạn bấm 2 lần: nếu 1 lần chưa ra like thì đặt 2)
    "max_scan": 40,                             # chỉ xét tối đa N tin có link ở cuối khung chat
    # --- Tin chỉ có text (chưa có link hồ sơ): tra CCS bằng SĐT ---
    "phone_search": True,                       # bật tra hồ sơ bằng SĐT cho tin chỉ có text
    "wait_link_min": 2,                         # tin text vừa đăng: chờ N phút xem NV có chat link không rồi mới tra SĐT
    "match_percent": 50,                        # % ý chính của 'Vấn đề KH' phải có trong 'Nội dung xử lý' (NKXL) của ICD (MST + SĐT phải khớp hết)
    "phone_tries": 3,                           # tra không ra: thử lại tối đa N lượt quét rồi ghi 'cần xử lý tay'
    "text_window_min": 120,                     # chỉ xét tin text đăng trong N phút gần nhất (tránh xử lý tin quá cũ)
    # --- Reply nhắc gấp vào tin link ("Chưa có ai hỗ trợ, KH cần gấp") ---
    "reply_chase": True,                        # bật xử lý tin reply nhắc gấp
    "priority_line": "A/E ưu tiên nhé",         # dòng cuối tin gửi NV: link hồ sơ + nội dung nhắc + dòng này
    "reply_cooldown_min": 10,                   # cùng hồ sơ bị nhắc lại trong N phút: chỉ like, không gửi NV thêm lần nữa
}

# Desktop: %APPDATA%\PPC_Tool. PPC Web: thư mục dữ liệu LÂU DÀI của nhóm (giữ nhật ký / tin đã xử lý giữa các lượt chạy)
LOG_FILE = os.path.join(get_persistent_data_dir(), "vala_relay_log.csv")
STATE_FILE = os.path.join(get_persistent_data_dir(), "vala_relay_state.json")
LOG_COLS = ["Thời gian", "Link hồ sơ", "Acc nhận việc", "Kết quả", "Box", "Ghi chú", "Cách tìm"]
M_LINK, M_PHONE = "Link", "SĐT"
M_REPLY, M_CHASER = "Reply nhắc gấp", "Tin nhắc"

R_FORWARD = "Đã chuyển"
R_LIKE_ONLY = "Chỉ like (không chuyển)"      # hồ sơ đã đóng / NV đã được chuyển trước đó theo SĐT
_R_LIKE_ONLY_OLD = "Đã đóng - chỉ like"       # tên cũ trong file nhật ký đã ghi
R_ERROR = "Lỗi - cần xử lý tay"
R_DRY = "THỬ (chưa thực hiện)"

INCIDENT_RE = re.compile(r"Incident_Id=(\d+)", re.IGNORECASE)
WORK_RE = re.compile(r"Work_Id=(\d+)", re.IGNORECASE)
TIME_RE = re.compile(r"\b(\d{1,2}:\d{2})\b")
_LINK_BASE_RE = re.compile(r"https?://[^\s?#\"'<>]+\.aspx", re.IGNORECASE)
_LINK_PARAM_RE = re.compile(r"\b(Incident_Id|Work_Id|ProductType_Id|Customer_Id)\s*=\s*(\d+)", re.IGNORECASE)
_LINK_PARAM_ORDER = ("Incident_Id", "Work_Id", "ProductType_Id", "Customer_Id")


def clean_ccs_link(href) -> str:
    """Chuẩn lại link hồ sơ CCS NV dán vào chat: bỏ ký tự lạ dính kèm (vd dấu ':' '.' ')' cuối link, khoảng trắng,
    &amp;, chữ dính sau số...). Dựng lại link chỉ gồm trang .aspx + các tham số Id, mỗi tham số chỉ lấy phần chữ số.
    vd '...TechSupport.aspx?Incident_Id=172149468&Work_Id=59&ProductType_Id=2&Customer_Id=8038967:'
      -> '...TechSupport.aspx?Incident_Id=172149468&Work_Id=59&ProductType_Id=2&Customer_Id=8038967'"""
    s = (href or "").replace("&amp;", "&").strip()
    params = {}
    for name, val in _LINK_PARAM_RE.findall(s):
        key = next(k for k in _LINK_PARAM_ORDER if k.lower() == name.lower())
        params.setdefault(key, val)
    if "Incident_Id" not in params:
        return s
    base = _LINK_BASE_RE.search(s)
    base = base.group(0) if base else "https://ccs3.bkav.com/Managements/MasterPage/TechSupport.aspx"
    return base + "?" + "&".join(f"{k}={params[k]}" for k in _LINK_PARAM_ORDER if k in params)


# ==================== CẤU HÌNH / TRẠNG THÁI / NHẬT KÝ ====================
def load_cfg() -> dict:
    cfg = dict(DEFAULT_CFG)
    saved = read_config().get(CFG_KEY)
    if isinstance(saved, dict):
        cfg.update({k: v for k, v in saved.items() if k in DEFAULT_CFG})
    cfg["boxes"] = [b.strip() for b in cfg.get("boxes", []) if str(b).strip()]
    cfg["works"] = [str(w).strip() for w in cfg.get("works", []) if str(w).strip()]
    # PPC Web: chế độ Chạy thử / Chạy thật chọn KHI BẤM CHẠY (như nút radio của desktop), không bị cấu hình đọc lại mỗi lượt ghi đè.
    # Tool desktop không đặt khóa này -> giữ nguyên cách cũ.
    mode = read_config().get("vala_relay_run_mode")
    if mode in ("dry", "real"):
        cfg["dry_run"] = mode == "dry"
    return cfg


def save_cfg(cfg: dict):
    update_config({CFG_KEY: {k: cfg[k] for k in DEFAULT_CFG if k in cfg}})


def _load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            st = json.load(f)
        if isinstance(st, dict):
            st.setdefault("seen", {})
            st.setdefault("init", {})
            return st
    except Exception:
        pass
    return {"seen": {}, "init": {}}


def _save_state(st: dict):
    # giữ tối đa 3000 tin gần nhất cho nhẹ
    if len(st["seen"]) > 3000:
        for k in sorted(st["seen"], key=lambda x: st["seen"][x])[:len(st["seen"]) - 3000]:
            st["seen"].pop(k, None)
    texts = st.get("texts", {})
    if len(texts) > 500:
        for k in sorted(texts, key=lambda x: texts[x].get("ts", 0))[:len(texts) - 500]:
            texts.pop(k, None)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


_pending_rows = []      # dòng nhật ký chưa ghi được (file đang mở bằng Excel) -> ghi lại ở lần sau


def append_log(link, acc, result, box="", note="", method=M_LINK):
    row = [datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S"), link, acc, result, box, note, method]
    _pending_rows.append(row)
    flush_log()


def _ensure_log_header():
    """File nhật ký cũ (6 cột, chưa có 'Cách tìm') -> ghi lại với đủ cột, các dòng cũ coi là tìm theo Link"""
    try:
        with open(LOG_FILE, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    except OSError:
        return
    if not rows or LOG_COLS[-1] in rows[0]:
        return
    fixed = [LOG_COLS] + [(r + [""] * 6)[:6] + [M_LINK] for r in rows[1:]]
    tmp = LOG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(fixed)
    os.replace(tmp, LOG_FILE)


def flush_log():
    if not _pending_rows:
        return True
    try:
        _ensure_log_header()
        new = not os.path.exists(LOG_FILE)
        with open(LOG_FILE, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(LOG_COLS)
            w.writerows(_pending_rows)
        _pending_rows.clear()
        return True
    except OSError:
        return False        # đang mở bằng Excel -> giữ trong bộ nhớ, ghi lại lần sau


def read_log() -> list:
    """Danh sách dict theo LOG_COLS (mới nhất ở CUỐI)"""
    flush_log()
    try:
        with open(LOG_FILE, "r", encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    except OSError:
        return []


def parse_dt(s):
    try:
        return datetime.datetime.strptime(s, "%d/%m/%Y %H:%M:%S")
    except Exception:
        return None


def compute_stats(rows, d_from=None, d_to=None) -> dict:
    """Thống kê từ nhật ký (bỏ dòng THỬ). Trả về {'by_day': {ngày: {...}}, 'by_acc': {acc: n}, 'total': {...}}"""
    by_day, by_acc = {}, {}
    total = {R_FORWARD: 0, R_LIKE_ONLY: 0, R_ERROR: 0}
    for r in rows:
        res = r.get("Kết quả", "")
        if res == _R_LIKE_ONLY_OLD:
            res = R_LIKE_ONLY
        if res not in total:
            continue
        dt = parse_dt(r.get("Thời gian", ""))
        if not dt:
            continue
        if d_from and dt.date() < d_from:
            continue
        if d_to and dt.date() > d_to:
            continue
        total[res] += 1
        day = by_day.setdefault(dt.strftime("%d/%m/%Y"), {R_FORWARD: 0, R_LIKE_ONLY: 0, R_ERROR: 0})
        day[res] += 1
        if res == R_FORWARD and r.get("Acc nhận việc"):
            by_acc[r["Acc nhận việc"]] = by_acc.get(r["Acc nhận việc"], 0) + 1
    return {"by_day": by_day, "by_acc": by_acc, "total": total}


# ==================== ĐỌC TIN TRÊN VALA ====================
# Gắn nhãn data-ppc-row cho từng tin có link hồ sơ (m<i>) và tin mô tả liền sau (d<i>) để thao tác bằng locator.
# Dòng tin = phần tử cha của cột '.ant-col-21' (theo codegen: div:nth-child(N) > .ant-col.ant-col-21 > ...).
SCAN_JS = """
() => {
  document.querySelectorAll('[data-ppc-row]').forEach(e => e.removeAttribute('data-ppc-row'));
  const URL_RE = /https?:\\/\\/[^\\s]*Incident_Id=\\d+[^\\s]*/i;
  const rows = [], seenRows = new Set();
  for (const col of document.querySelectorAll('.ant-col-21')) {       // dòng tin = cha của cột .ant-col-21; mỗi tin có mã riêng data-selector (cmid...)
    const r = col.parentElement;
    if (r && !seenRows.has(r) && r.getClientRects().length > 0) { seenRows.add(r); rows.push(r); }
  }
  if (!rows.length) {                                                  // dự phòng khi Vala đổi bố cục: dòng tin = phần tử mang mã tin cmid...
    for (const r of document.querySelectorAll('[data-selector^="cmid"]')) {
      if (!seenRows.has(r) && r.getClientRects().length > 0) { seenRows.add(r); rows.push(r); }
    }
  }
  const infos = rows.map(r => {
    const ownEl = r.querySelector('.snw-cursor-text');                  // phần chữ NGƯỜI GỬI gõ (bong bóng); trích dẫn của reply nằm ngoài phần này
    const yz = r.querySelector('.yiZJk');
    const q = yz ? yz.firstElementChild : null;
    const quote = (q && ownEl && !q.contains(ownEl)) ? (q.innerText || '').trim() : '';   // khối trích dẫn (tin được reply)
    return {r: r, id: r.getAttribute('data-selector') || '', own: ownEl ? (ownEl.innerText || '').trim() : '',
            text: (r.innerText || '').trim(), a: r.querySelector('a[href*="Incident_Id="]'),
            hasSender: !!r.querySelector('h5'), quote: quote};
  });
  const out = [], texts = [];
  let li = 0, ti = 0;
  // Lượt 1: tin LINK (có thẻ link) và tin REPLY vào tin link (link nằm trong khối trích dẫn dưới dạng chữ, không bấm được)
  for (let k = 0; k < infos.length; k++) {
    const x = infos[k];
    let kind = '', href = '';
    if (x.a) { kind = 'link'; href = x.a.href; }
    else if (x.quote) { const m = x.quote.match(URL_RE); if (m) { kind = 'reply'; href = m[0].replace(/&amp;/g, '&'); } }
    if (!kind) continue;
    x.r.setAttribute('data-ppc-row', 'm' + li);
    x.done = true;
    let desc = null, inline = '';
    if (kind === 'link') {
      inline = x.own.replace(/https?:\\/\\/[^\\s]*/g, '').replace(/\\s+/g, ' ').trim();     // mô tả viết NGAY TRONG tin link
      // Mô tả nằm ở tin liền sau chỉ khi tin link không có mô tả sẵn, và tin sau cùng người gửi (không có tên người gửi mới), không phải link / reply
      const n = infos[k + 1];
      if (inline.length < 12 && n && !n.hasSender && !n.a && !n.quote && n.own) { desc = n; n.r.setAttribute('data-ppc-row', 'd' + li); n.done = true; }
    }
    out.push({idx: li, id: x.id, kind: kind, href: href, text: x.text, own: x.own, inline: inline, desc: desc ? desc.text : ''});
    li++;
  }
  // Lượt 2: tin CHỈ CÓ TEXT: có chuỗi >= 9 chữ số (SĐT / MST) hoặc câu nhắc gấp, hoặc reply vào tin text -> nhãn t<i>
  for (const x of infos) {
    if (x.done || !x.text) continue;
    const flat = x.text.replace(/[ .\\-]/g, '');
    const chaseWords = /gấp|ưu tiên|chưa (có )?ai|chưa thấy|nhắc/i.test(x.own || x.text);
    if (!(/\\d{9,}/.test(flat) || chaseWords || x.quote)) continue;
    x.r.setAttribute('data-ppc-row', 't' + ti);
    texts.push({idx: ti, id: x.id, text: x.text, own: x.own, hasQuote: !!x.quote});
    ti++;
  }
  const lastRow = infos.length ? infos[infos.length - 1].text.replace(/\\s+/g, ' ').slice(0, 250) : '';
  return {links: out, texts: texts, total: infos.length, cols: document.querySelectorAll('.ant-col-21').length,
          last: lastRow};
}
"""
_LAST_SCAN = {}     # box -> {"total", "cols", "last"} của lượt quét gần nhất (để chẩn đoán khi đọc được 0 tin)

# Gắn data-ppc-like cho nút like (trigger KHÔNG chứa .anticon) và data-ppc-more cho nút '...' (trigger chứa .anticon) trong 1 dòng tin
MARK_BTN_JS = """
row => {
  row.querySelectorAll('[data-ppc-like],[data-ppc-more]').forEach(e => { e.removeAttribute('data-ppc-like'); e.removeAttribute('data-ppc-more'); });
  const trig = Array.from(row.querySelectorAll('.ant-dropdown-trigger'));
  // '...' thật = trigger chứa biểu tượng ellipsis (bong bóng tin nhắn cũng là trigger nhưng chứa biểu tượng link -> KHÔNG bấm)
  const more = trig.filter(t => t.querySelector('.anticon-ellipsis, [aria-label="ellipsis"]'));
  const like = trig.filter(t => !more.includes(t) && t.querySelector('img.snw-icon, img[src*="like"]'));
  more.forEach((t, i) => t.setAttribute('data-ppc-more', String(i)));
  like.forEach((t, i) => t.setAttribute('data-ppc-like', String(i)));
  return {more: more.length, like: like.length, snw: row.querySelectorAll('.snw-icon').length};
}
"""


def _norm(s) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _msg_key(box, href, text, desc, mid="") -> str:
    if mid:         # mỗi tin Vala có mã riêng (data-selector cmid...) -> khóa chính xác, không phụ thuộc giờ / nội dung
        return hashlib.md5(f"{box}|{mid}".encode("utf-8")).hexdigest()
    inc = (INCIDENT_RE.search(href) or [None, "?"])[1]
    # Khóa chỉ gồm box + mã hồ sơ + giờ đăng của TIN LINK: tin mô tả đăng thêm sau đó không làm đổi khóa (tránh xử lý lại 1 hồ sơ 2 lần)
    hhmm = (TIME_RE.findall(text) or [""])[-1]
    return hashlib.md5(f"{box}|{inc}|{hhmm}".encode("utf-8")).hexdigest()


def _clean_msg_text(text) -> str:
    """Bỏ giờ cuối tin và số lượt like ở dòng cuối cho gọn log"""
    return _norm(re.sub(r"\b\d{1,2}:\d{2}\b", "", text or ""))


def _scan_messages(page, box, cfg) -> list:
    """Các tin có link CCS với Work_Id hợp lệ, cũ -> mới, tối đa cfg['max_scan'] tin cuối"""
    return _scan_all(page, box, cfg)[0]


def _scan_texts(page, box, cfg) -> list:
    return _scan_all(page, box, cfg)[1]


def _scan_all(page, box, cfg):
    """(các tin link, các tin chỉ có text). Gắn lại nhãn data-ppc-row (m<i>, d<i>, t<i>) cho các dòng tin"""
    res = page.evaluate(SCAN_JS) or {}
    if isinstance(res, dict):
        _LAST_SCAN[box] = {"total": res.get("total", 0), "cols": res.get("cols", 0), "last": res.get("last", "")}
    raw = res.get("links", []) if isinstance(res, dict) else []
    texts = []
    for t in (res.get("texts", []) if isinstance(res, dict) else []):
        key = _text_key(box, t["text"], t.get("id", ""))
        if t.get("hasQuote"):               # reply vào tin text (không có link): không biết hồ sơ nào -> chỉ ghi log
            texts.append({"idx": t["idx"], "text": t["text"], "own": t.get("own", ""), "key": key, "chaser": True,
                          "phones": [], "msts": [], "numbers": [], "phone": ""})
            continue
        info = extract_ids(t["text"])
        if info["numbers"]:
            texts.append({"idx": t["idx"], "text": t["text"], "own": t.get("own", ""), "key": key, **info})
        elif CHASE_RE.search(t.get("own") or t["text"]):        # câu nhắc ngắn không link, không số: chỉ ghi log
            texts.append({"idx": t["idx"], "text": t["text"], "own": t.get("own", ""), "key": key, "chaser": True,
                          "phones": [], "msts": [], "numbers": [], "phone": ""})
    items = []
    for m in raw:
        m["href"] = clean_ccs_link(m["href"])          # bỏ ký tự lạ NV gõ dính vào link -> mở CCS không lỗi
        inc, wk = INCIDENT_RE.search(m["href"]), WORK_RE.search(m["href"])
        if not inc or not wk or wk.group(1) not in cfg["works"]:
            continue
        if m.get("kind") == "reply" and not cfg.get("reply_chase", True):
            continue
        items.append({"idx": m["idx"], "href": m["href"], "incident": inc.group(1), "work": wk.group(1),
                      "kind": m.get("kind", "link"), "own": m.get("own", ""), "inline": m.get("inline", ""),
                      "text": m["text"], "desc": m["desc"],
                      "key": _msg_key(box, m["href"], m["text"], m["desc"], m.get("id", ""))})
    uniq = {}
    for it in items:                    # cùng hồ sơ đăng 2 lần trong cùng phút -> chỉ giữ tin mới nhất
        uniq[it["key"]] = it
    utext = {}
    for t in texts:
        utext[t["key"]] = t
    n = int(cfg.get("max_scan") or 40)
    return list(uniq.values())[-n:], list(utext.values())[-n:]


# ---------- Tin chỉ có text: tách SĐT / MST, so khớp với mô tả ICD ----------
PHONE_RE = re.compile(r"(?<!\d)(0\d{2,3}[ .]?\d{3}[ .]?\d{3,4})(?!\d)")
LONGNUM_RE = re.compile(r"(?<!\d)(\d{10}(?:[- ]?\d{3})?|\d{13})(?!\d)")
PHONE_HINT_RE = re.compile(r"(s[đd]t|đt|dt|đi[eệ]n tho[aạ]i|phone|tel|hotline|zalo)\W{0,6}$", re.IGNORECASE)


def _unaccent(s) -> str:
    s = unicodedata.normalize("NFD", s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def extract_ids(text) -> dict:
    """-> {'phones': [...], 'msts': [...], 'numbers': [tất cả], 'phone': SĐT dùng để tra (hoặc '')}"""
    t = _norm(re.sub(r"\b\d{1,2}:\d{2}\b", " ", text or ""))
    phones, spans = [], []
    for m in PHONE_RE.finditer(t):
        d = re.sub(r"\D", "", m.group(1))
        if 10 <= len(d) <= 11:
            phones.append((d, m.start()))
            spans.append((m.start(), m.end()))
    msts = []
    for m in LONGNUM_RE.finditer(t):
        if any(s <= m.start() < e for s, e in spans):
            continue
        d = re.sub(r"\D", "", m.group(1))
        if d not in msts:
            msts.append(d)
    uniq_phones = []
    for d, _ in phones:
        if d not in uniq_phones:
            uniq_phones.append(d)
    pick = ""
    for d, pos in phones:               # SĐT = số có chữ 'SĐT / điện thoại...' ngay trước; không có thì số đầu tiên
        if PHONE_HINT_RE.search(t[max(0, pos - 14):pos]):
            pick = d
            break
    if not pick and uniq_phones:
        pick = uniq_phones[0]
    # MST 10 số bắt đầu bằng 0 trông giống SĐT: số 0xxxxxxxxx nào KHÔNG phải SĐT được chọn để tra thì coi là MST
    for d in uniq_phones:
        if d != pick and len(d) == 10 and d not in msts:
            msts.append(d)
    phones_only = [d for d in uniq_phones if d == pick or len(d) != 10]
    return {"phones": phones_only, "msts": msts, "numbers": phones_only + msts, "phone": pick}


CHASE_RE = re.compile(r"gấp|ưu tiên|chưa (có )?ai|chưa thấy|nhắc", re.IGNORECASE)


def _text_key(box, text, mid="") -> str:
    if mid:
        return hashlib.md5(f"{box}|T|{mid}".encode("utf-8")).hexdigest()
    hhmm = (TIME_RE.findall(text or "") or [""])[-1]
    body = _unaccent(re.sub(r"\b\d{1,2}:\d{2}\b", "", _norm(text))).lower()[:200]
    return hashlib.md5(f"{box}|T|{hhmm}|{body}".encode("utf-8")).hexdigest()


def _problem_tokens(text) -> set:
    """Các từ chính của phần 'Vấn đề ...' (không có thì cả tin), bỏ số dài / từ ngắn"""
    t = _unaccent(_norm(re.sub(r"\b\d{1,2}:\d{2}\b", " ", text or ""))).lower()
    m = re.search(r"van\s*de(?:\s*cua)?(?:\s*kh|\s*khach\s*hang)?\s*[:\-]?\s*(.+)", t)
    part = m.group(1) if m else t
    return {w for w in re.findall(r"[a-z0-9]+", part) if len(w) > 1 and not (w.isdigit() and len(w) >= 9)}


def icd_matches(tinfo, desc, percent, extra_text="") -> tuple:
    """(khớp?, lý do). MST + SĐT trong tin chat phải có hết trong mô tả ICD HOẶC trong trang hồ sơ khách hàng (extra_text, đã bỏ
    dấu cách / chấm / gạch) - khách đã tra theo SĐT, MST nằm ở bảng sản phẩm của hồ sơ chứ không nhất thiết trong mô tả ICD;
    phần vấn đề chỉ cần đúng ngữ cảnh (>= percent% ý chính)"""
    dd = re.sub(r"[\s.\-]", "", desc or "") + (extra_text or "")
    miss = [n for n in tinfo["numbers"] if n not in dd]
    if miss:
        return False, f"không thấy số {', '.join(miss)} trong hồ sơ khách / Nội dung xử lý"
    a, b = _problem_tokens(tinfo["text"]), _problem_tokens(desc)
    if len(a) >= 2:
        score = len(a & b) / len(a)
        if score * 100 < percent:
            return False, f"nội dung vấn đề chỉ giống {score * 100:.0f}% (< {percent}%)"
        return True, f"MST/SĐT khớp, vấn đề giống {score * 100:.0f}%"
    return True, "MST/SĐT khớp"


def _minutes_since(text) -> int:
    """Số phút kể từ giờ ghi ở cuối tin (hh:mm, cùng ngày). Không có giờ / sang ngày khác -> -1"""
    m = TIME_RE.findall(text or "")
    if not m:
        return -1
    h, mi = (int(x) for x in m[-1].split(":"))
    now = datetime.datetime.now()
    d = (now.hour * 60 + now.minute) - (h * 60 + mi)
    return d if d >= 0 else -1


def _too_fresh(it) -> bool:
    """Tin link vừa đăng (<= 1 phút) mà chưa có mô tả (không có mô tả ngay trong tin, chưa có tin mô tả liền sau) -> chờ lượt quét sau
    để lấy luôn tin mô tả. Tin reply nhắc gấp thì xử lý ngay."""
    if it["desc"] or it.get("inline") or it.get("kind") == "reply":
        return False
    m = TIME_RE.findall(it["text"])
    if not m:
        return False
    h, mi = (int(x) for x in m[-1].split(":"))
    now = datetime.datetime.now()
    return 0 <= (now.hour * 60 + now.minute) - (h * 60 + mi) <= 1


# ==================== MỞ BOX CHAT ====================
_BOX_URL_RE = re.compile(r"https://vala\.bkav\.com/messenger/[\w.\-/]+", re.IGNORECASE)


def _open_chat(page, name, log_callback, stop_event, pause_event):
    """Mở cuộc trò chuyện / nhóm 'name'. Box khai báo kèm LINK (vd 'VĐ HT/CS KH CA | https://vala.bkav.com/messenger/gid.71811853248543'
    hoặc chỉ link) -> mở thẳng link, không phụ thuộc ô tìm kiếm của Vala (hay đổi giao diện). Không có link -> tìm theo tên."""
    url = _BOX_URL_RE.search(name or "")
    if url:
        page.goto(url.group(0), timeout=45000, wait_until="domcontentloaded")
        for _ in range(40):                  # chờ khung chat của box hiện tin (tối đa 20 giây)
            check_pause_and_stop(stop_event, pause_event)
            try:
                if page.get_by_role("textbox", name=re.compile(r"Nhập tin nhắn", re.I)).count() or \
                        page.locator(VALA_CHAT_PANEL).count():
                    break
            except Exception:
                pass
            page.wait_for_timeout(500)
        page.wait_for_timeout(2500)
        return
    page.goto(VALA_MESSENGER_URL, timeout=45000, wait_until="domcontentloaded")    # Vala mới: /start mở Bảng tin
    page.wait_for_timeout(3000)
    try:
        search = vala_chat_search(page)
    except Exception:
        raise RuntimeError("không thấy ô 'Tìm kiếm và bắt đầu cuộc hội thoại' trên Vala (đã thử mở trang chat)")
    search.click()
    search.fill("")
    search.type(name, delay=60)
    panel = page.locator(VALA_CHAT_PANEL)
    contact = None
    for poll in range(40):
        check_pause_and_stop(stop_event, pause_event)
        has_panel = panel.count() > 0
        for rx, allow_body, from_poll in _vala_match_res(name):
            if poll < from_poll:
                continue
            scopes = [panel] if has_panel else []
            if allow_body or not has_panel:
                scopes.append(page.locator("body"))
            for scope in scopes:
                cands = scope.get_by_text(rx)
                for k in range(min(cands.count(), 10)):
                    if cands.nth(k).is_visible():
                        contact = cands.nth(k)
                        break
                if contact:
                    break
            if contact:
                break
        if contact:
            break
        page.wait_for_timeout(500)
    if not contact:
        raise RuntimeError(f"không thấy box '{name}' trong kết quả tìm kiếm Vala (tên phải đúng nguyên văn)")
    contact.click()
    page.wait_for_timeout(3500)


# ==================== ĐỌC HỒ SƠ TRÊN CCS ====================
ICD_JS = """
incId => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const heads = Array.from(document.querySelectorAll('th,td')).filter(c => norm(c.innerText) === 'NV XLC');
  const rows = [];
  const tables = Array.from(document.querySelectorAll('table'));
  for (const h of heads) {
    const hr = h.parentElement, table = h.closest('table');
    if (!table) continue;
    const col = Array.from(hr.children).indexOf(h);
    let trs = Array.from(table.querySelectorAll('tr')).filter(r => r !== hr && r.children.length > col);
    if (!trs.length) {
      const nt = tables[tables.indexOf(table) + 1];
      if (nt) trs = Array.from(nt.querySelectorAll('tr')).filter(r => r.children.length > col);
    }
    for (const r of trs) {
      const cells = Array.from(r.children);
      if (cells.some(c => c.tagName === 'TH')) continue;
      const radio = r.querySelector('input[type=radio]');
      const html = r.outerHTML;
      rows.push({
        owner: norm(cells[col].innerText),
        cells: cells.map(c => norm(c.innerText).slice(0, 600)),
        imgs: Array.from(r.querySelectorAll('img')).map(i => ({src: i.getAttribute('src') || '',
                  dc: i.getAttribute('data-content') || i.getAttribute('title') || i.getAttribute('alt') || ''})),
        checked: radio ? radio.checked : false,
        fin: radio ? (radio.getAttribute('data-isfinish') || '') : '',     // N = ICD đang mở, Y = đã đóng
        disabled: radio ? radio.disabled : false,
        cls: r.className || '',
        hasId: !!incId && html.indexOf(incId) >= 0,
      });
    }
    if (rows.length) break;
  }
  return rows;
}
"""


def _icd_status(imgs, fin="") -> str:
    """'open' / 'closed' / 'unknown'. Ưu tiên cờ data-isfinish của nút chọn (N = đang mở, Y = đã đóng);
    không có thì theo biểu tượng cột TT: unlock.png = 'ICD đang mở', lock.png = 'ICD đã đóng'"""
    f = (fin or "").strip().upper()
    if f == "N":
        return "open"
    if f == "Y":
        return "closed"
    for im in imgs:
        s = f"{im.get('src', '')} {im.get('dc', '')}".lower()
        if "unlock" in s or "đang mở" in s:
            return "open"
    for im in imgs:
        s = f"{im.get('src', '')} {im.get('dc', '')}".lower()
        if "lock.png" in s or "đã đóng" in s:
            return "closed"
    return "unknown"


def _pick_current_row(rows, incident):
    by_id = [r for r in rows if r["hasId"]]
    if len(by_id) == 1:
        return by_id[0]
    checked = [r for r in (by_id or rows) if r["checked"]]
    if len(checked) == 1:
        return checked[0]
    disabled = [r for r in (by_id or rows) if r["disabled"]]      # dòng đang xem: nút chọn bị làm mờ
    if len(disabled) == 1:
        return disabled[0]
    if by_id:
        return by_id[0]
    return None


def check_incident(ctx, href, incident, ccs_user, ccs_pass, log_callback, stop_event, pause_event) -> dict:
    """Mở link hồ sơ trên tab CCS mới -> {'status': open/closed/unknown, 'owner': 'HungNHh' hoặc '', 'error': ''}"""
    res = {"status": "unknown", "owner": "", "error": "", "desc": "", "page_text": "", "nkxl": []}
    p = ctx.new_page()
    try:
        p.goto(href, timeout=45000, wait_until="domcontentloaded")
        # chưa đăng nhập CCS -> form đăng nhập
        try:
            box = p.get_by_role("textbox", name="Tên đăng nhập")
            if box.count() and box.first.is_visible():
                box.first.fill(ccs_user)
                p.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
                try:
                    p.get_by_role("checkbox", name="Duy trì đăng nhập").check(timeout=800)
                except Exception:
                    pass
                p.get_by_role("button", name="Đăng nhập").click()
                p.wait_for_timeout(3000)
                if INCIDENT_RE.search(p.url or "") is None:
                    p.goto(href, timeout=45000, wait_until="domcontentloaded")
        except Exception as e:
            log_callback(f"[Task 8] [!] Đăng nhập CCS: {_first_line(e)}")
        rows = []
        for _ in range(40):                 # chờ bảng Danh sách ICD (tối đa ~40s)
            check_pause_and_stop(stop_event, pause_event)
            try:
                rows = p.evaluate(ICD_JS, incident) or []
            except Exception:
                rows = []
            if rows:
                break
            p.wait_for_timeout(1000)
        cur = _pick_current_row(rows, incident) if rows else None
        if rows and cur is None:            # chế độ 'ICD theo Work công việc' không có dòng của hồ sơ -> xem 'Tất cả ICD'
            try:
                p.get_by_text("Tất cả ICD").first.click(timeout=3000)
                p.wait_for_timeout(2500)
                rows = p.evaluate(ICD_JS, incident) or rows
                cur = _pick_current_row(rows, incident)
            except Exception:
                pass
        if not rows:
            res["error"] = "không thấy bảng 'Danh sách ICD' (link không mở được / CCS chậm / hồ sơ không tồn tại)"
            save_debug_screenshot(p, f"vala_relay_ccs_{incident}.png")
            return res
        if cur is None:
            res["error"] = f"không xác định được dòng ICD của hồ sơ {incident} trong bảng ({len(rows)} dòng)"
            save_debug_screenshot(p, f"vala_relay_ccs_{incident}.png")
            return res
        res["status"] = _icd_status(cur["imgs"], cur.get("fin", ""))
        res["owner"] = cur["owner"].strip()
        res["desc"] = max(cur["cells"], key=len) if cur.get("cells") else ""      # ô dài nhất = 'Mô tả vấn đề'
        try:        # cả trang hồ sơ khách (bỏ dấu cách / chấm / gạch): để đối chiếu MST + SĐT của tin text với khách này
            res["page_text"] = re.sub(r"[\s.\-]", "", p.inner_text("body", timeout=8000))[:400000]
        except Exception:
            pass
        try:        # các 'Nội dung xử lý' (NKXL) của CHÍNH ICD này: để ghép với tin text NV đã chat trong box
            nk = _read_nkxl_rows(p, wait_sec=6)
            res["nkxl"] = [x["content"] for x in nk if x["icd"] == incident and x["content"]]
            if not res["nkxl"] and nk:
                nk = _read_nkxl_rows(p, want_all=True, wait_sec=6)
                res["nkxl"] = [x["content"] for x in nk if x["icd"] == incident and x["content"]]
        except Exception:
            res["nkxl"] = []
        if res["status"] == "unknown":
            res["error"] = f"không nhận ra trạng thái đóng/mở (biểu tượng cột TT: {cur['imgs']})"
        return res
    except (InterruptedError, BrowserClosedError):
        raise
    except Exception as e:
        res["error"] = f"lỗi mở hồ sơ: {_first_line(e)}"
        return res
    finally:
        try:
            p.close()
        except Exception:
            pass


# ==================== TRA HỒ SƠ BẰNG SĐT (tin chỉ có text) ====================
# Giống task rà soát NKXL: CCS -> Tìm kiếm -> Tìm HSKH theo thông tin KH -> SĐT -> mở từng hồ sơ khách hàng. Trên trang hồ sơ
# đọc bảng 'Danh sách ICD' (cột Mô tả vấn đề, TT, NV XLC, Work...) + mã ICD (từ link / giá trị nút chọn trong dòng).
ICD_ROWS_JS = """
() => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const heads = Array.from(document.querySelectorAll('th,td')).filter(c => norm(c.innerText) === 'NV XLC');
  const tables = Array.from(document.querySelectorAll('table'));
  const rows = [];
  for (const h of heads) {
    const hr = h.parentElement, table = h.closest('table');
    if (!table) continue;
    const hdr = Array.from(hr.children).map(c => norm(c.innerText));
    const col = hdr.indexOf('NV XLC');
    let trs = Array.from(table.querySelectorAll('tr')).filter(r => r !== hr && r.children.length > col);
    if (!trs.length) {
      const nt = tables[tables.indexOf(table) + 1];
      if (nt) trs = Array.from(nt.querySelectorAll('tr')).filter(r => r.children.length > col);
    }
    for (const r of trs) {
      const cells = Array.from(r.children);
      if (cells.some(c => c.tagName === 'TH')) continue;
      const html = r.outerHTML;
      const ids = [];
      for (const m of html.matchAll(/Incident_Id=(\\d+)/gi)) ids.push(m[1]);
      const radio = r.querySelector('input[type=radio]');
      if (radio && /^\\d{6,}$/.test(radio.value || '')) ids.push(radio.value);
      if (radio && /^\\d{6,}$/.test(radio.getAttribute('data-icd') || '')) ids.unshift(radio.getAttribute('data-icd'));   // mã ICD chính xác
      const dataUrl = radio ? (radio.getAttribute('data-url') || '').replace(/&amp;/g, '&') : '';   // link ICD (tương đối)
      const fin = radio ? (radio.getAttribute('data-isfinish') || '') : '';                         // N = đang mở, Y = đã đóng
      for (const m of html.matchAll(/[(,]\\s*(?:'|&#39;|&quot;)?(\\d{8,})(?:'|&#39;|&quot;)?\\s*[,)]/g)) ids.push(m[1]);
      const a = r.querySelector('a[href*="Incident_Id="]');
      rows.push({
        owner: norm(cells[col].innerText), hdr: hdr,
        cells: cells.map(c => norm(c.innerText).slice(0, 600)),
        imgs: Array.from(r.querySelectorAll('img')).map(i => ({src: i.getAttribute('src') || '',
                dc: i.getAttribute('data-content') || i.getAttribute('title') || i.getAttribute('alt') || ''})),
        ids: Array.from(new Set(ids)), href: a ? a.href : '', dataUrl: dataUrl, fin: fin,
      });
    }
    if (rows.length) break;
  }
  return rows;
}
"""


# Bảng 'Nhật ký xử lý' (NKXL): STT | Người xử lý | Thời gian xử lý | Nội dung xử lý. Ô 'Thời gian' của mỗi dòng gắn sẵn mã ICD
# (onclick="OpenICDProcessDetail(<mã ICD>)") -> biết dòng NKXL thuộc ICD nào. Mặc định hiện '50 NKXL cuối'; radio 'Tất cả NKXL' xem hết.
NKXL_ROWS_JS = """
() => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const out = [];
  for (const table of document.querySelectorAll('table')) {
    const hdrRow = Array.from(table.querySelectorAll('tr')).find(r => {
      const t = norm(r.innerText);
      return t.includes('Người xử lý') && t.includes('Nội dung xử lý') && r.querySelectorAll('td,th').length <= 6;
    });
    if (!hdrRow) continue;
    const hdr = Array.from(hdrRow.children).map(c => norm(c.innerText));
    const iUser = hdr.findIndex(h => h.includes('Người xử lý'));
    const iTime = hdr.findIndex(h => h.includes('Thời gian'));
    const iCont = hdr.findIndex(h => h.includes('Nội dung xử lý'));
    for (const r of table.querySelectorAll('tbody tr')) {
      const cells = Array.from(r.children);
      if (cells.length <= iCont || iCont < 0) continue;
      const m = r.outerHTML.match(/OpenICDProcessDetail\\((\\d+)\\)/);
      out.push({user: norm(cells[iUser].innerText), time: iTime >= 0 ? norm(cells[iTime].innerText) : '',
                content: norm(cells[iCont].innerText), icd: m ? m[1] : ''});
    }
    if (out.length) break;
  }
  return out;
}
"""


def _read_nkxl_rows(pg, want_all=False, wait_sec=12) -> list:
    """Các dòng NKXL [{user, time, content, icd}] của trang hồ sơ khách. want_all=True: chọn radio 'Tất cả NKXL' trước"""
    if want_all:
        try:
            pg.get_by_role("radio", name="Tất cả NKXL").first.check(timeout=3000)
        except Exception:
            try:
                pg.evaluate("() => { const r = document.getElementById('rblTypeLoadListICDProcessesAll'); if (r) r.click(); }")
            except Exception:
                pass
        pg.wait_for_timeout(2500)
    rows = []
    for _ in range(wait_sec):
        try:
            rows = pg.evaluate(NKXL_ROWS_JS) or []
        except Exception:
            rows = []
        if rows:
            break
        pg.wait_for_timeout(1000)
    return rows


def nkxl_match(tinfo, contents, percent, extra_text="") -> tuple:
    """So tin chat với các 'Nội dung xử lý' (NKXL) của 1 ICD: khớp nếu BẤT KỲ dòng NKXL nào khớp (MST + SĐT có trong hồ sơ khách,
    nội dung vấn đề đúng ngữ cảnh). -> (khớp?, lý do)"""
    if not contents:
        return False, "ICD chưa có Nội dung xử lý (NKXL)"
    first_why = ""
    for c in contents:
        ok, why = icd_matches(tinfo, c, percent, extra_text)
        if ok:
            return True, why
        first_why = first_why or why
    return False, first_why


def _read_icd_rows(pd, wait_sec=25) -> list:
    rows = []
    for _ in range(wait_sec):
        try:
            rows = pd.evaluate(ICD_ROWS_JS) or []
        except Exception:
            rows = []
        if rows:
            break
        pd.wait_for_timeout(1000)
    return rows


def find_icd_by_phone(ctx, tinfo, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event) -> dict:
    """Tìm ICD đang mở khớp tin chat bằng TẤT CẢ các số trong tin (không cố phân biệt đâu là SĐT đâu là MST, vì MST 10 số bắt
    đầu bằng 0 giống hệt SĐT): lần lượt tra CCS bằng từng số theo 'SĐT'; số 10 / 13 chữ số còn tra thêm theo 'MST'. Dừng ở lần đầu
    tìm được ICD đang mở có MST + SĐT khớp hết (trong trang hồ sơ khách) và NKXL đúng ngữ cảnh.
    -> {'icd': {incident, link, owner, desc, why} | None, 'error': '', 'note': ''}"""
    pick = tinfo.get("phone", "")
    nums = ([pick] if pick in tinfo["numbers"] else []) + [x for x in tinfo["numbers"] if x != pick]
    if not nums:
        return {"icd": None, "error": "không thấy số điện thoại / MST nào trong tin chat", "note": ""}
    notes, errors, skip_mst = [], [], False
    for num in nums:
        for kind in ("phone", "mst"):
            if kind == "mst" and (skip_mst or len(num) not in (10, 13)):
                continue
            check_pause_and_stop(stop_event, pause_event)
            res = _find_icd_one(ctx, tinfo, num, kind, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
            if res["icd"]:
                return res
            if res.get("no_mst_radio"):
                skip_mst = True
            if res["error"]:
                errors.append(res["error"])
            if res["note"]:
                notes.append(res["note"])
    return {"icd": None, "error": "; ".join(errors) if errors and not notes else "", "note": " || ".join(notes)[:700]}


def _find_icd_one(ctx, tinfo, phone, kind, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event) -> dict:
    """1 lượt tra CCS bằng số 'phone' theo cách tìm 'kind' (phone = radio SĐT, mst = radio MST)"""
    out = {"icd": None, "error": "", "note": ""}
    label = "SĐT" if kind == "phone" else "MST"
    percent = int(cfg.get("match_percent") or 50)
    p = ctx.new_page()
    try:
        open_ccs(p, log_callback)
        lb = p.get_by_role("button", name="Đăng nhập")
        if lb.count() and lb.first.is_visible():
            login_ccs(p, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
        p.get_by_role("link", name="Tìm kiếm", exact=True).click(timeout=15000)
        p.wait_for_timeout(700)
        frame = p.frame_locator('iframe[name="pnlcontent"]')
        btn = frame.get_by_role("link", name="Tìm HSKH theo thông tin KH")
        btn.wait_for(timeout=15000)
        btn.click()
        p.wait_for_timeout(500)
        if kind == "phone":
            frame.get_by_role("radio", name="SĐT").check()
        else:
            radio = frame.get_by_role("radio", name=re.compile(r"MST|Mã số thuế|Mã số thuê", re.IGNORECASE))
            if radio.count() == 0:
                try:        # ghi lại các lựa chọn của form tìm kiếm để biết đặt tên radio MST là gì
                    opts = [t.strip() for t in frame.locator("label").all_inner_texts() if t.strip() and len(t.strip()) < 30][:15]
                except Exception:
                    opts = []
                log_callback(f"[Task 8] [!] Form 'Tìm HSKH theo thông tin KH' không có lựa chọn MST (các lựa chọn thấy: {opts}) -> chỉ tra theo SĐT.")
                out["no_mst_radio"] = True
                return out
            radio.first.check()
        frame.get_by_role("textbox", name="Nhập thông tin cần tìm").fill(phone)
        frame.get_by_role("button", name="Tìm kiếm", exact=True).click()
        p.wait_for_timeout(1800)
        tbl = frame.locator("table").filter(has_text="Họ tên").filter(has_text="Chức năng").last
        try:
            tbl.wait_for(state="attached", timeout=8000)
        except Exception:
            out["note"] = f"{label} {phone}: không có hồ sơ khách hàng nào trên CCS"
            return out
        n = tbl.locator("tr:has(td)").count()
        if n == 0:
            out["note"] = f"{label} {phone}: không có hồ sơ khách hàng nào trên CCS"
            return out
        log_callback(f"[Task 8] Tra theo {label} {phone}: {n} hồ sơ khách hàng, đang tìm ICD đang mở khớp nội dung...")
        cands, closed_hits, total_icd, dumped = [], 0, 0, False
        open_diag, cust_notes, open_total = [], [], 0
        for idx in range(min(n, 6)):
            check_pause_and_stop(stop_event, pause_event)
            row = tbl.locator("tr:has(td)").nth(idx)
            cols = row.locator("td")
            if cols.count() < 8:
                continue
            btn_view = row.locator('img[src*="view.png"], img[alt*="Xem chi tiết HSKH"], [data-content*="Xem chi tiết HSKH"]').first
            if btn_view.count() == 0:
                btn_view = cols.nth(7).locator("a").first
            if btn_view.count() == 0:
                continue
            pd = None
            try:
                with p.expect_popup(timeout=8000) as pi:
                    btn_view.click()
                pd = pi.value
                pd.wait_for_load_state("domcontentloaded")
                rows = _read_icd_rows(pd)
                try:        # cả trang hồ sơ khách (bỏ dấu cách / chấm / gạch): MST + SĐT của tin chat phải có trong đó
                    cust_text = re.sub(r"[\s.\-]", "", pd.inner_text("body", timeout=8000))[:400000]
                except Exception:
                    cust_text = ""
                miss_cust = [x for x in tinfo["numbers"] if x not in cust_text]
                if miss_cust and cust_text:
                    cust_notes.append(f"hồ sơ KH #{idx + 1} không có số {', '.join(miss_cust)} (MST/SĐT khác)")
                nk_rows, nk_all = _read_nkxl_rows(pd), False
                for attempt in (1, 2):
                    for r in rows:
                        st = _icd_status(r["imgs"], r.get("fin", ""))
                        rid = next((i for i in r["ids"] if i.isdigit()), "")
                        contents = [x["content"] for x in nk_rows if x["icd"] == rid and x["content"]]
                        if st == "open" and not contents and not nk_all:      # NKXL của ICD này nằm ngoài '50 NKXL cuối' -> xem 'Tất cả NKXL'
                            nk_rows, nk_all = _read_nkxl_rows(pd, want_all=True), True
                            contents = [x["content"] for x in nk_rows if x["icd"] == rid and x["content"]]
                        ok, why = nkxl_match(tinfo, contents, percent, cust_text)
                        desc = contents[0] if contents else ""
                        if not ok:
                            if st == "open" and len(open_diag) < 3:
                                open_diag.append(f"{rid or '?'} ({r['owner'].strip() or 'chưa chia'}): {why}")
                            continue
                        if st != "open":
                            closed_hits += 1
                            continue
                        ids = [i for i in r["ids"] if i.isdigit()]
                        if not ids and not r["href"] and not r.get("dataUrl"):
                            continue
                        hdr = r.get("hdr", [])
                        work = ""
                        if "Work" in hdr and hdr.index("Work") < len(r["cells"]):
                            work = re.sub(r"\D", "", r["cells"][hdr.index("Work")])
                        if r["href"] or r.get("dataUrl"):
                            # data-url dạng '../../Managements/MasterPage/TechSupport.aspx?Customer_Id=..&Incident_Id=..&Work_Id=..'
                            link = r["href"] or urljoin(pd.url or "https://ccs3.bkav.com/", r["dataUrl"])
                            inc = (INCIDENT_RE.search(link) or [None, ids[0] if ids else ""])[1]
                        else:
                            inc = max(ids, key=int)
                            q = [f"Incident_Id={inc}", f"Work_Id={work or cfg['works'][0]}"]
                            pt = re.search(r"ProductType_Id=(\d+)", pd.url or "", re.IGNORECASE)
                            cu = re.search(r"Customer_Id=(\d+)", pd.url or "", re.IGNORECASE)
                            if pt:
                                q.append(f"ProductType_Id={pt.group(1)}")
                            if cu:
                                q.append(f"Customer_Id={cu.group(1)}")
                            link = urljoin(pd.url or "https://ccs3.bkav.com/", "/Managements/MasterPage/TechSupport.aspx?" + "&".join(q))
                        cands.append({"incident": inc, "link": link, "owner": r["owner"].strip(), "desc": desc, "why": why})
                    if cands or attempt == 2:
                        break
                    try:        # chế độ 'ICD theo Work công việc' có thể thiếu ICD -> xem 'Tất cả ICD'
                        pd.get_by_text("Tất cả ICD").first.click(timeout=3000)
                        pd.wait_for_timeout(2500)
                        rows = pd.evaluate(ICD_ROWS_JS) or rows
                    except Exception:
                        break
                total_icd += len(rows)
                open_total += sum(1 for r in rows if _icd_status(r["imgs"], r.get("fin", "")) == "open")
                if not rows and not dumped:
                    dumped = True
                    shot = save_debug_screenshot(pd, "vala_relay_cust.png")
                    try:
                        dump = _write_dump("vala_relay_cust.html", pd.content()[:300000])
                    except Exception:
                        dump = ""
                    log_callback(f"[Task 8] [!] Trang hồ sơ khách hàng không có bảng 'Danh sách ICD' tool đọc được (ảnh: {shot} | HTML: {dump})")
            except (InterruptedError, BrowserClosedError):
                raise
            except Exception as e:
                log_callback(f"[Task 8] [!] Mở hồ sơ khách hàng #{idx + 1}: {_first_line(e)}")
            finally:
                if pd:
                    try:
                        pd.close()
                    except Exception:
                        pass
            if cands:
                break
        if cands:
            best = max(cands, key=lambda c: int(c["incident"] or 0))        # ICD mới nhất
            out["icd"] = best
        else:
            detail = "; ".join(cust_notes[:2])
            if open_diag:
                detail = "; ".join(x for x in (detail, "ICD đang mở: " + " | ".join(open_diag)) if x)
            out["note"] = (f"{label} {phone}: {n} hồ sơ KH, {total_icd} ICD ({open_total} đang mở). " +
                           (f"Có {closed_hits} ICD khớp nhưng ĐÃ ĐÓNG. " if closed_hits else "Không có ICD đang mở nào khớp. ") + detail)
        return out
    except (InterruptedError, BrowserClosedError):
        raise
    except Exception as e:
        out["error"] = f"lỗi tra CCS bằng SĐT: {_first_line(e)}"
        return out
    finally:
        try:
            p.close()
        except Exception:
            pass


# ==================== THAO TÁC TRÊN VALA: CHUYỂN TIẾP + LIKE ====================
def _row_html_dump(page, tag, name):
    try:
        html = page.evaluate("t => { const e = document.querySelector('[data-ppc-row=\"' + t + '\"]'); return e ? e.outerHTML : ''; }", tag)
        d = os.path.join(get_data_dir(), "logs")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html or "(không thấy dòng tin)")
        return path
    except Exception:
        return ""


def _write_dump(name, html):
    try:
        d = os.path.join(get_data_dir(), "logs")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html or "(không lấy được HTML dòng tin)")
        return path
    except Exception:
        return ""


def _close_dialog(page, dlg):
    """Đóng hộp thoại bằng nút Close / Hủy / Đóng. Escape chỉ là cách cuối (Escape có thể đóng luôn cửa sổ chat)"""
    for scope in (dlg, page):
        try:
            btn = scope.get_by_role("button", name=re.compile(r"^(Close|Hủy|Đóng)$"))
            for k in range(min(btn.count(), 4)):
                if btn.nth(k).is_visible():
                    btn.nth(k).click()
                    page.wait_for_timeout(500)
                    return
        except Exception:
            continue
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
    except Exception:
        pass


def _forward_one(page, tag, acc, log_callback, stop_event, pause_event):
    """Chuyển tiếp 1 tin (dòng có nhãn data-ppc-row=tag) cho acc. Lỗi -> raise RuntimeError"""
    row = page.locator(f'[data-ppc-row="{tag}"]')
    if row.count() == 0:
        raise RuntimeError("không tìm thấy lại dòng tin trên Vala (khung chat đã cuộn / tải lại)")
    row.first.scroll_into_view_if_needed(timeout=5000)
    row.first.hover()
    page.wait_for_timeout(800)
    info = page.evaluate(MARK_BTN_JS, row.first.element_handle())
    html_before = ""
    try:
        html_before = row.first.evaluate("e => e.outerHTML")
    except Exception:
        pass
    if not info or not info.get("more"):
        dump = _write_dump(f"vala_relay_row_{tag}.html", html_before)
        raise RuntimeError(f"không thấy nút '...' (menu) của tin (đã lưu HTML: {dump})")
    menu_item = page.get_by_text(re.compile(r"Chuyển tiếp"))      # khớp 1 phần như codegen (mục menu có thể kèm biểu tượng / chữ thêm)
    opened, reasons = False, []
    for i in range(int(info["more"])):
        try:
            row.first.hover()
            page.wait_for_timeout(300)
            # Vala vẽ lại dòng khi rê chuột -> gắn lại nhãn nút ngay trước khi bấm
            page.evaluate(MARK_BTN_JS, row.first.element_handle())
            row.first.locator(f'[data-ppc-more="{i}"]').first.click(timeout=4000)
            page.wait_for_timeout(900)
            vis = [menu_item.nth(k) for k in range(min(menu_item.count(), 6)) if menu_item.nth(k).is_visible()]
            if vis:
                vis[0].click()
                opened = True
                break
            reasons.append(f"nút {i}: bấm được nhưng không hiện mục 'Chuyển tiếp'")
            # KHÔNG bấm Escape: Escape làm Vala đóng luôn cửa sổ chat
        except Exception as e:
            reasons.append(f"nút {i}: {_first_line(e)}")
    if not opened:
        dump = _write_dump(f"vala_relay_row_{tag}.html", html_before)
        shot = save_debug_screenshot(page, "vala_relay_menu.png")
        try:
            menus = page.evaluate("() => Array.from(document.querySelectorAll('.ant-dropdown, [role=menu]')).filter(e => e.getClientRects().length)"
                                  ".map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120))")
        except Exception:
            menus = []
        raise RuntimeError(f"không mở được mục 'Chuyển tiếp' ({'; '.join(reasons)}). Menu đang hiện: {menus}. "
                           f"HTML dòng tin: {dump} | ảnh: {shot}")

    dlg = page.get_by_role("dialog", name="Chuyển tiếp đến")
    try:
        dlg.wait_for(timeout=10000)
    except Exception:
        # Vala đổi tiêu đề hộp -> lấy hộp thoại đang mở có chữ 'Chuyển tiếp' và ô 'Tìm kiếm'
        dlg = page.get_by_role("dialog").filter(has_text=re.compile(r"Chuyển tiếp", re.I)).last
        try:
            dlg.wait_for(timeout=3000)
        except Exception:
            raise RuntimeError("không hiện hộp 'Chuyển tiếp đến'")
    search = dlg.get_by_placeholder("Tìm kiếm")
    if not search.count():
        search = dlg.get_by_role("textbox", name=re.compile(r"Tìm kiếm", re.I))    # theo code click ghi 20/10/2026
    search.click()
    search.fill(acc)
    page.wait_for_timeout(2500)
    # AN TOÀN: chỉ gửi khi danh sách kết quả có đúng người 'Tên (acc)' -> tránh chuyển nhầm sang người khác
    shown = _norm(dlg.inner_text(timeout=5000))
    if not re.search(r"\(\s*" + re.escape(acc) + r"\s*\)", shown, re.IGNORECASE):
        save_debug_screenshot(page, "vala_relay_forward.png")
        _close_dialog(page, dlg)
        raise RuntimeError(f"trong hộp Chuyển tiếp không thấy người '({acc})' -> KHÔNG gửi (tránh nhầm người). Nội dung hộp: {shown[:120]}")
    # Mỗi người trong danh sách có nút 'Gửi' riêng -> bấm đúng nút nằm CÙNG DÒNG với 'Tên (acc)' (dòng trong cùng chứa cả 2)
    row_rx = re.compile(r"\(\s*" + re.escape(acc) + r"\s*\)", re.IGNORECASE)
    send_btn = (dlg.locator("div").filter(has_text=row_rx).filter(has=dlg.get_by_role("button", name="Gửi"))
                .last.get_by_role("button", name="Gửi"))
    if send_btn.count() != 1:
        send_btn = dlg.get_by_role("button", name="Gửi")
        if send_btn.count() != 1:
            _close_dialog(page, dlg)
            raise RuntimeError(f"hộp Chuyển tiếp có {send_btn.count()} nút 'Gửi', không xác định được nút của '{acc}' -> KHÔNG gửi")
    send_btn.click()
    page.wait_for_timeout(4500)                  # đợi vài giây để gửi xong mới đóng (theo yêu cầu)
    close = page.get_by_role("button", name="Close", exact=True)
    closed_ok = False
    try:
        if close.count() and close.first.is_visible():
            close.first.click()
            closed_ok = True
    except Exception:
        pass
    page.wait_for_timeout(800)
    try:
        still_open = dlg.count() > 0 and dlg.first.is_visible()
    except Exception:
        still_open = False
    if still_open:
        _close_dialog(page, dlg)
        if not closed_ok:
            still_btn = dlg.get_by_role("button", name="Gửi")
            if still_btn.count() and still_btn.first.is_visible():
                raise RuntimeError("bấm Gửi nhưng hộp Chuyển tiếp vẫn ở trạng thái chưa gửi")


def _like_row(page, tag, clicks):
    """Bấm like tin (hover rồi bấm biểu tượng ngón cái). Trả về (đã đổi giao diện?, ghi chú)"""
    row = page.locator(f'[data-ppc-row="{tag}"]')
    if row.count() == 0:
        return False, "không tìm thấy lại dòng tin để like"
    row.first.scroll_into_view_if_needed(timeout=5000)
    row.first.hover()
    page.wait_for_timeout(500)
    info = page.evaluate(MARK_BTN_JS, row.first.element_handle())
    before = row.first.inner_html()
    if not (info and info.get("like")):
        dump = _write_dump(f"vala_relay_row_{tag}.html", before)
        return False, f"không thấy nút like (đã lưu HTML: {dump})"
    target = row.first.locator('[data-ppc-like="0"]').first

    def reaction():
        """Tin đã có like chưa: Vala hiện biểu tượng like xanh nhỏ (snw-icon-reaction) kèm số đếm cạnh tin;
        nút like (ngón cái viền) vẫn giữ ảnh mặc định kể cả khi đã like nên KHÔNG dùng ảnh nút để nhận biết"""
        try:
            return row.first.evaluate("e => { const r = !!e.querySelector('.snw-icon-reaction'); "
                                      "const box = e.querySelector('._20srp') || e; "
                                      "const n = parseInt(((box.innerText || '') + '').replace(/\\D/g, '')) || 0; return {react: r, cnt: n}; }")
        except Exception:
            return {"react": False, "cnt": 0}
    before_state = reaction()
    if before_state["react"]:               # đã có người like (NV hoặc chính tool lần trước): bấm nữa có thể GỠ like -> không bấm
        return True, ""
    for i in range(max(1, int(clicks))):
        target.click(timeout=4000)
        page.wait_for_timeout(700)
    page.wait_for_timeout(800)
    after_state = reaction()
    if after_state["react"] or after_state["cnt"] > before_state["cnt"]:
        return True, ""
    after = page.locator(f'[data-ppc-row="{tag}"]').first.inner_html() if page.locator(f'[data-ppc-row="{tag}"]').count() else before
    return (after != before), ("" if after != before else "bấm like nhưng giao diện không đổi - kiểm tra tin trên Vala")


# ==================== XỬ LÝ 1 TIN ====================
def _refind(page, box, cfg, key):
    """Gắn nhãn lại các dòng tin (DOM Vala có thể đã vẽ lại) rồi tìm tin có cùng khóa"""
    items = _scan_messages(page, box, cfg)
    for it in items:
        if it["key"] == key:
            return it
    return None


def _find_same(page, box, cfg, it):
    cur = _refind(page, box, cfg, it["key"])
    if cur:
        return cur
    same = [x for x in _scan_messages(page, box, cfg) if x["incident"] == it["incident"]]
    if len(same) > 1:
        head = _norm(it["desc"])[:30]
        better = [x for x in same if head and _norm(x["desc"])[:30] == head]
        same = better or same
    return same[-1] if same else None


def _refind_item(page, box, cfg, it, log_callback, stop_event, pause_event):
    """Tìm lại tin sau khi Vala vẽ lại: khớp khóa; không được thì khớp theo mã hồ sơ (+ đầu tin mô tả).
    Cửa sổ chat bị đóng (về trang chủ) -> mở lại box rồi tìm tiếp"""
    cur = _find_same(page, box, cfg, it)
    if cur:
        return cur
    try:
        log_callback(f"[Task 8] [i] Không thấy tin trên màn hình (cửa sổ chat có thể đã đóng) -> mở lại box '{box}'...")
        _open_chat(page, box, log_callback, stop_event, pause_event)
        return _find_same(page, box, cfg, it)
    except (InterruptedError, BrowserClosedError):
        raise
    except Exception:
        return None


def _find_text(page, box, cfg, t):
    for x in _scan_texts(page, box, cfg):
        if x["key"] == t["key"]:
            return x
    return None


def _refind_text(page, box, cfg, t, log_callback, stop_event, pause_event):
    cur = _find_text(page, box, cfg, t)
    if cur:
        return cur
    try:
        log_callback(f"[Task 8] [i] Không thấy tin text trên màn hình -> mở lại box '{box}'...")
        _open_chat(page, box, log_callback, stop_event, pause_event)
        return _find_text(page, box, cfg, t)
    except (InterruptedError, BrowserClosedError):
        raise
    except Exception:
        return None


M_LINK_SENT = "Link (đã chuyển theo SĐT)"
M_LINK_TEXT = "Link (kèm tin text)"


def _pair_with_text(it, nkxl_list, texts, state, cfg, page_text=""):
    """Tin link này có phải hồ sơ của 1 tin text trong box không? (tin text không liền kề tin link)
    -> ('sent', mục nhớ)  tool ĐÃ chuyển tin text đó cho NV theo SĐT (cùng mã ICD, hoặc mô tả ICD khớp) -> chỉ like
       ('before', tin text) tin text chưa xử lý, mô tả ICD khớp (MST + SĐT + ngữ cảnh) -> gộp: chuyển link kèm tin text
       (None, None)"""
    if not cfg.get("phone_search") or state is None:
        return None, None
    percent = int(cfg.get("match_percent") or 50)
    window = int(cfg.get("text_window_min") or 120)
    mem = state.get("texts", {})
    for k, e in sorted(mem.items(), key=lambda kv: kv[1].get("ts", 0), reverse=True):
        if e.get("status") != "found":
            continue
        if e.get("incident") == it["incident"]:
            return "sent", e
        if nkxl_list and e.get("numbers") and nkxl_match(e, nkxl_list, percent, page_text)[0]:
            return "sent", e
    for t in reversed(texts or []):
        if t.get("chaser") or t["key"] in state["seen"]:
            continue
        age = _minutes_since(t["text"])
        if age < 0 or age > window:
            continue
        if nkxl_list and nkxl_match(t, nkxl_list, percent, page_text)[0]:
            return "before", t
    return None, None


def handle_item(page, ctx, box, it, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event, dry,
                texts=None, state=None, paired_keys=None) -> tuple:
    """Xử lý 1 tin link. Trả về (kết quả, acc, ghi chú, đã_xử_lý?, cách tìm) - đã_xử_lý=False: để lần quét sau thử lại"""
    link, inc = it["href"], it["incident"]
    info = check_incident(ctx, link, inc, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
    try:
        page.bring_to_front()
    except Exception:
        pass
    if info["error"]:
        return R_ERROR, "", info["error"], True, M_LINK
    status, owner = info["status"], info["owner"]
    log_callback(f"[Task 8] Hồ sơ {inc}: {'ĐANG MỞ' if status == 'open' else 'ĐÃ ĐÓNG'}, NV XLC = {owner or '(chưa chia)'}")

    pair_kind, pair = _pair_with_text(it, info.get("nkxl", []), texts, state, cfg, info.get("page_text", ""))
    method = M_LINK
    target, do_forward, note = "", False, ""
    if pair_kind == "sent":
        target, method = pair.get("acc", ""), M_LINK_SENT
        note = f"đã chuyển cho {target} trước đó theo SĐT (tin text trong box khớp ICD này) -> chỉ like, không chuyển lại"
    elif status == "closed":
        note = f"NV XLC {owner or '?'} đã xử lý xong"
    else:
        target = owner or cfg["default_acc"].strip()
        if not target:
            return R_ERROR, "", "hồ sơ đang mở nhưng chưa chia cho ai và chưa cấu hình acc nhận mặc định", True, M_LINK
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", target):
            return R_ERROR, target, f"NV XLC '{target}' không giống acc (kiểm tra bảng ICD)", True, M_LINK
        do_forward = True
        if not owner:
            note = "chưa chia cho ai -> acc nhận mặc định"
        if acc_matches(target, ccs_user):
            do_forward, note = False, "NV XLC chính là tài khoản chạy tool -> chỉ like"
    if pair_kind == "before":
        method = M_LINK_TEXT
        note = "; ".join(x for x in (note, "gộp tin text đăng trước link (MST/SĐT/nội dung khớp)") if x)

    # các tin sẽ chuyển tiếp: tin link + (tin mô tả liền sau | tin text đăng trước nếu link không có mô tả)
    fwd = [("m", "tin link", it)]
    if it["desc"]:
        fwd.append(("d", "tin mô tả", it))
    elif pair_kind == "before":
        fwd.append(("t", "tin text", pair))

    if dry:
        what = f"SẼ chuyển tiếp {len(fwd)} tin cho {target}" if do_forward else "SẼ chỉ bấm like"
        return R_DRY, target, f"{what}{' + like' if do_forward and cfg['do_like'] else ''} ({note})".strip(" ()"), True, method

    def mark_text_paired():
        if pair_kind == "before" and state is not None:
            state.setdefault("texts", {})[pair["key"]] = {"status": "paired", "incident": inc, "acc": target, "ts": time.time(),
                                                           "text": pair["text"][:500], "numbers": pair["numbers"]}
            state["seen"][pair["key"]] = time.time()
            if paired_keys is not None:
                paired_keys.add(pair["key"])

    n_ok, errs = 0, []
    if do_forward:
        for kind, label, obj in fwd:
            if kind == "t":
                cur = _refind_text(page, box, cfg, obj, log_callback, stop_event, pause_event)
            else:
                cur = _refind_item(page, box, cfg, it, log_callback, stop_event, pause_event)
            if cur is None:
                errs.append(f"{label}: không tìm lại được tin trên Vala")
                save_debug_screenshot(page, "vala_relay_refind.png")
                break
            try:
                _forward_one(page, f"{kind}{cur['idx']}", target, log_callback, stop_event, pause_event)
                n_ok += 1
            except (InterruptedError, BrowserClosedError):
                raise
            except Exception as e:
                errs.append(f"{label}: {_first_line(e)}")
                break
        if errs:
            return R_ERROR, target, f"chuyển tiếp lỗi (đã gửi {n_ok}/{len(fwd)} tin): " + "; ".join(errs), n_ok > 0, method
    mark_text_paired()

    like_note = ""
    if cfg["do_like"]:
        cur = _refind_item(page, box, cfg, it, log_callback, stop_event, pause_event)
        try:
            if cur is None:
                like_note = "không tìm lại được tin để like"
            else:
                ok, ln = _like_row(page, f"m{cur['idx']}", cfg.get("like_clicks", 1))
                like_note = ln if not ok else ""
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            like_note = f"lỗi bấm like: {_first_line(e)}"
    note = "; ".join(x for x in (note, f"chưa like được ({like_note})" if like_note else "") if x)
    return (R_FORWARD if do_forward else R_LIKE_ONLY), target, note, True, method


def handle_reply(page, ctx, box, it, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event, dry, state) -> tuple:
    """Tin REPLY vào tin link hồ sơ (nhắc gấp, vd 'Chưa có ai hỗ trợ, KH cần gấp'). Mở hồ sơ trong tin được reply:
      - đang mở (NV XLC, hoặc acc nhận mặc định nếu chưa chia): NHẮN RIÊNG cho NV 1 tin gồm: link hồ sơ + nội dung nhắc nguyên văn
        của người reply + dòng ưu tiên (cfg 'priority_line'); rồi like tin reply. Cùng hồ sơ nhắc lại trong 'reply_cooldown_min' phút
        thì chỉ like (không gửi NV trùng).
      - đã đóng: chỉ like. Lỗi / không đọc được hồ sơ: chỉ ghi log.
    Trả về (kết quả, acc, ghi chú, đã_xử_lý?, cách tìm)"""
    link, inc = it["href"], it["incident"]
    info = check_incident(ctx, link, inc, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
    try:
        page.bring_to_front()
    except Exception:
        pass
    if info["error"]:
        return R_ERROR, "", info["error"], True, M_REPLY
    status, owner = info["status"], info["owner"]
    log_callback(f"[Task 8] Reply nhắc hồ sơ {inc}: {'ĐANG MỞ' if status == 'open' else 'ĐÃ ĐÓNG'}, NV XLC = {owner or '(chưa chia)'}")

    target, send, note = "", False, ""
    if status == "closed":
        note = f"hồ sơ đã đóng (NV XLC {owner or '?'}) -> chỉ like"
    else:
        target = owner or cfg["default_acc"].strip()
        if not target:
            return R_ERROR, "", "hồ sơ đang mở nhưng chưa chia cho ai và chưa cấu hình acc nhận mặc định", True, M_REPLY
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", target):
            return R_ERROR, target, f"NV XLC '{target}' không giống acc (kiểm tra bảng ICD)", True, M_REPLY
        send = True
        if not owner:
            note = "chưa chia cho ai -> acc nhận mặc định"
        if acc_matches(target, ccs_user):
            send, note = False, "NV XLC chính là tài khoản chạy tool -> chỉ like"
        else:
            cool = float(cfg.get("reply_cooldown_min") or 0)
            last = (state or {}).get("chasers", {}).get(inc, 0) if state is not None else 0
            if cool > 0 and last and time.time() - last < cool * 60:
                send = False
                note = f"đã nhắc {target} về hồ sơ này cách đây {int((time.time() - last) / 60)} phút (< {cool:g}) -> chỉ like, không gửi trùng"
    reply_txt = re.sub(r"[ \t]+", " ", (it.get("own") or "").strip()) or "Nhắc xử lý hồ sơ này"
    msg = f"{link}\n{reply_txt}\n{cfg.get('priority_line') or 'A/E ưu tiên nhé'}"

    if dry:
        what = f"SẼ nhắn riêng cho {target}: link hồ sơ + nội dung nhắc + '{cfg.get('priority_line')}'" if send else "SẼ chỉ bấm like"
        return R_DRY, target, f"{what}{' + like' if send and cfg['do_like'] else ''} ({note}; nội dung nhắc: {reply_txt[:80]})".replace(" ()", ""), True, M_REPLY

    if send:
        def _fail(step):
            raise RuntimeError(step)
        try:
            page.goto(VALA_MESSENGER_URL, timeout=45000, wait_until="domcontentloaded")     # Vala mới: /start = Bảng tin
            page.wait_for_timeout(3000)
            _send_one(page, target, msg, log_callback, stop_event, pause_event, _fail)
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            # có thể tin đã gửi rồi -> KHÔNG thử lại (tránh gửi trùng), để người dùng kiểm tra
            return R_ERROR, target, f"nhắn cho {target} lỗi: {_first_line(e)} (kiểm tra trên Vala, tool không tự gửi lại)", True, M_REPLY
        if state is not None:
            state.setdefault("chasers", {})[inc] = time.time()
    like_note = ""
    if cfg["do_like"]:
        try:
            _open_chat(page, box, log_callback, stop_event, pause_event)
            cur = _find_same(page, box, cfg, it)
            if cur is None:
                like_note = "không tìm lại được tin reply để like"
            else:
                ok, ln = _like_row(page, f"m{cur['idx']}", cfg.get("like_clicks", 1))
                like_note = ln if not ok else ""
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            like_note = f"lỗi bấm like: {_first_line(e)}"
    note = "; ".join(x for x in (note, f"chưa like được ({like_note})" if like_note else "") if x)
    return (R_FORWARD if send else R_LIKE_ONLY), target, note, True, M_REPLY


def _strip_time_tail(text) -> str:
    return re.sub(r"\s*\n?\s*\d{1,2}:\d{2}\s*\d*\s*$", "", (text or "").strip()).strip()


def handle_text(page, ctx, box, t, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event, dry, state) -> tuple:
    """Tin CHỈ CÓ TEXT (không có link): tra CCS bằng SĐT -> ICD đang mở khớp -> nhắn riêng cho NV XLC link ICD + text, like tin text.
    Trả về (kết quả, acc, ghi chú, đã_xử_lý?, link ICD, cách tìm)"""
    info = find_icd_by_phone(ctx, t, cfg, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
    try:
        page.bring_to_front()
    except Exception:
        pass
    if info["error"]:
        return R_ERROR, "", info["error"], False, "", M_PHONE
    icd = info["icd"]
    if not icd:
        return R_ERROR, "", info["note"] or "không tìm được ICD khớp", False, "", M_PHONE
    link = icd["link"]
    owner = icd["owner"].strip() or cfg["default_acc"].strip()
    note = f"ICD {icd['incident']}: {icd['why']}" + ("" if icd["owner"].strip() else "; ICD chưa chia cho ai -> acc nhận mặc định")
    log_callback(f"[Task 8] Tìm được ICD {icd['incident']} (NV XLC = {icd['owner'] or '(chưa chia)'}): {icd['why']}")
    if not owner:
        return R_ERROR, "", "tìm được ICD nhưng chưa chia cho ai và chưa cấu hình acc nhận mặc định", False, link, M_PHONE
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", owner):
        return R_ERROR, owner, f"NV XLC '{owner}' không giống acc (kiểm tra bảng ICD)", False, link, M_PHONE
    send = not acc_matches(owner, ccs_user)
    if not send:
        note += "; NV XLC chính là tài khoản chạy tool -> chỉ like"
    if dry:
        return (R_DRY, owner, (f"SẼ nhắn riêng cho {owner}: link ICD + text" if send else "SẼ chỉ bấm like")
                + (" + like" if cfg["do_like"] else "") + f" ({note})", True, link, M_PHONE)

    if send:
        msg = f"[ƯU TIÊN] {link}\n{_strip_time_tail(t['text'])}"

        def _fail(step):
            raise RuntimeError(step)
        try:
            page.goto(VALA_MESSENGER_URL, timeout=45000, wait_until="domcontentloaded")     # Vala mới: /start = Bảng tin
            page.wait_for_timeout(3000)
            _send_one(page, owner, msg, log_callback, stop_event, pause_event, _fail)
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            # có thể tin đã gửi rồi -> KHÔNG thử lại (tránh gửi trùng), để người dùng kiểm tra
            return R_ERROR, owner, f"nhắn cho {owner} lỗi: {_first_line(e)} (kiểm tra trên Vala, tool không tự gửi lại)", True, link, M_PHONE
    state.setdefault("texts", {})[t["key"]] = {"status": "found", "incident": icd["incident"], "link": link, "acc": owner,
                                                "ts": time.time(), "text": t["text"][:500], "numbers": t["numbers"]}
    like_note = ""
    if cfg["do_like"]:
        try:
            _open_chat(page, box, log_callback, stop_event, pause_event)
            cur = _find_text(page, box, cfg, t)
            if cur is None:
                like_note = "không tìm lại được tin text để like"
            else:
                ok, ln = _like_row(page, f"t{cur['idx']}", cfg.get("like_clicks", 1))
                like_note = ln if not ok else ""
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            like_note = f"lỗi bấm like: {_first_line(e)}"
    note = "; ".join(x for x in (note, f"chưa like được ({like_note})" if like_note else "") if x)
    return (R_FORWARD if send else R_LIKE_ONLY), owner, note, True, link, M_PHONE


# ==================== VÒNG CHẠY ====================
def _open_ctx(pw, hidden):
    # Chrome ẩn: đặt kích thước trang cố định (no_viewport khi ẩn làm trang Vala trắng / không hiện form đăng nhập)
    size = {"viewport": {"width": 1600, "height": 1000}} if hidden else {"no_viewport": True}
    ctx = pw.chromium.launch_persistent_context(
        chrome_profile_dir("relay"), channel="chrome", headless=hidden,
        args=(HIDDEN_WINDOW_ARGS if hidden else ["--start-maximized"]), **size)
    vala_restore_cookies(ctx, "relay")
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(VALA_MESSENGER_URL, timeout=45000, wait_until="domcontentloaded")      # Vala mới: /start = Bảng tin
    pg.wait_for_timeout(3000)
    return ctx, pg


def _page_alive(page) -> bool:
    """Trang Chrome của lượt quét trước còn dùng được không (PPC Web giữ Chrome mở giữa các lượt)"""
    try:
        return page is not None and not page.is_closed() and bool(page.evaluate("1"))
    except Exception:
        return False


def _open_session(pw, user, pwd, log_callback, stop_event, pause_event):
    """Mở Chrome (profile dùng chung với task báo cáo / KPI) và đăng nhập Vala như các task cũ: Chrome ẩn nếu được,
    cần OTP thì mở lại hiện lên cho người dùng nhập"""
    hidden = chrome_hidden()
    try:
        ctx, page = _open_ctx(pw, hidden)
    except Exception as e:
        if re.search(r"already in use|ProcessSingleton", str(e), re.IGNORECASE):
            raise RuntimeError("Profile Chrome 'User Data PPC' đang được cửa sổ Chrome khác dùng (task báo cáo / KPI đang gửi Vala?) "
                               "- sẽ thử lại ở lượt quét sau.")
        raise
    try:
        if hidden and _vala_on_login(page) and not _web_prompt_available():
            # PPC Web: giữ Chrome ẩn, OTP hỏi trên web (task_bao_cao_ngay._vala_web_otp)
            log_callback("[Task 8] Vala cần đăng nhập lại (OTP) -> mở Chrome hiện lên để bạn nhập mã...")
            ctx.close()
            ctx, page = _open_ctx(pw, False)
        _vala_login(page, user, pwd, log_callback, stop_event, pause_event)
    except BaseException:
        try:
            ctx.close()
        except Exception:
            pass
        raise
    return ctx, page


def _sleep(sec, stop_event, pause_event):
    end = time.time() + sec
    while time.time() < end:
        check_pause_and_stop(stop_event, pause_event)
        time.sleep(1)


def run_vala_relay(ccs_user, ccs_pass, cfg=None, log_callback=print, stop_event=None, pause_event=None, once=False,
                   fresh_start=False):
    """Chạy liên tục tới khi Dừng (once=True: quét 1 lượt rồi thôi). Cấu hình đọc lại mỗi lượt quét.
    fresh_start=True: lượt quét đầu coi MỌI box như lần đầu theo dõi -> bỏ qua các tin đang có (kể cả box đã theo dõi
    từ trước, vd tắt tool qua đêm hoặc bộ nhớ chép từ desktop), chỉ xử lý tin mới từ lúc bấm Chạy."""
    cfg = cfg or load_cfg()
    fresh_boxes = set(cfg["boxes"]) if fresh_start else set()
    if not cfg["boxes"]:
        raise RuntimeError("Chưa cấu hình box chat nào (tab ⚙ Cấu hình).")
    if not cfg["works"]:
        raise RuntimeError("Chưa cấu hình Work_Id nào (tab ⚙ Cấu hình).")
    dry_seen = set()            # chạy thử: mỗi tin chỉ báo 1 lần trong phiên chạy
    dry_baselined = set()       # chạy thử: box đã "bỏ qua tin có sẵn" trong phiên này
    cycle = 0
    with sync_playwright() as pw:
        ctx = page = None
        try:
            log_callback(f"[Task 8] Bắt đầu theo dõi {len(cfg['boxes'])} box, "
                         f"{'CHẠY THỬ (không chuyển / không like thật)' if cfg['dry_run'] else 'CHẠY THẬT'}.")
            while True:
                cycle += 1
                if cycle > 1:
                    cfg = load_cfg()        # sửa cấu hình khi đang chạy có tác dụng từ lượt sau
                dry = bool(cfg["dry_run"])
                state = _load_state()
                total_new = 0
                log_callback(f"[Task 8] ── Lượt quét {cycle} ({datetime.datetime.now():%H:%M:%S}) ──")
                try:
                    if ctx is not None and _page_alive(page):
                        # PPC Web: Chrome của lượt trước vẫn mở -> dùng tiếp; hết phiên thì đăng nhập lại
                        if _vala_on_login(page):
                            _vala_login(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
                    else:
                        if ctx is not None:
                            try:
                                ctx.close()
                            except Exception:
                                pass
                        ctx, page = _open_session(pw, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
                except (InterruptedError, BrowserClosedError):
                    raise
                except Exception as e:
                    log_callback(f"[Task 8] [-] Không mở được Vala: {_first_line(e)}")
                    if once:
                        raise RuntimeError(f"Không mở được Vala: {_first_line(e)}")
                    _sleep(60, stop_event, pause_event)
                    continue
                for box in cfg["boxes"]:
                    check_pause_and_stop(stop_event, pause_event)
                    try:
                        if _vala_on_login(page):
                            _vala_login(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
                        _open_chat(page, box, log_callback, stop_event, pause_event)
                        items, page_texts = _scan_all(page, box, cfg)
                    except (InterruptedError, BrowserClosedError):
                        raise
                    except Exception as e:
                        log_callback(f"[Task 8] [-] Box '{box}': {_first_line(e)}")
                        save_debug_screenshot(page, "vala_relay_box.png")
                        continue
                    scan_info = _LAST_SCAN.get(box, {})
                    if not scan_info.get("total"):
                        # Box mở được nhưng không đọc ra dòng tin nào -> gần như chắc chắn Vala đổi cấu trúc khung chat
                        log_callback(f"[Task 8] [-] Box '{box}': không thấy dòng tin nào trong khung chat (giao diện Vala có thể "
                                     "đã đổi) -> lượt này bỏ qua box, đã chụp ảnh lỗi.")
                        save_debug_screenshot(page, "vala_relay_khong_doc_duoc_tin.png")
                        continue
                    log_callback(f"[Task 8] Box '{box}': đọc {scan_info['total']} dòng tin trên màn hình, tin cuối: "
                                 f"'{scan_info.get('last', '')}'")
                    paired_keys = set()
                    fresh_box = box in fresh_boxes
                    fresh_boxes.discard(box)            # "bắt đầu mới" chỉ áp dụng ở lượt quét đầu tiên của box
                    if fresh_box:
                        state["init"].pop(box, None)    # coi như box mới -> nhánh "bỏ qua tin có sẵn" bên dưới
                    if dry and (cfg["baseline"] or fresh_box) and box not in state["init"] and box not in dry_baselined:
                        # Chạy thử cũng tôn trọng "bỏ qua tin có sẵn" (chỉ trong phiên này, KHÔNG ghi bộ nhớ -> lần chạy
                        # thật đầu tiên vẫn tự bỏ qua tin có sẵn như bình thường)
                        dry_baselined.add(box)
                        dry_seen.update(it["key"] for it in items)
                        dry_seen.update(t["key"] for t in page_texts)
                        log_callback(f"[Task 8] Box '{box}': (chạy thử) lần đầu theo dõi -> bỏ qua {len(items)} tin link + "
                                     f"{len(page_texts)} tin text có sẵn, chỉ báo tin mới từ giờ.")
                        continue
                    if not dry and (cfg["baseline"] or fresh_box) and box not in state["init"]:
                        now = time.time()
                        for it in items:
                            state["seen"][it["key"]] = now
                        for t in page_texts:
                            state["seen"][t["key"]] = now
                        state["init"][box] = True
                        _save_state(state)
                        log_callback(f"[Task 8] Box '{box}': lần đầu theo dõi -> bỏ qua {len(items)} tin link + {len(page_texts)} tin text có sẵn, "
                                     "chỉ nhận tin mới từ giờ.")
                        continue
                    state["init"][box] = True
                    new_items = [it for it in items if it["key"] not in state["seen"] and (not dry or it["key"] not in dry_seen)]
                    fresh = [it for it in new_items if _too_fresh(it)]
                    if fresh:
                        new_items = [it for it in new_items if it not in fresh]
                        log_callback(f"[Task 8] Box '{box}': {len(fresh)} tin vừa đăng chưa có tin mô tả -> chờ lượt quét sau để lấy luôn tin mô tả.")
                    log_callback(f"[Task 8] Box '{box}': {len(items)} tin có link hồ sơ hợp lệ, {len(new_items)} tin mới.")
                    for it in new_items:
                        check_pause_and_stop(stop_event, pause_event)
                        total_new += 1
                        if it.get("kind") == "reply":
                            log_callback(f"[Task 8] → Xử lý TIN REPLY nhắc hồ sơ {it['incident']} (Work {it['work']}): {_clean_msg_text(it['own'])[:90]}")
                        else:
                            log_callback(f"[Task 8] → Xử lý hồ sơ {it['incident']} (Work {it['work']}): "
                                         f"{_clean_msg_text(it['desc'] or it.get('inline') or it['text'])[:90]}")
                        try:
                            if it.get("kind") == "reply":
                                result, acc, note, done, method = handle_reply(page, ctx, box, it, cfg, ccs_user, ccs_pass,
                                                                               log_callback, stop_event, pause_event, dry, state)
                            else:
                                result, acc, note, done, method = handle_item(page, ctx, box, it, cfg, ccs_user, ccs_pass,
                                                                              log_callback, stop_event, pause_event, dry,
                                                                              texts=page_texts, state=state, paired_keys=paired_keys)
                        except (InterruptedError, BrowserClosedError):
                            raise
                        except Exception as e:
                            result, acc, note, done, method = R_ERROR, "", f"lỗi không mong đợi: {_first_line(e)}", True, M_LINK
                        append_log(it["href"], acc, result, box, note, method)
                        mark = {R_FORWARD: "[+]", R_LIKE_ONLY: "[+]", R_DRY: "[i]"}.get(result, "[-]")
                        log_callback(f"[Task 8] {mark} {result}{' -> ' + acc if acc else ''}{' | ' + note if note else ''}")
                        if dry:
                            dry_seen.add(it["key"])
                        else:
                            tries = state.setdefault("tries", {})
                            tries[it["key"]] = tries.get(it["key"], 0) + 1
                            if done or tries[it["key"]] >= 2:       # lỗi chưa gửi được: thử lại 1 lần ở lượt sau, rồi bỏ để không lặp mãi
                                state["seen"][it["key"]] = time.time()
                            _save_state(state)
                    # ---- Tin CHỈ CÓ TEXT (NV chưa chat link): chờ N phút, hết hạn mà chưa có link thì tra CCS bằng SĐT ----
                    if cfg.get("phone_search"):
                        wait_min = float(cfg.get("wait_link_min") or 0)
                        window = int(cfg.get("text_window_min") or 120)
                        max_tries = max(1, int(cfg.get("phone_tries") or 3))
                        for t in page_texts:
                            check_pause_and_stop(stop_event, pause_event)
                            if t["key"] in state["seen"] or t["key"] in paired_keys or (dry and t["key"] in dry_seen):
                                continue
                            if t.get("chaser"):
                                # câu nhắc không kèm link (hoặc reply vào tin text): không biết nhắc hồ sơ nào -> CHỈ GHI LOG cho người dùng xử lý tay
                                age = _minutes_since(t["text"])
                                if dry:
                                    dry_seen.add(t["key"])
                                if age < 0 or age > window:
                                    if not dry:
                                        state["seen"][t["key"]] = time.time()
                                    continue
                                total_new += 1
                                body = _clean_msg_text(t["own"] or t["text"])[:150]
                                note = f"Tin nhắc không kèm link hồ sơ (không biết nhắc hồ sơ nào) -> chỉ thả like, không chuyển cho ai: {body}"
                                if dry:
                                    append_log("", "", R_DRY, box, "SẼ chỉ thả like. " + note, M_CHASER)
                                    log_callback(f"[Task 8] [i] {R_DRY} | SẼ chỉ thả like. {note}")
                                    continue
                                like_note = ""
                                if cfg["do_like"]:
                                    try:
                                        cur_t = _refind_text(page, box, cfg, t, log_callback, stop_event, pause_event)
                                        if cur_t is None:
                                            like_note = "không tìm lại được tin để like"
                                        else:
                                            ok_l, ln = _like_row(page, f"t{cur_t['idx']}", cfg.get("like_clicks", 1))
                                            like_note = ln if not ok_l else ""
                                    except (InterruptedError, BrowserClosedError):
                                        raise
                                    except Exception as e:
                                        like_note = f"lỗi bấm like: {_first_line(e)}"
                                if like_note:
                                    note += f"; chưa like được ({like_note})"
                                append_log("", "", R_LIKE_ONLY, box, note, M_CHASER)
                                log_callback(f"[Task 8] [+] {R_LIKE_ONLY} | {note}")
                                state["seen"][t["key"]] = time.time()
                                _save_state(state)
                                continue
                            if not t["numbers"]:
                                continue            # không có số nào đủ dài (SĐT / MST) -> không có gì để tra
                            age = _minutes_since(t["text"])
                            if age < 0 or age > window:
                                if not dry:
                                    state["seen"][t["key"]] = time.time()       # quá cũ / không rõ giờ đăng -> không xử lý
                                continue
                            if age < wait_min:
                                log_callback(f"[Task 8] Tin text (các số: {', '.join(t['numbers'])}) vừa đăng {age} phút trước -> chờ NV chat link "
                                             f"(đủ {wait_min:g} phút mới tra SĐT).")
                                continue
                            total_new += 1
                            log_callback(f"[Task 8] → Xử lý tin text, tra bằng các số: {', '.join(t['numbers'])}: "
                                         f"{_clean_msg_text(t['text'])[:90]}")
                            try:
                                result, acc, note, done, link, method = handle_text(page, ctx, box, t, cfg, ccs_user, ccs_pass,
                                                                                    log_callback, stop_event, pause_event, dry, state)
                            except (InterruptedError, BrowserClosedError):
                                raise
                            except Exception as e:
                                result, acc, note, done, link, method = R_ERROR, "", f"lỗi không mong đợi: {_first_line(e)}", False, "", M_PHONE
                            if result == R_ERROR and not done and not dry:
                                tries = state.setdefault("tries", {})
                                tries[t["key"]] = tries.get(t["key"], 0) + 1
                                if tries[t["key"]] < max_tries:
                                    log_callback(f"[Task 8] [!] Chưa tìm được hồ sơ ({note}) -> thử lại ở lượt sau "
                                                 f"({tries[t['key']]}/{max_tries}).")
                                    _save_state(state)
                                    continue
                                done, note = True, f"{note} (đã thử {max_tries} lượt - cần xử lý tay)"
                            append_log(link, acc, result, box, note, method)
                            mark = {R_FORWARD: "[+]", R_LIKE_ONLY: "[+]", R_DRY: "[i]"}.get(result, "[-]")
                            log_callback(f"[Task 8] {mark} {result}{' -> ' + acc if acc else ''}{' | ' + note if note else ''}")
                            if dry:
                                dry_seen.add(t["key"])
                            elif done:
                                state["seen"][t["key"]] = time.time()
                                _save_state(state)
                if not dry:
                    _save_state(state)
                log_callback(f"[Task 8] Xong lượt {cycle}: {total_new} tin mới.")
                if not _web_prompt_available():
                    # Desktop: nghỉ giữa các lượt thì đóng Chrome, nhường profile 'User Data PPC' cho task khác.
                    # PPC Web: Task 8 có profile riêng -> GIỮ Chrome mở (đóng là mất phiên Vala, lượt sau phải OTP lại)
                    try:
                        ctx.close()
                    except Exception:
                        pass
                    ctx = page = None
                if once:
                    break
                wait = max(1, int(cfg.get("interval_min") or 3)) * 60
                log_callback(f"[Task 8] Nghỉ {wait // 60} phút rồi quét lại (bấm Dừng để kết thúc)...")
                _sleep(wait, stop_event, pause_event)
        finally:
            if ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass
