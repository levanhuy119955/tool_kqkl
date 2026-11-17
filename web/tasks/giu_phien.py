"""Giữ phiên đăng nhập CCS / Vala – bớt phải nhập OTP khi tool chạy ngoài giờ (anh HuyLV 16/11).

- Lịch (2 giờ / lần, cả đêm + cuối tuần), chế độ MODE_ALL: với MỌI người đã có cookie lưu ở
  <profiles>/<acc>/ccs_cookies.json và <profiles>/<acc>/vala/ppc_vala_cookies.json: mở CCS / Vala bằng Chrome ẩn với
  cookie đó (chỉ mở trang chủ, không thao tác) -> còn đăng nhập thì lưu lại cookie mới, hết phiên thì ghi nhận +
  báo 🔔 cho chủ tài khoản (chỉ trong giờ làm việc, 1 lần mỗi lần hết phiên). Ghi lại phiên sống được bao lâu.
- Chạy tay, chế độ MODE_ME: đăng nhập lại CCS + Vala bằng tài khoản của người chạy (hỏi OTP trên web) -> lưu phiên.
"""

import datetime
import json
import os
import re
from pathlib import Path

from web.tasks import Param, RunResult, ScheduleSpec, TaskSpec

TASK_ID = "giu_phien"
EVERY_HOURS = 2
STATUS_FILE = "_session_status.json"
VALA_COOKIE = os.path.join("vala", "ppc_vala_cookies.json")
# shortcut: giờ làm việc cố định T2–T7 07:30–17:30 (chỉ để quyết định có báo 🔔 không); cần thì đưa vào tab Cấu hình
WORK_DAYS, WORK_FROM, WORK_TO = (0, 1, 2, 3, 4, 5), datetime.time(7, 30), datetime.time(17, 30)
KINDS = {"ccs": "CCS", "vala": "Vala"}
MODE_ME = "Đăng nhập lại CCS + Vala của tôi (hỏi OTP trên web)"
MODE_ALL = "Làm mới phiên đã lưu của mọi người (quản trị)"


def _now():
    return datetime.datetime.now().replace(microsecond=0)


def _hours(a, b) -> str:
    try:
        return f"{(datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds() / 3600:.1f}"
    except (TypeError, ValueError):
        return "?"


def update_status(status, acc, kind, alive, now):
    """Cập nhật trạng thái 1 phiên. Trả về None, hoặc câu mô tả khi phiên VỪA hết (kèm thời gian đã sống)"""
    st = status.setdefault(acc, {}).setdefault(kind, {})
    iso = now.isoformat()
    if alive:
        if not st.get("alive"):
            st.update(first_ok=iso, dead_at="", notified=False)
        st.update(alive=True, last_ok=iso)
        return None
    if st.get("alive") is False:
        return None                     # đã ghi nhận hết phiên từ lượt trước
    was_alive = st.get("alive") is True
    st.update(alive=False, dead_at=iso, notified=False)
    if not was_alive:
        return f"Phiên {KINDS[kind]} của {acc} không còn (chưa từng thấy còn sống)."
    life = f"{_hours(st.get('first_ok'), st.get('last_ok'))}–{_hours(st.get('first_ok'), iso)}"
    st.setdefault("lifetimes_h", []).append(life)
    st["lifetimes_h"] = st["lifetimes_h"][-20:]
    return (f"Phiên {KINDS[kind]} của {acc} đã hết – sống khoảng {life} giờ "
            f"(từ {st.get('first_ok', '?')[:16]}, còn sống lần cuối {st.get('last_ok', '?')[:16]}).")


