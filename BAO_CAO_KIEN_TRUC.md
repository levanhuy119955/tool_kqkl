# Báo cáo rà soát kiến trúc PPC Web – 11/11/2026

Phạm vi: toàn bộ repo `tool_kqkl` (~80.000 dòng, 119 file Python, 15 file JS). Chỉ đọc code + dữ liệu
`C:\ProgramData\PPC_Web` (chế độ chỉ đọc). **Chưa sửa dòng code nào.** Các lỗi đánh ✅ đã được kiểm tra lại trực tiếp
trong code; các lỗi khác rút ra từ đọc code, chưa tái hiện (không được thử trên tổng đài / CCS thật).

---

## 1. Kiến trúc hiện tại

```
Trình duyệt (app.js, roster.js… 15 file JS, không đóng gói)
   │  HTTP + 2 loại WebSocket (/ws?run_id=N: log 1 lượt · /ws/updates: sự kiện chung)
   ▼
web/server.py  (FastAPI, 4.900 dòng, 106 route)  ── web/roster.py (Xếp lịch chạy NGAY trong tiến trình server)
   │  tạo lượt
   ▼
web/runner/manager.py  (vòng lặp 0,25 s: chọn lượt theo ưu tiên + khóa work59/pbx/vala)
   │  multiprocessing 'spawn'  (1 tiến trình con / lượt)
   ▼
web/runner/worker.py → app_config.set_runtime_overrides(cấu hình lượt) → web/tasks/<task>.py
   │                                                                   → module desktop dùng chung
   │                                                                     (task_*.py, duty_auto.py, pbx.py, mail_ai/)
   │  log / kết quả / hỏi OTP / persist_keys  ← hàng đợi tin nhắn
   ▼
SQLite ppc_web.db (runs, config_entries, schedules…) · runs/<id>/log.txt · groups/<gid>/<task>/state.json
   ▲
web/scheduler.py (tick 30 s: mốc chính + mốc phụ do TaskSpec.schedule.planner trả về, đọc state.json)
```

Bên ngoài: CCS (Playwright, 8 nơi tự đăng nhập), tổng đài voipca/voipcg (pbx.py), Vala (gửi tin + OTP),
MySQL 10.3.45.15, AI (Gemini / LM Studio).

**Luồng chính Tự động cấu hình trực:** Lịch đã chốt (`roster_done`, cấu hình nhóm) → `duty_auto.session_plan` → các mốc
trong `state.json["plan"]` → bộ hẹn giờ chạy mốc → ghi hàng đợi 2 tổng đài + % Work 59 trên CCS → ghi sổ vào
`state.json` (`pending_restore`, `w59_opened`, `w59_weekday`, `tool_done`) → sáng hôm sau trả lại / bàn giao.

**Điểm mạnh nên giữ:** mỗi lượt 1 tiến trình con (task lỗi không làm sập server); khóa tài nguyên work59/pbx/vala;
chế độ Chạy thử từng mục; giao diện không có lỗi XSS (mọi chỗ đưa dữ liệu vào trang đều qua `textContent`);
SQL đều dùng tham số; các test hiện có không gọi mạng thật.

---

## 2. Vấn đề, xếp theo mức nghiêm trọng

### 🔴 Nghiêm trọng – có thể mất dữ liệu / cấu hình sai trên tổng đài, CCS

