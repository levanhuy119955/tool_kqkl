"""
Giao diện task 2.3 Xếp lịch trực Phòng 1:
    - trong tool chính: card '2.3 Xếp lịch trực Phòng 1' > nút '📅 Mở xếp lịch' (RosterWindow)
    - chạy riêng để thử: cd C:\\Users\\Admin\\Desktop\\tool_kqkl; python main_roster_demo.py (App)
Dùng chung cấu hình / tài khoản CCS (⚙ CÀI ĐẶT CHUNG của tool) và danh sách ngày lễ của task 2.2.
"""
import re
import time
import datetime
import threading
import traceback
import tkinter as tk
from tkinter import messagebox, filedialog

import customtkinter as ctk
import ui_style
ui_style.install()      # kiểu nút theo vai trò dùng chung cả tool (ui_style.py)

from app_config import read_config, load_secret
import task_xep_lich as xl

# Chế độ sáng / tối + cỡ chữ: theo lựa chọn lưu trong config (ui_style.install() ở trên)
ctk.set_default_color_theme("blue")
SMALL = ("Segoe UI", 11)
PARITY_UI = {"": "–", "chan": "Chẵn", "le": "Lẻ"}
PARITY_FROM_UI = {v: k for k, v in PARITY_UI.items()}


class Tip:
    """Rê chuột ~0,5 giây -> hiện giải thích"""

    def __init__(self, widget, text):
        self.w, self.text, self.tip, self.job = widget, text, None, None
        for seq, fn in (("<Enter>", self._sched), ("<Leave>", self._hide), ("<ButtonPress>", self._hide)):
            try:
                widget.bind(seq, fn, add="+")
            except Exception:
                pass

    def _sched(self, _e=None):
        self._hide()
        self.job = self.w.after(450, self._show)

    def _show(self):
        try:
            self.tip = tw = tk.Toplevel(self.w)
            tw.wm_overrideredirect(True)
            tw.attributes("-topmost", True)
            tk.Label(tw, text=self.text, justify="left", wraplength=480, bg="#1E293B", fg="#E2E8F0", relief="solid",
                     bd=1, font=("Segoe UI", 9), padx=8, pady=5).pack()
            tw.wm_geometry(f"+{self.w.winfo_pointerx() + 14}+{self.w.winfo_pointery() + 18}")
        except tk.TclError:
            self.tip = None

    def _hide(self, _e=None):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.tip:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


def tip(widget, text):
    Tip(widget, text)
    return widget


class SearchCombo(ctk.CTkFrame):
    """Ô tìm kiếm + danh sách chọn (lọc theo chữ gõ vào)"""

    def __init__(self, master, values, width=380):
        super().__init__(master, fg_color="transparent")
        self.values = list(values)
        self.entry = tip(ctk.CTkEntry(self, width=140, height=28, font=SMALL, placeholder_text="🔍 lọc..."),
                         "Gõ vài chữ (vd '12h', 'AC', 'Ca 5') để lọc danh sách bên cạnh chỉ còn các lựa chọn có chữ đó.")
        self.entry.pack(side="left")
        self.combo = tip(ctk.CTkComboBox(self, values=self.values or [""], width=width, height=28, font=SMALL),
                         "Chọn trong danh sách (hoặc gõ đúng tên).\n"
                         "• Danh sách lấy từ CCS bằng nút '🔄 Lấy danh sách ca từ CCS' (bên trái).\n"
                         "• Khi nhập CCS, tool so khớp tên KHÔNG phân biệt hoa thường, dấu cách, dấu gạch.\n"
                         "• Khớp nhiều lựa chọn hoặc không khớp lựa chọn nào -> báo lỗi ô đó, KHÔNG ghi gì lên CCS.")
        self.combo.pack(side="left", padx=(6, 0))
        self.combo.set("")
        self.entry.bind("<KeyRelease>", self._filter)

    def _filter(self, _e=None):
        q = xl.norm(self.entry.get())
        vals = [v for v in self.values if q in xl.norm(v)] if q else self.values
        self.combo.configure(values=vals or ["(không có lựa chọn khớp)"])
        if vals and self.combo.get() not in vals:
            self.combo.set(vals[0])

    def set_values(self, values):
        self.values = list(values)
        self._filter()

    def get(self):
        v = self.combo.get().strip()
        return "" if v.startswith("(không có") else v

    def set(self, v):
        self.entry.delete(0, "end")
        self.combo.configure(values=self.values or [""])
        self.combo.set(v or "")


class NavTabs(ctk.CTkFrame):
    """Thay CTkTabview: mỗi tab là 1 NÚT RIÊNG (to, cách nhau, dễ bấm; tab đang mở màu xanh) + vùng nội dung bên dưới.
    Cùng cách dùng: add(name) -> khung của tab, tab(name), get(); command() gọi khi người dùng bấm đổi tab"""
    ACTIVE, ACTIVE_HOVER, IDLE, IDLE_HOVER = "#2563EB", "#1D4ED8", "#334155", "#475569"

    def __init__(self, master, command=None):
        super().__init__(master, fg_color="transparent")
        self._command = command
        self._bar = ctk.CTkFrame(self, fg_color="transparent")
        self._bar.pack(fill="x", pady=(0, 6))
        self._body = ctk.CTkFrame(self, corner_radius=8)
        self._body.pack(fill="both", expand=True)
        self._frames, self._buttons, self._current = {}, {}, None

    def add(self, name, icon="", tip_text=""):
        fr = ctk.CTkFrame(self._body, fg_color="transparent")
        btn = ctk.CTkButton(self._bar, text=f"{icon}  {name}" if icon else name, height=36, corner_radius=8,
                            font=("Segoe UI", 13, "bold"), fg_color=self.IDLE, hover_color=self.IDLE_HOVER,
                            border_width=1, border_color="#475569", command=lambda n=name: self.set(n, user=True))
        btn.pack(side="left", padx=(0, 8))
        if tip_text:
            tip(btn, tip_text)
        self._frames[name], self._buttons[name] = fr, btn
        if self._current is None:
            self.set(name)
        return fr

    def tab(self, name):
        return self._frames[name]

    def get(self):
        return self._current

    def set(self, name, user=False):
        if name == self._current:
            return
        if self._current:
            self._frames[self._current].pack_forget()
            self._buttons[self._current].configure(fg_color=self.IDLE, hover_color=self.IDLE_HOVER, border_color="#475569")
        self._current = name
        self._frames[name].pack(fill="both", expand=True, padx=6, pady=6)
        self._buttons[name].configure(fg_color=self.ACTIVE, hover_color=self.ACTIVE_HOVER, border_color="#93C5FD")
        if user and self._command:
            self._command()