def overview(root) -> list:
    """Bảng cho Quản trị → Phiên đăng nhập: mỗi tài khoản có cookie lưu -> trạng thái CCS / Vala theo lượt kiểm tra gần nhất"""
    root = Path(root)
    try:
        status = json.loads((root / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = {}
    folders = sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")) if root.is_dir() else []
    rows = []
    for acc in sorted(set(folders) | set(status), key=str.casefold):
        row = {"acc": acc}
        for kind, rel in (("ccs", "ccs_cookies.json"), ("vala", VALA_COOKIE)):
            st = status.get(acc, {}).get(kind, {})
            saved = (root / acc / rel).is_file()
            state = ("alive" if st.get("alive") else "dead") if "alive" in st else ("unchecked" if saved else "none")
            row[kind] = {"state": state, "last_ok": (st.get("last_ok") or "")[:16].replace("T", " "),
                         "dead_at": (st.get("dead_at") or "")[:16].replace("T", " "),
                         "lifetimes": st.get("lifetimes_h", [])[-3:]}
        if any(row[k]["state"] != "none" for k in KINDS):
            rows.append(row)
    return rows


def in_work_hours(now) -> bool:
    return now.weekday() in WORK_DAYS and WORK_FROM <= now.time() <= WORK_TO


def _profiles_root() -> Path:
    # read_config() bỏ các khóa _ppc_* nên không đọc _ppc_profiles_root được; worker đặt đúng thư mục này
    from web import settings
    return settings.DATA_ROOT / "profiles"


def _check_ccs(browser, cookies):
    """-> (còn đăng nhập?, cookie mới)"""
    import ccs_common

    context = browser.new_context(ignore_https_errors=True)
    try:
        context.add_cookies(cookies)
        page = context.new_page()
        # không dùng open_ccs: nó tự nạp cookie của người CHẠY lượt này
        for host in ccs_common._hosts_in_order():
            try:
                page.goto(host, timeout=ccs_common.CCS_GOTO_TIMEOUT_MS, wait_until="domcontentloaded")
                page.locator(ccs_common._CCS_READY_SELECTOR).first.wait_for(
                    state="attached", timeout=ccs_common.CCS_READY_TIMEOUT_MS)
                break
            except Exception:
                if host == ccs_common._hosts_in_order()[-1]:
                    raise
        page.wait_for_timeout(2500)
        alive = not page.locator("input[type='password']").count() and bool(
            page.locator("iframe[name='pnlcontent']").count())
        return alive, (context.cookies() if alive else [])
    finally:
        context.close()


def _check_vala(browser, cookies):
    from task_bao_cao_ngay import _vala_on_login, _vala_wait_ready

    context = browser.new_context(viewport={"width": 1600, "height": 1000})
    try:
        context.add_cookies(cookies)
        page = context.new_page()
        page.goto("https://vala.bkav.com/messenger/", timeout=45000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        _vala_wait_ready(page, None, None)
        alive = not _vala_on_login(page)
        return alive, (context.cookies() if alive else [])
    finally:
        context.close()


def _notify_dead(acc, kind, run_id):
    from web import db, notifications

    with db.connect() as conn:
        row = conn.execute("SELECT id FROM users WHERE acc = ? COLLATE NOCASE", (acc,)).fetchone()
    if not row:
        return False
    notifications.notify(
        [row["id"]], "schedule_note", f"⚠ Phiên đăng nhập {KINDS[kind]} đã hết",
        f"Lượt chạy ngoài giờ có {KINDS[kind]} sẽ bị đòi OTP. Bấm vào đây (hoặc menu tài khoản → 🔑 Đăng nhập lại "
        f"CCS / Vala), bấm Chạy rồi nhập OTP.", f"/tasks/{TASK_ID}", ref=("run", run_id))
    return True


def refresh_all(ctx):
    from playwright.sync_api import sync_playwright

    import ccs_common

    root = _profiles_root()
    status_path = root / STATUS_FILE
    status = {}
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    jobs = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")):
        for kind, rel, check in (("ccs", ccs_common.CCS_COOKIE_FILE, _check_ccs), ("vala", VALA_COOKIE, _check_vala)):
            cookies = ccs_common.read_cookie_file(folder / rel)
            if cookies:
                jobs.append((folder.name, kind, folder / rel, cookies, check))
    if not jobs:
        ctx.log("Chưa có phiên đăng nhập nào được lưu (chạy 1 task có CCS / Vala trên web trước).")
        return RunResult(summary="Chưa có phiên nào để giữ.")
    now, alive_n, dead = _now(), 0, []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            for acc, kind, path, cookies, check in jobs:
                from web.runner.bridge import check_pause_and_stop
                check_pause_and_stop(ctx.stop_event, ctx.pause_event)
                try:
                    alive, fresh = check(browser, cookies)
                except Exception as exc:
                    # lỗi mạng / máy chủ chậm: KHÔNG coi là hết phiên (tránh báo nhầm), lượt sau thử lại
                    ctx.log(f"[!] {acc} – {KINDS[kind]}: chưa kiểm tra được ({str(exc).splitlines()[0][:150]}).")
                    continue
                if alive:
                    ccs_common.write_cookie_file(str(path), fresh)
                    alive_n += 1
                    ctx.log(f"{acc} – {KINDS[kind]}: còn đăng nhập, đã lưu phiên mới.")
                change = update_status(status, acc, kind, alive, now)
                if change:
                    ctx.log(f"[!] {change}")
                elif not alive:         # đã báo ở lượt trước: vẫn ghi 1 dòng để ô "cần lưu ý" đếm đúng
                    ctx.log(f"[!] {acc} – {KINDS[kind]}: vẫn hết phiên từ {(status[acc][kind].get('dead_at') or '?')[:16].replace('T', ' ')}"
                            " – chạy 'Đăng nhập lại' để lưu phiên mới.")
                if not alive:
                    dead.append(f"{acc} {KINDS[kind]}")
                    st = status[acc][kind]
                    if not st.get("notified") and in_work_hours(now):
                        st["notified"] = _notify_dead(acc, kind, ctx.run_id)
        finally:
            browser.close()
    tmp = status_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(status_path)
    for acc, kinds in sorted(status.items()):
        for kind, st in kinds.items():
            if st.get("lifetimes_h"):
                ctx.log(f"[i] {acc} – {KINDS.get(kind, kind)}: các lần phiên sống (giờ): {', '.join(st['lifetimes_h'][-5:])}")
    return RunResult(summary=f"Còn đăng nhập {alive_n}/{alive_n + len(dead)} phiên"
                     + (f"; hết phiên: {', '.join(dead)}" if dead else ""), problems=len(dead))


def login_me(ctx):
    """Đăng nhập lại CCS + Vala bằng tài khoản người chạy (hỏi OTP trên web), lưu phiên cho các lượt sau"""
    from playwright.sync_api import sync_playwright

    from app_config import HIDDEN_WINDOW_ARGS, chrome_profile_dir
    from ccs_common import open_ccs
    from task_bao_cao_ngay import _vala_login, vala_restore_cookies
    from task_chuyen_viec_59 import login_ccs

    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_context(ignore_https_errors=True).new_page()
            open_ccs(page, ctx.log)
            login_ccs(page, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event, ctx.pause_event,
                      menu_name=re.compile(r"Phân công làm việc|Thư Chưa xác định|Tìm kiếm"))
            ctx.log("✔ CCS: đã đăng nhập và lưu phiên.")
        except InterruptedError:
            raise
        except Exception as exc:
            problems.append(f"CCS: {str(exc).splitlines()[0][:200]}")
            ctx.log(f"[!] {problems[-1]}")
        finally:
            browser.close()
        try:
            context = p.chromium.launch_persistent_context(
                chrome_profile_dir("vala"), channel="chrome", headless=True, args=HIDDEN_WINDOW_ARGS,
                viewport={"width": 1600, "height": 1000})
        except Exception as exc:
            problems.append("Vala: profile Chrome Vala đang được lượt khác dùng – chờ lượt đó xong rồi chạy lại."
                            if re.search(r"already in use|ProcessSingleton", str(exc), re.I) else f"Vala: {exc}")
            ctx.log(f"[!] {problems[-1]}")
            context = None
        if context is not None:
            try:
                vala_restore_cookies(context, "vala")
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://vala.bkav.com/messenger/", timeout=45000, wait_until="domcontentloaded")
                page.wait_for_timeout(3000)
                _vala_login(page, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event, ctx.pause_event)
                ctx.log("✔ Vala: đã đăng nhập và lưu phiên.")
            except InterruptedError:
                raise
            except Exception as exc:
                problems.append(f"Vala: {str(exc).splitlines()[0][:200]}")
                ctx.log(f"[!] {problems[-1]}")
            finally:
                context.close()
    return RunResult(summary="Đã đăng nhập lại và lưu phiên CCS + Vala" if not problems
                     else "Chưa xong: " + "; ".join(problems), problems=len(problems))


def _is_admin(user_id) -> bool:
    from web import db

    with db.connect() as conn:
        row = conn.execute("SELECT is_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row and row["is_admin"])


def _run(ctx):
    if ctx.params.get("mode") == MODE_ALL:
        if not _is_admin(ctx.user_id):
            raise ValueError("Chế độ 'Làm mới phiên của mọi người' chỉ dành cho quản trị (thường chạy theo lịch).")
        return refresh_all(ctx)
    return login_me(ctx)


def planner(group_id, today) -> list:
    """Mỗi EVERY_HOURS giờ (ngoài 'Giờ chạy' 00:00). Chỉ mốc tương lai + mốc vừa qua gần nhất (server bật lại không chạy dồn)"""
    times = [f"{h:02d}:00" for h in range(EVERY_HOURS, 24, EVERY_HOURS)]
    now = datetime.datetime.now()
    if today == now.date():
        past = [x for x in times if x <= now.strftime("%H:%M")]
        times = past[-1:] + [x for x in times if x > now.strftime("%H:%M")]
    return [{"id": f"gp:{today.isoformat()}:{x}", "time": x, "label": f"giữ phiên {x}",
             "params": {"mode": MODE_ALL}} for x in times]


TASK = TaskSpec(
    id=TASK_ID,
    name="Giữ phiên đăng nhập CCS / Vala",
    menu="Hệ thống",
    kind="report",
    services=("ccs", "vala"),
    supports_pause=False,
    params=(
        Param("mode", "Chế độ", "select", MODE_ME,
              "Đăng nhập lại: đăng nhập CCS + Vala bằng tài khoản của bạn (nhập OTP trên web) rồi lưu phiên, để lượt chạy "
              "ngoài giờ không bị đòi OTP. Làm mới phiên của mọi người: lịch tự chạy 2 giờ / lần (quản trị).",
              options=(MODE_ME, MODE_ALL)),
    ),
    run=_run,
    description="Giữ phiên CCS / Vala còn sống để task chạy ngoài giờ không bị đòi OTP; phiên hết thì báo 🔔 trong giờ làm việc.",
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4, 5, 6), default_time="00:00", planner=planner, skip_if_running=True,
        fixed_params={"mode": MODE_ALL}, skip_holidays=False, retry_count=0,
        note=f"Chạy 00:00 và mỗi {EVERY_HOURS} giờ, cả cuối tuần / lễ: mở CCS / Vala bằng phiên đã lưu của từng người "
             "(chỉ mở trang chủ) để phiên không hết hạn. Phiên đã hết -> báo 🔔 cho người đó trong giờ làm việc "
             "(T2–T7 07:30–17:30). 'Chạy bằng tài khoản' phải là quản trị.",
    ),
)