| # | Vấn đề | Bằng chứng | Hậu quả |
|---|---|---|---|
| C1 ✅ | **`state.json` ghi đồng thời không khóa** | `cau_hinh_truc.py:150-177`: mọi tiến trình dùng chung 1 file tạm `state.json.tmp`; `replace` lỗi thì ghi thẳng file thật; `load_state` gặp JSON hỏng trả `{}` không báo. Người ghi: các lượt trực, Báo cáo đầu ngày (`bao_cao_ngay.py:107`), **server khi ✔ Chốt lịch** (`resync_sessions`, không khóa). Lượt chờ OTP nhả khóa (`manager.py:67`). | File hỏng / bị đọc dở → `{}` → lần lưu sau xóa `plan`, `pending_restore`, `w59_weekday`: Thứ 2 **không trả tổng đài, không trả % Work 59** mà không ai biết. Hai lượt đọc-sửa-ghi chồng nhau cũng làm mất phần ghi của nhau. |
| C2 | **Đổi CCS trước, ghi sổ sau** | `_w59_reset` ngắt 0% rồi mới ghi `w59_weekday`; `_open_w59` mở 100% rồi mới ghi `w59_opened`; lỗi / bấm Dừng ở giữa → bỏ qua cả `_ledger_add`. | Bấm Dừng lúc ngắt Thứ 7: acc ca ngày ở 0% nhưng không có trong sổ → Thứ 2 không trả, **0% cả tuần**. |
| C3 ✅ | **Rà soát ghi đè lịch vừa ✔ Chốt** | `manager.py:894-900` `_persist_roster_days` thay nguyên bản ghi của ngày bằng bản lượt đã chụp lúc bắt đầu. | Anh chốt lại Thứ 7 trong lúc lượt Rà soát đang chạy (vài phút) → bản cũ đè bản mới. (Đã giảm nhiều nhờ 5911657 – chỉ đồng bộ sau Nhập CCS – nhưng chưa hết.) |
| C4 ✅ | **Lượt có thể chạy với cấu hình thiếu** | `manager.py:302-303`: ghi lượt vào DB (commit) **trước**, gán cấu hình đầy đủ **sau**; nhánh dự phòng `manager.py:1087` chỉ lấy cấu hình thường, thiếu phần gộp `tldu_*`, `roster_*`, AI, khóa cert, mật khẩu tham số. Lượt còn xếp hàng khi khởi động lại server luôn đi nhánh này. | Sau khởi động lại: Rà soát Log báo "Không tìm thấy cấu hình chấm", Export cert VPN chạy thiếu mật khẩu… |

### 🟠 Cao

| # | Vấn đề | Bằng chứng | Hậu quả |
|---|---|---|---|
| H1 ✅ | **Server đứng hình khi dùng Xếp lịch** | Các route `/api/roster/*` là `async def` nhưng gọi code đồng bộ nặng + giữ khóa `roster._LOCK` (`server.py:2739-2962`, `roster.py:54`); ✔ Chốt còn có thể `sleep` tới ~9 giây khi ghi `state.json`. | Trong lúc đó **toàn bộ** server không trả lời: trang khác, WebSocket log, đăng nhập. |
| H2 | **Cấu hình ghi đè toàn tiến trình server** | `roster.runtime` đặt `app_config._runtime_overrides` (biến toàn cục) cho cả server. | Một luồng khác của server đọc cấu hình đúng lúc đó sẽ thấy cấu hình Xếp lịch của nhóm khác. |
| H3 | **Bí mật nằm ở chỗ ai trên máy cũng đọc được** | `C:\ProgramData\PPC_Web\secret.key` + `ppc_web.db` cho `BUILTIN\Users` quyền đọc; key đã chuyển vào keyring nhưng file cũ không xóa (`security.py:31`); `config.json` cạnh code còn `ccs_pass`, `gemini_api_key` dạng chữ (đã `.gitignore`, không lên GitHub, nhưng nằm trên đĩa); cookie phiên Vala lưu JSON thường (`task_bao_cao_ngay.py:484`). | Ai đăng nhập được máy chủ → giải mã mật khẩu Bkav của mọi người dùng web, chiếm phiên admin. **Phần quyền thư mục anh phải tự làm** (CLAUDE.md cấm em đổi ACL). |
| H4 | **Lưu cấu hình mất cập nhật** | `config_store.py:251-308`: đọc bản cũ ở 1 kết nối, ghi `version+1` ở kết nối khác, không so phiên bản. | 2 admin lưu cùng lúc / lượt chạy lưu `persist_keys` đúng lúc anh bấm Lưu → 1 bên mất mà không báo. |
| H5 | **Chặn đăng nhập theo tài khoản, không theo IP** | `auth.py:30-42`; mỗi lần sai mở 1 Chrome headless. | Ai trong mạng cũng khóa được tài khoản HuyLV bằng 5 lần sai; nhiều lần thử → cạn tài nguyên máy chủ. |

### 🟡 Trung bình

- **M1 – Báo cáo đầu ngày sửa thẳng ruột `cau_hinh_truc`** (`bao_cao_ngay.py:99-118` tự `load_state/save_state`, sửa
  `w59_opened`) và nhận biết "bàn giao lỗi" bằng **so đầu câu tiếng Việt** (`:95-97`). Đổi chữ 1 câu log là hỏng.