class RosterUI:
    """Toàn bộ giao diện xếp lịch: dùng cho cửa sổ chạy riêng (App) và cửa sổ con mở từ tool chính (RosterWindow)"""

    def _setup_roster(self):
        self.title("Xếp lịch trực Phòng 1")
        self.geometry("1360x880")
        self.minsize(1100, 720)
        self.cfg = xl.load_cfg()
        self.history = None
        self.draft = None
        self.cell_boxes = {}            # (date_iso, shift_id) -> CTkTextbox
        self.last_png = ""
        self.suggestion = None          # kết quả '📊 Đề xuất số người' gần nhất (để so với bảng nháp)
        self.main_plan = None           # {"sat": ngày, "shifts": {shift_id: {"chat", "mail"}}} người làm CHÍNH Chat / Mail (từ Áp dụng)
        self.stop_event = threading.Event()
        self.busy = False
        self._run_title, self._run_started, self._run_step = "", 0.0, ""
        self._last_log_text, self._last_log_at, self._spin = "", 0.0, 0

        # Thanh trạng thái trên cùng (giống tool chính): đang chạy thao tác gì, bao lâu, đang chờ phản hồi, dòng log mới nhất
        top = ctk.CTkFrame(self, fg_color="#0F172A", corner_radius=6)
        top.pack(fill="x", padx=10, pady=(8, 0))
        self.lbl_run = tip(ctk.CTkLabel(top, text="✔ Sẵn sàng", font=("Segoe UI", 12, "bold"), text_color="#94A3B8",
                                        anchor="w", justify="left"),
                           "Trạng thái thao tác chạy ngầm (đọc lịch CCS, nhập CCS, xuất ảnh, đề xuất số người...): tên thao tác, "
                           "thời gian đã chạy, dòng log mới nhất. Chữ vàng 'đang chờ phản hồi' = 5 giây chưa có log mới (CCS / "
                           "MySQL đang xử lý) - vẫn đang chạy, chưa phải treo. Muốn dừng: nút ⏹ Dừng ở tab Xếp lịch.")
        self.lbl_run.pack(fill="x", padx=10, pady=(6, 2))
        self.run_bar = ctk.CTkProgressBar(top, height=6, corner_radius=3, mode="indeterminate")
        self.run_bar.pack(fill="x", padx=10, pady=(0, 8))
        self.run_bar.set(0)

        self.cur_shift = None
        self.tabs = NavTabs(self, command=lambda: self._on_tab_change())
        self.tabs.pack(fill="both", expand=True, padx=10, pady=(8, 0))
        for name, icon, tp in (
                ("Xếp lịch", "📅", "Xếp lịch tuần: Thứ 7 + Chủ nhật của tuần chọn và ca trực Thứ 2-6 tuần sau; nghỉ phép, đổi lịch, "
                                   "đề xuất số người, xuất ảnh / Excel, nhập CCS, chốt lịch."),
                ("Kéo thả T7-CN", "✋", "Sửa lịch Thứ 7 - CN bằng kéo thả: chuyển / thêm / bỏ người, chọn việc chính, bật +Chat / +Mail."),
                ("Phân việc T7-CN", "🗂", "Bảng phân việc từng người trong từng ca Thứ 7 - CN (Nghe / Gọi đi / Mail / Chat + kiêm)."),
                ("Lịch trực Lễ", "🎉", "Lịch trực các ngày lễ: import file của phòng (số lượng hoặc đã xếp tên) -> xếp -> ảnh -> nhập CCS."),
                ("Thống kê", "📊", "Số lượt mỗi NV đã làm từng ca, đọc từ lịch CCS các tuần trước."),
                ("NV Phòng 1", "👥", "Danh sách NV: nhóm Chẵn / Lẻ đi làm Thứ 7, việc làm được (Nghe / Gọi đi / Mail / Chat), "
                                     "người phụ trách, mốc luân phiên."),
                ("Ca trực", "🕒", "Cấu hình các ca: ngày áp dụng, loại ca, dòng ca CCS, ca bộ chia việc, số người, NV được xếp.")):
            self.tabs.add(name, icon, tp)
        # Nút hướng dẫn: rê chuột = tóm tắt tab đang mở, bấm = mở hướng dẫn chi tiết đúng mục đó (có ví dụ)
        btn_help = ctk.CTkButton(self.tabs._bar, text="❓  Hướng dẫn", height=36, width=130, corner_radius=8,
                                 font=("Segoe UI", 13, "bold"), fg_color="#B45309", hover_color="#92400E",
                                 command=lambda: self.show_help(self.tabs.get()))
        btn_help.pack(side="right")
        self._help_tip = Tip(btn_help, "")
        self._update_help_tip()
        self._drag = None
        self.work = {}                  # phân việc T7-CN đã sửa trên bản nháp {acc_lower: {"primary", "extras"}}
        self.log_box = ctk.CTkTextbox(self, height=150, font=("Consolas", 11))
        self.log_box.pack(fill="x", padx=10, pady=(4, 8))
        self.log_box.tag_config("err", foreground="#F87171")
        self.log_box.tag_config("warn", foreground="#FCD34D")
        self.log_box.tag_config("ok", foreground="#4ADE80")

        self._build_staff_tab()
        self._build_shift_tab()
        self._build_plan_tab()
        self._build_board_tab()
        self._build_work_tab()
        self._build_stats_tab()
        self._build_holiday_tab()
        self._refresh_plan_info()
        self.after(300, lambda: self.do_load_done(auto=True))      # tuần đang chọn đã chốt -> mở lại luôn
        self.log("[*] Xếp lịch trực Phòng 1. Cấu hình: tab 'NV Phòng 1' và 'Ca trực' (nhớ bấm Lưu). Rê chuột lên chữ / nút để xem giải thích. "
                 "Tài khoản CCS lấy từ ⚙ CÀI ĐẶT CHUNG của tool.")

    # ==================== LOG / LUỒNG ====================
    def log(self, text):
        line = f"[{datetime.datetime.now():%H:%M:%S}] {text}\n"
        self._last_log_text, self._last_log_at = " ".join(str(text).split()), time.time()
        tag = ("err" if re.search(r"\[-\]|LỖI|Lỗi", text) else "warn" if re.search(r"\[!\]|⚠|\[i\]", text)
               else "ok" if re.search(r"\[\+\]|✔", text) else None)

        def _do():
            self.log_box.insert("end", line, tag)
            self.log_box.see("end")
        try:
            self.after(0, _do)
        except Exception:
            pass

    def run_bg(self, fn, done=None, title="Đang xử lý"):
        if self.busy:
            messagebox.showwarning("Đang chạy", f"Đang chạy '{self._run_title}', chờ xong rồi bấm tiếp.", parent=self)
            return
        self.busy = True
        self.stop_event.clear()
        self._run_title, self._run_started, self._last_log_at = title, time.time(), time.time()
        self._run_step = ""                     # bước hiện tại (vd 'ô 3/15: ...') - thao tác nào có thì cập nhật
        self.run_bar.configure(mode="indeterminate")
        self.run_bar.start()
        self._status_tick()
        outcome = {"text": "", "color": "#4ADE80"}

        def _worker():
            result = None
            try:
                result = fn()
                outcome["text"] = "✔ Xong"
            except InterruptedError:
                self.log("[!] Đã dừng theo yêu cầu.")
                outcome.update(text="■ Đã dừng", color="#FCD34D")
            except Exception as e:
                self.log(f"[-] Lỗi: {(str(e).splitlines() or ['?'])[0][:200]}")
                self.log(traceback.format_exc().strip().splitlines()[-1])
                outcome.update(text="✖ Lỗi", color="#F87171")
            finally:
                self.busy = False

                def _finish():
                    sec = int(time.time() - self._run_started)
                    try:
                        self.run_bar.stop()
                        self.run_bar.configure(mode="determinate")
                        self.run_bar.set(1 if outcome["text"] == "✔ Xong" else 0)
                        self.lbl_run.configure(text=f"{outcome['text']}: {self._run_title}  •  {sec // 60:02d}:{sec % 60:02d}"
                                                    f"\n{self._last_log_text[:180]}", text_color=outcome["color"])
                    except Exception:
                        pass        # cửa sổ đã đóng
                    if done:
                        done(result)
                self.after(0, _finish)
        threading.Thread(target=_worker, daemon=True).start()

    def _status_tick(self):
        """Cập nhật thanh trạng thái 4 lần / giây trong lúc chạy (giống tool chính)"""
        if not self.busy:
            return
        now = time.time()
        elapsed, idle = int(now - self._run_started), int(now - self._last_log_at)
        if self.stop_event.is_set():
            icon, state = "■", "Đang dừng (chờ xong bước hiện tại)"
        else:
            icon, state = "◐◓◑◒"[self._spin % 4], "Đang chạy"
            self._spin += 1
        wait_note = f"  •  đang chờ phản hồi {idle}s" if state == "Đang chạy" and idle >= 5 else ""
        try:
            step = f"  •  {self._run_step}" if self._run_step else ""
            self.lbl_run.configure(text=f"{icon} {state}: {self._run_title}{step}  •  {elapsed // 60:02d}:{elapsed % 60:02d}"
                                        f"{wait_note}\n{self._last_log_text[:180]}",
                                   text_color="#FCD34D" if wait_note or self.stop_event.is_set() else "#38BDF8")
            self.after(250, self._status_tick)
        except Exception:
            pass                    # cửa sổ đã đóng

    def ccs_creds(self):
        user, pwd = read_config().get("ccs_user", "").strip(), load_secret("ccs_pass")
        if not user or not pwd:
            messagebox.showerror("Thiếu tài khoản", "Chưa có tài khoản / mật khẩu CCS trong ⚙ CÀI ĐẶT CHUNG của tool.", parent=self)
            return None
        return user, pwd

    # ==================== TAB NV PHÒNG 1 ====================
    def _build_staff_tab(self):
        t = self.tabs.tab("NV Phòng 1")
        ctk.CTkLabel(t, text="Danh sách NV Phòng 1: tick nhóm đi làm Thứ 7 (Tuần chẵn / Tuần lẻ theo số tuần) và nhóm việc Thứ 7 "
                             "(tick được nhiều: dòng chính là Nghe / Gọi đi, Mail / Chat thành nhãn '+ mail' / '+ chat' trên ảnh).",
                     font=SMALL, text_color="#94A3B8", wraplength=1250, justify="left").pack(anchor="w", padx=6)
        top = ctk.CTkFrame(t, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=4)
        self.staff_search = tip(ctk.CTkEntry(top, width=280, height=28, font=SMALL, placeholder_text="🔍 Tìm acc / tên..."),
                                "Gõ một phần acc hoặc tên để lọc nhanh danh sách (không phân biệt hoa thường).")
        self.staff_search.pack(side="left")
        self.staff_search.bind("<KeyRelease>", lambda e: self._filter_staff())
        self.staff_count = ctk.CTkLabel(top, text="", font=SMALL, text_color="#94A3B8")
        self.staff_count.pack(side="left", padx=10)
        head = ctk.CTkFrame(t, fg_color="transparent")
        head.pack(fill="x", padx=6)
        work_note = ("\n\nCác ô tick Nghe / Gọi đi / Mail / Chat = NV này LÀM ĐƯỢC việc gì (Thứ 7 / Chủ nhật):\n"
                     "• Việc chính mặc định (dòng trên ảnh) lấy theo thứ tự ưu tiên Nghe > Gọi đi > Mail > Chat trong các ô đã tick.\n"
                     "• Ở tab Kéo thả / Phân việc, nút chọn việc chính và nút +Chat / +Mail CHỈ cho chọn các việc đã tick ở đây.\n"
                     "• Khi tự chọn người kiêm Chat / Mail cho ca, tool chỉ chọn người có tick Chat / Mail.\n"
                     "Sửa tick xong nhớ bấm 💾 Lưu cấu hình.")
        head_tips = {
            "Acc": "Tài khoản NV, viết ĐÚNG như trên CCS (vd AnhLVb) - tool dùng acc để:\n"
                   "• tìm NV trong cửa sổ Phân công làm việc khi nhập lịch lên CCS;\n"
                   "• đọc ai đã làm ca nào các tuần trước (xoay vòng Chủ nhật, cân đối Thứ 7, tab Thống kê).",
            "Tên": "Họ tên (chỉ để dễ nhìn / tìm kiếm, không bắt buộc, không in lên ảnh).",
            "Đi làm Thứ 7": "NV thuộc nhóm Chẵn hay Lẻ. Hai nhóm thay nhau đi làm Thứ 7 từng tuần, tính từ 'Mốc luân phiên Thứ 7' "
                            "ở cuối tab này.\n"
                            "• '–' = không đi làm Thứ 7 theo luân phiên (vẫn kéo vào ca bằng tay được ở tab Kéo thả, cột 'Ngoài nhóm').\n"
                            "• Chủ nhật và Thứ 2-6 KHÔNG phụ thuộc cột này - chỉ theo danh sách NV tick trong từng ca (tab Ca trực).\n"
                            "• Người phụ trách khai ở khung 'Người phụ trách Thứ 7' bên dưới, không cần tick ở đây.",
            "Nghe": "Làm được việc Nghe máy (dòng 'Nghe' trên ảnh)." + work_note,
            "Gọi đi": "Làm được việc Gọi đi (dòng 'Gọi đi' trên ảnh).\n"
                      "Lưu ý: người làm CẢ NGÀY Thứ 7 (có cả hành chính sáng và ca Chiều) mà BUỔI SÁNG làm Gọi đi thì KHÔNG được "
                      "nhập ca Chiều lên CCS (chiều làm Nghe hay gì cũng vậy) - để CCS vẫn chia việc gọi đi buổi sáng; phụ trách "
                      "tự xếp ca chiều cho họ trên CCS cuối buổi sáng. Ảnh ghi nhãn 'PT xếp ca chiều' cạnh tên." + work_note,
            "Mail": "Làm được việc xử lý Mail: thường là KIÊM (nhãn '+ mail' cạnh tên trên ảnh). Nếu NV chỉ tick Mail (không tick "
                    "Nghe / Gọi đi) thì việc chính là Mail - có dòng 'Mail' riêng." + work_note,
            "Chat": "Làm được việc care Chat: thường là KIÊM (nhãn '+ chat' cạnh tên trên ảnh). Nếu NV chỉ tick Chat thì việc chính "
                    "là Chat - có dòng 'Chat' riêng." + work_note,
        }
        for txt, w in (("Acc", 130), ("Tên", 200), ("Đi làm Thứ 7", 170), ("Nghe", 70), ("Gọi đi", 70), ("Mail", 70), ("Chat", 70)):
            tip(ctk.CTkLabel(head, text=txt, width=w, anchor="w" if w > 70 else "center",
                             font=("Segoe UI", 11, "bold")), head_tips[txt]).pack(side="left", padx=3)
        self.staff_frame = ctk.CTkScrollableFrame(t, fg_color="#0F172A")
        self.staff_frame.pack(fill="both", expand=True, padx=6, pady=4)
        self.staff_rows = []
        for s in self.cfg["staff"]:
            self._add_staff_row(s)
        self._filter_staff()

        lead_box = ctk.CTkFrame(t, fg_color="#1E293B")
        lead_box.pack(fill="x", padx=6, pady=4)
        tip(ctk.CTkLabel(lead_box, text="Người phụ trách Thứ 7:", font=("Segoe UI", 12, "bold")),
            "Người phụ trách đi làm Thứ 7 luân phiên Chẵn / Lẻ giống nhóm NV.\n"
            "• Tên phụ trách ghi trên tiêu đề ảnh gửi NV.\n"
            "• Phụ trách KHÔNG được tool xếp vào ca nào (kể cả khi có tên trong danh sách NV / danh sách ca).\n"
            "• Tuần nào phụ trách đổi lịch cho nhau: tab Xếp lịch > Đổi lịch Thứ 7 > chọn 'Phụ trách'.").pack(side="left", padx=8, pady=6)
        self.lead_rows = []
        for x in self.cfg["leads"]:
            self._add_lead_row(lead_box, x)
        tip(ctk.CTkButton(lead_box, text="＋", width=30, fg_color="#334155",
                          command=lambda: self._add_lead_row(lead_box, {"acc": "", "parity": ""})),
            "Thêm 1 người phụ trách.").pack(side="left", padx=6)

        anc = ctk.CTkFrame(t, fg_color="#1E293B")
        anc.pack(fill="x", padx=6, pady=(0, 4))
        tip(ctk.CTkLabel(anc, text="Mốc luân phiên Thứ 7:", font=("Segoe UI", 12, "bold")),
            "Hai nhóm thay nhau đi làm ĐỀU từng tuần tính từ mốc này, kể cả khi sang năm mới. Không tính theo số tuần chẵn/lẻ "
            "thuần túy vì năm có 53 tuần (vd 2026: tuần 53 rồi tới tuần 1 năm 2027, đều là số lẻ) sẽ làm 1 nhóm phải đi 2 tuần liền. "
            "Nếu thực tế phòng tính khác ở chỗ giao năm, sửa lại mốc là xong.").pack(side="left", padx=8, pady=6)
        ctk.CTkLabel(anc, text="Thứ 7 ngày", font=SMALL).pack(side="left")
        self.e_anchor = tip(ctk.CTkEntry(anc, width=100, height=26, font=SMALL),
                            "Một ngày Thứ 7 bất kỳ đã biết nhóm nào đi làm (dd/mm/yyyy). Nhập ngày khác Thứ 7 thì tool lấy Thứ 7 cùng tuần.")
        a = self.cfg.get("anchor") or xl.DEFAULT_ANCHOR
        self.e_anchor.insert(0, datetime.date.fromisoformat(a["date"]).strftime("%d/%m/%Y"))
        self.e_anchor.pack(side="left", padx=6)
        ctk.CTkLabel(anc, text="là nhóm", font=SMALL).pack(side="left")
        self.seg_anchor = tip(ctk.CTkSegmentedButton(anc, values=["Chẵn", "Lẻ"], height=26, font=SMALL),
                              "Nhóm đi làm vào Thứ 7 mốc ở trên.")
        self.seg_anchor.set(PARITY_UI.get(a["parity"], "Chẵn"))
        self.seg_anchor.pack(side="left", padx=6)
        ctk.CTkLabel(anc, text="-> các tuần sau / trước tự xen kẽ", font=SMALL, text_color="#94A3B8").pack(side="left")

        btns = ctk.CTkFrame(t, fg_color="transparent")
        btns.pack(fill="x", padx=6, pady=(0, 4))
        tip(ctk.CTkButton(btns, text="＋ Thêm NV", width=110, fg_color="#334155",
                          command=lambda: (self._add_staff_row({"acc": "", "name": "", "parity": "", "groups": ["nghe"]}),
                                           self._filter_staff())),
            "Thêm 1 dòng NV trống ở cuối danh sách: điền acc (đúng như CCS), tên, nhóm Chẵn / Lẻ, tick việc làm được.\n"
            "Muốn NV mới được xếp vào ca nào thì sang tab Ca trực tick tên họ trong ca đó. Nhớ bấm 💾 Lưu cấu hình.").pack(side="left")
        tip(ctk.CTkButton(btns, text="💾 Lưu cấu hình", width=150, fg_color="#10B981", hover_color="#059669",
                          command=self.save_cfg),
            "Lưu TOÀN BỘ cấu hình (NV, phụ trách, mốc luân phiên + tất cả ca trực ở tab Ca trực).\n"
            "• Chưa lưu thì các tab Xếp lịch / Kéo thả / Phân việc vẫn dùng cấu hình cũ.\n"
            "• Lưu xong: bản nháp đang có KHÔNG tự xếp lại - bấm '🎲 Xếp tự động' nếu muốn xếp theo cấu hình mới; "
            "nút chọn việc ở tab Kéo thả / Phân việc cập nhật ngay khi mở lại tab.").pack(side="right")

    def _add_staff_row(self, s):
        fr = ctk.CTkFrame(self.staff_frame, fg_color="transparent")
        fr.pack(fill="x", pady=1)
        e_acc = ctk.CTkEntry(fr, width=130, height=26, font=SMALL)
        e_acc.insert(0, s["acc"])
        e_acc.pack(side="left", padx=3)
        e_name = ctk.CTkEntry(fr, width=200, height=26, font=SMALL)
        e_name.insert(0, s.get("name", ""))
        e_name.pack(side="left", padx=3)
        # Mỗi ô đặt trong khung cố định bề rộng để thẳng cột với tiêu đề (nút chọn Chẵn/Lẻ tự co theo chữ)
        def _cell(w):
            c = ctk.CTkFrame(fr, width=w, height=28, fg_color="transparent")
            c.pack(side="left", padx=3)
            c.pack_propagate(False)
            return c
        seg = tip(ctk.CTkSegmentedButton(_cell(170), values=["–", "Chẵn", "Lẻ"], height=26, font=SMALL),
                  "Nhóm đi làm Thứ 7: Chẵn / Lẻ ('–' = không đi Thứ 7 theo luân phiên).")
        seg.set(PARITY_UI.get(s.get("parity", ""), "–"))
        seg.pack(side="left")
        gv = {}
        g_tips = {"nghe": "Làm được Nghe (việc chính ưu tiên số 1).",
                  "goi": "Làm được Gọi đi (việc chính nếu không tick Nghe; làm cả ngày Thứ 7 mà sáng Gọi đi thì không nhập ca chiều lên CCS).",
                  "mail": "Làm được Mail: được chọn kiêm '+ mail' trong ca. Bỏ tick = không bao giờ được chọn kiêm mail.",
                  "chat": "Làm được Chat: được chọn kiêm '+ chat' trong ca. Bỏ tick = không bao giờ được chọn kiêm chat."}
        for g, _lab in xl.GROUPS:
            v = ctk.BooleanVar(value=g in s.get("groups", []))
            tip(ctk.CTkCheckBox(_cell(70), text="", variable=v, width=24, checkbox_width=18, checkbox_height=18),
                g_tips[g]).pack(side="left", padx=(26, 0))
            gv[g] = v
        row = {"acc": e_acc, "name": e_name, "par": seg, "groups": gv, "frame": fr}

        def _del():
            if messagebox.askyesno("Xóa", f"Xóa '{e_acc.get().strip() or '(trống)'}'?", parent=self):
                self.staff_rows.remove(row)
                fr.destroy()
                self._filter_staff()
        tip(ctk.CTkButton(fr, text="✖", width=28, height=24, fg_color="#991B1B", hover_color="#DC2626", command=_del),
            "Xóa NV này khỏi danh sách (bấm Lưu cấu hình để lưu).").pack(side="left", padx=6)
        self.staff_rows.append(row)

    def _filter_staff(self):
        q = self.staff_search.get().strip().lower()
        shown = 0
        for r in self.staff_rows:
            r["frame"].pack_forget()
        for r in self.staff_rows:
            if not q or q in r["acc"].get().lower() or q in r["name"].get().lower():
                r["frame"].pack(fill="x", pady=1)
                shown += 1
        self.staff_count.configure(text=f"Đang hiện {shown} / {len(self.staff_rows)} người")

    def _add_lead_row(self, parent, x):
        fr = ctk.CTkFrame(parent, fg_color="transparent")
        fr.pack(side="left", padx=6)
        e = tip(ctk.CTkEntry(fr, width=100, height=26, font=SMALL), "Acc người phụ trách (vd HuyLV).")
        e.insert(0, x.get("acc", ""))
        e.pack(side="left")
        seg = tip(ctk.CTkSegmentedButton(fr, values=["–", "Chẵn", "Lẻ"], width=140, height=26, font=SMALL),
                  "Người này phụ trách Thứ 7 của nhóm Chẵn hay Lẻ.")
        seg.set(PARITY_UI.get(x.get("parity", ""), "–"))
        seg.pack(side="left", padx=3)
        row = {"acc": e, "par": seg, "frame": fr}

        def _del():
            self.lead_rows.remove(row)
            fr.destroy()
        tip(ctk.CTkButton(fr, text="✖", width=24, height=24, fg_color="#991B1B", command=_del),
            "Xóa người phụ trách này.").pack(side="left")
        self.lead_rows.append(row)

    def _collect_staff(self):
        staff = []
        for r in self.staff_rows:
            acc = r["acc"].get().strip()
            if acc:
                staff.append({"acc": acc, "name": r["name"].get().strip(), "parity": PARITY_FROM_UI.get(r["par"].get(), ""),
                              "groups": [g for g, v in r["groups"].items() if v.get()]})
        leads = [{"acc": r["acc"].get().strip(), "parity": PARITY_FROM_UI.get(r["par"].get(), "")}
                 for r in self.lead_rows if r["acc"].get().strip()]
        return staff, leads

    # ==================== TAB CA TRỰC ====================
    def _build_shift_tab(self):
        t = self.tabs.tab("Ca trực")
        ctk.CTkLabel(t, text="Mỗi ca: ngày áp dụng, loại (để xếp dải trên ảnh), dòng ca trên bảng CCS, 'Ca làm việc cho bộ chia việc', "
                             "số người mặc định và danh sách NV được xếp. Tên ca khớp theo chữ (không phân biệt hoa thường, dấu cách, "
                             "dấu gạch); gõ vào ô 🔍 để lọc danh sách.", font=SMALL, text_color="#94A3B8", wraplength=1250,
                     justify="left").pack(anchor="w", padx=6)
        body = ctk.CTkFrame(t, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6, pady=4)
        left = ctk.CTkFrame(body, fg_color="#1E293B", width=300)
        left.pack(side="left", fill="y", padx=(0, 8))
        self.shift_list = ctk.CTkScrollableFrame(left, width=280, fg_color="#0F172A")
        self.shift_list.pack(fill="both", expand=True, padx=6, pady=6)
        lb = ctk.CTkFrame(left, fg_color="transparent")
        lb.pack(fill="x", padx=6, pady=(0, 6))
        tip(ctk.CTkButton(lb, text="＋ Thêm ca", width=90, fg_color="#334155", command=self._add_shift),
            "Thêm 1 ca trực mới (vd ca phát sinh), rồi điền thông tin ở khung bên phải.").pack(side="left")
        tip(ctk.CTkButton(lb, text="✖ Xóa ca", width=80, fg_color="#7F1D1D", command=self._del_shift),
            "Xóa ca đang chọn (có hỏi lại).").pack(side="left", padx=6)
        tip(ctk.CTkButton(left, text="🔄 Lấy danh sách ca từ CCS", fg_color="#334155", command=self.fetch_options),
            "Đăng nhập CCS, mở trang 'Tạo lịch làm việc': đọc tên các dòng ca và toàn bộ lựa chọn 'Ca làm việc cho bộ chia việc' "
            "(mở 1 ô rồi đóng, không ghi gì) để nạp vào các danh sách chọn.\n"
            "• Chỉ đọc dòng ca của công việc 439; bỏ các dòng không phải ca (ghi chú đăng ký làm thêm...).\n"
            "• Danh sách sắp xếp theo tên (Ca 1, Ca 2, Ca 3, Ca 3 Plus...); log liệt kê đủ tên từng dòng để đối chiếu.\n"
            "• KHÔNG tự tạo ca trong danh sách bên trái - ca nào cần xếp thì '＋ Thêm ca' rồi chọn dòng CCS.\n"
            "Nhớ bấm 💾 Lưu cấu hình để giữ danh sách mới.").pack(fill="x", padx=6, pady=(0, 8))

        ed = ctk.CTkFrame(body, fg_color="#1E293B")
        ed.pack(side="left", fill="both", expand=True)
        g = ctk.CTkFrame(ed, fg_color="transparent")
        g.pack(fill="x", padx=10, pady=8)
        r = 0

        def lab(text, tip_text=""):
            nonlocal r
            w = ctk.CTkLabel(g, text=text, width=190, anchor="w", font=SMALL)
            w.grid(row=r, column=0, sticky="w", pady=3)
            if tip_text:
                tip(w, tip_text)
            r += 1
            return r - 1
        row_i = lab("Tên ca (hiển thị)", "Tên ca hiện trong bảng nháp, ô số người và Excel (đặt sao cho dễ hiểu, vd 'Ca 4 Thứ 2-6 (12h-21h)').")
        self.ed_name = tip(ctk.CTkEntry(g, width=380, height=28, font=SMALL), "Tên ca hiển thị trong tool.")
        self.ed_name.grid(row=row_i, column=1, sticky="w")
        days_tip = ("Ca này xếp cho ngày nào - mỗi loại ngày xếp theo cách khác nhau:\n"
                    "• Thứ 7 (của tuần đang xếp): chỉ chọn người vừa có tick trong danh sách ca này, vừa thuộc nhóm đi làm tuần đó "
                    "(Chẵn / Lẻ, đã tính đổi lịch), trừ phụ trách. Chọn ngẫu nhiên có cân đối: ai làm ca này ít hơn trong mấy tuần "
                    "gần đây thì dễ được chọn hơn.\n"
                    "• Chủ nhật (của tuần đang xếp): XOAY VÒNG theo thứ tự danh sách ca - người làm Chủ nhật tuần trước (đọc từ "
                    "CCS) nhường cho người kế tiếp.\n"
                    "• Thứ 2-6 (của tuần LIỀN SAU): mỗi ngày chọn ngẫu nhiên trong danh sách ca; ngày lễ (danh sách ngày lễ của "
                    "task 2.2) bỏ qua.\n"
                    "• Ngày lễ (mọi thứ trong tuần, kể cả T7 / CN): xếp ở tab 'Lịch trực Lễ' theo file kế hoạch số lượng NV "
                    "(ô 'Số người mặc định' không dùng). Ca Ngày lễ - Ca 3 = 'Ca 1' trong file, Ngày lễ - Ca 4 = 'Ca 2'. "
                    "Tick ở danh sách bên dưới = những người được xếp trực lễ.\n"
                    "Mọi loại ngày đều bỏ người nghỉ phép và người đã có ca khác cùng ngày.")
        row_i = lab("Ngày áp dụng", days_tip)
        self.ed_days = tip(ctk.CTkSegmentedButton(g, values=[v for _, v in xl.DAY_KINDS], width=380, font=SMALL), days_tip)
        self.ed_days.grid(row=row_i, column=1, sticky="w")
        kind_tip = ("Loại ca quyết định 3 việc:\n"
                    "1. Dải hiển thị trên ảnh Thứ 7 - CN (trực sớm / hành chính sáng / chiều / Ca 4 / tối). Ca có giờ thật "
                    "(đọc từ dòng ca CCS, không có thì từ tên ca) khác giờ của dải - vd Chủ nhật 8h-16h so với dải Sáng "
                    "8h-12h - thì tiêu đề dải tách theo cột: cột Thứ 7 'Sáng 8h – 12h', cột Chủ nhật 'Sáng 8h – 16h'. "
                    "Riêng khi cùng ngày còn ca khác cùng loại có người thì ca lệch giờ được vẽ dải riêng.\n"
                    "2. Thứ tự xếp Thứ 7: Trực sớm -> Ca 4 / Tối / Khác -> Chiều 13h-17h được xếp ĐỦ số người trước "
                    "(mỗi người 1 ca); ai còn lại làm 'Thứ 7 hành chính sáng'. Hành chính sáng còn thiếu thì lấy thêm người ca "
                    "Chiều làm thêm buổi sáng (thành cả ngày).\n"
                    "3. Ca nào được kiêm cùng ngày: chỉ được Trực sớm + Hành chính sáng, Trực sớm + Chiều, Sáng + Chiều. "
                    "Các cặp khác (vd Ca 4 + Chiều) báo '⚠ trùng ca'.")
        row_i = lab("Loại ca", kind_tip)
        self.ed_kind = tip(ctk.CTkComboBox(g, values=[v for _, v in xl.KINDS], width=240, height=28, font=SMALL, state="readonly"),
                           kind_tip)
        self.ed_kind.grid(row=row_i, column=1, sticky="w")
        row_i = lab("Dòng ca trên bảng CCS", "Tên dòng ca ở cột 'Ca làm việc' (cột đầu tiên) trên trang Tạo lịch làm việc / "
                                             "Lịch làm việc của CCS. Dùng để:\n"
                                             "• tìm đúng ô (dòng ca × cột ngày) cần bấm khi nhập lịch;\n"
                                             "• đọc ai đã làm ca này các tuần trước (xoay vòng Chủ nhật, cân đối Thứ 7, Thống kê).\n"
                                             "Để trống = ca này không nhập CCS và không đọc được lịch sử từ CCS.")
        self.ed_row = SearchCombo(g, self.cfg["row_options"])
        self.ed_row.grid(row=row_i, column=1, sticky="w")
        row_i = lab("Ca làm việc cho bộ chia việc", "Lựa chọn trong ô 'Ca làm việc cho bộ chia việc' của cửa sổ Phân công làm "
                                                    "việc (bấm vào 1 ô lịch trên CCS sẽ mở cửa sổ này). Phải chọn ĐÚNG khung giờ "
                                                    "thì CCS mới chia cuộc gọi / việc cho NV trong giờ đó.\n"
                                                    "Để trống = ca này không nhập CCS (bỏ qua, có ghi chú trong log).")
        self.ed_dist = SearchCombo(g, self.cfg["dist_options"])
        self.ed_dist.grid(row=row_i, column=1, sticky="w")
        count_tip = ("Số người MỖI NGÀY của ca này (số nguyên, 0 = không xếp ca này). Đây là mặc định - mỗi lần xếp sửa được ở "
                     "khung 'Số người lần này' bên tab Xếp lịch.\n"
                     "Riêng Thứ 7:\n"
                     "• Trực sớm, Ca 4, Tối, Chiều: xếp ĐỦ số người này trước.\n"
                     "• 'Thứ 7 hành chính sáng': nhận TẤT CẢ người đi làm còn lại; con số ở đây là số người TỐI THIỂU cần cho buổi "
                     "sáng (người trực sớm cũng được tính). Còn thiếu thì lấy thêm người ca Chiều làm thêm buổi sáng (thành cả ngày); "
                     "lấy hết vẫn thiếu thì cảnh báo trong log.")
        row_i = lab("Số người mặc định", count_tip)
        self.ed_count = tip(ctk.CTkEntry(g, width=70, height=28, font=SMALL), count_tip)
        self.ed_count.grid(row=row_i, column=1, sticky="w")
        row_i = lab("Số người kiêm Chat / Mail", "Chỉ dùng cho ca Thứ 7 / Chủ nhật. Sau khi xếp người vào ca, tool chọn ngẫu nhiên "
                                                 "đủ chừng này người kiêm care chat / xử lý mail (nhãn '+ chat' / '+ mail' trên ảnh).\n"
                                                 "• CHỈ chọn người có tick Chat / Mail ở tab NV Phòng 1.\n"
                                                 "• Hạn chế 1 người kiêm cả 2; chỉ khi không đủ người mới cho 1 người kiêm cả chat lẫn mail.\n"
                                                 "• Vẫn không đủ -> cảnh báo trong log (tick thêm NV hoặc kéo người khác vào ca).\n"
                                                 "• Người trực sớm không bị chọn kiêm cho ca hành chính sáng.\n"
                                                 "Vd ca sáng: 1 chat, 1 mail; ca chiều: 1 chat, 0 mail. Ca Thứ 2-6 bỏ qua 2 ô này.")
        ex_row = ctk.CTkFrame(g, fg_color="transparent")
        ex_row.grid(row=row_i, column=1, sticky="w")
        ctk.CTkLabel(ex_row, text="Chat", font=SMALL).pack(side="left")
        self.ed_chat = tip(ctk.CTkEntry(ex_row, width=50, height=28, font=SMALL), "Số người kiêm care chat trong ca (0 = không cần).")
        self.ed_chat.pack(side="left", padx=(4, 14))
        ctk.CTkLabel(ex_row, text="Mail", font=SMALL).pack(side="left")
        self.ed_mail = tip(ctk.CTkEntry(ex_row, width=50, height=28, font=SMALL), "Số người kiêm xử lý mail trong ca (0 = không cần).")
        self.ed_mail.pack(side="left", padx=4)
        row_i = lab("Nhập lên CCS", "Bỏ tick với ca không xếp trên CCS (vd hành chính sáng Thứ 7 - NV quẹt thẻ theo giờ công ty): "
                                    "ca chỉ hiện trên bảng nháp, ảnh và Excel.\n"
                                    "Ca không nhập CCS thì lịch sử để cân đối lấy từ các lần '✔ Chốt lịch' (không đọc được từ CCS).")
        self.var_push = ctk.BooleanVar(value=True)
        self.ed_push = tip(ctk.CTkCheckBox(g, text="Nhập ca này lên CCS", variable=self.var_push, font=SMALL,
                                           checkbox_width=18, checkbox_height=18),
                           "Tick = khi bấm 'Nhập lên CCS' sẽ nhập ca này (cần chọn dòng ca CCS và ca bộ chia việc).")
        self.ed_push.grid(row=row_i, column=1, sticky="w")

        tip(ctk.CTkLabel(ed, text="NV có thể xếp vào ca này (Chủ nhật: xếp xoay vòng theo thứ tự danh sách; ca khác: chọn ngẫu nhiên):",
                         font=("Segoe UI", 11, "bold")),
            "Tick những người ĐƯỢC PHÉP xếp vào ca này - tool chỉ chọn trong số người đã tick (vd ai chỉ muốn làm Ca 2 thì chỉ tick "
            "họ ở ca Ca 4).\n"
            "• Thứ 7: còn phải thuộc nhóm đi làm tuần đó; riêng 'Thứ 7 hành chính sáng' lấy mọi người còn lại nên danh sách ở ca "
            "này gần như không dùng.\n"
            "• Chủ nhật: thứ tự trong danh sách = thứ tự xoay vòng (người tick trước đứng trước; người mới tick thêm vào cuối).\n"
            "• Luôn bỏ qua: người nghỉ phép, người đã có ca khác cùng ngày, người phụ trách (Thứ 7).\n"
            "Danh sách gồm NV ở tab NV Phòng 1 + các acc ngoài danh sách đã thêm riêng cho ca này.").pack(anchor="w", padx=10)
        sr = ctk.CTkFrame(ed, fg_color="transparent")
        sr.pack(fill="x", padx=10, pady=2)
        self.ed_staff_search = tip(ctk.CTkEntry(sr, width=240, height=28, font=SMALL, placeholder_text="🔍 Tìm acc..."),
                                   "Gõ một phần acc để lọc danh sách bên dưới.")
        self.ed_staff_search.pack(side="left")
        self.ed_staff_search.bind("<KeyRelease>", lambda e: self._filter_shift_staff())
        tip(ctk.CTkButton(sr, text="☑ Tick tất cả đang hiện", width=150, fg_color="#334155",
                          command=lambda: self._tick_shift_staff(True)),
            "Tick mọi người đang hiện (sau khi lọc).").pack(side="left", padx=8)
        tip(ctk.CTkButton(sr, text="☐ Bỏ tick", width=90, fg_color="#334155",
                          command=lambda: self._tick_shift_staff(False)),
            "Bỏ tick mọi người đang hiện (sau khi lọc).").pack(side="left")
        self.ed_add_acc = tip(ctk.CTkEntry(sr, width=140, height=28, font=SMALL, placeholder_text="acc ngoài danh sách"),
                              "Thêm acc chưa có trong tab 'NV Phòng 1' (vd NV phòng khác sang trực hộ) vào RIÊNG ca này. "
                              "Gõ acc rồi Enter hoặc bấm '＋ Thêm vào ca'.\n"
                              "• Acc này không có ô tick việc nên ở tab Kéo thả / Phân việc được chọn cả 4 việc (Nghe / Gọi đi / "
                              "Mail / Chat) và bấm được +Chat / +Mail - tự chọn cho họ.\n"
                              "• Tool tự chọn người kiêm Chat / Mail sẽ KHÔNG chọn acc này (vì không có tick).\n"
                              "• Bỏ tick là bỏ khỏi ca. Muốn sửa / xóa NV của cả phòng thì sửa ở tab 'NV Phòng 1'.")
        self.ed_add_acc.pack(side="left", padx=(16, 4))
        self.ed_add_acc.bind("<Return>", lambda e: self._add_shift_acc())
        tip(ctk.CTkButton(sr, text="＋ Thêm vào ca", width=110, fg_color="#334155", command=self._add_shift_acc),
            "Thêm acc vừa gõ vào danh sách của riêng ca này (đã tick sẵn).").pack(side="left")
        self.ed_staff_frame = ctk.CTkScrollableFrame(ed, fg_color="#0F172A")
        self.ed_staff_frame.pack(fill="both", expand=True, padx=10, pady=4)
        self.ed_staff_vars = {}
        tip(ctk.CTkButton(ed, text="💾 Lưu cấu hình", width=150, fg_color="#10B981", hover_color="#059669",
                          command=self.save_cfg),
            "Lưu toàn bộ cấu hình (ca trực, NV, phụ trách, mốc luân phiên).").pack(anchor="e", padx=10, pady=(0, 8))
        self.cur_shift = None
        self._render_shift_list()
        if self.cfg["shifts"]:
            self._select_shift(self.cfg["shifts"][0]["id"])

    def _render_shift_list(self):
        for w in self.shift_list.winfo_children():
            w.destroy()
        for s in self.cfg["shifts"]:
            active = self.cur_shift == s["id"]
            tip(ctk.CTkButton(self.shift_list, text=f"{xl.DAY_LABEL[s['days']]} · {s['name']}", anchor="w", height=28, font=SMALL,
                              fg_color="#2563EB" if active else "#334155",
                              command=lambda sid=s["id"]: self._select_shift(sid)),
                f"Bấm để xem / sửa ca này. Dòng CCS: {s['ccs_row'] or '(chưa chọn)'} · Ca bộ chia việc: {s['ccs_dist'] or '(chưa chọn)'} · "
                f"{s['count']} người · {len(s['staff'])} NV trong danh sách").pack(fill="x", pady=1)

    def _commit_shift(self):
        if not self.cur_shift:
            return
        s = next((x for x in self.cfg["shifts"] if x["id"] == self.cur_shift), None)
        if not s:
            return
        s["name"] = self.ed_name.get().strip() or s["name"]
        s["days"] = next((k for k, v in xl.DAY_KINDS if v == self.ed_days.get()), s["days"])
        s["kind"] = next((k for k, v in xl.KINDS if v == self.ed_kind.get()), s["kind"])
        s["ccs_row"] = self.ed_row.get()
        s["ccs_dist"] = self.ed_dist.get()
        try:
            s["count"] = max(0, int(self.ed_count.get().strip() or 0))
        except ValueError:
            pass
        s["push"] = bool(self.var_push.get())
        for fld, ent in (("chat_count", self.ed_chat), ("mail_count", self.ed_mail)):
            try:
                s[fld] = max(0, int(ent.get().strip() or 0))
            except ValueError:
                pass
        ticked = [a for a, v in self.ed_staff_vars.items() if v.get()]
        keep_order = [a for a in s["staff"] if a in ticked]
        s["staff"] = keep_order + [a for a in ticked if a not in keep_order]

    def _select_shift(self, sid):
        self._commit_shift()
        self.cur_shift = sid
        s = next(x for x in self.cfg["shifts"] if x["id"] == sid)
        self.ed_name.delete(0, "end")
        self.ed_name.insert(0, s["name"])
        self.ed_days.set(xl.DAY_LABEL[s["days"]])
        self.ed_kind.set(xl.KIND_LABEL[s["kind"]])
        self.ed_row.set(s["ccs_row"])
        self.ed_dist.set(s["ccs_dist"])
        self.ed_count.delete(0, "end")
        self.ed_count.insert(0, str(s["count"]))
        self.var_push.set(s.get("push", True))
        for fld, ent in (("chat_count", self.ed_chat), ("mail_count", self.ed_mail)):
            ent.delete(0, "end")
            ent.insert(0, str(s.get(fld, 0)))
        for w in self.ed_staff_frame.winfo_children():
            w.destroy()
        self.ed_staff_vars = {}
        staff, _ = self._collect_staff()
        accs = [x["acc"] for x in staff]
        for a in s["staff"]:              # giữ cả acc đã chọn mà không còn trong danh sách NV
            if a not in accs:
                accs.append(a)
        for i, a in enumerate(accs):
            v = ctk.BooleanVar(value=a in s["staff"])
            cb = ctk.CTkCheckBox(self.ed_staff_frame, text=a, variable=v, font=SMALL, width=150, checkbox_width=18, checkbox_height=18)
            cb.grid(row=i // 5, column=i % 5, sticky="w", padx=4, pady=2)
            self.ed_staff_vars[a] = v
        self._filter_shift_staff()
        self._render_shift_list()

    def _filter_shift_staff(self):
        q = self.ed_staff_search.get().strip().lower()
        for cb in self.ed_staff_frame.winfo_children():
            if not q or q in cb.cget("text").lower():
                cb.grid()
            else:
                cb.grid_remove()

    def _add_shift_acc(self):
        acc = self.ed_add_acc.get().strip()
        if not acc or not self.cur_shift:
            return
        if not re.fullmatch(r"[\w.]+", acc):
            messagebox.showerror("Acc", "Acc chỉ gồm chữ, số, dấu chấm (vd AnhLVb).", parent=self)
            return
        self._commit_shift()
        s = next(x for x in self.cfg["shifts"] if x["id"] == self.cur_shift)
        if acc.lower() not in (a.lower() for a in s["staff"]):
            s["staff"].append(acc)
        self.ed_add_acc.delete(0, "end")
        self._select_shift(self.cur_shift)

    def _update_help_tip(self):
        import roster_help as rh
        cur = self.tabs.get()
        self._help_tip.text = (f"Hướng dẫn tab '{cur}': {rh.SUMMARY.get(cur, '')}\n\n"
                               "Bấm để mở hướng dẫn chi tiết (có ví dụ); bên trái chọn mục khác hoặc 'Quy trình chung'.")

    def show_help(self, topic=None):
        """Cửa sổ hướng dẫn: trái = danh sách mục, phải = nội dung (tiêu đề / bước / ví dụ tô màu)"""
        import roster_help as rh
        win = getattr(self, "_help_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        win = self._help_win = ctk.CTkToplevel(self)
        win.title("Hướng dẫn - Xếp lịch trực Phòng 1")
        win.geometry("1100x720")
        win.after(150, win.focus_force)
        left = ctk.CTkFrame(win, width=210, fg_color="#0F172A")
        left.pack(side="left", fill="y", padx=(10, 0), pady=10)
        right = ctk.CTkFrame(win, fg_color="#0F172A")
        right.pack(side="left", fill="both", expand=True, padx=10, pady=10)
        txt = tk.Text(right, wrap="word", bg="#0F172A", fg="#E2E8F0", insertbackground="#E2E8F0", relief="flat",
                      font=("Segoe UI", 12), padx=16, pady=12, spacing1=2, spacing3=4)
        sb = ctk.CTkScrollbar(right, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_configure("h1", font=("Segoe UI", 17, "bold"), foreground="#38BDF8", spacing1=4, spacing3=10)
        txt.tag_configure("h2", font=("Segoe UI", 13, "bold"), foreground="#FCD34D", spacing1=12, spacing3=4)
        txt.tag_configure("ex", font=("Segoe UI", 12, "italic"), foreground="#86EFAC", lmargin1=18, lmargin2=34)
        txt.tag_configure("warn", foreground="#FCA5A5", lmargin1=8, lmargin2=24)
        txt.tag_configure("item", lmargin1=8, lmargin2=26)
        buttons = {}

        def _show(name):
            for n, b in buttons.items():
                b.configure(fg_color="#2563EB" if n == name else "#334155")
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            for ln in rh.HELP.get(name, "").strip("\n").splitlines():
                s = ln.strip()
                if s.startswith("# "):
                    txt.insert("end", s[2:] + "\n", "h1")
                elif s.startswith("## "):
                    txt.insert("end", s[3:] + "\n", "h2")
                elif s.startswith(("VD", "➜")):
                    txt.insert("end", ln + "\n", "ex")
                elif s.startswith("⚠"):
                    txt.insert("end", ln + "\n", "warn")
                else:
                    txt.insert("end", ln + "\n", "item")
            txt.configure(state="disabled")
            txt.yview_moveto(0)
        for name in rh.TOPICS:
            b = ctk.CTkButton(left, text=name, anchor="w", height=34, font=("Segoe UI", 12, "bold"), fg_color="#334155",
                              command=lambda n=name: _show(n))
            b.pack(fill="x", padx=8, pady=3)
            buttons[name] = b
        _show(topic if topic in rh.HELP else "Quy trình chung")

    def _on_tab_change(self):
        self._update_help_tip()
        if self.tabs.get() == "Ca trực" and self.cur_shift:
            self._select_shift(self.cur_shift)      # nạp lại danh sách NV vừa sửa ở tab 'NV Phòng 1'
        elif self.tabs.get() == "Phân việc T7-CN":
            self._sync_work(build_ui=True)          # lấy đúng những người đang có trong bảng nháp T7 / CN
        elif self.tabs.get() == "Kéo thả T7-CN":
            self._render_board()

    # ==================== TAB KÉO THẢ T7-CN ====================
    POOL_KEY, OTHERS_KEY, TRASH_KEY = ("pool", ""), ("others", ""), ("trash", "")

    def _build_board_tab(self):
        t = self.tabs.tab("Kéo thả T7-CN")
        tip(ctk.CTkLabel(t, text="Kéo tên NV sang ca khác để chuyển ca. Giữ Ctrl khi thả = thêm vào ca mới mà vẫn giữ ca cũ (vd cho làm cả ngày: "
                                 "sáng + chiều). Kéo từ cột 'Chưa có ca' / 'Ngoài nhóm' để thêm người; thả vào '🗑 Bỏ khỏi ca' để bỏ ra. "
                                 "Bảng này sửa trực tiếp bảng nháp ở tab Xếp lịch.",
                         font=SMALL, text_color="#94A3B8", wraplength=1250, justify="left"),
            "Mỗi cột = 1 ca, tiêu đề ghi (đang có / cần). Mỗi thẻ NV gồm:\n"
            "• ⠿ Tên: giữ chuột kéo sang cột khác để chuyển ca; giữ Ctrl lúc thả = thêm vào ca mới mà vẫn giữ ca cũ.\n"
            "• [Nghe ▾]: việc chính trong ca (dòng trên ảnh) - chỉ có các việc NV được tick ở tab NV Phòng 1.\n"
            "• [+Chat] [+Mail]: bật / tắt kiêm (tím = đang kiêm). Mờ = NV chưa được tick việc đó.\n"
            "• ✖: bỏ người khỏi ca.\n"
            "Thẻ viền đỏ '⚠ trùng ca' = người đó có 2 ca trùng giờ cùng ngày.\n"
            "Người mới vào ca lấy việc chính theo cấu hình, chưa kiêm gì. Muốn tool chọn lại người kiêm cho đủ số thì sang tab "
            "Phân việc T7-CN bấm '🎲 Chọn lại người kiêm'. Sửa xong sang tab Xếp lịch bấm '🖼 Xuất ảnh T7-CN'.").pack(anchor="w", padx=6)
        self.board = ctk.CTkScrollableFrame(t, fg_color="#0F172A")
        self.board.pack(fill="both", expand=True, padx=6, pady=4)
        ctk.CTkLabel(self.board, text="Chưa có bản nháp - bấm '🎲 Xếp tự động' ở tab Xếp lịch.", font=SMALL,
                     text_color="#94A3B8").pack(pady=20)

    def _set_cell(self, key, accs):
        box = self.cell_boxes.get(key)
        if box is not None:
            box.delete("1.0", "end")
            box.insert("1.0", "\n".join(accs))
            box.configure(height=max(48, min(220, 20 * max(1, len(accs)) + 12)))
            if hasattr(self, "_schedule_cells_changed"):
                self._schedule_cells_changed()      # bảng kéo thả đổi ô -> co giãn dòng + kiểm tra cảnh báo

    def _render_board(self):
        if not self.draft:
            return
        for w in self.board.winfo_children():
            w.destroy()
        self._sync_work()                           # bảo đảm mọi người trong ca đều có phân việc
        cells = self._cells_from_ui()
        sat, sun = self.draft["dates"]["sat"], self.draft["dates"]["sun"]
        counts = {}
        for sid, e in self.count_entries.items():
            try:
                counts[sid] = int(e.get().strip() or 0)
            except ValueError:
                pass
        sat_people = {a.lower() for (d, _sid), accs in cells.items() if d == sat.isoformat() for a in accs}
        group = list(self.draft.get("group", []))
        pool = [a for a in group if a.lower() not in sat_people]
        group_low = {a.lower() for a in group}
        leads = {x["acc"].lower() for x in self.cfg["leads"]}
        others = [s["acc"] for s in self.cfg["staff"] if s["acc"].lower() not in group_low and s["acc"].lower() not in leads
                  and s["acc"].lower() not in sat_people]          # người tăng cường đã vào ca thì không hiện ở đây nữa

        all_accs = [s["acc"] for s in self.cfg["staff"] if s["acc"].lower() not in leads]
        conflicts = {}                              # (acc_lower, ngày) -> "ca A + ca B"
        for acc_c, d_c, a_c, b_c in xl.find_conflicts(self.cfg, cells):
            conflicts[(acc_c.lower(), d_c)] = f"{a_c} + {b_c}"
        label_of = {g: lab for g, lab in xl.GROUPS}
        from_label = {lab: g for g, lab in xl.GROUPS}
        PER_ROW = 5
        ON, OFF = "#6D28D9", "#334155"

        def mark(w, key):
            w._drop_key = key
            return w

        def chip_editor(body, a, key, color):
            """1 người trong 1 ca: kéo tên để chuyển ca; chọn việc chính; bật/tắt + Chat / + Mail; ✖ bỏ khỏi ca"""
            clash = conflicts.get((a.lower(), key[0]))
            box = mark(tk.Frame(body, bg="#0F172A", highlightthickness=2 if clash else 1,
                                highlightbackground="#DC2626" if clash else "#334155"), key)
            box.pack(fill="x", pady=2)
            name = mark(tk.Label(box, text=f"⠿ {a}" + ("  ⚠ trùng ca" if clash else ""), bg="#0F172A",
                                 fg="#FCA5A5" if clash else "#E2E8F0", font=("Segoe UI", 10, "bold"),
                                 cursor="fleur", anchor="w", padx=6, pady=2), key)
            name.pack(fill="x")
            Tip(name, (f"⚠ TRÙNG CA cùng ngày: {clash} - kéo bỏ 1 trong 2 ca. Chỉ được kiêm: trực sớm + hành chính sáng, "
                       "trực sớm + chiều, sáng + chiều.\n\n" if clash else "")
                + "Giữ chuột trái vào tên rồi kéo:\n"
                  "• thả vào cột ca khác = CHUYỂN sang ca đó (bỏ khỏi ca này);\n"
                  "• giữ Ctrl khi thả = THÊM vào ca đó, vẫn giữ ca này (vd cho làm cả ngày sáng + chiều);\n"
                  "• thả vào '🗑 Bỏ khỏi ca' (hoặc bấm ✖) = bỏ khỏi ca này.\n"
                  "Trùng ca / trùng tên trong ca đích thì tool hỏi lại hoặc chặn.")
            for ev, fn in (("<ButtonPress-1>", lambda e, aa=a, kk=key: self._drag_start(e, aa, kk)),
                           ("<B1-Motion>", self._drag_move), ("<ButtonRelease-1>", self._drag_end)):
                name.bind(ev, fn)
            wk = self.work.get(xl.work_key(a, *key))
            if wk is None:
                return
            ctl = mark(tk.Frame(box, bg="#0F172A"), key)
            ctl.pack(fill="x", padx=4, pady=(0, 4))
            # Chỉ cho chọn những việc NV được cấu hình làm ở tab NV Phòng 1 (acc ngoài danh sách -> tất cả)
            allowed = xl.allowed_groups(self.cfg, a)
            prim_opts = [g for g, _ in xl.GROUPS if g in allowed or g == wk["primary"]]
            om = tip(ctk.CTkOptionMenu(ctl, values=[label_of[g] for g in prim_opts], width=78, height=22, font=("Segoe UI", 10),
                                       command=lambda v, w_=wk: w_.update(primary=from_label[v])),
                     "Việc chính của người này TRONG CA NÀY (dòng hiện trên ảnh: Nghe / Gọi đi / Mail / Chat).\n"
                     "• Chỉ có các việc NV được tick ở tab NV Phòng 1 (acc ngoài danh sách: cả 4 việc).\n"
                     "• Người làm 2 ca có 2 thẻ, chọn riêng từng ca.\n"
                     "• Người làm cả ngày Thứ 7: chọn 'Gọi đi' ở thẻ ca SÁNG thì ca Chiều của họ không nhập lên CCS "
                     "(nhãn 'PT xếp ca chiều' trên ảnh), dù ca Chiều chọn việc gì.\n"
                     "Thay đổi có hiệu lực ngay (không cần lưu) - xuất lại ảnh để thấy.")
            om.set(label_of[wk["primary"]])
            om.pack(side="left")
            for g, txt in (("chat", "+Chat"), ("mail", "+Mail")):
                can = g in allowed or g in wk["extras"]
                btn = ctk.CTkButton(ctl, text=txt, width=46, height=22, font=("Segoe UI", 10),
                                    fg_color=ON if g in wk["extras"] else OFF, hover_color="#7C3AED",
                                    state="normal" if can else "disabled")

                def _toggle(b=btn, gg=g, w_=wk):
                    if gg in w_["extras"]:
                        w_["extras"].remove(gg)
                    else:
                        w_["extras"].append(gg)
                    b.configure(fg_color=ON if gg in w_["extras"] else OFF)
                btn.configure(command=_toggle)
                tip(btn, (f"Bật / tắt kiêm {'care chat' if g == 'chat' else 'xử lý mail'} trong ca này: tím = đang kiêm "
                          f"(ảnh hiện nhãn '+ {g}' cạnh tên), xám = không kiêm.\n"
                          f"Số người cần kiêm của ca xem ở tiêu đề cột (rê chuột lên tiêu đề)."
                          if can else f"Bị khóa: {a} chưa được cấu hình làm {xl.GROUP_LABEL[g]}.\n"
                          f"Muốn cho kiêm: tab NV Phòng 1 > tick ô {xl.GROUP_LABEL[g]} của {a} > 💾 Lưu cấu hình > quay lại tab này."))
                btn.pack(side="left", padx=(3, 0))
            tip(ctk.CTkButton(ctl, text="✖", width=22, height=22, fg_color="#7F1D1D", hover_color="#DC2626",
                              command=lambda aa=a, kk=key: self._board_remove(aa, kk)),
                "Bỏ người này khỏi ca này (ca khác của họ giữ nguyên). Người thuộc nhóm đi làm sẽ về cột 'Nhóm đi làm chưa có ca'.").pack(
                side="left", padx=(3, 0))

        def column(parent, idx, key, title, accs, color="#1E293B", hint="", editable=True):
            fr = mark(ctk.CTkFrame(parent, fg_color=color, corner_radius=8), key)
            fr.grid(row=idx // PER_ROW, column=idx % PER_ROW, padx=4, pady=4, sticky="nsew")
            head = mark(ctk.CTkLabel(fr, text=title, font=("Segoe UI", 11, "bold"), wraplength=210, justify="left", anchor="w"), key)
            head.pack(fill="x", padx=8, pady=(6, 2))
            if hint:
                tip(head, hint)
            body = mark(tk.Frame(fr, bg=color), key)
            body.pack(fill="x", padx=6)
            for a in accs:
                if editable:
                    chip_editor(body, a, key, color)
                else:
                    chip = mark(tk.Label(body, text=f"⠿ {a}", bg="#334155", fg="#E2E8F0", font=("Segoe UI", 10), padx=8,
                                         pady=3, cursor="fleur", anchor="w"), key)
                    chip.pack(fill="x", pady=2)
                    for ev, fn in (("<ButtonPress-1>", lambda e, aa=a, kk=key: self._drag_start(e, aa, kk)),
                                   ("<B1-Motion>", self._drag_move), ("<ButtonRelease-1>", self._drag_end)):
                        chip.bind(ev, fn)
            if not accs:
                mark(tk.Label(body, text="(thả vào đây)", bg=color, fg="#64748B", font=("Segoe UI", 9, "italic"), pady=6),
                     key).pack(fill="x")
            if editable:                            # thêm NV bằng tay ngay trong cột
                add = mark(tk.Frame(fr, bg=color), key)
                add.pack(fill="x", padx=6, pady=(4, 8))
                cb = tip(ctk.CTkComboBox(add, values=all_accs, width=150, height=24, font=("Segoe UI", 10)),
                         "Thêm người vào ca này mà không cần kéo: chọn trong danh sách NV Phòng 1 (trừ phụ trách) hoặc gõ acc bất kỳ "
                         "(vd NV phòng khác), rồi bấm ＋.\n"
                         "Acc gõ ngoài danh sách được chọn cả 4 việc. Người đã có trong ca -> chặn; trùng giờ ca khác cùng ngày -> hỏi lại.")
                cb.set("")
                cb.pack(side="left")
                tip(ctk.CTkButton(add, text="＋", width=30, height=24, fg_color="#334155",
                                  command=lambda c=cb, kk=key: self._board_add(c.get().strip(), kk)),
                    "Thêm acc ở ô bên trái vào ca này (việc chính theo cấu hình NV, chưa kiêm gì).").pack(side="left", padx=4)
            else:
                mark(tk.Frame(fr, bg=color, height=6), key).pack()

        for d, title in ((sat, f"Thứ 7 · {sat:%d/%m}"), (sun, f"Chủ nhật · {sun:%d/%m}")):
            ctk.CTkLabel(self.board, text=title, font=("Segoe UI", 13, "bold"), text_color="#38BDF8").pack(anchor="w", padx=6, pady=(8, 0))
            row = ctk.CTkFrame(self.board, fg_color="transparent")
            row.pack(fill="x", padx=2)
            for i in range(PER_ROW):
                row.grid_columnconfigure(i, weight=1, uniform="col")
            idx = 0
            for s in self.cfg["shifts"]:
                if s["days"] != xl.day_kind(d):
                    continue
                key = (d.isoformat(), s["id"])
                accs = cells.get(key, [])
                need = counts.get(s["id"], s["count"])
                title_c = f"{s['name']}  ({len(accs)}/{need})" if need else f"{s['name']}  ({len(accs)})"
                hint = ""
                if need:
                    hint = (f"Cần {need} người (khung 'Số người lần này' ở tab Xếp lịch), đang có {len(accs)}"
                            + (" - ĐANG THIẾU!" if len(accs) < need else "") + ".")
                if s["id"] == xl.SAT_AM_ID:
                    hint += "\nHành chính sáng: số trên là số TỐI THIỂU; người trực sớm cũng tính vào buổi sáng."
                if s.get("chat_count") or s.get("mail_count"):
                    n_chat = sum(1 for a in accs if "chat" in self.work.get(xl.work_key(a, *key), {}).get("extras", []))
                    n_mail = sum(1 for a in accs if "mail" in self.work.get(xl.work_key(a, *key), {}).get("extras", []))
                    hint += (f"\nCần kiêm: {s.get('chat_count', 0)} chat, {s.get('mail_count', 0)} mail - lúc vẽ bảng có "
                             f"{n_chat} chat, {n_mail} mail (tab Ca trực > 'Số người kiêm Chat / Mail').")
                if not s.get("push", True):
                    hint += "\nCa này KHÔNG nhập lên CCS (chỉ hiện trên ảnh / Excel)."
                column(row, idx, key, title_c, accs, hint=hint.strip())
                idx += 1
            if d == sat:
                column(row, idx, self.POOL_KEY, f"Nhóm đi làm chưa có ca ({len(pool)})", pool, color="#1F2D1F", editable=False,
                       hint="Người thuộc nhóm đi làm Thứ 7 tuần này (đã tính đổi lịch, trừ phụ trách) nhưng CHƯA có ca nào "
                            "Thứ 7 - thường là người nghỉ phép hoặc vừa bị bỏ khỏi ca. Kéo tên vào cột ca để xếp.\n"
                            "Cột này chỉ để lấy người, thả vào đây không có tác dụng.")
                column(row, idx + 1, self.OTHERS_KEY, f"Ngoài nhóm tuần này ({len(others)})", others, color="#2A2333",
                       editable=False,
                       hint="NV Phòng 1 KHÔNG thuộc nhóm đi làm tuần này (trừ phụ trách) - kéo vào ca nếu cần tăng cường "
                            "(dùng được cho cả ca Chủ nhật).\nNếu là đổi lịch hẳn (người kia nghỉ) thì nên khai ở 'Đổi lịch Thứ 7' "
                            "tab Xếp lịch để tuần sau tool tự trả lượt.")
            else:
                column(row, idx, self.TRASH_KEY, "🗑 Bỏ khỏi ca (thả vào đây)", [], color="#3A1F1F", editable=False,
                       hint="Kéo tên từ bất kỳ ca nào (Thứ 7 hoặc Chủ nhật) thả vào đây = bỏ người đó khỏi ca vừa kéo "
                            "(giống bấm ✖ trên thẻ).")

    def _board_add(self, acc, key):
        if not acc:
            return
        if not re.fullmatch(r"[\w.]+", acc):
            messagebox.showerror("Acc", "Acc chỉ gồm chữ, số, dấu chấm (vd AnhLVb).", parent=self)
            return
        cells = self._cells_from_ui()
        cur = cells.get(key, [])
        if acc.lower() in (x.lower() for x in cur):
            messagebox.showwarning("Trùng NV", f"{acc} đã có trong ca {self._key_name(key)} rồi - không thêm nữa.", parent=self)
            return
        if not self._confirm_no_conflict(acc, key, cells):
            return
        self._set_cell(key, cur + [acc])
        self.log(f"[+] Thêm {acc} vào {self._key_name(key)}.")
        self._render_board()

    def _confirm_no_conflict(self, acc, target, cells, moving_from=None) -> bool:
        """Thêm acc vào ca 'target' có trùng ca khác cùng ngày không (vd đang ở Ca 4 mà kéo vào ca Chiều)? Trùng -> hỏi lại"""
        shifts = {s["id"]: s for s in self.cfg["shifts"]}
        t_shift = shifts.get(target[1])
        if not t_shift:
            return True
        clash = [shifts[sid]["name"] for (d_iso, sid), accs in cells.items()
                 if d_iso == target[0] and sid != target[1] and (d_iso, sid) != moving_from and sid in shifts
                 and acc.lower() in (x.lower() for x in accs) and xl.kinds_conflict(t_shift["kind"], shifts[sid]["kind"])]
        if not clash:
            return True
        return messagebox.askyesno("Trùng ca",
                                   f"{acc} đang ở ca {', '.join(clash)} cùng ngày - trùng giờ với ca '{t_shift['name']}'.\n\n"
                                   "Chỉ được kiêm: trực sớm + hành chính sáng, sáng + chiều. Vẫn thêm?", parent=self)

    def _confirm_conflicts(self, action: str) -> bool:
        """Trước khi xuất ảnh / nhập CCS / chốt: bản nháp còn người bị trùng ca thì hỏi lại"""
        conf = xl.find_conflicts(self.cfg, self._cells_from_ui())
        if not conf:
            return True
        lines = [f"- {acc}: {xl.fmt_day(datetime.date.fromisoformat(d))} trùng '{a}' và '{b}'" for acc, d, a, b in conf[:15]]
        for ln in lines:
            self.log(f"[!] Trùng ca {ln[2:]}")
        return messagebox.askyesno("Trùng ca", f"Bản nháp có {len(conf)} chỗ 1 người bị xếp 2 ca trùng giờ:\n\n" + "\n".join(lines)
                                   + f"\n\nVẫn {action}?", parent=self)

    def _board_remove(self, acc, key):
        cells = self._cells_from_ui()
        self._set_cell(key, [x for x in cells.get(key, []) if x.lower() != acc.lower()])
        self.log(f"[+] Bỏ {acc} khỏi {self._key_name(key)}.")
        self._render_board()

    def _drag_start(self, e, acc, key):
        win = tk.Toplevel(self)
        win.wm_overrideredirect(True)
        win.attributes("-topmost", True)
        tk.Label(win, text=acc, bg="#2563EB", fg="#FFFFFF", font=("Segoe UI", 10, "bold"), padx=8, pady=3).pack()
        win.wm_geometry(f"+{e.x_root + 8}+{e.y_root + 8}")
        self._drag = {"acc": acc, "src": key, "win": win}

    def _drag_move(self, e):
        if self._drag:
            self._drag["win"].wm_geometry(f"+{e.x_root + 8}+{e.y_root + 8}")

    def _drag_end(self, e):
        d = self._drag
        self._drag = None
        if not d:
            return
        try:
            d["win"].destroy()
        except tk.TclError:
            pass
        w = self.winfo_containing(e.x_root, e.y_root)
        target = None
        while w is not None:
            if hasattr(w, "_drop_key"):
                target = w._drop_key
                break
            w = getattr(w, "master", None)
        if target is None or target == d["src"]:
            return
        copy = bool(e.state & 0x0004)               # giữ Ctrl -> thêm, không bỏ ở ca cũ
        acc, src = d["acc"], d["src"]
        cells = self._cells_from_ui()
        special = (self.POOL_KEY, self.OTHERS_KEY, self.TRASH_KEY)
        if src in special and target in special:
            return
        msg = ""
        if target not in special:
            dst = cells.get(target, [])
            if acc.lower() in (x.lower() for x in dst):
                messagebox.showwarning("Trùng NV", f"{acc} đã có trong ca {self._key_name(target)} rồi - không thêm nữa.", parent=self)
                return
            moving_from = src if (src not in special and not copy) else None
            if not self._confirm_no_conflict(acc, target, cells, moving_from):
                return
            self._set_cell(target, dst + [acc])
            msg = f"thêm {acc} vào {self._key_name(target)}"
        if src not in special and (not copy or target in special):
            self._set_cell(src, [x for x in cells.get(src, []) if x.lower() != acc.lower()])
            msg = (f"chuyển {acc} từ {self._key_name(src)} sang {self._key_name(target)}" if target not in special
                   else f"bỏ {acc} khỏi {self._key_name(src)}")
        self.log(f"[+] Kéo thả: {msg}.")
        self._sync_work()
        self._render_board()

    def _key_name(self, key):
        names = {s["id"]: s["name"] for s in self.cfg["shifts"]}
        d_iso, sid = key
        return f"{xl.fmt_day(datetime.date.fromisoformat(d_iso))} · {names.get(sid, sid)}"

    # ==================== TAB PHÂN VIỆC T7-CN ====================
    def _build_work_tab(self):
        t = self.tabs.tab("Phân việc T7-CN")
        tip(ctk.CTkLabel(t, text="Phân việc cho từng người TRONG TỪNG CA Thứ 7 / Chủ nhật: việc chính (dòng trên ảnh) và việc kiêm "
                                 "(nhãn '+ mail' / '+ chat'). Việc chính mặc định theo tab NV Phòng 1; người kiêm Chat / Mail được chọn "
                                 "ngẫu nhiên đủ số người cấu hình của ca (tab Ca trực). Sửa ở đây chỉ áp dụng cho lần xếp này và có hiệu lực "
                                 "NGAY (không cần lưu) - sửa xong sang tab Xếp lịch bấm '🖼 Xuất ảnh T7-CN'.",
                         font=SMALL, text_color="#94A3B8", wraplength=1250, justify="left"),
            "Sửa xong bấm '🖼 Xuất ảnh T7-CN' ở tab Xếp lịch để vẽ lại ảnh. Người làm cả ngày (có cả ca sáng và ca Chiều) "
            "mà dòng ca SÁNG chọn 'Gọi đi' thì không nhập ca chiều lên CCS (nhãn 'PT xếp ca chiều' trên ảnh).").pack(anchor="w", padx=6)
        bar = ctk.CTkFrame(t, fg_color="transparent")
        bar.pack(fill="x", padx=6, pady=4)
        tip(ctk.CTkButton(bar, text="↻ Cập nhật theo bảng nháp", width=180, fg_color="#334155",
                          command=self._refresh_work),
            "Vẽ lại danh sách theo bảng nháp hiện tại (dùng sau khi sửa tay tên trong các ô ở tab Xếp lịch, hoặc sau khi sửa "
            "tick ở tab NV Phòng 1 + Lưu).\n"
            "• GIỮ NGUYÊN việc chính / kiêm đã chọn của người cũ.\n"
            "• Người mới thêm: việc chính theo cấu hình, chưa kiêm gì.\n"
            "• Người đã bị xóa khỏi bảng nháp: tự mất khỏi danh sách.").pack(side="left")
        tip(ctk.CTkButton(bar, text="🎲 Chọn lại người kiêm Chat / Mail", width=230, fg_color="#334155", command=self._reroll_extras),
            "GIỮ việc chính đang chọn, XÓA hết các ô kiêm Chat / Mail rồi chọn lại ngẫu nhiên cho đủ 'Số người kiêm Chat / Mail' "
            "của từng ca (tab Ca trực).\n"
            "• Chỉ chọn người có tick Chat / Mail ở tab NV Phòng 1.\n"
            "• Thiếu người có tick -> cảnh báo trong log.\n"
            "Bấm nhiều lần để ra kết quả khác.").pack(side="left", padx=8)
        tip(ctk.CTkButton(bar, text="↺ Lấy lại theo cấu hình NV", width=190, fg_color="#334155", command=self._reset_work),
            "Bỏ HẾT phần đã sửa ở tab này và tab Kéo thả (việc chính + kiêm): việc chính lấy lại theo tick ở tab NV Phòng 1 "
            "(Nghe > Gọi đi > Mail > Chat), rồi chọn lại người kiêm Chat / Mail như nút 🎲.\n"
            "KHÔNG đổi người trong ca (chỉ đổi việc).").pack(side="left")
        head = ctk.CTkFrame(t, fg_color="transparent")
        head.pack(fill="x", padx=6)
        for txt, w, tp in (("Acc", 140, "NV có tên trong bảng nháp Thứ 7 / Chủ nhật."),
                           ("Ngày · Ca", 330, "Mỗi dòng là 1 người trong 1 ca: người làm 2 ca (vd sáng + chiều) có 2 dòng, "
                                             "phân việc riêng từng ca (vd sáng kiêm mail, chiều không)."),
                           ("Việc chính", 290, "Dòng hiển thị trên ảnh trong ca này: Nghe / Gọi đi / Mail / Chat.\n"
                                               "Chỉ có các việc NV được tick ở tab NV Phòng 1 (acc ngoài danh sách: cả 4 việc). "
                                               "Người làm cả ngày Thứ 7 mà dòng ca SÁNG chọn 'Gọi đi' thì ca Chiều của họ không "
                                               "nhập lên CCS (dù ca Chiều chọn việc gì)."),
                           ("+ Mail", 70, "Kiêm xử lý mail trong ca này: nhãn '+ mail' cạnh tên trên ảnh.\n"
                                          "Ô mờ = NV chưa được tick Mail ở tab NV Phòng 1."),
                           ("+ Chat", 70, "Kiêm care chat trong ca này: nhãn '+ chat' cạnh tên trên ảnh.\n"
                                          "Ô mờ = NV chưa được tick Chat ở tab NV Phòng 1.")):
            tip(ctk.CTkLabel(head, text=txt, width=w, anchor="w" if w > 70 else "center", font=("Segoe UI", 11, "bold")),
                tp).pack(side="left", padx=3)
        self.work_frame = ctk.CTkScrollableFrame(t, fg_color="#0F172A")
        self.work_frame.pack(fill="both", expand=True, padx=6, pady=4)
        ctk.CTkLabel(self.work_frame, text="Chưa có bản nháp - bấm '🎲 Xếp tự động' ở tab Xếp lịch.", font=SMALL,
                     text_color="#94A3B8").pack(pady=20)

    def _sync_work(self, build_ui=False):
        """Đồng bộ phân việc với bảng nháp T7 / CN: giữ phần đã có, người mới thêm lấy việc chính theo cấu hình (chưa kiêm gì)"""
        if not self.draft:
            return
        cells = self._cells_from_ui()
        entries = xl.weekend_entries(self.draft, cells)
        new = {}
        for acc, d_iso, sid in entries:
            k = xl.work_key(acc, d_iso, sid)
            new[k] = self.work.get(k) or {"primary": xl.config_primary(self.cfg, acc), "extras": []}
        self.work = new
        if not build_ui:
            return
        for w in self.work_frame.winfo_children():
            w.destroy()
        if not entries:
            ctk.CTkLabel(self.work_frame, text="Bảng nháp Thứ 7 / Chủ nhật đang trống.", font=SMALL, text_color="#94A3B8").pack(pady=20)
            return
        names = {s["id"]: s["name"] for s in self.cfg["shifts"]}
        sat_iso = self.draft["dates"]["sat"].isoformat()
        label_of = {g: lab for g, lab in xl.GROUPS}
        from_label = {lab: g for g, lab in xl.GROUPS}
        order = {s["id"]: i for i, s in enumerate(self.cfg["shifts"])}
        for acc, d_iso, sid in sorted(entries, key=lambda e: (e[1], order.get(e[2], 99), e[0].lower())):
            key = xl.work_key(acc, d_iso, sid)
            fr = ctk.CTkFrame(self.work_frame, fg_color="transparent")
            fr.pack(fill="x", pady=1)
            ctk.CTkLabel(fr, text=acc, width=140, anchor="w", font=("Segoe UI", 11, "bold")).pack(side="left", padx=3)
            ctk.CTkLabel(fr, text=f"{'Thứ 7' if d_iso == sat_iso else 'Chủ nhật'} · {names.get(sid, sid)}", width=330,
                         anchor="w", font=SMALL, wraplength=325, justify="left").pack(side="left", padx=3)
            # Nút chọn tự co theo chữ -> đặt trong khung cố định bề rộng để các cột phía sau thẳng với tiêu đề
            seg_cell = ctk.CTkFrame(fr, width=290, height=28, fg_color="transparent")
            seg_cell.pack(side="left", padx=3)
            seg_cell.pack_propagate(False)
            allowed = xl.allowed_groups(self.cfg, acc)       # chỉ các việc NV được tick ở tab NV Phòng 1
            seg = ctk.CTkSegmentedButton(seg_cell, values=[lab for g, lab in xl.GROUPS
                                                           if g in allowed or g == self.work[key]["primary"]], height=26, font=SMALL,
                                         command=lambda v, k=key: self.work[k].update(primary=from_label[v]))
            seg.set(label_of[self.work[key]["primary"]])
            seg.pack(side="left")
            for g in ("mail", "chat"):
                v = ctk.BooleanVar(value=g in self.work[key]["extras"])

                def _tog(k=key, gg=g, vv=v):
                    ex = [x for x in self.work[k]["extras"] if x != gg]
                    self.work[k]["extras"] = ex + ([gg] if vv.get() else [])
                c = ctk.CTkFrame(fr, width=70, height=28, fg_color="transparent")
                c.pack(side="left", padx=3)
                c.pack_propagate(False)
                can = g in allowed or v.get()
                cb = ctk.CTkCheckBox(c, text="", variable=v, width=24, checkbox_width=18, checkbox_height=18,
                                     command=_tog, state="normal" if can else "disabled")
                cb.pack(side="left", padx=(26, 0))
                if not can:
                    tip(cb, f"{acc} chưa được cấu hình làm {xl.GROUP_LABEL[g]} (tick ở tab NV Phòng 1 nếu cần).")

    def _refresh_work(self):
        if not self.draft:
            return
        self._sync_work(build_ui=True)
        self.log(f"[+] Đã cập nhật danh sách phân việc theo bảng nháp ({len(self.work)} dòng). Thay đổi trong tab này áp dụng "
                 "ngay, không cần lưu - bấm '🖼 Xuất ảnh T7-CN' để vẽ lại ảnh.")

    def _assign_extras(self, keep):
        """Chọn người kiêm Chat / Mail đủ số người cấu hình của từng ca (giữ việc chính trong 'keep')"""
        if not self.draft:
            return
        plan = getattr(self, "main_plan", None) or {}
        main = plan.get("shifts") if plan.get("sat") == self.draft["dates"]["sat"] else None
        self.work, warns = xl.assign_extras(self.cfg, self.draft, self._cells_from_ui(), keep, main=main)
        for w in warns:
            self.log(f"[!] {w}")

    def _reroll_extras(self):
        if not self.draft:
            return
        self._sync_work()
        self._assign_extras(self.work)
        self._sync_work(build_ui=True)
        self.log("[+] Đã chọn lại người kiêm Chat / Mail cho các ca Thứ 7 / CN.")

    def _reset_work(self):
        if not self.draft:
            return
        self._assign_extras({})
        self._sync_work(build_ui=True)
        self.log("[+] Đã lấy lại phân việc Thứ 7 / CN theo cấu hình NV và chọn lại người kiêm Chat / Mail.")

    def _tick_shift_staff(self, value):
        for cb in self.ed_staff_frame.winfo_children():
            if cb.winfo_ismapped():
                self.ed_staff_vars[cb.cget("text")].set(value)

    def _add_shift(self):
        self._commit_shift()
        sid = f"ca{int(datetime.datetime.now().timestamp() * 1000)}"
        self.cfg["shifts"].append({"id": sid, "name": "Ca mới", "days": "wd", "kind": "other", "ccs_row": "", "ccs_dist": "",
                                   "count": 1, "staff": [], "push": True, "chat_count": 0, "mail_count": 0})
        self._select_shift(sid)

    def _del_shift(self):
        if not self.cur_shift:
            return
        s = next(x for x in self.cfg["shifts"] if x["id"] == self.cur_shift)
        if not messagebox.askyesno("Xóa ca", f"Xóa ca '{s['name']}'?", parent=self):
            return
        self.cfg["shifts"] = [x for x in self.cfg["shifts"] if x["id"] != self.cur_shift]
        self.cur_shift = None
        self._render_shift_list()
        if self.cfg["shifts"]:
            self._select_shift(self.cfg["shifts"][0]["id"])

    def save_cfg(self):
        self._commit_shift()
        staff, leads = self._collect_staff()
        low = [s["acc"].lower() for s in staff]
        dup = sorted({a for a in low if low.count(a) > 1})
        if dup:
            messagebox.showerror("Trùng acc", "Acc bị khai 2 lần: " + ", ".join(dup), parent=self)
            return
        try:
            anc_date = datetime.datetime.strptime(self.e_anchor.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            messagebox.showerror("Mốc luân phiên", "Ngày mốc phải có dạng dd/mm/yyyy.", parent=self)
            return
        self.cfg["staff"], self.cfg["leads"] = staff, leads
        self.cfg["anchor"] = {"date": anc_date.isoformat(), "parity": PARITY_FROM_UI.get(self.seg_anchor.get(), "chan")}
        xl.save_cfg(self.cfg)
        self.cfg = xl.load_cfg()
        self.log(f"[+] Đã lưu cấu hình: {len(staff)} NV, {len(leads)} phụ trách, {len(self.cfg['shifts'])} ca trực.")
        for w in xl.hours_mismatch(self.cfg):
            self.log(f"[!] {w}")
        self._build_count_inputs()
        self._refresh_plan_info()

    def fetch_options(self):
        creds = self.ccs_creds()
        if not creds:
            return

        def _job():
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser, page = xl.open_ccs_session(p, creds[0], creds[1], self.log, self.stop_event)
                try:
                    return xl.fetch_options(page, self.log)
                finally:
                    browser.close()

        def _done(res):
            if not res:
                return
            rows, dist = res
            self._commit_shift()
            self.cfg["row_options"], self.cfg["dist_options"] = rows, dist
            self.ed_row.set_values(rows)
            self.ed_dist.set_values(dist)
            if self.cur_shift:
                self._select_shift(self.cur_shift)
            self.log("[+] Đã nạp danh sách ca từ CCS vào các ô chọn (bấm 💾 Lưu cấu hình để giữ lại).")
        self.run_bg(_job, _done, "Lấy danh sách ca từ CCS")

    # ==================== TAB XẾP LỊCH ====================
    def _build_plan_tab(self):
        t = self.tabs.tab("Xếp lịch")
        r1 = ctk.CTkFrame(t, fg_color="transparent")
        r1.pack(fill="x", padx=6, pady=(2, 4))
        tip(ctk.CTkLabel(r1, text="Tuần xếp lịch:", font=("Segoe UI", 12, "bold")),
            "Chọn tuần cần xếp. Tool xếp 3 phần:\n"
            "1. Thứ 7 của tuần này (nhóm Chẵn / Lẻ theo mốc luân phiên, đã tính đổi lịch);\n"
            "2. Chủ nhật của tuần này (xoay vòng);\n"
            "3. Ca trực Thứ 2 - Thứ 6 của tuần LIỀN SAU (trực sớm, Ca 4, ca lệch...; hành chính ngày thường không xếp).\n"
            "Vd chọn tuần 05/10 - 11/10: xếp T7 10/10, CN 11/10 và ca trực 12/10 - 16/10.\n\n"
            "QUY TRÌNH GỢI Ý: khai nghỉ phép / đổi lịch -> 🎲 Xếp tự động -> sửa ở bảng nháp / tab Kéo thả / tab Phân việc -> "
            "🖼 Xuất ảnh, 📋 Copy ảnh gửi NV -> ⬆ Nhập lên CCS -> ✔ Chốt lịch.").pack(
            side="left", anchor="n", pady=4)
        today = datetime.date.today()
        this_mon = today - datetime.timedelta(days=today.weekday())
        self.plan_weeks = {}
        for k in range(-4, 9):
            mon = this_mon + datetime.timedelta(weeks=k)
            label = (f"Tuần {mon.isocalendar()[1]} · {mon:%d/%m} – {mon + datetime.timedelta(days=6):%d/%m/%Y}"
                     + ("  (tuần này)" if k == 0 else ""))
            self.plan_weeks[label] = mon
        self.cb_plan_week = tip(ctk.CTkComboBox(r1, values=list(self.plan_weeks), width=270, height=30, font=SMALL, state="readonly",
                                                command=lambda _v: self._on_week_change()),
                                "Tuần cần xếp (mặc định tuần này). Đổi tuần thì thông tin bên cạnh, ô ngày nghỉ và danh sách đổi lịch cập nhật theo.")
        self.cb_plan_week.set(next(lab for lab, m in self.plan_weeks.items() if m == this_mon))
        self.cb_plan_week.pack(side="left", padx=8, anchor="n", pady=2)
        # Thông tin tuần đang xếp: mỗi mục 1 dòng cho dễ đọc
        info = ctk.CTkFrame(r1, fg_color="#1E293B")
        info.pack(side="left", padx=10, fill="x", expand=True)
        self.lbl_sat = tip(ctk.CTkLabel(info, text="", font=SMALL, anchor="w", justify="left"),
                           "Nhóm đi làm Thứ 7 theo mốc luân phiên (tab NV Phòng 1 > Mốc luân phiên Thứ 7).\n"
                           "• Số người = NV tick nhóm đó, đã cộng / trừ theo các khai báo đổi lịch (tuần này + trả lượt tuần trước).\n"
                           "• Phụ trách cũng luân phiên Chẵn / Lẻ và tính đổi lịch tương tự; phụ trách không được xếp ca.\n"
                           "Thấy sai nhóm thì sửa mốc luân phiên ở tab NV Phòng 1 rồi Lưu.")
        self.lbl_sat.grid(row=0, column=0, sticky="w", padx=10, pady=(4, 0))
        self.lbl_sun = tip(ctk.CTkLabel(info, text="", font=SMALL, anchor="w", justify="left"),
                           "Chủ nhật cùng tuần: xếp XOAY VÒNG theo thứ tự danh sách NV của từng ca Chủ nhật (tab Ca trực).\n"
                           "Cần tick 'Đọc lịch CCS' để tool biết Chủ nhật tuần trước ai làm (người đó nhường người kế tiếp); "
                           "không đọc thì xếp từ đầu danh sách (có cảnh báo).")
        self.lbl_sun.grid(row=1, column=0, sticky="w", padx=10)
        self.lbl_wd = tip(ctk.CTkLabel(info, text="", font=SMALL, anchor="w", justify="left"),
                          "Thứ 2 - Thứ 6 của tuần LIỀN SAU: các ca trực ngày thường (trực sớm, Ca 4, ca lệch...), hành chính "
                          "không xếp.\nMỗi ngày chọn ngẫu nhiên trong danh sách NV của ca; ngày lễ (theo danh sách ngày lễ của "
                          "task 2.2) bỏ qua, có cảnh báo trong log.")
        self.lbl_wd.grid(row=2, column=0, sticky="w", padx=10, pady=(0, 4))

        bold = ("Segoe UI", 11, "bold")
        r2 = ctk.CTkFrame(t, fg_color="transparent")
        r2.pack(fill="x", padx=6)
        # ---- Nghỉ phép: chọn ngày + NV ----
        lf = ctk.CTkFrame(r2, fg_color="#1E293B")
        lf.pack(side="left", fill="both", expand=True, padx=(0, 6))
        lh = ctk.CTkFrame(lf, fg_color="transparent")
        lh.pack(fill="x", padx=6, pady=(4, 2))
        tip(ctk.CTkLabel(lh, text="Nghỉ phép:", font=bold),
            "Khai người nghỉ phép / bận TRƯỚC khi bấm Xếp tự động: người nghỉ ngày nào thì không được xếp vào ca nào của "
            "ngày đó (kể cả hành chính sáng Thứ 7 - họ sẽ nằm ở cột 'Nhóm đi làm chưa có ca' bên tab Kéo thả).\n"
            "• Danh sách lưu lại luôn (không cần Lưu cấu hình), hiện các ngày từ 2 tuần trước trở đi.\n"
            "• Chữ vàng = ngày thuộc tuần đang xếp; chữ xám = ngày khác.\n"
            "• Bấm ✖ để xóa. Khai sau khi đã xếp thì bấm Xếp tự động lại (hoặc sửa tay).\n"
            "Nghỉ CẢ Thứ 7 theo kiểu đổi lượt với người nhóm kia thì dùng 'Đổi lịch Thứ 7' bên phải thay vì ở đây.").pack(side="left")
        self.cb_leave_day = tip(ctk.CTkComboBox(lh, values=[""], width=130, height=28, font=SMALL, state="readonly"),
                                "Ngày nghỉ - chỉ có các ngày đang xếp: Thứ 7, Chủ nhật của tuần đang chọn và Thứ 2 - 6 tuần sau.")
        self.cb_leave_day.pack(side="left", padx=6)
        self.cb_leave_acc = tip(ctk.CTkComboBox(lh, values=[""], width=140, height=28, font=SMALL),
                                "NV nghỉ: chọn trong danh sách (NV Phòng 1 + acc ngoài danh sách đã thêm vào các ca) hoặc gõ acc.")
        self.cb_leave_acc.pack(side="left")
        tip(ctk.CTkButton(lh, text="＋ Thêm", width=70, height=28, fg_color="#334155", command=self._add_leave),
            "Thêm (ngày, NV) vào danh sách nghỉ bên dưới, lưu lại luôn.\n"
            "Bản nháp đang có KHÔNG tự đổi - bấm '🎲 Xếp tự động' lần nữa để xếp lại theo danh sách mới.").pack(side="left", padx=6)
        self.leave_list = ctk.CTkScrollableFrame(lf, height=80, fg_color="#0F172A")
        self.leave_list.pack(fill="x", padx=6, pady=(0, 6))
        # ---- Đổi lịch Thứ 7: chọn tuần + người nghỉ + người làm thay, có lịch sử ----
        sf = ctk.CTkFrame(r2, fg_color="#1E293B")
        sf.pack(side="left", fill="both", expand=True)
        sh = ctk.CTkFrame(sf, fg_color="transparent")
        sh.pack(fill="x", padx=6, pady=(4, 2))
        tip(ctk.CTkLabel(sh, text="Đổi lịch Thứ 7:", font=bold),
            "Dùng khi 2 người ĐỔI LƯỢT đi làm Thứ 7 cho nhau (khác nghỉ phép: có người nhóm kia đi làm thay).\n"
            "Cách khai: chọn tuần -> NV hay Phụ trách -> người đến lượt tuần đó (nghỉ) -> người nhóm kia (làm thay) -> ＋ Thêm.\n"
            "• Tuần LIỀN SAU tool tự trả lượt: người làm thay được nghỉ, người đã nghỉ đi làm lại - không cần khai thêm.\n"
            "• Khai được cả tuần đã qua (vd tuần trước đã đổi thì tuần này tool tự trả lượt).\n"
            "• Lịch sử lưu lại bên dưới (lưu luôn, không cần Lưu cấu hình); chữ vàng = ảnh hưởng tới Thứ 7 đang xếp; ✖ để xóa.\n"
            "Ảnh gửi NV sẽ ghi 'thay X' cạnh tên người làm thay.").pack(side="left")
        self.cb_sw_week = tip(ctk.CTkComboBox(sh, values=[""], width=210, height=28, font=SMALL, state="readonly",
                                              command=lambda _v: self._update_swap_choices()),
                              "Tuần xảy ra đổi lịch (8 tuần trước tới 4 tuần sau tuần đang xếp). Khai báo cả tuần đã qua được, "
                              "vd tuần 40 đã đổi thì tuần 41 tool tự trả lượt.")
        self.cb_sw_week.pack(side="left", padx=6)
        self.seg_sw_kind = tip(ctk.CTkSegmentedButton(sh, values=["NV", "Phụ trách"], height=28, font=SMALL,
                                                      command=lambda _v: self._update_swap_choices()),
                               "Đổi lịch giữa 2 NV, hay giữa 2 người phụ trách (danh sách 2 ô bên cạnh đổi theo).")
        self.seg_sw_kind.set("NV")
        self.seg_sw_kind.pack(side="left")
        self.cb_sw_off = tip(ctk.CTkComboBox(sh, values=[""], width=120, height=28, font=SMALL, state="readonly"),
                             "Người ĐẾN LƯỢT đi làm tuần đó nhưng nghỉ - chỉ hiện người thuộc nhóm (Chẵn / Lẻ) của tuần đã "
                             "chọn. Không thấy tên thì kiểm tra cột 'Đi làm Thứ 7' ở tab NV Phòng 1 (nhớ Lưu).")
        self.cb_sw_off.pack(side="left", padx=(6, 2))
        ctk.CTkLabel(sh, text="nghỉ →", font=SMALL).pack(side="left")
        self.cb_sw_on = tip(ctk.CTkComboBox(sh, values=[""], width=120, height=28, font=SMALL, state="readonly"),
                            "Người thuộc nhóm KIA đi làm thay tuần này (tuần liền sau - vốn là lượt của họ - họ được nghỉ, "
                            "người đã nghỉ đi làm lại để trả lượt).")
        self.cb_sw_on.pack(side="left", padx=(2, 2))
        ctk.CTkLabel(sh, text="làm thay", font=SMALL).pack(side="left")
        tip(ctk.CTkButton(sh, text="＋ Thêm", width=70, height=28, fg_color="#334155", command=self._add_swap),
            "Lưu khai báo đổi lịch vào lịch sử bên dưới (tuần sau tự trả lượt).").pack(side="left", padx=6)
        self.swap_list = ctk.CTkScrollableFrame(sf, height=80, fg_color="#0F172A")
        self.swap_list.pack(fill="x", padx=6, pady=(0, 6))
        self.leave = xl.load_leave()
        self.week_opts, self.leave_day_opts = {}, {}

        self.count_frame = ctk.CTkFrame(t, fg_color="#1E293B")
        self.count_frame.pack(fill="x", padx=6, pady=4)
        self.count_entries = {}
        self._build_count_inputs()

        r4 = ctk.CTkFrame(t, fg_color="transparent")
        r4.pack(fill="x", padx=6, pady=2)
        self.var_hist = ctk.BooleanVar(value=True)
        tip(ctk.CTkCheckBox(r4, text="Đọc lịch CCS", variable=self.var_hist, font=SMALL),
            "Tick = khi bấm Xếp tự động, tool đăng nhập CCS đọc trang 'Lịch làm việc' các tuần trước (chỉ đọc, không ghi) để:\n"
            "• xoay vòng Chủ nhật (người làm Chủ nhật tuần trước nhường người kế tiếp);\n"
            "• cân đối Thứ 7: ai làm ca Thứ 7 ít hơn gần đây thì dễ được chọn hơn (ca không nhập CCS thì dựa vào các lần ✔ Chốt lịch);\n"
            "• số liệu cho tab Thống kê.\n"
            "Bỏ tick = xếp nhanh không cần mạng / CCS nhưng Chủ nhật xếp từ đầu danh sách.").pack(side="left")
        self.e_weeks = tip(ctk.CTkEntry(r4, width=40, height=26, font=SMALL),
                           "Số tuần trước cần đọc từ CCS (mặc định 4). Cũng là khoảng thời gian dùng để cân đối Thứ 7. "
                           "Càng nhiều thì cân đối / thống kê dài hơn nhưng chạy lâu hơn (mỗi tuần mở 1 trang CCS).")
        self.e_weeks.insert(0, "4")
        self.e_weeks.pack(side="left", padx=4)
        ctk.CTkLabel(r4, text="tuần trước", font=SMALL).pack(side="left")
        self.var_boost = ctk.BooleanVar(value=False)
        tip(ctk.CTkCheckBox(r4, text="Tăng cường cả bộ phận", variable=self.var_boost, font=SMALL),
            "Tick khi Thứ 7 này tải cao, cần cả phòng đi làm (nút 📊 Đề xuất số người sẽ gợi ý khi nhóm tuần này không đủ người).\n"
            "Khi bấm Xếp tự động:\n"
            "• Nhóm đi làm tuần này: xếp Trực sớm, Ca 4 như thường; TẤT CẢ người còn lại vào ca Chiều (làm cả ngày) - nhập CCS. "
            "Người trực sớm mặc định không làm chiều (cần thì tự thêm ở tab Kéo thả).\n"
            "• Nhóm NGHỈ tuần này: đi làm buổi sáng (vào ca hành chính sáng, KHÔNG nhập CCS), nhãn 'tăng cường' trên ảnh. "
            "Ai xin không tăng cường thì bấm ✖ bỏ ra ở tab Kéo thả; phân Nghe / Gọi như thường.\n"
            "• Phụ trách: không xếp.\n"
            "Chỉ áp dụng cho lần xếp này (không lưu).").pack(side="left", padx=(14, 0))
        r5 = ctk.CTkFrame(t, fg_color="transparent")       # hàng nút thao tác (riêng 1 hàng cho đủ chỗ)
        r5.pack(fill="x", padx=6, pady=(2, 2))
        for text, cmd, color, tp in (
                ("🎲 Xếp tự động", self.do_schedule, "#2563EB",
                 "Tạo bản nháp mới cho tuần đang chọn theo cấu hình + nghỉ phép + đổi lịch + số người lần này:\n"
                 "• Thứ 7: xếp đủ Trực sớm -> Ca 4 / Tối -> Chiều trước (ngẫu nhiên có cân đối), còn lại làm hành chính sáng; "
                 "thiếu thì lấy thêm người Chiều làm cả ngày.\n"
                 "• Chủ nhật: xoay vòng. Thứ 2-6 tuần sau: ngẫu nhiên.\n"
                 "• Phân việc T7-CN: việc chính theo cấu hình NV, chọn ngẫu nhiên người kiêm Chat / Mail.\n"
                 "Cảnh báo (thiếu người, ngày lễ...) hiện màu vàng trong log.\n"
                 "⚠ Bấm lại = xếp lại TỪ ĐẦU, mất hết phần đã sửa tay / kéo thả / phân việc."),
                ("📂 Mở lịch đã chốt", lambda: self.do_load_done(auto=False), "#334155",
                 "Nạp lại lịch đã ✔ Chốt của tuần đang chọn (bảng nháp + kéo thả + phân việc Nghe / Gọi / + Chat / + Mail) để "
                 "sửa tiếp, xuất lại ảnh hoặc nhập CCS - không phải xếp lại từ đầu.\n"
                 "• Mở cửa sổ xếp lịch / đổi tuần: tuần đó đã chốt thì tool tự nạp (khi chưa có bảng nháp nào).\n"
                 "• Bảng đang mở giống hệt lịch đã chốt -> chỉ báo 'đang mở sẵn', không nạp lại; khác (đã sửa mà chưa "
                 "chốt) -> hỏi trước khi thay.\n"
                 "• Nhóm đi làm, phụ trách, nhãn đổi lịch tính lại theo cấu hình + đổi lịch hiện tại.\n"
                 "• Lịch chốt trước bản tool này chỉ có việc chính, phần kiêm + Chat / + Mail chọn lại."),
                ("🖼 Xuất ảnh T7-CN", self.do_image, "#334155",
                 "Vẽ ảnh lịch Thứ 7 - Chủ nhật (không gồm Thứ 2-6) để gửi NV, lấy từ:\n"
                 "• bảng nháp hiện tại (đã sửa tay / kéo thả);\n"
                 "• phân việc ở tab Kéo thả / Phân việc (dòng Nghe / Gọi đi..., nhãn '+ chat' / '+ mail').\n"
                 "Còn người trùng ca thì hỏi lại trước. Mỗi lần xuất ra 1 file mới (tên kèm giờ) và tự mở ảnh. "
                 "Sửa xong bấm lại để vẽ lại."),
                ("📋 Copy ảnh", self.do_copy_image, "#334155",
                 "Copy ảnh VỪA XUẤT (lần bấm 🖼 gần nhất) vào bộ nhớ tạm, sang Vala / Zalo bấm Ctrl+V để dán. "
                 "Sửa lịch sau khi xuất thì phải xuất lại rồi mới copy."),
                ("📄 Xuất Excel", self.do_excel, "#334155",
                 "Lưu toàn bộ bảng nháp (Thứ 7, Chủ nhật, Thứ 2-6 tuần sau) ra file Excel để lưu trữ / đối chiếu. "
                 "File đang mở trong Excel thì không ghi đè được - đóng file rồi bấm lại."),
                ("✔ Chốt lịch", self.do_finalize, "#047857",
                 "Bấm SAU CÙNG khi lịch đã xong: lưu bản nháp hiện tại (đã sửa tay) làm lịch đã chốt.\n"
                 "• Các lần xếp sau dựa vào đây + lịch CCS để cân đối: ai làm ca Thứ 7 ít hơn gần đây thì dễ được chọn hơn - "
                 "đặc biệt cần cho các ca KHÔNG nhập CCS như hành chính sáng (tool không đọc được từ CCS).\n"
                 "• Chốt lại nhiều lần thì lấy lần sau cùng. Không ghi gì lên CCS."),
                ("⬆ Nhập lên CCS", self.do_push, "#B45309",
                 "Nhập các ca trong bảng nháp lên CCS 'Tạo lịch làm việc' (có hỏi lại, xem trước danh sách ô sẽ nhập).\n"
                 "• Chỉ THÊM người, KHÔNG xóa người đã có; người đã có sẵn trong ô thì bỏ qua.\n"
                 "• Bỏ qua: ca không tick 'Nhập ca này lên CCS' (vd hành chính sáng), ca chưa chọn dòng CCS / ca bộ chia việc, "
                 "ca Chiều Thứ 7 của người làm cả ngày mà buổi sáng làm Gọi đi (nhãn 'PT xếp ca chiều').\n"
                 "• Mỗi ô: chọn NV + 'Ca làm việc cho bộ chia việc' rồi Ghi lại; log ghi từng bước kèm số giây.\n"
                 "• NV / ô nào lỗi: ghi log, làm tiếp các NV / ô khác; cuối cùng liệt kê 'DANH SÁCH CẦN KIỂM TRA TAY'.\n"
                 "• Chrome / trang CCS bị sập: tự mở lại, đăng nhập lại rồi làm tiếp.\n"
                 "• Xong: đọc lại bảng CCS từng tuần để xác nhận các ô vừa ghi đã có đủ NV.\n"
                 "Ghi xong tool tự bấm 'Gửi thông báo tới Acs' từng tuần (chờ + thử lại); không được thì báo để bấm tay."),
                ("⏹ Dừng", lambda: self.stop_event.set(), "#7F1D1D",
                 "Dừng thao tác đang chạy với CCS (đọc lịch / nhập lịch / lấy danh sách ca) sau bước hiện tại. "
                 "Các ô đã ghi trước đó vẫn giữ trên CCS.")):
            tip(ctk.CTkButton(r5, text=text, width=130, height=30, fg_color=color, command=cmd), tp).pack(side="left", padx=4)

        # Khung chứa bảng lịch tuần. KHÔNG còn là vùng cuộn: _render_draft tự dựng 4 vùng cuộn đồng bộ (ghim hàng ngày + cột Ca)
        self.grid_frame = ctk.CTkFrame(t, fg_color="#0F172A")
        self.grid_frame.pack(fill="both", expand=True, padx=6, pady=4)
        ctk.CTkLabel(self.grid_frame, text="Bấm '🎲 Xếp tự động' để tạo bản nháp. Mỗi ô ghi mỗi NV 1 dòng, sửa tay được.",
                     font=SMALL, text_color="#94A3B8").pack(pady=20)

    def _build_count_inputs(self):
        for w in self.count_frame.winfo_children():
            w.destroy()
        self.count_entries = {}
        tip(ctk.CTkButton(self.count_frame, text="📊 Đề xuất số người", width=150, height=26, fg_color="#0E7490",
                          hover_color="#0891B2", command=self.do_suggest),
            "Đề xuất số NV Nghe / NV Gọi cho Thứ 7 đang xếp (mục tiêu tỷ lệ đáp ứng ≥ 95%), chỉ đọc, không ghi gì:\n"
            "1. Số cuộc cần nghe (ĐƯ + CĐƯ) từng buổi = trung bình 3 Thứ 7 NGÀY THƯỜNG gần nhất - đếm từ MySQL đúng như task 2.1 "
            "(cần mật khẩu MySQL ở card 2.1 của tool chính).\n"
            "2. Thứ 7 tải cao (hạn kê khai tháng / quý / quyết toán năm rơi trong 4 ngày sau Thứ 7, hoặc 3 ngày cuối tháng): nhân "
            "mức tăng học từ các Thứ 7 CÙNG LOẠI trong 1 năm qua. Dưới 2 lần cùng loại -> ghi 'chưa xác định được', không đoán.\n"
            "3. Năng lực 1 NV = số cuộc / NV Nghe (lấy NV từ Google Sheet 2.1) của các Thứ 7 gần nhất vẫn đạt ≥ 95%.\n"
            "4. NV Gọi: như các tuần trước (sáng 1-2), tải cao -> sáng 3.\n"
            "5. Chat / Mail: số người cần theo 'Số người kiêm Chat / Mail' của ca sáng / ca Chiều (tab Ca trực, mặc định sáng "
            "1 chat + 1 mail, chiều 1 chat). Nhóm đi làm còn dư người sau khi đủ Nghe + Gọi -> đề xuất người làm CHÍNH Chat / "
            "Mail; không dư -> người Nghe / Gọi kiêm thêm.\n"
            "Hiện báo cáo chi tiết từng tuần làm căn cứ; bấm 'Áp dụng' để điền vào các ô số người bên dưới.\n"
            "Lần đầu đếm MySQL 1 năm hơi lâu (vài phút), các lần sau dùng lại số đã đếm.").grid(
            row=1, column=0, padx=6, pady=(0, 4), sticky="w")
        tip(ctk.CTkLabel(self.count_frame, text="Số người lần này:", font=("Segoe UI", 11, "bold")),
            "Số người mỗi ngày của từng ca CHO LẦN XẾP NÀY. Mặc định lấy từ tab Ca trực ('Số người mặc định'); sửa ở đây "
            "không đổi cấu hình, mở lại tool hoặc Lưu cấu hình sẽ về mặc định.\n"
            "• 0 = không xếp ca đó lần này.\n"
            "• Sửa xong bấm '🎲 Xếp tự động' để áp dụng.\n"
            "• Tiêu đề cột ở tab Kéo thả ghi (đang có / cần) theo các số này.").grid(row=0, column=0, padx=6, pady=4, sticky="w")
        for i, s in enumerate(x for x in self.cfg["shifts"] if x["days"] != "hol"):     # ca lễ: số người theo file kế hoạch
            f = ctk.CTkFrame(self.count_frame, fg_color="transparent")
            f.grid(row=i // 4, column=1 + i % 4, padx=6, pady=2, sticky="w")
            ctk.CTkLabel(f, text=f"{xl.DAY_LABEL[s['days']]} · {s['name']}", font=SMALL, width=240, anchor="w").pack(side="left")
            e = tip(ctk.CTkEntry(f, width=40, height=24, font=SMALL),
                    (f"Số người TỐI THIỂU cho buổi sáng Thứ 7 (người trực sớm cũng tính): tool đưa TẤT CẢ người đi làm còn lại "
                     f"vào hành chính sáng; chưa đủ số này thì lấy thêm người ca Chiều làm cả ngày, vẫn thiếu thì cảnh báo. "
                     f"Mặc định {s['count']} (tab Ca trực)." if s["id"] == xl.SAT_AM_ID else
                     f"Số người ca '{s['name']}' mỗi ngày cho lần xếp này (0 = không xếp). Mặc định {s['count']} (tab Ca trực)."))
            e.insert(0, str(s["count"]))
            e.pack(side="left")
            self.count_entries[s["id"]] = e

    def _base_date(self):
        return self.plan_weeks.get(self.cb_plan_week.get())

    def _on_week_change(self):
        self._refresh_plan_info()
        base = self._base_date()
        if not base:
            return
        if self.draft is None:
            self.do_load_done(auto=True)
        elif self.draft["dates"]["sat"] != xl.plan_dates(base)["sat"] and xl.load_finalized(self.cfg, base):
            self.log("[i] Tuần vừa chọn đã có lịch chốt - bấm '📂 Mở lịch đã chốt' để nạp (bảng nháp đang mở là của tuần khác).")

    def _same_as_finalized(self, res) -> bool:
        """Bảng đang mở có giống hệt lịch đã chốt không (cùng tuần, cùng người từng ô, cùng phân việc, cùng tăng cường)"""
        fin, fin_work, _at = res
        if self.draft["dates"]["sat"] != fin["dates"]["sat"] or bool(self.draft.get("boost")) != bool(fin.get("boost")):
            return False
        cur_cells = self._cells_from_ui()

        def _norm_cells(cells):
            return {k: sorted(a.lower() for a in v) for k, v in cells.items() if v}
        if _norm_cells(cur_cells) != _norm_cells(fin["cells"]):
            return False
        self._sync_work()

        def _norm_work(work, cells):
            out = {}
            for acc, d_iso, sid in xl.weekend_entries(fin, cells):
                k = xl.work_key(acc, d_iso, sid)
                w = work.get(k) or {"primary": xl.config_primary(self.cfg, acc), "extras": []}
                out[k] = (w["primary"], tuple(sorted(w["extras"])))
            return out
        return _norm_work(self.work, cur_cells) == _norm_work(fin_work, fin["cells"])

    def do_load_done(self, auto=False):
        """Nạp lại lịch đã chốt của tuần đang chọn vào bảng nháp / kéo thả / phân việc"""
        base = self._base_date()
        if not base:
            return
        res = xl.load_finalized(self.cfg, base)
        if not res:
            if not auto:
                messagebox.showinfo("Chưa có lịch chốt", "Tuần đang chọn chưa có lịch nào được ✔ Chốt.", parent=self)
            return
        if self.draft is not None and not auto and self._same_as_finalized(res):
            self.log("[i] Lịch đã chốt đang mở sẵn (bảng hiện tại giống hệt lịch đã chốt) - không cần nạp lại.")
            return
        if self.draft is not None and not auto and not messagebox.askyesno(
                "Mở lịch đã chốt", "Thay bảng nháp đang mở bằng lịch đã chốt của tuần này?\n"
                                   "(phần đang sửa mà chưa Chốt sẽ mất)", parent=self):
            return
        self.draft, work, at = res
        self.work = work
        self.var_boost.set(bool(self.draft.get("boost")))
        self._render_draft()
        self._sync_work()               # người chưa có phân việc (lịch chốt bản cũ) -> theo cấu hình
        self._render_board()
        self.log(f"[+] Đã mở lịch đã chốt{(' lúc ' + at) if at else ''}: Thứ 7 {self.draft['dates']['sat']:%d/%m} + CN + "
                 "Thứ 2-6 tuần sau. Sửa tiếp / xuất ảnh / nhập CCS; sửa xong nhớ ✔ Chốt lại.")

    def _refresh_plan_info(self):
        base = self._base_date()
        if not base:
            return
        d = xl.plan_dates(base)
        swaps = xl.load_swaps()
        lead, lead_note = xl.sat_lead(self.cfg, swaps, d["sat"])
        group, _notes = xl.sat_group(self.cfg, swaps, d["sat"])
        self.lbl_sat.configure(text=f"📅 Thứ 7 {d['sat']:%d/%m/%Y}   ·   Nhóm đi làm: {xl.PARITY_LABEL[xl.parity_of(d['sat'], self.cfg)]} "
                                    f"({len(group)} người)   ·   Phụ trách: {lead or '? (chưa cấu hình)'}"
                                    + (f" ({lead_note.replace('thay', 'làm thay')})" if lead_note else ""))
        self.lbl_sun.configure(text=f"📅 Chủ nhật {d['sun']:%d/%m/%Y}")
        self.lbl_wd.configure(text=f"📅 Ca trực tuần sau: Thứ 2 {d['wd'][0]:%d/%m} → Thứ 6 {d['wd'][-1]:%d/%m/%Y}")
        # Ô chọn ngày nghỉ = các ngày đang xếp; ô chọn NV = NV Phòng 1 + acc ngoài danh sách của các ca
        self.leave_day_opts = {xl.fmt_day(x): x.isoformat() for x in d["all"]}
        today = datetime.date.today()
        for x in (getattr(self, "hol_plan", None) or {}).get("days", []):       # + các ngày của đợt lễ sắp tới
            dd = datetime.date.fromisoformat(x["date"])
            if dd >= today:
                self.leave_day_opts.setdefault(f"{xl.fmt_day(dd)}/{dd.year} (lễ)", x["date"])
        self.cb_leave_day.configure(values=list(self.leave_day_opts))
        if self.cb_leave_day.get() not in self.leave_day_opts:
            self.cb_leave_day.set(next(iter(self.leave_day_opts)))
        accs = [s["acc"] for s in self.cfg["staff"]]
        accs += sorted({a for s in self.cfg["shifts"] for a in s["staff"] if a.lower() not in (x.lower() for x in accs)})
        self.cb_leave_acc.configure(values=accs or [""])
        # Ô chọn tuần đổi lịch: 8 tuần trước -> 4 tuần sau tuần đang xếp
        self.week_opts = {}
        for k in range(-8, 5):
            sat = d["sat"] + datetime.timedelta(weeks=k)
            self.week_opts[f"Tuần {sat.isocalendar()[1]} · T7 {sat:%d/%m/%Y} · {xl.PARITY_LABEL[xl.parity_of(sat, self.cfg)]}"] = xl.week_key(sat)
        cur_label = next(lab for lab, key in self.week_opts.items() if key == xl.week_key(d["sat"]))
        self.cb_sw_week.configure(values=list(self.week_opts))
        if self.cb_sw_week.get() not in self.week_opts:
            self.cb_sw_week.set(cur_label)
        self._update_swap_choices()
        self._render_swaps()
        self._render_leave()

    def _update_swap_choices(self):
        key = self.week_opts.get(self.cb_sw_week.get())
        if not key:
            return
        par = xl.parity_of(xl.sat_of_week(key), self.cfg)
        pool = self.cfg["leads"] if self.seg_sw_kind.get() == "Phụ trách" else self.cfg["staff"]
        off = [x["acc"] for x in pool if x["parity"] == par]
        on = [x["acc"] for x in pool if x["parity"] and x["parity"] != par]
        for cb, vals in ((self.cb_sw_off, off), (self.cb_sw_on, on)):
            cb.configure(values=vals or [""])
            if cb.get() not in vals:
                cb.set(vals[0] if vals else "")

    def _add_swap(self):
        key = self.week_opts.get(self.cb_sw_week.get())
        off, on = self.cb_sw_off.get().strip(), self.cb_sw_on.get().strip()
        kind = "lead" if self.seg_sw_kind.get() == "Phụ trách" else "staff"
        if not key or not off or not on:
            messagebox.showerror("Đổi lịch", "Chọn đủ tuần, người nghỉ và người làm thay (nhớ tick Chẵn/Lẻ ở tab NV Phòng 1 rồi Lưu).",
                                 parent=self)
            return
        swaps = xl.load_swaps()
        if any(x["week"] == key and x.get("kind", "staff") == kind and x["off"].lower() == off.lower() for x in swaps):
            messagebox.showerror("Đổi lịch", f"{off} đã có khai báo đổi lịch trong tuần này (xóa dòng cũ nếu muốn sửa).", parent=self)
            return
        if any(x["week"] == key and x.get("kind", "staff") == kind and x["on"].lower() == on.lower() for x in swaps):
            messagebox.showerror("Đổi lịch", f"{on} đã làm thay cho người khác trong tuần này.", parent=self)
            return
        swaps.append({"week": key, "kind": kind, "off": off, "on": on})
        xl.save_swaps(swaps)
        self.log(f"[+] Đã lưu đổi lịch tuần {key[-2:]}: {'phụ trách ' if kind == 'lead' else ''}{off} nghỉ -> {on} làm thay "
                 "(tuần sau tự trả lượt).")
        self._refresh_plan_info()

    def _render_swaps(self):
        for w in self.swap_list.winfo_children():
            w.destroy()
        base = self._base_date()
        cur = xl.week_key(xl.plan_dates(base)["sat"]) if base else ""
        prev = xl.week_key(xl.plan_dates(base)["sat"] - datetime.timedelta(days=7)) if base else ""
        swaps = sorted(xl.load_swaps(), key=lambda x: x["week"], reverse=True)
        if not swaps:
            ctk.CTkLabel(self.swap_list, text="Chưa có lịch sử đổi lịch.", font=SMALL, text_color="#94A3B8").pack(anchor="w")
        for x in swaps:
            sat = xl.sat_of_week(x["week"])
            who = "PT " if x.get("kind") == "lead" else ""
            text = (f"Tuần {sat.isocalendar()[1]} (T7 {sat:%d/%m}): {who}{x['off']} nghỉ → {x['on']} làm thay  ·  "
                    f"Tuần {(sat + datetime.timedelta(days=7)).isocalendar()[1]} (T7 {sat + datetime.timedelta(days=7):%d/%m}) "
                    f"tự trả: {x['on']} nghỉ → {x['off']} làm thay")
            color = "#FCD34D" if x["week"] in (cur, prev) else "#E2E8F0"      # vàng = ảnh hưởng Thứ 7 đang xếp
            row = ctk.CTkFrame(self.swap_list, fg_color="transparent")
            row.pack(fill="x", pady=1)
            tip(ctk.CTkButton(row, text="✖", width=24, height=22, fg_color="#7F1D1D", hover_color="#DC2626",
                              command=lambda item=x: self._del_swap(item)),
                "Xóa khai báo đổi lịch này (tuần sau cũng không tự trả lượt nữa).").pack(side="left", padx=(0, 6))
            ctk.CTkLabel(row, text=text, font=SMALL, text_color=color, anchor="w").pack(side="left")

    def _del_swap(self, item):
        if not messagebox.askyesno("Xóa", "Xóa khai báo đổi lịch này? (tuần sau cũng sẽ không tự trả lượt nữa)", parent=self):
            return
        xl.save_swaps([x for x in xl.load_swaps() if x != item])
        self._refresh_plan_info()

    def _add_leave(self):
        d_iso = self.leave_day_opts.get(self.cb_leave_day.get())
        acc = self.cb_leave_acc.get().strip()
        if not d_iso or not acc:
            messagebox.showerror("Nghỉ phép", "Chọn ngày và NV.", parent=self)
            return
        lst = self.leave.setdefault(d_iso, [])
        if acc.lower() not in (a.lower() for a in lst):
            lst.append(acc)
        xl.save_leave(self.leave)
        self._render_leave()

    def _render_leave(self):
        for w in self.leave_list.winfo_children():
            w.destroy()
        base = self._base_date()
        days = {x.isoformat() for x in xl.plan_dates(base)["all"]} if base else set()
        items = [(k, a) for k in sorted(self.leave) for a in self.leave[k]
                 if k >= (datetime.date.today() - datetime.timedelta(days=14)).isoformat()]
        if not items:
            ctk.CTkLabel(self.leave_list, text="Chưa có ai nghỉ.", font=SMALL, text_color="#94A3B8").pack(anchor="w")
        for k, a in items:
            dd = datetime.date.fromisoformat(k)
            row = ctk.CTkFrame(self.leave_list, fg_color="transparent")
            row.pack(fill="x", pady=1)
            tip(ctk.CTkButton(row, text="✖", width=24, height=22, fg_color="#7F1D1D", hover_color="#DC2626",
                              command=lambda kk=k, aa=a: self._del_leave(kk, aa)),
                "Xóa ngày nghỉ này.").pack(side="left", padx=(0, 6))
            ctk.CTkLabel(row, text=f"{xl.fmt_day(dd)}/{dd.year}: {a}", font=SMALL, anchor="w",
                         text_color="#FCD34D" if k in days else "#94A3B8").pack(side="left")

    def _del_leave(self, k, a):
        self.leave[k] = [x for x in self.leave.get(k, []) if x != a]
        xl.save_leave(self.leave)
        self._render_leave()

    def do_schedule(self):
        base = self._base_date()
        if not base:
            messagebox.showerror("Ngày", "Ngày phải có dạng dd/mm/yyyy.", parent=self)
            return
        self._commit_shift()
        d = xl.plan_dates(base)
        leave = {x.isoformat(): {a.lower() for a in self.leave.get(x.isoformat(), [])} for x in d["all"]}
        counts, errs = {}, []
        for sid, e in self.count_entries.items():
            try:
                counts[sid] = max(0, int(e.get().strip() or 0))
            except ValueError:
                errs.append(f"Số người ca '{sid}' phải là số")
        if errs:
            messagebox.showerror("Chưa đúng", "\n".join(errs), parent=self)
            return
        swaps = xl.load_swaps()
        try:
            weeks = max(1, int(self.e_weeks.get().strip() or 4))
        except ValueError:
            weeks = 4
        want_hist = self.var_hist.get()
        boost = bool(self.var_boost.get())
        creds = self.ccs_creds() if want_hist else None
        if want_hist and not creds:
            return

        def _job():
            hist = None
            if want_hist:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as p:
                    browser, page = xl.open_ccs_session(p, creds[0], creds[1], self.log, self.stop_event)
                    try:
                        hist = xl.read_history(page, base, weeks, self.log, self.stop_event)
                    finally:
                        browser.close()
            return hist, xl.schedule(self.cfg, swaps, base, leave, counts, hist, done=xl.load_done(), weeks=weeks, boost=boost)

        def _done(res):
            if not res:
                return
            self.history, self.draft = res
            self.work = {}                  # xếp lại -> phân việc lấy lại theo cấu hình
            for w in self.draft["warnings"] + xl.hours_mismatch(self.cfg):
                self.log(f"[!] {w}")
            self.log(f"[+] Đã xếp nháp: Thứ 7 {self.draft['dates']['sat']:%d/%m} ({xl.PARITY_LABEL[self.draft['parity']]}, "
                     f"{len(self.draft['group'])} người đi làm, phụ trách {self.draft['lead'] or '?'}) + CN + Thứ 2-6 tuần sau. "
                     "Sửa tay trong bảng nếu cần rồi xuất ảnh / nhập CCS.")
            self._render_draft()
            self._assign_extras({})         # việc chính theo cấu hình + chọn người kiêm Chat / Mail theo số người của ca
            self._render_board()
            self._render_stats()
            self._check_vs_suggestion()
        self.run_bg(_job, _done, "Xếp tự động" + (" (đọc lịch CCS các tuần trước)" if want_hist else ""))

    # ---------- Bảng lịch tuần: kẻ ô, GHIM hàng ngày + cột Ca khi cuộn, sửa trực tiếp trong ô ----------
    # Bố cục 4 vùng (mỗi vùng 1 Canvas, cuộn đồng bộ): góc "Ca" (cố định) | hàng ngày (cuộn ngang) |
    # cột tên ca (cuộn dọc) | thân bảng (cuộn dọc + ngang). Mỗi ô nhân viên VẪN là 1 CTkTextbox (mỗi NV 1 dòng) trong
    # self.cell_boxes -> _cells_from_ui / _set_cell / xuất ảnh / Excel / nhập CCS / bảng kéo thả dùng như cũ.
    LEFT_W, CELL_W, HDR_H, ROW_MIN, ROW_MAX = 230, 132, 34, 54, 300

    def _tbl_colors(self):
        dark = ui_style.current_mode() == "dark"
        return {
            "dark": dark,
            "border": "#475569" if dark else "#C9D3DE",
            "head": "#1E3A5F" if dark else "#2D7DD2",
            "rows": ("#0F172A", "#16213A") if dark else ("#FFFFFF", "#F7FAFD"),
            "empty": "#111827" if dark else "#EEF2F6",
            "label_bg": "#172033" if dark else "#F3F6FA",
            "text": "#E2E8F0" if dark else "#1F2937",
            "muted": "#94A3B8" if dark else "#64748B",
            "red_bg": "#7F1D1D" if dark else "#FDECEA", "red_fg": "#FECACA" if dark else "#B91C1C", "red_b": "#EF4444" if dark else "#C0392B",
            "yel_bg": "#713F12" if dark else "#FFF1D6", "yel_fg": "#FDE68A" if dark else "#8A5A00", "yel_b": "#F59E0B" if dark else "#E0A100",
        }

    def _render_draft(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.cell_boxes = {}
        self._cell_meta = {}            # (ngày, ca) -> {"frame", "box", "badge", "row"}
        self._row_ui = []               # mỗi dòng ca: {"h", "left", "frames", "keys"}
        self._cells_job = None
        C = self._tbl_colors()
        L, W, HH = self.LEFT_W, self.CELL_W, self.HDR_H
        dates = self.draft["dates"]["all"]
        bold = ("Segoe UI", 11, "bold")
        gf = self.grid_frame
        gf.grid_columnconfigure(1, weight=1)
        gf.grid_rowconfigure(1, weight=1)

        # ---- góc + hàng ngày (ghim trên cùng) ----
        corner = tk.Frame(gf, width=L, height=HH, bg=C["head"], highlightthickness=1, highlightbackground=C["border"])
        corner.grid(row=0, column=0, sticky="nw")
        corner.pack_propagate(False)
        lbl = tk.Label(corner, text="Ca  (sửa tay trong từng ô)", font=bold, fg="#FFFFFF", bg=C["head"], anchor="w")
        lbl.pack(fill="both", expand=True, padx=6)
        tip(lbl, "Mỗi ô = 1 ca của 1 ngày, mỗi NV 1 dòng. Sửa tay thoải mái (thêm / xóa / đổi tên) trước khi xuất ảnh, Excel hay "
                 "nhập CCS - tool lấy đúng nội dung đang hiện trong các ô. Chữ sau acc (vd 'AnhLVb thay X') được bỏ qua.\n"
                 "• Nút ▾ ở góc ô: chọn NV từ danh sách (tick thêm / bỏ).\n"
                 "• Viền ĐỎ: NV trùng ca cùng ngày hoặc acc không có trong danh sách NV Phòng 1. Viền VÀNG: NV không thuộc "
                 "danh sách trực của ca (chỉ nhắc, vẫn xếp được).\n"
                 "• Hàng ngày và cột Ca được ghim khi cuộn; Shift + lăn chuột = cuộn ngang.\n"
                 "Bấm Xếp tự động lại sẽ xếp lại từ đầu (mất phần đã sửa).")
        hdr_cv = tk.Canvas(gf, height=HH, width=100, highlightthickness=0, bg=C["head"], yscrollincrement=1)
        hdr_cv.grid(row=0, column=1, sticky="ew")
        hdr = tk.Frame(hdr_cv, bg=C["head"])
        hdr_cv.create_window(0, 0, window=hdr, anchor="nw")
        for j, d in enumerate(dates):
            f = tk.Frame(hdr, width=W, height=HH, bg=C["head"], highlightthickness=1, highlightbackground=C["border"])
            f.grid(row=0, column=j)
            f.pack_propagate(False)
            tk.Label(f, text=xl.fmt_day(d), font=bold, fg="#FFFFFF", bg=C["head"]).pack(fill="both", expand=True)

        # ---- cột tên ca (ghim bên trái) + thân bảng ----
        left_cv = tk.Canvas(gf, width=L, height=100, highlightthickness=0, bg=C["label_bg"], xscrollincrement=1)
        left_cv.grid(row=1, column=0, sticky="ns")
        left = tk.Frame(left_cv, bg=C["label_bg"])
        left_cv.create_window(0, 0, window=left, anchor="nw")
        body_cv = tk.Canvas(gf, width=100, height=100, highlightthickness=0, bg=C["rows"][0],
                            yscrollincrement=20, xscrollincrement=20)
        body_cv.grid(row=1, column=1, sticky="nsew")
        body = tk.Frame(body_cv, bg=C["rows"][0])
        body_cv.create_window(0, 0, window=body, anchor="nw")
        self._tbl = {"hdr_cv": hdr_cv, "left_cv": left_cv, "body_cv": body_cv, "body": body, "left": left, "hdr": hdr}

        def yview(*a):                    # chỉ cuộn thân bảng; cột Ca tự theo qua on_y (tránh cuộn 2 lần)
            body_cv.yview(*a)

        def xview(*a):                    # chỉ cuộn thân bảng; hàng ngày tự theo qua on_x
            body_cv.xview(*a)

        sbv = ctk.CTkScrollbar(gf, orientation="vertical", command=yview)
        sbv.grid(row=1, column=2, sticky="ns")
        sbh = ctk.CTkScrollbar(gf, orientation="horizontal", command=xview)
        sbh.grid(row=2, column=1, sticky="ew")

        def on_y(lo, hi):
            sbv.set(lo, hi)
            left_cv.yview_moveto(lo)

        def on_x(lo, hi):
            sbh.set(lo, hi)
            hdr_cv.xview_moveto(lo)

        body_cv.configure(yscrollcommand=on_y, xscrollcommand=on_x)
        self._yview, self._xview = yview, xview

        def wheel(e):
            try:
                step = -3 * int(e.delta / 120) if e.delta else 0        # 1 nấc lăn = 3 đơn vị x 20 px
                if e.state & 0x1:                 # Shift + lăn = cuộn ngang
                    xview("scroll", step, "units")
                else:
                    yview("scroll", step, "units")
            except tk.TclError:
                pass
            return "break"
        self._wheel = wheel
        for w in (hdr_cv, left_cv, body_cv, hdr, left, body, corner, lbl):
            w.bind("<MouseWheel>", wheel, add="+")

        # ---- các dòng ca ----
        rows = [(s["id"], s["name"] + ("" if s.get("push", True) else " (không nhập CCS)"), s["days"]) for s in self.cfg["shifts"]
                if s["days"] != "hol"]          # ca ngày lễ xếp ở tab 'Lịch trực Lễ'
        if xl.SAT_AM_ID not in {s["id"] for s in self.cfg["shifts"]}:
            rows.insert(0, (xl.SAT_AM_ID, "Thứ 7 hành chính sáng 8h-12h (không nhập CCS)", "sat"))
        cell_tip = ("Mỗi NV 1 dòng, gõ trực tiếp hoặc bấm ▾ để chọn từ danh sách. Viền đỏ = trùng ca cùng ngày / acc không có "
                    "trong Phòng 1; viền vàng = NV không thuộc danh sách trực của ca này (chỉ nhắc).")
        for i, (sid, name, days) in enumerate(rows):
            shift = next((s for s in self.cfg["shifts"] if s["id"] == sid), None)
            if sid == xl.SAT_AM_ID:
                row_tip = ("Người đi làm hành chính sáng Thứ 7 (trong nhóm đi làm, trừ người nghỉ / trực sớm / Ca 4): KHÔNG nhập CCS. "
                           "Người có ở cả dòng ca Chiều (được lấy thêm cho đủ số người sáng) sẽ có nhãn 'cả ngày' trên ảnh.")
            elif shift and not shift.get("push", True):
                row_tip = "Ca này đặt 'không nhập CCS' (tab Ca trực): chỉ hiện trên bảng nháp / ảnh / Excel."
            else:
                row_tip = (f"Dòng CCS: {shift['ccs_row'] or '(chưa chọn - sẽ không nhập CCS)'} · Ca bộ chia việc: "
                           f"{shift['ccs_dist'] or '(chưa chọn - sẽ không nhập CCS)'}")
            row_accs = {d: self.draft["cells"].get((d.isoformat(), sid), []) for d in dates if xl.day_kind(d) == days}
            h = self._row_height(max([len(a) for a in row_accs.values()] or [1]))
            lf = tk.Frame(left, width=L, height=h, bg=C["label_bg"], highlightthickness=1, highlightbackground=C["border"])
            lf.grid(row=i, column=0)
            lf.pack_propagate(False)
            nl = tk.Label(lf, text=name, font=SMALL, fg=C["text"], bg=C["label_bg"], anchor="nw", justify="left", wraplength=L - 16)
            nl.pack(fill="both", expand=True, padx=6, pady=4)
            tip(nl, row_tip)
            lf.bind("<MouseWheel>", wheel, add="+")
            nl.bind("<MouseWheel>", wheel, add="+")
            ui = {"h": h, "left": lf, "frames": [], "keys": []}
            bgrow = C["rows"][i % 2]
            for j, d in enumerate(dates):
                if xl.day_kind(d) != days:
                    ef = tk.Frame(body, width=W, height=h, bg=C["empty"], highlightthickness=1, highlightbackground=C["border"])
                    ef.grid(row=i, column=j)
                    ef.pack_propagate(False)
                    ef.bind("<MouseWheel>", wheel, add="+")
                    ui["frames"].append(ef)
                    continue
                key = (d.isoformat(), sid)
                cf = tk.Frame(body, width=W, height=h, bg=bgrow, highlightthickness=2, highlightbackground=C["border"])
                cf.grid(row=i, column=j)
                cf.pack_propagate(False)
                try:
                    box = ctk.CTkTextbox(cf, font=("Consolas", 11), fg_color=bgrow, text_color=C["text"], border_width=0,
                                         corner_radius=0, wrap="none", activate_scrollbars=False)
                except TypeError:
                    box = ctk.CTkTextbox(cf, font=("Consolas", 11), fg_color=bgrow, text_color=C["text"], border_width=0,
                                         corner_radius=0, wrap="none")
                box.pack(fill="both", expand=True, padx=1, pady=1)
                box.insert("1.0", "\n".join(row_accs.get(d, [])))
                box.bind("<KeyRelease>", lambda _e: self._schedule_cells_changed(), add="+")
                try:
                    box._textbox.bind("<MouseWheel>", wheel)      # lăn chuột trên ô gõ chữ -> cuộn cả bảng
                except Exception:
                    pass
                pick = tk.Label(cf, text="▾", cursor="hand2", font=("Segoe UI", 10, "bold"), fg="#FFFFFF", bg="#2563EB", padx=4)
                pick.place(relx=1.0, x=-3, y=2, anchor="ne")
                pick.bind("<Button-1>", lambda _e, k=key: self._open_cell_picker(k))
                tip(pick, "Chọn NV cho ô này từ danh sách (tick để thêm / bỏ; ưu tiên danh sách trực của ca).")
                badge = tk.Label(cf, text="", font=("Segoe UI", 8), fg=C["muted"], bg=bgrow)
                badge.place(relx=1.0, rely=1.0, x=-4, y=-2, anchor="se")
                tip(box, cell_tip)
                cf.bind("<MouseWheel>", wheel, add="+")
                badge.bind("<MouseWheel>", wheel, add="+")
                self.cell_boxes[key] = box
                self._cell_meta[key] = {"frame": cf, "box": box, "badge": badge, "row": i}
                ui["frames"].append(cf)
                ui["keys"].append(key)
            self._row_ui.append(ui)

        # ---- dòng ghi chú cảnh báo (dưới bảng) ----
        self.grid_note = ctk.CTkLabel(gf, text="", font=SMALL, anchor="w", justify="left", wraplength=1150, text_color=C["muted"])
        self.grid_note.grid(row=3, column=0, columnspan=3, sticky="ew", padx=6, pady=(4, 2))
        self._update_scroll()
        self._validate_cells()

    def _row_height(self, n_lines):
        return max(self.ROW_MIN, min(self.ROW_MAX, 18 * max(1, n_lines) + 20))

    def _update_scroll(self):
        t = getattr(self, "_tbl", None)
        if not t:
            return
        try:
            t["body"].update_idletasks()
            t["left"].update_idletasks()
            t["hdr"].update_idletasks()
            w, h = t["body"].winfo_reqwidth(), t["body"].winfo_reqheight()
            t["body_cv"].configure(scrollregion=(0, 0, w, h))
            t["left_cv"].configure(scrollregion=(0, 0, self.LEFT_W, h))
            t["hdr_cv"].configure(scrollregion=(0, 0, w, self.HDR_H))
        except tk.TclError:
            pass

    def _schedule_cells_changed(self):
        """Sau khi gõ / chọn xong (~0,45 giây): co giãn chiều cao dòng theo số NV + kiểm tra cảnh báo"""
        job = getattr(self, "_cells_job", None)
        if job:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
        try:
            self._cells_job = self.after(450, self._on_cells_changed)
        except tk.TclError:
            self._cells_job = None

    def _on_cells_changed(self):
        self._cells_job = None
        try:
            self._fit_rows()
            self._validate_cells()
        except tk.TclError:
            pass                        # bảng vừa được dựng lại / cửa sổ đang đóng

    def _fit_rows(self):
        """Dòng ca cao vừa đủ cho ô nhiều NV nhất; cột Ca và thân bảng luôn cùng chiều cao (để thẳng hàng khi cuộn)"""
        changed = False
        for ui in getattr(self, "_row_ui", []):
            lines = [max(1, len([x for x in self.cell_boxes[k].get("1.0", "end").splitlines()])) for k in ui["keys"]
                     if k in self.cell_boxes]
            need = self._row_height(max(lines or [1]))
            if need != ui["h"]:
                ui["h"] = need
                ui["left"].configure(height=need)
                for f in ui["frames"]:
                    f.configure(height=need)
                changed = True
        if changed:
            self._update_scroll()

    @staticmethod
    def _first_token(line):
        s = line.strip()
        return s.split(" ")[0].strip(",;") if s else ""

    def _validate_cells(self):
        """Tô viền / dòng: ĐỎ = trùng ca cùng ngày hoặc acc không có trong NV Phòng 1; VÀNG = không thuộc danh sách trực của ca"""
        meta = getattr(self, "_cell_meta", None)
        if not meta:
            return
        C = self._tbl_colors()
        cells = self._cells_from_ui()
        shifts = {s["id"]: s for s in self.cfg["shifts"]}
        known = {x["acc"].lower() for x in self.cfg["staff"]} | {x["acc"].lower() for x in self.cfg["leads"]}
        sid_by_name = {s["name"]: sid for sid, s in shifts.items()}
        conflict, notes = {}, []
        for acc, d_iso, n1, n2 in xl.find_conflicts(self.cfg, cells):
            for n in (n1, n2):
                if n in sid_by_name:
                    conflict.setdefault((d_iso, sid_by_name[n]), set()).add(acc.lower())
            try:
                dd = datetime.date.fromisoformat(d_iso).strftime("%d/%m")
            except ValueError:
                dd = d_iso
            notes.append(("red", f"{acc}: trùng ca '{n1}' + '{n2}' ({dd})"))
        unknown_seen = set()
        for key, m in meta.items():
            d_iso, sid = key
            box = m["box"]
            allowed = {a.lower() for a in (shifts.get(sid, {}).get("staff") or [])}
            bad, warn = set(), set()
            for a in cells.get(key, []):
                low = a.lower()
                if low in conflict.get(key, set()):
                    bad.add(low)
                elif low not in known:
                    bad.add(low)
                    if low not in unknown_seen:
                        unknown_seen.add(low)
                        notes.append(("red", f"'{a}' không có trong danh sách NV Phòng 1 (gõ sai acc?)"))
                elif allowed and low not in allowed:
                    warn.add(low)
                    try:
                        dd = datetime.date.fromisoformat(d_iso).strftime("%d/%m")
                    except ValueError:
                        dd = d_iso
                    notes.append(("yellow", f"{a}: không thuộc danh sách trực '{shifts[sid]['name']}' ({dd})"))
            try:
                tb = box._textbox
                tb.tag_remove("bad", "1.0", "end")
                tb.tag_remove("warn", "1.0", "end")
                tb.tag_config("bad", background=C["red_bg"], foreground=C["red_fg"])
                tb.tag_config("warn", background=C["yel_bg"], foreground=C["yel_fg"])
                for n, line in enumerate(box.get("1.0", "end").splitlines(), start=1):
                    tok = self._first_token(line).lower()
                    if tok and tok in bad:
                        tb.tag_add("bad", f"{n}.0", f"{n}.end")
                    elif tok and tok in warn:
                        tb.tag_add("warn", f"{n}.0", f"{n}.end")
                m["frame"].configure(highlightbackground=C["red_b"] if bad else C["yel_b"] if warn else C["border"])
                cnt = len(cells.get(key, []))
                m["badge"].configure(text=f"{cnt} người" if cnt else "")
            except tk.TclError:
                continue
        try:
            if not notes:
                self.grid_note.configure(text="✔ Không có cảnh báo (không trùng ca, mọi NV đều thuộc danh sách trực).",
                                         text_color=C["muted"])
            else:
                reds = [t for c, t in notes if c == "red"]
                yels = [t for c, t in notes if c == "yellow"]
                shown = (reds + yels)[:8]
                more = f"  … và {len(notes) - len(shown)} cảnh báo khác" if len(notes) > len(shown) else ""
                self.grid_note.configure(text="⚠ " + "  |  ".join(shown) + more,
                                         text_color=C["red_b"] if reds else C["yel_b"])
        except tk.TclError:
            pass

    def _open_cell_picker(self, key):
        """Hộp chọn NV cho 1 ô: tick để thêm / bỏ; danh sách trực của ca đứng đầu, rồi các NV Phòng 1 còn lại"""
        box = self.cell_boxes.get(key)
        if box is None:
            return
        d_iso, sid = key
        shift = next((s for s in self.cfg["shifts"] if s["id"] == sid), None)
        lines = [ln for ln in box.get("1.0", "end").splitlines() if ln.strip()]
        cur_by_low = {}
        for ln in lines:
            tok = self._first_token(ln)
            if tok and tok.lower() not in cur_by_low:
                cur_by_low[tok.lower()] = (tok, ln)
        listed = [a for a in (shift["staff"] if shift else [])]
        listed_low = {a.lower() for a in listed}
        staff_all = [x["acc"] for x in self.cfg["staff"]]
        others = [a for a in staff_all if a.lower() not in listed_low]
        known_low = listed_low | {a.lower() for a in staff_all}
        strange = [tok for low, (tok, _ln) in cur_by_low.items() if low not in known_low]   # acc lạ đang có trong ô

        win = ctk.CTkToplevel(self)
        sname = shift["name"] if shift else "Thứ 7 hành chính sáng"
        try:
            dd = datetime.date.fromisoformat(d_iso).strftime("%d/%m/%Y")
        except ValueError:
            dd = d_iso
        win.title(f"Chọn NV - {sname} - {dd}")
        win.geometry("400x600")
        win.transient(self)
        win.after(150, win.focus_force)
        ctk.CTkLabel(win, text=f"{sname}\n{dd}", font=("Segoe UI", 12, "bold"), justify="left", anchor="w").pack(
            fill="x", padx=12, pady=(10, 4))
        q = ctk.CTkEntry(win, placeholder_text="🔍 lọc theo acc...", font=SMALL)
        q.pack(fill="x", padx=12, pady=(0, 6))
        sf = ctk.CTkScrollableFrame(win)
        sf.pack(fill="both", expand=True, padx=12, pady=4)
        vars_, rows_ = {}, []

        def section(title):
            ctk.CTkLabel(sf, text=title, font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x", pady=(8, 2))

        def add_row(acc):
            if acc.lower() in vars_:
                return
            v = tk.BooleanVar(value=acc.lower() in cur_by_low)
            cb = ctk.CTkCheckBox(sf, text=acc, variable=v, font=SMALL)
            cb.pack(anchor="w", pady=1)
            vars_[acc.lower()] = (acc, v)
            rows_.append((acc, cb))
        if strange:
            section("⚠ Đang có trong ô nhưng không có trong danh sách NV")
            for a in strange:
                add_row(a)
        if listed:
            section(f"Danh sách trực của ca ({len(listed)})")
            for a in listed:
                add_row(a)
        section("Các NV Phòng 1 khác (thêm người ngoài danh sách trực của ca)" if listed else "NV Phòng 1")
        for a in others:
            add_row(a)

        def filt(_e=None):
            s = q.get().strip().lower()
            for acc, cb in rows_:
                cb.pack_forget()
                if not s or s in acc.lower():
                    cb.pack(anchor="w", pady=1)
        q.bind("<KeyRelease>", filt)

        def apply():
            keep = [ln for low, (_tok, ln) in cur_by_low.items() if low in vars_ and vars_[low][1].get()]
            keep_low = {self._first_token(ln).lower() for ln in keep}
            new = [acc for acc, v in vars_.values() if v.get() and acc.lower() not in keep_low]
            box.delete("1.0", "end")
            box.insert("1.0", "\n".join(keep + new))
            self._schedule_cells_changed()
            win.destroy()
        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(4, 10))
        ctk.CTkButton(bar, text="✔ Áp dụng", width=110, command=apply, role="save").pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, command=win.destroy, role="secondary").pack(side="right", padx=8)

    def _cells_from_ui(self):
        cells = {}
        for key, box in self.cell_boxes.items():
            accs = []
            for ln in box.get("1.0", "end").splitlines():
                tok = ln.strip().split(" ")[0].strip(",;") if ln.strip() else ""
                if tok and tok.lower() not in (a.lower() for a in accs):
                    accs.append(tok)
            cells[key] = accs
        return cells

    def _need_draft(self):
        if not self.draft:
            messagebox.showinfo("Chưa có bản nháp", "Bấm '🎲 Xếp tự động' trước.", parent=self)
            return False
        return True

    # ---------- Đề xuất số người Thứ 7 ----------
    @staticmethod
    def _mysql_cfg():
        """Kết nối MySQL tổng đài - dùng chung cài đặt '⚙ Cài đặt MySQL' của card 2.1 (mật khẩu trong keyring)"""
        pwd = load_secret("mysql_pass")
        if not pwd:
            return None
        c = read_config()
        return {"host": c.get("mysql_host") or "10.3.45.15", "port": int(c.get("mysql_port") or 3306),
                "user": c.get("mysql_user") or "bkavca", "password": pwd}

    def do_suggest(self):
        base = self._base_date()
        if not base:
            return
        mysql_cfg = self._mysql_cfg()
        if not mysql_cfg:
            messagebox.showerror("Thiếu MySQL", "Chưa có mật khẩu MySQL tổng đài - nhập ở card '2.1 Số liệu HTKH Thứ 7' > "
                                                "'⚙ Cài đặt MySQL' của tool chính.", parent=self)
            return
        sat = xl.plan_dates(base)["sat"]
        group, _ = xl.sat_group(self.cfg, xl.load_swaps(), sat)
        off = {a.lower() for a in self.leave.get(sat.isoformat(), [])}
        leads = {x["acc"].lower() for x in self.cfg["leads"]}
        group_size = len([a for a in group if a.lower() not in off and a.lower() not in leads])
        group_low = {a.lower() for a in group}
        boost_size = len([s for s in self.cfg["staff"] if s["parity"] in ("chan", "le") and s["acc"].lower() not in group_low
                          and s["acc"].lower() not in leads and s["acc"].lower() not in off]) if self.var_boost.get() else 0
        counts = {}
        for sid, e in self.count_entries.items():
            try:
                counts[sid] = int(e.get().strip() or 0)
            except ValueError:
                pass
        cfg = self.cfg
        self.log(f"[*] Đang tính đề xuất số người Thứ 7 {sat:%d/%m/%Y} (MySQL + Google Sheet 2.1)...")

        def _job():
            return xl.suggest_staff(cfg, sat, mysql_cfg, self.log, self.stop_event, group_size, counts, boost_size)

        def _done(res):
            if not res:
                return
            self.suggestion = dict(res, sat=sat)
            for ln in res["lines"]:
                if ln.strip():
                    self.log(("[!] " if "⚠" in ln else "[i] ") + ln)
            self._show_suggestion(res)
        self.run_bg(_job, _done, f"Đề xuất số người Thứ 7 {sat:%d/%m} (MySQL + Google Sheet)")

    def _show_suggestion(self, res):
        win = ctk.CTkToplevel(self)
        win.title("Đề xuất số người Thứ 7")
        win.geometry("980x620")
        win.after(150, win.focus_force)
        box = ctk.CTkTextbox(win, font=("Consolas", 12), wrap="word")
        box.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        box.insert("1.0", "\n".join(res["lines"]))
        box.configure(state="disabled")
        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(0, 10))
        can = any(res[s]["nghe"] is not None and res[s]["goi"] is not None for s in ("Sáng", "Chiều"))
        tip(ctk.CTkButton(bar, text="✔ Áp dụng vào 'Số người lần này'", width=240, fg_color="#047857",
                          state="normal" if can else "disabled",
                          command=lambda: (self._apply_suggestion(res), win.destroy())),
            "Điền vào khung 'Số người lần này' (tab Xếp lịch) - buổi nào chưa xác định được thì giữ nguyên:\n"
            "• 'Thứ 7 hành chính sáng' = NV Nghe + NV Gọi buổi Sáng (người trực sớm tính trong số này) + người làm CHÍNH Chat / Mail;\n"
            "• ca Chiều 13h-17h = NV Nghe + NV Gọi buổi Chiều + người làm CHÍNH Chat / Mail, trừ số người Ca 4 (Ca 4 tính vào buổi Chiều).\n"
            "Lần '🎲 Xếp tự động' tiếp theo: buổi đủ người -> tool chọn người có tick Chat / Mail làm CHÍNH việc đó; buổi không đủ "
            "-> người Nghe / Gọi kiêm như thường. Áp dụng xong bấm '🎲 Xếp tự động'.").pack(side="left")
        if res.get("boost_hint"):
            ctk.CTkLabel(bar, text="⚠ " + res["boost_hint"], font=SMALL, text_color="#FCD34D", wraplength=560,
                         justify="left").pack(side="left", padx=12)
        ctk.CTkButton(bar, text="Đóng", width=80, fg_color="#334155", command=win.destroy).pack(side="right")

    def _apply_suggestion(self, res):
        sat_shifts = [s for s in self.cfg["shifts"] if s["days"] == "sat"]

        def _cnt(sid):
            try:
                return int(self.count_entries[sid].get().strip() or 0)
            except (KeyError, ValueError):
                return 0

        def _set(sid, n):
            if sid in self.count_entries:
                self.count_entries[sid].delete(0, "end")
                self.count_entries[sid].insert(0, str(max(0, n)))
        done = []
        main_plan = {}
        s = res["Sáng"]
        if s["nghe"] is not None and s["goi"] is not None and xl.SAT_AM_ID in self.count_entries:
            m = sum((s.get("main") or {}).values())
            _set(xl.SAT_AM_ID, s["nghe"] + s["goi"] + m)
            done.append(f"hành chính sáng = {s['nghe']} Nghe + {s['goi']} Gọi" + (f" + {m} làm chính Chat / Mail" if m else "")
                        + f" = {s['nghe'] + s['goi'] + m}")
            if m:
                main_plan[xl.SAT_AM_ID] = dict(s["main"])
        c = res["Chiều"]
        pm = next((x for x in sat_shifts if x["kind"] == "pm"), None)
        if c["nghe"] is not None and c["goi"] is not None and pm:
            m = sum((c.get("main") or {}).values())
            ca4 = sum(_cnt(x["id"]) for x in sat_shifts if x["kind"] == "ca4")
            n = c["nghe"] + c["goi"] + m - ca4
            _set(pm["id"], n)
            done.append(f"{pm['name']} = {c['nghe']} Nghe + {c['goi']} Gọi" + (f" + {m} làm chính Chat / Mail" if m else "")
                        + f" - {ca4} người Ca 4 = {max(0, n)}")
            if m:
                main_plan[pm["id"]] = dict(c["main"])
        # Lần xếp sau: ca có người làm CHÍNH Chat / Mail (chỉ cho đúng Thứ 7 này)
        self.main_plan = {"sat": self.suggestion["sat"] if self.suggestion else None, "shifts": main_plan}
        self.log("[+] Đã áp dụng đề xuất vào 'Số người lần này': " + ("; ".join(done) if done else "không có buổi nào xác định được")
                 + ". Bấm '🎲 Xếp tự động' để xếp theo số mới.")

    def _check_vs_suggestion(self):
        """Bảng nháp có ít người làm Nghe / Gọi đi hơn đề xuất -> cảnh báo trong log"""
        sug = getattr(self, "suggestion", None)
        if not sug or not self.draft or sug.get("sat") != self.draft["dates"]["sat"]:
            return
        self._sync_work()
        sat_iso = self.draft["dates"]["sat"].isoformat()
        sess = xl.staff_by_session(self.cfg, self._cells_from_ui(), self.work, sat_iso)
        for s in ("Sáng", "Chiều"):
            for g, lab in (("nghe", "Nghe"), ("goi", "Gọi")):
                want, have = sug[s][g], len(sess[s][g])
                if want is not None and have < want:
                    self.log(f"[!] {s}: bảng nháp có {have} NV {lab}, đề xuất {want} - thêm người / đổi việc ở tab Kéo thả.")

    def do_image(self):
        if not self._need_draft() or not self._confirm_conflicts("xuất ảnh"):
            return
        self._sync_work()
        names = {s["id"]: s["name"] for s in self.cfg["shifts"]}
        kiem = [f"{acc} ({names.get(sid, sid)}: {', '.join('+' + g for g in w['extras'])})"
                for (acc, d_iso, sid), w in self.work.items() if w["extras"]]
        self.log("[i] Ảnh dùng phân việc hiện tại - người kiêm: " + ("; ".join(kiem) if kiem else "không có"))
        cells, sat_iso = self._cells_from_ui(), self.draft["dates"]["sat"].isoformat()
        goi_low = xl.goi_full_day(self.cfg, cells, self.work, sat_iso)
        goi = [a for a in cells.get((sat_iso, xl.SAT_AM_ID), []) if a.lower() in goi_low]
        if goi:
            self.log(f"[i] Không nhập ca chiều lên CCS (sáng làm Gọi đi, phụ trách tự xếp cuối buổi sáng): {', '.join(goi)} "
                     "- ảnh có dòng nhắc dưới tiêu đề + nhãn 'PT xếp ca chiều'.")
        self._check_vs_suggestion()
        html = xl.build_image_html(self.cfg, self.draft, self._cells_from_ui(), self.work)
        # Mỗi lần xuất 1 file mới (kèm giờ): trình xem ảnh đang mở file cũ thường không tự tải lại -> tưởng ảnh không đổi
        path = xl.output_path(f"Lich_truc_T7_CN_{self.draft['dates']['sat']:%Y%m%d}_{datetime.datetime.now():%H%M%S}.png")

        def _job():
            return xl.render_png(html, path)

        def _done(p):
            if p:
                self.last_png = p
                self.log(f"[+] Đã lưu ảnh: {p}")
                self._log_fallback(p)
                try:
                    import os
                    os.startfile(p)
                except Exception:
                    pass
        self.run_bg(_job, _done, "Xuất ảnh Thứ 7 - Chủ nhật")

    def _log_fallback(self, path):
        """File vừa lưu phải vào thư mục dự phòng (thư mục lưu báo cáo bị chặn ghi) -> ghi rõ lý do"""
        note = xl.fallback_note(path)
        if note:
            self.log(note)

    def do_copy_image(self):
        if not self.last_png:
            messagebox.showinfo("Chưa có ảnh", "Bấm '🖼 Xuất ảnh T7-CN' trước.", parent=self)
            return
        try:
            xl.copy_image_to_clipboard(self.last_png)
            self.log("[+] Đã copy ảnh vào bộ nhớ tạm (Ctrl+V để dán vào Vala / Zalo).")
        except Exception as e:
            self.log(f"[-] Không copy được ảnh: {e}")

    def do_excel(self):
        if not self._need_draft():
            return
        path = xl.output_path(f"Lich_truc_nhap_{self.draft['dates']['sat']:%Y%m%d}.xlsx")
        try:
            path = xl.export_excel(self.cfg, self.draft, self._cells_from_ui(), path)
            self.log(f"[+] Đã lưu Excel: {path}")
            self._log_fallback(path)
        except PermissionError as e:
            self.log(f"[-] Không lưu được Excel ({e}): {path}")

    def do_finalize(self):
        if not self._need_draft() or not self._confirm_conflicts("chốt lịch"):
            return
        self._sync_work()
        cells = self._cells_from_ui()
        sat = self.draft["dates"]["sat"]
        xl.save_done(cells, self.work, boost_dates={sat.isoformat()} if self.draft.get("boost") else ())
        n = sum(len(v) for v in cells.values())
        self.log(f"[+] Đã chốt lịch Thứ 7 {sat:%d/%m} + CN + Thứ 2-6 tuần sau ({n} lượt xếp) - "
                 "các lần xếp sau sẽ dựa vào đây để cân đối.")
        sess = xl.staff_by_session(self.cfg, cells, self.work, sat.isoformat())
        self.log("[i] Task 2.1 sẽ điền NV Nghe / NV Gọi: " + " | ".join(
            f"{s}: {len(sess[s]['nghe'])} Nghe, {len(sess[s]['goi'])} Gọi" for s in ("Sáng", "Chiều"))
            + " (sửa bảng rồi Chốt lại nếu cần).")

    def do_push(self):
        if not self._need_draft() or not self._confirm_conflicts("nhập lên CCS"):
            return
        self._sync_work()
        items, notes = xl.push_items(self.cfg, self._cells_from_ui(), self.work)
        self._run_push(items, notes)

    def _run_push(self, items, notes):
        """Hỏi lại rồi nhập các ô lên CCS (dùng chung cho lịch tuần và lịch trực lễ)"""
        for n in notes:
            self.log(f"[!] {n}")
        if not items:
            messagebox.showinfo("Nhập CCS", "Bản nháp không có ô nào cần nhập lên CCS.", parent=self)
            return
        preview = "\n".join(f"{xl.fmt_day(it['date'])} · {it['row']} · {', '.join(it['accs'])}" for it in items[:25])
        if not messagebox.askyesno("Nhập lên CCS", f"Nhập {len(items)} ô lên CCS 'Tạo lịch làm việc' (chỉ thêm, không xóa):\n\n"
                                                 f"{preview}" + (f"\n... (+{len(items) - 25})" if len(items) > 25 else "")
                                   + "\n\nTiếp tục?", parent=self):
            return
        creds = self.ccs_creds()
        if not creds:
            return

        def _job():
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                state = {"browser": None}

                def _open():
                    """Mở Chrome + đăng nhập CCS (gọi lại khi trang CCS bị sập)"""
                    if state["browser"] is not None:
                        try:
                            state["browser"].close()
                        except Exception:
                            pass
                    browser, page = xl.open_ccs_session(p, creds[0], creds[1], self.log, self.stop_event)
                    state["browser"] = browser
                    return page
                def _progress(i, n, label):
                    self._run_step = f"ô {i}/{n}: {label}"
                try:
                    return xl.push_to_ccs(_open(), items, self.log, self.stop_event, reopen=_open, progress=_progress)
                finally:
                    try:
                        state["browser"].close()
                    except Exception:
                        pass

        def _done(results):
            if not results:
                return
            ok = sum(1 for _, r in results if r.startswith("ok"))
            skip = sum(1 for _, r in results if r.startswith("bỏ qua"))
            err = [x for x in results if x[1].startswith("LỖI")]
            warn = [x for x in results if x[1].startswith("ok") and "⚠" in x[1]]
            self.log(f"[{'+' if not err and not warn else '!'}] Nhập CCS xong: {ok} ô đã ghi ({len(warn)} ô cần kiểm tra tay), "
                     f"{skip} ô đã có sẵn, {len(err)} ô lỗi.")
            if err or warn:
                self.log("[!] DANH SÁCH CẦN KIỂM TRA TAY TRÊN CCS:")
            for it, r in err + warn:
                self.log(f"[{'-' if r.startswith('LỖI') else '!'}]   {xl.fmt_day(it['date'])} · {it['row']} · "
                         f"{', '.join(it['accs'])}: {r}")
            self.log("[i] Vào CCS kiểm tra lại (tool đã tự bấm 'Gửi thông báo tới Acs' – xem dòng [Gửi Acs] ở trên).")
        self.run_bg(_job, _done, f"Nhập {len(items)} ô lên CCS")

    # ==================== TAB LỊCH TRỰC LỄ ====================
    def _build_holiday_tab(self):
        t = self.tabs.tab("Lịch trực Lễ")
        self.hol_plan = xl.load_holiday_plan()
        self.hol_draft_on = False
        self.hol_entries, self.hol_boxes = {}, {}
        self.hol_png = ""
        tip(ctk.CTkLabel(t, text="Xếp lịch trực các ngày lễ (mọi thứ trong tuần, kể cả T7 / CN) theo file kế hoạch số lượng NV của phòng: "
                                 "Import file -> kiểm tra / sửa số người -> Xếp lịch lễ -> sửa tay -> Xuất ảnh -> Nhập lên CCS -> Chốt.",
                         font=SMALL, text_color="#94A3B8", wraplength=1250, justify="left"),
            "• Ca 1 trong file = ca 'Ngày lễ - Ca 3 (8h-17h)' -> dòng CCS 'Ca 3 (8h - 17h00)'; Ca 2 = 'Ngày lễ - Ca 4 (12h-21h)' -> "
            "'Ca 4 (Từ thứ 2 - 6: 12h - 21h00)' (dùng cả khi lễ rơi vào T7 / CN). Dòng CCS, ca bộ chia việc và người được trực lễ "
            "cấu hình ở tab Ca trực (2 ca 'Ngày lễ').\n"
            "• Ô gộp '1' trải cả 2 phòng = 2 phòng chỉ cần 1 người -> Phòng 1 xếp, làm Ca 3.\n"
            "• Ngày lễ rơi vào tuần đang xếp ở tab Xếp lịch: lịch tuần bỏ qua ngày đó.").pack(anchor="w", padx=6)
        bar = ctk.CTkFrame(t, fg_color="transparent")
        bar.pack(fill="x", padx=6, pady=4)
        for text, cmd, color, tp in (
                ("📥 Import file trực lễ", self.do_hol_import, "#0E7490",
                 "Chọn file Excel (.xlsx) trực lễ của phòng. File có nhiều đợt lễ (nhiều khối) thì chọn đợt cần xếp. Tool tự nhận 2 loại:\n"
                 "• File SỐ LƯỢNG (Phòng / Ca làm việc / số người): '🎲 Xếp lịch lễ' tự chọn người.\n"
                 "• File ĐÃ XẾP TÊN (Ca làm việc / tên acc từng ngày): lấy đúng tên trong file. Ô ghi giờ ('08h00 - 21h00'): bắt đầu "
                 "từ 8h -> Ca 3, kết thúc từ 21h -> Ca 4. Dòng 'Dự Phòng' chỉ hiện trên bảng / ảnh, không nhập CCS.\n"
                 "• Ngày gõ nhầm năm (vd 01/09/2025 trong đợt 2026) được tự hiểu theo đợt lễ, log báo để kiểm tra.\n"
                 "• Chỉ đọc 2 dòng Ca 1 / Ca 2 của Phòng 1; số dạng '10(Huyđộng7)' lấy 10; màu ô bỏ qua.\n"
                 "• Các ngày của đợt lễ được thêm luôn vào danh sách ngày lễ dùng chung (task 2 / 2.2 / xếp lịch tuần), log ghi rõ "
                 "ngày nào vừa thêm - xóa được ở card 2.2 > ⚙ Cài đặt > tab Ngày lễ.\n"
                 "• File .xls (Excel cũ): mở ra, Save As .xlsx rồi import."),
                ("🎲 Xếp lịch lễ", self.do_hol_schedule, "#2563EB",
                 "Xếp người theo số người từng ngày ở bảng bên dưới (đã sửa tay thì lấy số đã sửa):\n"
                 "• Chọn trong danh sách NV đã tick ở 2 ca 'Ngày lễ' (tab Ca trực), bỏ người nghỉ phép (khai ở tab Xếp lịch, "
                 "ô ngày có các ngày lễ sắp tới).\n"
                 "• Mỗi ngày 1 người chỉ 1 ca (Ca 3 và Ca 4 trùng giờ 12h-17h).\n"
                 "• Cân đối: tránh trực 2 ngày liền -> ai ít ca trong đợt này hơn -> ai ít ca lễ ở các đợt đã chốt trước hơn.\n"
                 "⚠ Bấm lại = xếp lại từ đầu (mất phần đã sửa tay chưa chốt)."),
                ("📂 Mở lịch lễ đã chốt", self.do_hol_load, "#334155", "Nạp lại lịch trực lễ đã ✔ Chốt của đợt lễ đang mở để sửa / xuất ảnh / nhập CCS."),
                ("🖼 Xuất ảnh lịch lễ", self.do_hol_image, "#334155",
                 "Vẽ ảnh lịch trực lễ (cột = ngày kèm âm lịch, dòng = 2 ca) từ bảng nháp hiện tại để gửi NV; tự mở ảnh."),
                ("📋 Copy ảnh", self.do_hol_copy, "#334155", "Copy ảnh lịch lễ vừa xuất để dán (Ctrl+V) vào Vala / Zalo."),
                ("⬆ Nhập lên CCS", self.do_hol_push, "#B45309",
                 "Nhập các ô của bảng nháp lịch lễ lên CCS 'Tạo lịch làm việc' - giống nhập lịch tuần: chỉ THÊM, không xóa; NV / ô lỗi "
                 "thì ghi log và làm tiếp; Chrome sập thì tự mở lại; xong đọc lại bảng CCS để kiểm tra. Ghi xong tool tự bấm 'Gửi "
                 "thông báo tới Acs'."),
                ("✔ Chốt lịch lễ", self.do_hol_finalize, "#047857",
                 "Lưu bảng nháp lịch lễ làm lịch đã chốt: mở lại được bằng '📂 Mở lịch lễ đã chốt' và dùng để cân đối các đợt lễ sau "
                 "(ai đã trực nhiều thì đợt sau ít được chọn hơn).")):
            tip(ctk.CTkButton(bar, text=text, width=150, height=30, fg_color=color, command=cmd), tp).pack(side="left", padx=3)
        bar2 = ctk.CTkFrame(t, fg_color="transparent")       # số liệu sau lễ + đề xuất cho năm sau
        bar2.pack(fill="x", padx=6, pady=(0, 4))
        for text, cmd, color, tp in (
                ("📈 Số liệu đợt lễ", self.do_hol_stats, "#7C3AED",
                 "Sau khi trực lễ xong: lấy số liệu các ngày ĐÃ QUA của đợt đang mở và LƯU LẠI (dùng đối chiếu / đề xuất năm sau):\n"
                 "• Tổng đài MySQL 08:00 - 21:00 từng ngày, 2 nhánh 19001854 / 1900545414 + Tổng (đúng SQL của task 2.1); số cuộc "
                 "theo từng giờ.\n"
                 "• NV Nghe / NV gọi của CẢ NGÀY theo việc chính (tính cả người Ca 4): lấy từ lịch lễ đã ✔ Chốt trong tool; "
                 "chưa chốt trong tool (đợt cũ) thì đọc lịch trên CCS, việc chính theo tab NV Phòng 1.\n"
                 "• Tổng xử lý: CCS TK công việc work 59, dòng Tổng Cộng, cột XL mốc 21h30 (như task 2.1); TB xử lý = Tổng xử lý / NV gọi.\n"
                 "• Xong tự xuất Excel theo mẫu báo cáo (3 sheet: Số liệu, Nhân sự, Theo giờ) và mở file.\n"
                 "Đợt cũ (Tết 2025, Tết 2026...): import file của đợt đó (có âm lịch) rồi bấm nút này. Cần mật khẩu MySQL (card 2.1)."),
                ("🗄 Đợt cũ (nhập ngày)", self.do_hol_range, "#334155",
                 "Lấy số liệu cho 1 khoảng ngày lễ cũ không có file (vd 30/04 - 01/05/2026): nhập tên đợt + từ ngày / đến ngày; "
                 "nhân sự đọc từ lịch CCS. (Tết nên dùng file để có ngày âm lịch - đề xuất năm sau so theo âm lịch.)"),
                ("📑 Số liệu đã lưu", self.do_hol_view, "#334155",
                 "Xem lại số liệu các đợt lễ đã lưu (mỗi ngày: số cuộc, tỷ lệ, NV Nghe / gọi, Tổng xử lý, tên NV), xuất lại Excel, "
                 "xóa đợt lưu nhầm."),
                ("💡 Đề xuất số người", self.do_hol_suggest, "#0E7490",
                 "Đề xuất số người từng ca cho các ngày của kế hoạch đang mở dựa vào số liệu cùng kỳ các năm trước đã lưu:\n"
                 "• Tải = số cuộc (ĐƯ + CĐƯ) ngày cùng kỳ (Tết: cùng ngày âm lịch; lễ cố định: cùng ngày dương), nhiều năm thì lấy TB.\n"
                 "• Năng lực 1 NV Nghe = mức cao nhất từng đạt tỷ lệ ≥ 95% trong các ngày lễ đã lưu.\n"
                 "• Ca 3 = NV Nghe + 1-2 NV gọi (như cùng kỳ); Ca 4 = 1 NV Nghe (tính vào tổng NV Nghe cả ngày).\n"
                 "• Chưa đủ số liệu -> ghi 'chưa đề xuất', không đoán. Bấm 'Áp dụng' để điền vào bảng số người.")):
            tip(ctk.CTkButton(bar2, text=text, width=170, height=30, fg_color=color, command=cmd), tp).pack(side="left", padx=3)
        q_tip = ("Số liệu đợt lễ chạy SQL như báo cáo Thứ 7 (hàng đợi 6801, 6803). Ngày nào 0 cuộc vào 6801 / 6803 (vd Tết tổng "
                 "đài chuyển hàng đợi khác) thì tool chạy lại với các hàng đợi điền ở đây (cách nhau dấu phẩy, vd 6805, 6900).\n"
                 "Chưa biết hàng đợi: cứ chạy '📈 Số liệu đợt lễ' - log ghi cuộc gọi 2 đầu số hôm đó đi vào dst / dcontext nào "
                 "kèm số cuộc, xem log để biết số hàng đợi rồi điền vào. Enter hoặc rời ô để lưu.")
        tip(ctk.CTkLabel(bar2, text="Hàng đợi dự phòng ngày lễ:", font=SMALL), q_tip).pack(side="left", padx=(16, 4))
        self.e_hol_queues = tip(ctk.CTkEntry(bar2, width=150, height=30, font=SMALL, placeholder_text="vd 6805, 6900"), q_tip)
        self.e_hol_queues.insert(0, ", ".join(xl.load_holiday_queues()))
        self.e_hol_queues.pack(side="left")

        def _save_queues(_e=None):
            qs = [q.strip() for q in re.split(r"[,;\s]+", self.e_hol_queues.get()) if q.strip()]
            bad = [q for q in qs if not q.isdigit()]
            if bad:
                messagebox.showerror("Hàng đợi", f"Hàng đợi phải là số: {', '.join(bad)}", parent=self)
                return
            if qs != xl.load_holiday_queues():
                xl.save_holiday_queues(qs)
                self.log(f"[+] Đã lưu hàng đợi dự phòng ngày lễ: {', '.join(qs) or '(trống)'}.")
        self.e_hol_queues.bind("<Return>", _save_queues)
        self.e_hol_queues.bind("<FocusOut>", _save_queues)
        self.lbl_hol_info = ctk.CTkLabel(t, text="", font=("Segoe UI", 12, "bold"), text_color="#FCA5A5", anchor="w")
        self.lbl_hol_info.pack(fill="x", padx=8)
        self.hol_frame = ctk.CTkScrollableFrame(t, fg_color="#0F172A")
        self.hol_frame.pack(fill="both", expand=True, padx=6, pady=4)
        self.hol_work = {}
        res = xl.load_holiday_finalized(self.hol_plan) if self.hol_plan else None
        if res:
            self.hol_work = res[2]
        self._render_holiday(res[0] if res else None)

    def _hol_days(self) -> set:
        return {x["date"] for x in (self.hol_plan or {}).get("days", [])}

    def _hol_sync_work(self, cells=None):
        """Phân việc lịch lễ khớp với bảng nháp: giữ phần đã chọn, người mới thêm lấy việc chính theo cấu hình (chưa kiêm)"""
        cells = self._hol_cells() if cells is None else cells
        new = {}
        for (d_iso, sid), accs in cells.items():
            if sid == xl.HOL_RESERVE_ID:
                continue
            for a in accs:
                k = xl.work_key(a, d_iso, sid)
                new[k] = self.hol_work.get(k) or {"primary": xl.config_primary(self.cfg, a), "extras": []}
        self.hol_work = new

    def _render_holiday(self, cells=None):
        """Bảng số người từng ngày (sửa được) + bảng nháp (cells: {(ngày, ca): [acc]}; None = chưa xếp) + phân việc"""
        f = self.hol_frame
        for w in f.winfo_children():
            w.destroy()
        self.hol_entries, self.hol_boxes = {}, {}
        plan = self.hol_plan or {}
        assigned = plan.get("mode") == "assigned"
        if not plan.get("days"):
            self.lbl_hol_info.configure(text="")
            ctk.CTkLabel(f, text="Chưa có kế hoạch trực lễ - bấm '📥 Import file trực lễ'.", font=("Segoe UI", 13),
                         text_color="#94A3B8").grid(row=0, column=0, padx=10, pady=20, sticky="w")
            return
        self.lbl_hol_info.configure(text=f"Đợt lễ: {plan.get('title', '')}   ·   file: {plan.get('source', '')}"
                                         + ("   ·   FILE ĐÃ XẾP TÊN: tool lấy đúng tên trong file" if assigned else ""))
        shifts = {s["id"]: s for s in self.cfg["shifts"]}
        n1 = shifts.get(xl.HOL_CA1_ID, {}).get("name", "Ca 3")
        n2 = shifts.get(xl.HOL_CA2_ID, {}).get("name", "Ca 4")
        BOLD = ("Segoe UI", 12, "bold")
        W = 100                         # đợt Tết ~10 ngày vẫn vừa bề ngang cửa sổ
        # Hàng tiêu đề: ngày (thứ, dd/mm, âm lịch)
        tip(ctk.CTkLabel(f, text="SỐ NGƯỜI" + ("" if assigned else " (sửa được)"), font=BOLD, width=210, anchor="w"),
            ("File đã xếp sẵn tên: số người đếm theo tên trong file (chỉ để xem). '🎲 Xếp lịch lễ' lấy đúng tên trong file, "
             "muốn đổi người thì sửa ở bảng nháp bên dưới." if assigned else
             "Số người từng ca từng ngày đọc từ file (Phòng 1). Sửa trực tiếp trong ô rồi bấm '🎲 Xếp lịch lễ'. "
             "Số đã sửa được lưu lại cùng kế hoạch khi bấm Xếp lịch lễ.")).grid(row=0, column=0, padx=3, pady=3, sticky="w")
        for j, x in enumerate(plan["days"], start=1):
            dd = datetime.date.fromisoformat(x["date"])
            head = f"{xl.VN_WD[dd.weekday()]}\n{dd:%d/%m/%Y}" + (f"\nÂL {x['lunar']}" if x.get("lunar") else "")
            lb = ctk.CTkLabel(f, text=head, font=("Segoe UI", 11, "bold"), width=W, fg_color="#7F1D1D", corner_radius=4)
            lb.grid(row=0, column=j, padx=2, pady=3, sticky="nsew")
            if x.get("shared"):
                tip(lb, "Ô gộp trải cả 2 phòng trong file = cả 2 phòng chỉ cần 1 người -> Phòng 1 xếp, làm Ca 3 (8h-17h).")
        for i, (key, name) in enumerate((("ca1", n1), ("ca2", n2)), start=1):
            ctk.CTkLabel(f, text=name, font=SMALL, width=210, anchor="w",
                         wraplength=205, justify="left").grid(row=i, column=0, padx=3, pady=2, sticky="w")
            for j, x in enumerate(plan["days"], start=1):
                e = ctk.CTkEntry(f, width=W, height=26, font=SMALL, justify="center")
                e.insert(0, str(x.get(key, 0)))
                if assigned:
                    e.configure(state="disabled")       # file đã xếp tên: số người chỉ để xem
                e.grid(row=i, column=j, padx=2, pady=2)
                self.hol_entries[(x["date"], key)] = e
        # Bảng nháp
        tip(ctk.CTkLabel(f, text="BẢNG NHÁP (sửa tay)", font=BOLD, width=210, anchor="w"),
            "Mỗi ô = 1 ca của 1 ngày, mỗi NV 1 dòng. Sửa tay thoải mái trước khi xuất ảnh / nhập CCS / chốt - tool lấy đúng nội dung "
            "đang hiện trong ô.").grid(row=3, column=0, padx=3, pady=(14, 3), sticky="w")
        if cells is None:
            ctk.CTkLabel(f, text="Chưa xếp - bấm '🎲 Xếp lịch lễ' (hoặc '📂 Mở lịch lễ đã chốt').", font=SMALL,
                         text_color="#94A3B8").grid(row=3, column=1, columnspan=6, padx=3, pady=(14, 3), sticky="w")
            self.hol_draft_on = False
            return
        self.hol_draft_on = True
        rows = [(xl.HOL_CA1_ID, n1), (xl.HOL_CA2_ID, n2), (xl.HOL_RESERVE_ID, "Dự phòng (không nhập CCS)")]
        for i, (sid, name) in enumerate(rows, start=4):
            ctk.CTkLabel(f, text=name, font=SMALL, width=210, anchor="w", wraplength=205, justify="left",
                         text_color="#94A3B8" if sid == xl.HOL_RESERVE_ID else None).grid(row=i, column=0, padx=3, pady=2, sticky="nw")
            for j, x in enumerate(plan["days"], start=1):
                accs = cells.get((x["date"], sid), [])
                box = ctk.CTkTextbox(f, width=W, height=max(48, min(220, 20 * max(1, len(accs)) + 12)), font=("Consolas", 11))
                box.insert("1.0", "\n".join(accs))
                box.grid(row=i, column=j, padx=2, pady=2, sticky="n")
                self.hol_boxes[(x["date"], sid)] = box
        self._render_hol_work(f, row=8, cells=cells, ncols=len(plan["days"]) + 1)

    def _render_hol_work(self, f, row, cells, ncols):
        """Phân việc ngày lễ: mỗi người trong mỗi ca mỗi ngày 1 dòng - việc chính + bật / tắt kiêm Chat / Mail"""
        self._hol_sync_work(cells)
        head = ctk.CTkFrame(f, fg_color="transparent")
        head.grid(row=row, column=0, columnspan=ncols, sticky="w", pady=(16, 4))
        tip(ctk.CTkLabel(head, text="PHÂN VIỆC (Nghe / Gọi đi / Chat / Mail)", font=("Segoe UI", 12, "bold")),
            "Giống phân việc Thứ 7 - CN: việc chính mặc định theo tab NV Phòng 1 (chỉ chọn được việc NV được tick), bật / tắt kiêm "
            "+Chat / +Mail (tím = đang kiêm). Hiện trên ảnh lịch lễ, KHÔNG nhập lên CCS. Số người kiêm Chat / Mail của 2 ca lễ "
            "theo ô 'Số người kiêm Chat / Mail' ở tab Ca trực.").pack(side="left")
        tip(ctk.CTkButton(head, text="↻ Cập nhật theo bảng nháp", width=170, height=26, fg_color="#334155",
                          command=lambda: self._render_holiday(self._hol_cells())),
            "Sau khi sửa tên trong bảng nháp: vẽ lại danh sách phân việc (giữ phần đã chọn, người mới lấy việc theo cấu hình).").pack(
            side="left", padx=8)
        tip(ctk.CTkButton(head, text="🎲 Chọn lại người kiêm Chat / Mail", width=220, height=26, fg_color="#334155",
                          command=self._hol_reroll),
            "Giữ việc chính, chọn lại ngẫu nhiên người kiêm Chat / Mail cho đủ số của từng ca (chỉ người có tick Chat / Mail).").pack(
            side="left")
        box = ctk.CTkFrame(f, fg_color="transparent")
        box.grid(row=row + 1, column=0, columnspan=ncols, sticky="w")
        label_of = {g: lab for g, lab in xl.GROUPS}
        from_label = {lab: g for g, lab in xl.GROUPS}
        names = {s["id"]: s["name"] for s in self.cfg["shifts"]}
        ON, OFF = "#6D28D9", "#334155"
        r = 0
        for x in self.hol_plan.get("days", []):
            dd = datetime.date.fromisoformat(x["date"])
            for sid in (xl.HOL_CA1_ID, xl.HOL_CA2_ID):
                for a in cells.get((x["date"], sid), []):
                    wk = self.hol_work.get(xl.work_key(a, x["date"], sid))
                    if wk is None:
                        continue
                    ctk.CTkLabel(box, text=f"{xl.fmt_day(dd)} · {names.get(sid, sid).replace('Ngày lễ - ', '')}",
                                 font=SMALL, width=230, anchor="w").grid(row=r, column=0, padx=3, pady=1, sticky="w")
                    ctk.CTkLabel(box, text=a, font=("Segoe UI", 11, "bold"), width=110, anchor="w").grid(row=r, column=1, padx=3)
                    allowed = xl.allowed_groups(self.cfg, a)
                    om = ctk.CTkOptionMenu(box, values=[label_of[g] for g, _ in xl.GROUPS if g in allowed or g == wk["primary"]],
                                           width=90, height=24, font=SMALL,
                                           command=lambda v, w_=wk: w_.update(primary=from_label[v]))
                    om.set(label_of[wk["primary"]])
                    om.grid(row=r, column=2, padx=3)
                    for c, (g, txt) in enumerate((("chat", "+Chat"), ("mail", "+Mail")), start=3):
                        can = g in allowed or g in wk["extras"]
                        btn = ctk.CTkButton(box, text=txt, width=56, height=24, font=SMALL,
                                            fg_color=ON if g in wk["extras"] else OFF, hover_color="#7C3AED",
                                            state="normal" if can else "disabled")

                        def _toggle(b=btn, gg=g, w_=wk):
                            if gg in w_["extras"]:
                                w_["extras"].remove(gg)
                            else:
                                w_["extras"].append(gg)
                            b.configure(fg_color=ON if gg in w_["extras"] else OFF)
                        btn.configure(command=_toggle)
                        if not can:
                            tip(btn, f"{a} chưa được cấu hình làm {xl.GROUP_LABEL[g]} (tick ở tab NV Phòng 1 nếu cần).")
                        btn.grid(row=r, column=c, padx=2)
                    r += 1
        if r == 0:
            ctk.CTkLabel(box, text="(chưa có người trong bảng nháp)", font=SMALL, text_color="#94A3B8").grid(row=0, column=0)

    def _hol_reroll(self):
        if not self._hol_need_draft():
            return
        cells = self._hol_cells()
        self._hol_sync_work(cells)
        self.hol_work, warns = xl.assign_extras(self.cfg, None, cells, self.hol_work, days=self._hol_days())
        for w in warns:
            self.log(f"[!] {w}")
        self._render_holiday(cells)
        self.log("[+] Đã chọn lại người kiêm Chat / Mail cho lịch lễ.")

    def _hol_plan_from_ui(self) -> bool:
        """Lấy số người đã sửa trên bảng vào kế hoạch (lưu lại). Ô không phải số -> báo lỗi"""
        for x in (self.hol_plan or {}).get("days", []):
            for key in ("ca1", "ca2"):
                e = self.hol_entries.get((x["date"], key))
                if e is None:
                    continue
                try:
                    x[key] = max(0, int(e.get().strip() or 0))
                except ValueError:
                    messagebox.showerror("Số người", f"Ngày {x['date']} - {key.upper()}: '{e.get()}' không phải số.", parent=self)
                    return False
        xl.save_holiday_plan(self.hol_plan)
        return True

    def _hol_cells(self) -> dict:
        cells = {}
        for key, box in self.hol_boxes.items():
            accs = []
            for ln in box.get("1.0", "end").splitlines():
                tok = ln.strip().split(" ")[0].strip(",;") if ln.strip() else ""
                if tok and tok.lower() not in (a.lower() for a in accs):
                    accs.append(tok)
            cells[key] = accs
        return cells

    def _hol_need_draft(self) -> bool:
        if not self.hol_plan or not self.hol_draft_on:
            messagebox.showinfo("Lịch trực lễ", "Chưa có bảng nháp lịch lễ - Import file rồi bấm '🎲 Xếp lịch lễ'.", parent=self)
            return False
        return True

    def _hol_conflicts_ok(self, action) -> bool:
        """1 người 2 ca cùng ngày (Ca 3 + Ca 4 trùng giờ) -> hỏi lại"""
        cells = self._hol_cells()
        dup = []
        for x in self.hol_plan["days"]:
            a = {v.lower() for v in cells.get((x["date"], xl.HOL_CA1_ID), [])}
            b = {v.lower() for v in cells.get((x["date"], xl.HOL_CA2_ID), [])}
            ok = {v.lower() for v in ((x.get("names") or {}).get("both") or [])}    # file ghi '08h00 - 21h00' = cố ý cả 2 ca
            dup += [f"{x['date']}: {v}" for v in sorted((a & b) - ok)]
        if not dup:
            return True
        return messagebox.askyesno("Trùng ca", "Có người làm cả Ca 3 và Ca 4 cùng ngày (trùng giờ 12h-17h):\n\n" + "\n".join(dup[:15])
                                   + f"\n\nVẫn {action}?", parent=self)

    def do_hol_import(self):
        path = filedialog.askopenfilename(parent=self, title="Chọn file kế hoạch trực lễ",
                                          filetypes=[("Excel", "*.xlsx *.xlsm"), ("Tất cả", "*.*")])
        if not path:
            return
        try:
            blocks = xl.parse_holiday_file(path)
        except Exception as e:
            messagebox.showerror("Import", f"Không đọc được file:\n{(str(e).splitlines() or ['?'])[0][:200]}\n\n"
                                           "File .xls (Excel cũ) thì Save As .xlsx rồi import lại.", parent=self)
            return
        if not blocks:
            messagebox.showerror("Import", "Không thấy bảng kế hoạch nào (ô 'Phòng' + các cột ngày + dòng 'Phòng 1' / 'Ca 1').",
                                 parent=self)
            return
        if len(blocks) == 1:
            self._hol_use_block(blocks[0], path)
            return
        win = ctk.CTkToplevel(self)
        win.title("Chọn đợt lễ")
        win.geometry("520x" + str(120 + 44 * len(blocks)))
        win.after(150, win.focus_force)
        ctk.CTkLabel(win, text="File có nhiều đợt lễ - chọn đợt cần xếp:", font=("Segoe UI", 13, "bold")).pack(pady=(12, 6))
        for b in blocks:
            tot1, tot2 = sum(x["ca1"] for x in b["days"]), sum(x["ca2"] for x in b["days"])
            ctk.CTkButton(win, text=f"{b['title']}  ·  sheet '{b['sheet']}'  ·  {tot1} lượt Ca 1, {tot2} lượt Ca 2", height=34,
                          command=lambda bb=b: (win.destroy(), self._hol_use_block(bb, path))).pack(fill="x", padx=14, pady=4)

    def _hol_use_block(self, block, path):
        import os
        self.hol_plan = {"title": block["title"], "source": os.path.basename(path), "days": block["days"],
                         "mode": block.get("mode", "count")}
        xl.save_holiday_plan(self.hol_plan)
        self.hol_work = {}
        dates = [datetime.date.fromisoformat(x["date"]) for x in block["days"]]
        added = xl.sync_holidays(dates)
        if self.hol_plan["mode"] == "assigned":
            self.log(f"[+] Đã import lịch trực lễ ĐÃ XẾP TÊN {block['title']}: " + "; ".join(
                f"{x['date'][8:]}/{x['date'][5:7]}: Ca 3 = {', '.join(x['names'][xl.HOL_CA1_ID]) or '-'}"
                f" | Ca 4 = {', '.join(x['names'][xl.HOL_CA2_ID]) or '-'}"
                + (f" | dự phòng {', '.join(x['names'][xl.HOL_RESERVE_ID])}" if x["names"][xl.HOL_RESERVE_ID] else "")
                for x in block["days"]))
        else:
            self.log(f"[+] Đã import kế hoạch trực lễ {block['title']} (Phòng 1): "
                     + "; ".join(f"{x['date'][8:]}/{x['date'][5:7]}: Ca1={x['ca1']} Ca2={x['ca2']}"
                                 + (" (chung 2 phòng)" if x["shared"] else "") for x in block["days"]))
        for n in block.get("notes") or []:
            self.log(f"[!] Import: {n} - kiểm tra lại.")
        self.log(f"[i] Danh sách ngày lễ (task 2 / 2.2 / lịch tuần): " + (f"đã thêm {', '.join(added)}." if added else
                                                                          "các ngày này đã có sẵn, không thêm."))
        res = xl.load_holiday_finalized(self.hol_plan)
        self._render_holiday(res[0] if res else None)
        self._refresh_plan_info()           # ô chọn ngày nghỉ phép có thêm các ngày lễ

    def do_hol_schedule(self):
        if not self.hol_plan:
            messagebox.showinfo("Lịch trực lễ", "Chưa có kế hoạch - bấm '📥 Import file trực lễ'.", parent=self)
            return
        if not self._hol_plan_from_ui():
            return
        if self.hol_draft_on and not messagebox.askyesno("Xếp lại", "Xếp lại từ đầu? Phần đã sửa tay chưa chốt sẽ mất.", parent=self):
            return
        self._commit_shift()
        leave = {k: {a.lower() for a in v} for k, v in self.leave.items()}
        draft = xl.schedule_holiday(self.cfg, self.hol_plan, leave, done=xl.load_done())
        # Phân việc: việc chính theo cấu hình NV + chọn người kiêm Chat / Mail theo số người của 2 ca lễ (tab Ca trực)
        self.hol_work, warns = xl.assign_extras(self.cfg, None, draft["cells"], {}, days=self._hol_days())
        for w in draft["warnings"] + warns:
            self.log(f"[!] {w}")
        n = sum(len(v) for (d, s), v in draft["cells"].items() if s != xl.HOL_RESERVE_ID)
        self.log(f"[+] Đã {'lấy lịch đã xếp trong file' if self.hol_plan.get('mode') == 'assigned' else 'xếp lịch trực lễ'} "
                 f"{self.hol_plan['title']}: {n} lượt. Sửa tay / phân việc nếu cần rồi xuất ảnh / nhập CCS / chốt.")
        self._render_holiday(draft["cells"])

    def do_hol_load(self):
        if not self.hol_plan:
            return
        res = xl.load_holiday_finalized(self.hol_plan)
        if not res:
            messagebox.showinfo("Lịch trực lễ", "Đợt lễ này chưa có lịch nào được ✔ Chốt.", parent=self)
            return
        if self.hol_draft_on and not messagebox.askyesno("Mở lịch đã chốt", "Thay bảng nháp đang mở bằng lịch đã chốt?", parent=self):
            return
        self.hol_work = res[2]
        self._render_holiday(res[0])
        self.log(f"[+] Đã mở lịch trực lễ đã chốt{(' lúc ' + res[1]) if res[1] else ''}.")

    def do_hol_image(self):
        if not self._hol_need_draft() or not self._hol_conflicts_ok("xuất ảnh"):
            return
        cells = self._hol_cells()
        self._hol_sync_work(cells)
        html, width = xl.build_holiday_image_html(self.cfg, self.hol_plan, cells, self.hol_work)
        d0 = self.hol_plan["days"][0]["date"].replace("-", "")
        path = xl.output_path(f"Lich_truc_Le_{d0}_{datetime.datetime.now():%H%M%S}.png")

        def _job():
            return xl.render_png(html, path, width=width)

        def _done(p):
            if p:
                self.hol_png = p
                self.log(f"[+] Đã lưu ảnh lịch lễ: {p}")
                self._log_fallback(p)
                try:
                    import os
                    os.startfile(p)
                except Exception:
                    pass
        self.run_bg(_job, _done, "Xuất ảnh lịch trực lễ")

    def do_hol_copy(self):
        if not self.hol_png:
            messagebox.showinfo("Chưa có ảnh", "Bấm '🖼 Xuất ảnh lịch lễ' trước.", parent=self)
            return
        try:
            xl.copy_image_to_clipboard(self.hol_png)
            self.log("[+] Đã copy ảnh lịch lễ vào bộ nhớ tạm (Ctrl+V để dán).")
        except Exception as e:
            self.log(f"[-] Không copy được ảnh: {e}")

    def do_hol_push(self):
        if not self._hol_need_draft() or not self._hol_conflicts_ok("nhập lên CCS"):
            return
        self._commit_shift()
        items, notes = xl.holiday_push_items(self.cfg, self._hol_cells())
        self._run_push(items, notes)

    # ---------- Số liệu sau lễ ----------
    def do_hol_stats(self):
        if not self.hol_plan:
            messagebox.showinfo("Số liệu đợt lễ", "Chưa có đợt lễ - Import file của đợt đó trước (đợt cũ cũng được).", parent=self)
            return
        today = datetime.date.today()
        days = [x for x in self.hol_plan["days"] if datetime.date.fromisoformat(x["date"]) < today]
        if not days:
            messagebox.showinfo("Số liệu đợt lễ", "Các ngày của đợt này chưa qua - trực xong rồi chạy.", parent=self)
            return
        res = xl.load_holiday_finalized(self.hol_plan)
        cells, work = (res[0], res[2]) if res else (None, {})
        d0, d1 = datetime.date.fromisoformat(days[0]["date"]), datetime.date.fromisoformat(days[-1]["date"])
        name = xl.holiday_name(days)
        self._run_hol_stats(f"{name + ' · ' if name else ''}{d0:%d/%m} - {d1:%d/%m/%Y}", days, cells, work)

    def do_hol_range(self):
        win = ctk.CTkToplevel(self)
        win.title("Số liệu đợt lễ cũ")
        win.geometry("460x250")
        win.after(150, win.focus_force)
        ents = {}
        for i, (key, lab, val) in enumerate((("name", "Tên đợt (vd Lễ 30/4 - 1/5/2026)", ""),
                                             ("from", "Từ ngày (dd/mm/yyyy)", ""), ("to", "Đến ngày (dd/mm/yyyy)", ""))):
            ctk.CTkLabel(win, text=lab, font=SMALL).grid(row=i, column=0, padx=10, pady=8, sticky="w")
            e = ctk.CTkEntry(win, width=200, font=SMALL)
            e.insert(0, val)
            e.grid(row=i, column=1, padx=10, pady=8)
            ents[key] = e

        def _ok():
            try:
                d0 = datetime.datetime.strptime(ents["from"].get().strip(), "%d/%m/%Y").date()
                d1 = datetime.datetime.strptime(ents["to"].get().strip(), "%d/%m/%Y").date()
            except ValueError:
                messagebox.showerror("Ngày", "Ngày phải có dạng dd/mm/yyyy.", parent=win)
                return
            if d1 < d0 or (d1 - d0).days > 20 or d1 >= datetime.date.today():
                messagebox.showerror("Ngày", "Khoảng ngày không hợp lệ (đến ≥ từ, tối đa 21 ngày, các ngày phải đã qua).", parent=win)
                return
            days = [{"date": (d0 + datetime.timedelta(days=k)).isoformat(), "lunar": ""} for k in range((d1 - d0).days + 1)]
            name = ents["name"].get().strip() or f"{d0:%d/%m} - {d1:%d/%m/%Y}"
            win.destroy()
            self._run_hol_stats(name, days, None, {})
        ctk.CTkButton(win, text="📈 Lấy số liệu (MySQL + lịch CCS)", command=_ok).grid(row=3, column=0, columnspan=2, pady=14)

    def _run_hol_stats(self, title, days, cells, work):
        """cells None = lấy nhân sự từ lịch CCS (đợt chưa chốt trong tool); việc chính theo tab NV Phòng 1"""
        mysql_cfg = self._mysql_cfg()
        if not mysql_cfg:
            messagebox.showerror("Thiếu MySQL", "Chưa có mật khẩu MySQL tổng đài - nhập ở card 2.1 > '⚙ Cài đặt MySQL'.", parent=self)
            return
        creds = self.ccs_creds()
        if not creds:
            return
        self._commit_shift()
        cfg = self.cfg
        dates = [datetime.date.fromisoformat(x["date"]) for x in days]
        staff_accs = read_config().get("work59_all_accs") or [s["acc"] for s in cfg["staff"]]
        source = "lịch lễ đã chốt trong tool" if cells is not None else "lịch CCS"
        self.log(f"[*] Lấy số liệu đợt lễ {title} ({len(dates)} ngày) - nhân sự theo {source}...")

        def _job():
            from playwright.sync_api import sync_playwright
            calls = xl.count_holiday_calls(dates, mysql_cfg, self.log, self.stop_event)
            # Ngày tổng đài chạy hàng đợi Tết (2 phòng nghe chung) -> cần cả người phòng khác trên lịch CCS
            shared = [d for d in dates if xl.shared_queue_day(calls.get(d.isoformat(), {}))]
            others = {}
            with sync_playwright() as p:
                browser, page = xl.open_ccs_session(p, creds[0], creds[1], self.log, self.stop_event)
                try:
                    cc = cells
                    read_days = dates if cc is None else shared
                    if read_days:
                        staff = xl.read_ccs_holiday_staff(page, cfg, read_days, self.log, self.stop_event)
                        others = {d: m.pop("_other", []) for d, m in staff.items()}
                        if cc is None:
                            cc = {(d, sid): accs for d, m in staff.items() for sid, accs in m.items()}
                    xls = xl.read_xl_days(page, dates, staff_accs, self.log, self.stop_event)
                finally:
                    browser.close()
            period = xl.build_holiday_period(cfg, title, days, cc, work, calls, xls, source, others)
            xl.save_holiday_period(period)
            # Mỗi lần 1 file mới (kèm giờ): file cũ đang mở trong Excel thì vẫn ghi được
            path = xl.output_path(f"So_lieu_truc_le_{period['id'].replace('-', '')}_{datetime.datetime.now():%H%M%S}.xlsx")
            path = xl.export_holiday_report(period, path)
            return period, path

        def _done(res):
            if not res:
                return
            period, path = res
            for rec in period["days"]:
                t = xl._day_totals(rec)
                self.log(f"[i] {rec['date'][8:]}/{rec['date'][5:7]}: gọi {t['total']}, ĐƯ {t['du']}, CĐƯ {t['cdu']}, "
                         + (f"tỷ lệ {t['rate'] * 100:.2f}%" if t["rate"] is not None else "tỷ lệ -")
                         + f" · NV Nghe {xl.day_nghe(rec)} ({', '.join(rec['nghe']) or '-'}) · NV gọi {len(rec['goi'])} "
                         f"({', '.join(rec['goi']) or '-'}) · Tổng xử lý {rec.get('xl') if rec.get('xl') is not None else '?'}"
                         + (f" · {xl.day_note(rec)}" if rec.get("p2") else ""))
            self.log(f"[+] Đã lưu số liệu đợt lễ '{period['title']}' và xuất Excel: {path}")
            self._log_fallback(path)
            try:
                import os
                os.startfile(path)
            except Exception:
                pass
        self.run_bg(_job, _done, f"Số liệu đợt lễ {title}")

    def do_hol_view(self):
        stats = xl.load_holiday_stats()
        if not stats:
            messagebox.showinfo("Số liệu đã lưu", "Chưa lưu số liệu đợt lễ nào.", parent=self)
            return
        win = ctk.CTkToplevel(self)
        win.title("Số liệu các đợt lễ đã lưu")
        win.geometry("1180x620")
        win.after(150, win.focus_force)
        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=8)
        labels = {f"{p['title']}  ({p['days'][0]['date'][8:]}/{p['days'][0]['date'][5:7]} - "
                  f"{p['days'][-1]['date'][8:]}/{p['days'][-1]['date'][5:7]}/{p['days'][-1]['date'][:4]})": pid
                  for pid, p in sorted(stats.items(), reverse=True) if p.get("days")}
        box = ctk.CTkTextbox(win, font=("Consolas", 12), wrap="none")

        def _show(label):
            p = stats[labels[label]]
            lines = [f"{p['title']} · nhân sự theo {p.get('staff_source', '?')} · lấy lúc {p.get('run_at', '?')}", "",
                     f"{'Ngày':<16}{'ÂL':<7}{'Gọi':>6}{'CĐƯ':>6}{'Nháy':>6}{'ĐƯ':>6}{'Tỷ lệ':>9}{'Nghe':>6}{'TB':>5}{'Gọi đi':>8}"
                     f"{'XL':>6}{'TB XL':>7}   NV Nghe / NV gọi"]
            for rec in p["days"]:
                d = datetime.date.fromisoformat(rec["date"])
                t = xl._day_totals(rec)
                n1, n2, x_ = xl.day_nghe(rec), len(rec["goi"]), rec.get("xl")
                wd = "CN" if d.weekday() == 6 else f"T{d.weekday() + 2}"
                rate = f"{t['rate'] * 100:.2f}%" if t["rate"] is not None else "-"
                tb = str(round(t["du"] / n1)) if n1 else "-"
                xl_txt = str(x_) if x_ is not None else "?"
                tb_xl = str(round(x_ / n2)) if (x_ is not None and n2) else "-"
                staff_txt = (f"{', '.join(rec['nghe']) or '-'} / {', '.join(rec['goi']) or '-'}"
                             + (f"   [{xl.day_note(rec)}]" if rec.get("p2") else ""))
                lines.append(f"{d:%d/%m/%Y} {wd:<5}{rec.get('lunar', ''):<7}{t['total']:>6}{t['cdu']:>6}{t['nhay']:>6}{t['du']:>6}"
                             f"{rate:>9}{n1:>6}{tb:>5}{n2:>8}{xl_txt:>6}{tb_xl:>7}   {staff_txt}")
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", "\n".join(lines))
            box.configure(state="disabled")
        om = ctk.CTkOptionMenu(bar, values=list(labels), width=520, command=_show)
        om.pack(side="left")

        def _export():
            p = stats[labels[om.get()]]
            path = xl.output_path(f"So_lieu_truc_le_{p['id'].replace('-', '')}_{datetime.datetime.now():%H%M%S}.xlsx")
            try:
                path = xl.export_holiday_report(p, path)
            except PermissionError as e:
                messagebox.showerror("Excel", f"Không ghi được file Excel ({e}):\n{path}", parent=win)
                return
            self.log(f"[+] Đã xuất Excel số liệu đợt lễ: {path}")
            self._log_fallback(path)
            try:
                import os
                os.startfile(path)
            except Exception:
                pass

        def _delete():
            pid = labels[om.get()]
            if messagebox.askyesno("Xóa", f"Xóa số liệu đã lưu của đợt '{stats[pid]['title']}'?", parent=win):
                xl.delete_holiday_period(pid)
                win.destroy()
                self.log(f"[+] Đã xóa số liệu đợt lễ '{stats[pid]['title']}'.")
        ctk.CTkButton(bar, text="📄 Xuất Excel", width=120, command=_export).pack(side="left", padx=8)
        ctk.CTkButton(bar, text="🗑 Xóa đợt này", width=120, fg_color="#7F1D1D", command=_delete).pack(side="left")
        box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        om.set(next(iter(labels)))
        _show(om.get())

    def do_hol_suggest(self):
        if not self.hol_plan:
            messagebox.showinfo("Đề xuất", "Chưa có kế hoạch - Import file trực lễ trước.", parent=self)
            return
        sug, lines = xl.suggest_holiday_counts(self.cfg, self.hol_plan)
        for ln in lines:
            self.log(("[!] " if "⚠" in ln or "chưa" in ln else "[i] ") + ln)
        win = ctk.CTkToplevel(self)
        win.title("Đề xuất số người trực lễ")
        win.geometry("1000x560")
        win.after(150, win.focus_force)
        box = ctk.CTkTextbox(win, font=("Consolas", 12), wrap="word")
        box.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        box.insert("1.0", f"💡 ĐỀ XUẤT SỐ NGƯỜI - {self.hol_plan.get('title', '')}\n\n" + "\n".join(lines))
        box.configure(state="disabled")
        can = bool(sug) and any(sug.values()) and self.hol_plan.get("mode") != "assigned"

        def _apply():
            n = 0
            for (d_iso, key), e in self.hol_entries.items():
                s = sug.get(d_iso)
                if s:
                    e.delete(0, "end")
                    e.insert(0, str(s[key]))
                    n += 1
            self.log(f"[+] Đã điền số người đề xuất vào bảng ({n // 2} ngày). Kiểm tra lại rồi bấm '🎲 Xếp lịch lễ'.")
            win.destroy()
        tip(ctk.CTkButton(win, text="✔ Áp dụng vào bảng số người", width=220, fg_color="#047857", state="normal" if can else "disabled",
                          command=_apply),
            "Điền số đề xuất vào bảng SỐ NGƯỜI (Ca 3 = Nghe + gọi, Ca 4 = Nghe); ngày chưa đề xuất được giữ nguyên. "
            "File đã xếp tên thì không áp dụng (tool lấy đúng tên trong file).").pack(side="left", padx=10, pady=(0, 10))
        ctk.CTkButton(win, text="Đóng", width=80, fg_color="#334155", command=win.destroy).pack(side="right", padx=10, pady=(0, 10))

    def do_hol_finalize(self):
        if not self._hol_need_draft() or not self._hol_conflicts_ok("chốt lịch"):
            return
        cells = self._hol_cells()
        self._hol_sync_work(cells)
        xl.save_done(cells, self.hol_work)
        self.log(f"[+] Đã chốt lịch trực lễ {self.hol_plan['title']} "
                 f"({sum(len(v) for (d, s), v in cells.items() if s != xl.HOL_RESERVE_ID)} lượt, kèm phân việc) - "
                 "các đợt lễ sau sẽ dựa vào đây để cân đối.")

    # ==================== TAB THỐNG KÊ ====================
    def _build_stats_tab(self):
        t = self.tabs.tab("Thống kê")
        tip(ctk.CTkLabel(t, text="Số lượt mỗi NV đã làm từng ca trong các tuần đọc từ CCS (để tham khảo khi sửa tay; tool không xếp theo số này).",
                         font=SMALL, text_color="#94A3B8"),
            "Đếm theo 'Dòng ca trên bảng CCS' của từng ca, trong số tuần đã chọn ở tab Xếp lịch (ô 'Đọc lịch CCS ... tuần trước'). "
            "Cập nhật mỗi lần bấm Xếp tự động có tick Đọc lịch CCS, hoặc bấm '🔄 Đọc lịch CCS' bên dưới.").pack(anchor="w", padx=6)
        bar = ctk.CTkFrame(t, fg_color="transparent")
        bar.pack(fill="x", padx=6, pady=4)
        ctk.CTkLabel(bar, text="Đọc", font=SMALL).pack(side="left")
        self.e_stats_weeks = tip(ctk.CTkEntry(bar, width=50, height=28, font=SMALL),
                                 "Số tuần trước tuần đang xếp (tab Xếp lịch) cần đọc từ CCS, vd 4 hoặc 8. "
                                 "Càng nhiều tuần càng chạy lâu (mỗi tuần mở 1 trang CCS, khoảng 2 giây).")
        self.e_stats_weeks.insert(0, "8")
        self.e_stats_weeks.pack(side="left", padx=4)
        ctk.CTkLabel(bar, text="tuần trước", font=SMALL).pack(side="left")
        tip(ctk.CTkButton(bar, text="🔄 Đọc lịch CCS", width=140, height=28, fg_color="#2563EB", command=self.do_read_stats),
            "Đăng nhập CCS, đọc trang 'Lịch làm việc' các tuần trước (CHỈ ĐỌC, không ghi gì) rồi đếm số lượt mỗi NV đã làm "
            "từng ca. Không đổi bảng nháp đang mở. Ca không nhập CCS (vd hành chính sáng Thứ 7) không có trong thống kê này.").pack(
            side="left", padx=10)
        self.lbl_stats_info = ctk.CTkLabel(bar, text="", font=SMALL, text_color="#94A3B8")
        self.lbl_stats_info.pack(side="left", padx=10)
        self.stats_frame = ctk.CTkScrollableFrame(t, fg_color="#0F172A", orientation="vertical")
        self.stats_frame.pack(fill="both", expand=True, padx=6, pady=4)
        self._render_stats()            # chưa có số -> hiện hướng dẫn bấm nút

    def do_read_stats(self):
        base = self._base_date()
        if not base:
            return
        try:
            weeks = max(1, min(26, int(self.e_stats_weeks.get().strip() or 8)))
        except ValueError:
            messagebox.showerror("Số tuần", "Số tuần phải là số (1 - 26).", parent=self)
            return
        creds = self.ccs_creds()
        if not creds:
            return

        def _job():
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser, page = xl.open_ccs_session(p, creds[0], creds[1], self.log, self.stop_event)
                try:
                    return xl.read_history(page, base, weeks, self.log, self.stop_event)
                finally:
                    browser.close()

        def _done(hist):
            if hist is None:
                return
            self.history = hist
            self._render_stats()
            self.log(f"[+] Đã đọc lịch CCS {weeks} tuần trước tuần đang xếp - xem tab Thống kê.")
        self.run_bg(_job, _done, f"Đọc lịch CCS {weeks} tuần trước (Thống kê)")

    def _render_stats(self):
        """Bảng thống kê: nhóm cột Thứ 7 / Chủ nhật / Thứ 2-6, mỗi ca 1 cột (tên đầy đủ, xuống dòng) + cột Tổng mỗi nhóm"""
        f = self.stats_frame
        for w in f.winfo_children():
            w.destroy()
        if not self.history:
            self.lbl_stats_info.configure(text="")
            ctk.CTkLabel(f, text="Chưa đọc lịch CCS - bấm '🔄 Đọc lịch CCS' ở trên (hoặc '🎲 Xếp tự động' có tick 'Đọc lịch CCS').",
                         font=("Segoe UI", 13), text_color="#94A3B8").grid(row=0, column=0, padx=10, pady=20, sticky="w")
            return
        days = sorted(self.history)
        self.lbl_stats_info.configure(
            text=f"Lịch CCS từ {datetime.date.fromisoformat(days[0]):%d/%m/%Y} đến "
                 f"{datetime.date.fromisoformat(days[-1]):%d/%m/%Y} • số = số lượt (ngày) mỗi NV làm ca đó")
        groups = []
        for dk, lab, color in (("sat", "THỨ 7", "#1E3A5F"), ("sun", "CHỦ NHẬT", "#3B2F5C"), ("wd", "THỨ 2 - 6", "#1F3D33")):
            sh = [s for s in self.cfg["shifts"] if s["days"] == dk and s["ccs_row"]]
            if sh:
                groups.append((lab, color, sh))
        stats = dict(xl.history_stats(self.cfg, self.history))
        n_cols = sum(len(sh) + 1 for _, _, sh in groups)
        avail = max(900, self.winfo_width() - 80)       # bề ngang cửa sổ -> cột tự co cho vừa, không bị cắt
        W = max(64, min(110, (avail - 140) // max(1, n_cols)))
        FONT, BOLD = ("Segoe UI", 13), ("Segoe UI", 13, "bold")

        def cell(r, c, text, bg, fg="#E2E8F0", font=FONT, width=W, span=1, height=30, anchor="center"):
            lb = ctk.CTkLabel(f, text=text, fg_color=bg, text_color=fg, font=font, width=width, height=height, corner_radius=0,
                              anchor=anchor, wraplength=width - 8, justify="center")
            lb.grid(row=r, column=c, columnspan=span, sticky="nsew", padx=(0, 1), pady=(0, 1))
            return lb
        cell(0, 0, "NV", "#0B1220", font=BOLD, width=130, height=30)
        cell(1, 0, "", "#0B1220", width=130, height=56)
        col = 1
        for lab, color, sh in groups:
            cell(0, col, lab, color, font=BOLD, span=len(sh) + 1)
            for s in sh:
                short = " ".join(re.sub(r"Thứ 7|Chủ nhật|Thứ 2-6|Thứ 2 - 6", "", s["name"]).split()) or s["name"]
                tip(cell(1, col, short, color, font=("Segoe UI", 11, "bold"), height=56),
                    f"{s['name']}\nDòng ca CCS: {s['ccs_row']}")
                col += 1
            cell(1, col, "Tổng", color, fg="#FCD34D", font=("Segoe UI", 11, "bold"), height=56)
            col += 1
        for i, s in enumerate(self.cfg["staff"], start=2):
            row = stats.get(s["acc"], {})
            bg = "#111827" if i % 2 else "#172033"
            cell(i, 0, s["acc"], bg, font=BOLD, width=130, anchor="w")
            col = 1
            for lab, color, sh in groups:
                total = 0
                for x in sh:
                    n = row.get(x["name"], 0)
                    total += n
                    cell(i, col, str(n) if n else "·", bg, fg="#E2E8F0" if n else "#475569")
                    col += 1
                cell(i, col, str(total) if total else "·", bg, fg="#FCD34D" if total else "#475569", font=BOLD)
                col += 1
        # 2 ca cùng ngày cùng dòng CCS -> số bị đếm 2 lần (và lúc xếp / nhập CCS cũng thành 2 ca)
        seen = {}
        for s in self.cfg["shifts"]:
            if s["ccs_row"]:
                seen.setdefault((s["days"], xl.norm(s["ccs_row"])), []).append(s["name"])
        for (dk, _row), names in seen.items():
            if len(names) > 1:
                self.log(f"[!] {xl.DAY_LABEL[dk]}: {len(names)} ca cùng dòng CCS ({' / '.join(names)}) - thống kê đếm trùng, "
                         "xếp lịch và nhập CCS cũng coi là 2 ca. Xóa ca thừa ở tab Ca trực nếu không cố ý.")


class App(RosterUI, ctk.CTk):
    """Chạy riêng: python main_roster_demo.py"""

    def __init__(self):
        ctk.CTk.__init__(self)
        self._setup_roster()


class RosterWindow(RosterUI, ctk.CTkToplevel):
    """Cửa sổ con mở từ card '2.3 Xếp lịch trực Phòng 1' của tool chính (main_app_v2)"""

    def __init__(self, master, icon_path=None):
        ctk.CTkToplevel.__init__(self, master)
        self._setup_roster()
        if icon_path:       # CustomTkinter tự đặt biểu tượng mặc định cho cửa sổ phụ sau ~200ms -> đặt lại sau đó
            self.after(250, lambda: self.winfo_exists() and self.iconbitmap(icon_path))
        self.after(150, self.focus_force)   # CTkToplevel hay mở nằm sau cửa sổ chính
        self.lift()


if __name__ == "__main__":
    App().mainloop()