- **M2 – Kế hoạch / mốc / rà soát tính hàng đợi theo 3 cách khác nhau** (`_session_actions`, `_session`,
  `_expected_now`); "ai nhận Work 59 lúc này" có **8 bản** (`session_plan`, `_w59_people`, `_w59_open_after`,
  `w59_receivers_now`, `_ca4w59_people`, `_extended_actions`, `_outlook`, `bao_cao_ngay`). Sửa quy tắc phải sửa nhiều nơi,
  dễ lệch giữa Chạy thử và Chạy thật.
- **M3 – Xóa lượt khi tiến trình con còn sống** (`manager.py:837` → `rmtree`), log sau đó tạo lại thư mục mồ côi.
- **M4 – Nuốt lỗi im lặng:** `_holidays` lỗi → `[]` → lượt hẹn giờ chạy cả ngày lễ (`scheduler.py:339`);
  `except Exception: pass` ~80 chỗ (vala_relay 19, bao_cao_ngay 14, ra_soat_log_nkxl 11…).
- **M5 – Mỗi bước tự mở Chrome + đăng nhập lại:** 1 lượt Rà soát đăng nhập CCS tới 3-4 lần, tổng đài 4 lần. Chậm
  (~1 phút/lượt) và tăng nguy cơ CCS khóa tài khoản.
- **M6 – Sự kiện WebSocket:** mọi dòng log của mọi lượt gửi tới mọi tab admin (`manager.py:1445`), hàng đợi 250 sự kiện
  có thể đẩy rơi sự kiện `completed` / hỏi OTP; khung log nhanh dần chậm lại theo bình phương số dòng (`app.js:1102`).

### ⚪ Thấp / bảo trì

- File khổng lồ: `server.py` 4.900 dòng, `cau_hinh_truc.py` 3.500, `main_app_v2.py` 4.300, `task_xep_lich.py` 3.200;
  hàm dài nhất: `run_pass` 669 dòng, `process_item` 488, `_check` 359, `_plan` 245.
- Dựa vào chữ tiếng Việt trên giao diện CCS/Vala làm bộ chọn (~80 chuỗi) – CCS đổi chữ là hỏng; không tránh được hết,
  nhưng nên gom về 1 chỗ.
- Code chết: `main_app.py`, `test_ai.py`, `*.bak`, `web/static/_mock/*` (vẫn tải được qua `/static`), `heroes.js`,
  `stickmen.js` (không trang nào nạp); server vẫn quét thư mục `heroes_img` mỗi lần dựng trang.
- `state.json` không bao giờ dọn bớt ngày cũ (`plan`, `tool_changes`).
- Không có test cho: `server.py` (WebSocket), `mail_ai/redact` (che dữ liệu khách hàng!), `mail_ai/classify`,
  `queue_runner`, `config_store`, toàn bộ JS.

---

## 3. Bản đồ trùng lặp

| Việc | Số bản | Nên gom về |
|---|---|---|
| Đăng nhập CCS | 8 (`task_chuyen_viec_59`, `task_hau_kiem_icd`, `task_ra_soat_log_nkxl` ×2, `task_vala_relay`, `mail_ai/queue_runner`, `web/auth`, `main_app_v2`) | `integrations/ccs.py` |
| Mở Chrome (Playwright) | ~22 chỗ, cờ không thống nhất | `integrations/browser.py` |
| Mở phiên Vala + mở lại Chrome hiện để nhập OTP | 4 | `integrations/vala.py` (chuyển `send_via_vala` ra khỏi `task_bao_cao_ngay`) |
| Kết nối MySQL / dựng cấu hình MySQL (IP viết cứng 7 lần) | 5 + 6 | `integrations/mysql.py` |
| Kiểm tra Dừng / Tạm dừng | ~14 (2 bản bỏ qua Tạm dừng) | 1 hàm `runctl.check()` + `runctl.sleep()` |
| Phân tích từ khóa ngày (`last_21`…) | 2 (`worker.py`, `scheduler.py` – bản scheduler thiếu từ khóa) | 1 hàm |
| JS: `el()` dựng DOM ~10, `api()` fetch 5 + 27 `fetch` tay, `toast` 7, đọc CSRF 8 | | `static/common.js` |
| CSS: 5 lớp "GIAO DIỆN MỚI / 2" chồng lên nhau, 19 `!important` | | gộp dần |

---

## 4. Chiến lược refactor

Nguyên tắc: **giữ nguyên chức năng**, mỗi đợt nhỏ, có test pytest anh tự chạy, Chạy thử trước khi Chạy thật, 1 commit /
việc để dễ quay lại. Không đụng đợt sau khi đợt trước chưa chạy ổn ≥ 1 cuối tuần.

| Đợt | Nội dung | Rủi ro | Ước lượng |
|---|---|---|---|
| **0 – An toàn dữ liệu** (làm ngay) | C1 khóa + ghi nguyên tử `state.json` (`update_state`), bản sao `.bak` khi hỏng; C2 ghi sổ trước khi đổi CCS; C4 gán cấu hình trước commit + 1 hàm `_build_run_config` dùng chung; C3 so phiên bản trước khi ghi lịch đồng bộ | Thấp – không đổi hành vi | 1-2 ngày |
| **1 – Lõi web** | H1 chuyển route Xếp lịch sang chạy luồng phụ (`asyncio.to_thread`); H2 `ContextVar` cho cấu hình; H4 `save_config` 1 giao dịch + so `version`; H5 giới hạn theo IP; M3; M4 `_holidays` báo lỗi thay vì `[]` | Thấp-vừa | 2-3 ngày |
| **2 – Gom tích hợp** | `integrations/{browser,ccs,vala,mysql}.py`, `runctl.py`; chuyển từng task một (bắt đầu task ít rủi ro: KPI, Thống kê lỗi; cuối cùng mới tới Cấu hình trực, Báo cáo đầu ngày); 1 phiên CCS / lượt (M5) | Vừa – đụng đăng nhập thật | 1-2 tuần, rải dần |
| **3 – Gỡ rối nghiệp vụ trực** | 1 hàm `w59_receivers(plan, at)` + 1 hàm `queue_target_for(plan, mode, current)` dùng cho kế hoạch / mốc / rà soát (M2); API rõ ràng giữa Báo cáo đầu ngày và Cấu hình trực, trả kết quả bàn giao có cấu trúc thay vì dò chữ (M1); tách `cau_hinh_truc.py` thành `duty/plan.py`, `duty/session.py`, `duty/check.py`, `duty/state.py` | Vừa – cần bộ test kịch bản T7/CN/lễ trước khi tách | 1 tuần |
| **4 – Server + giao diện** | Tách `server.py` thành `APIRouter` (`routes/roster.py`, `task7.py`, `runs.py`, `admin.py`); `static/common.js`; chỉ gửi sự kiện trạng thái (không gửi dòng log) cho `/ws/updates`; cắt bớt dòng log cũ trên trang; dọn code chết, `_mock`, CSS chồng lớp | Thấp | 3-5 ngày |
| **Anh tự làm** | Bỏ quyền đọc của `Users` trên `C:\ProgramData\PPC_Web`; xóa `secret.key` sau khi đã có trong keyring; xóa `config.json` cạnh code và **đổi mật khẩu CCS + khóa Gemini** trong đó | – | 15 phút |

---

## 5. Code đề xuất cho Đợt 0 (CHƯA áp dụng – chờ anh duyệt)

### 5.1 `state.json`: khóa liên tiến trình + ghi nguyên tử + bản sao dự phòng (`web/tasks/cau_hinh_truc.py`)

```python
import contextlib
import msvcrt
import os
import time
import uuid

STATE_LOCK = "state.lock"
STATE_BAK = STATE_FILE + ".bak"


@contextlib.contextmanager
def _state_lock(group_id, timeout=30.0):
    """Khóa liên tiến trình (lượt trực, Báo cáo đầu ngày, server khi ✔ Chốt) quanh 1 lần đọc-sửa-ghi state.json"""
    folder = state_dir(group_id)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / STATE_LOCK, "a+b") as fh:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"state.json nhóm {group_id} đang bị tiến trình khác giữ quá {timeout:.0f} giây")
                time.sleep(0.1)
        try:
            yield folder
        finally:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def load_state(group_id) -> dict:
    folder = state_dir(group_id)
    for name in (STATE_FILE, STATE_BAK):            # file chính hỏng -> dùng bản tốt gần nhất, KHÔNG trả {} im lặng
        try:
            return json.loads((folder / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except ValueError:
            logging.getLogger(__name__).error("state.json nhóm %s hỏng (%s) – thử bản dự phòng", group_id, name)
    return {}


def _write_state(folder, state):
    text = json.dumps(state, ensure_ascii=False, indent=1)
    tmp = folder / f"{STATE_FILE}.{os.getpid()}.{uuid.uuid4().hex}.tmp"     # tên riêng: 2 tiến trình không giẫm nhau
    tmp.write_text(text, encoding="utf-8")
    target = folder / STATE_FILE
    try:
        for attempt in range(8):                    # Windows: diệt virus đang quét file đích -> thử lại
            try:
                if target.exists():
                    os.replace(target, folder / STATE_BAK)
                os.replace(tmp, target)
                return
            except PermissionError:
                time.sleep(0.25 * (attempt + 1))
        raise PermissionError(f"Không ghi được {target} – file đang bị khóa")   # không ghi thẳng nửa vời nữa
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def save_state(group_id, state):
    """Giữ cho code cũ: ghi cả state (có khóa). Code mới dùng update_state."""
    with _state_lock(group_id) as folder:
        _write_state(folder, state)


def update_state(group_id, mutate) -> dict:
    """Đọc-sửa-ghi trong 1 khóa: mutate(state) sửa tại chỗ. Mọi chỗ 'load_state … sửa … save_state' chuyển dần sang đây
    để 2 tiến trình không xóa mất phần ghi của nhau."""
    with _state_lock(group_id) as folder:
        state = load_state(group_id)
        mutate(state)
        _write_state(folder, state)
        return state
```

Ví dụ chuyển 1 chỗ (`_open_w59`, đồng thời sửa C2 – ghi sổ **trước** khi đổi CCS):

```python
    pending = [a for a in accs if a.lower() not in daily]
    today = datetime.date.today().isoformat()

    def _remember(state):
        w = state.setdefault("w59_opened", {"accs": [], "days": {}})
        w["accs"] = list(dict.fromkeys((w.get("accs") or []) + pending))
        w.setdefault("days", {}).update({a: today for a in pending})
        w["at"] = today

    if pending:
        update_state(ctx.group_id, _remember)        # ghi ý định trước: lỗi / Dừng giữa chừng vẫn còn sổ để hôm sau xử lý
    done = enable_receiving(page, frame, accs, ctx.log, ctx.stop_event, ctx.pause_event, percent="100")
```

(Ghi thừa acc chưa mở được vào `w59_opened` là an toàn: hôm sau Báo cáo đầu ngày chỉ ngắt về 0% + chia hồ sơ – acc
đó vốn đang 0%.)

### 5.2 C4 – gán cấu hình lượt trước khi lượt hiện ra cho vòng lặp (`web/runner/manager.py`)

```python
            run_id = cursor.lastrowid
            # gán TRƯỚC khi khối with commit: vòng lặp 0,25 s chỉ thấy lượt sau commit -> luôn có cấu hình đầy đủ
            self._run_configs[run_id] = (effective["config"], effective["secrets"])
            if user_pwd:
                self._run_credentials[run_id] = user_pwd
```

và nhánh dự phòng (lượt còn xếp hàng sau khởi động lại) gọi cùng hàm dựng cấu hình với `create_run`
(`_build_run_config(user_id, group_id, task_id)` – tách nguyên khối `manager.py:224-256` ra, không đổi logic); lượt có
tham số mật khẩu (chỉ giữ trong bộ nhớ) thì báo lỗi rõ "cần chạy lại – server đã khởi động lại" thay vì chạy thiếu.

### 5.3 H1 – route Xếp lịch không chặn server (`web/server.py`, mẫu cho 1 route)

```python
@app.post("/api/roster/groups/{group_id}/finalize")
async def api_roster_finalize(request: Request, group_id: int):
    user = require_user(request)
    body = await request.json()
    # phần nặng (task_xep_lich + khóa roster + ghi state.json) chạy ở luồng phụ -> trang khác, WebSocket vẫn chạy
    return await asyncio.to_thread(_roster_finalize_sync, user, group_id, body)
```

---

## 6. Cần anh quyết

1. Duyệt **Đợt 0** để em làm (kèm test: 2 tiến trình cùng ghi `state.json`, file hỏng → đọc `.bak`, lượt xếp hàng sau
   khởi động lại có đủ cấu hình)?
2. Thứ tự các đợt sau có giữ như bảng mục 4 không?
3. Phần anh tự làm (quyền thư mục, `secret.key`, `config.json` + đổi mật khẩu CCS / khóa Gemini) – anh làm khi nào tiện.
