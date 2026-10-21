"""
Task 8 - Cửa sổ 'Tiếp nhận chat Vala -> chuyển hồ sơ cho NV' (mở từ card Task 8 ở cuối danh sách của tool chính).
Chạy riêng để thử: python main_vala_relay.py
"""
import datetime
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import customtkinter as ctk
import ui_style
ui_style.install()

from app_config import read_config, load_secret
import task_vala_relay as vr

HELP_TEXT = """TASK 8 - TIẾP NHẬN CHAT VALA, CHUYỂN HỒ SƠ CHO NV XỬ LÝ ƯU TIÊN

TOOL LÀM GÌ
Theo dõi các box chat Vala đã cấu hình. Khi có người dán link hồ sơ CCS (link có Work_Id=59 / 439 / 566 / 170 ...) kèm tin mô tả vấn đề liền sau, tool:
 1. Mở link trên CCS, xem bảng 'Danh sách ICD': hồ sơ ĐANG MỞ hay ĐÃ ĐÓNG (biểu tượng ổ khóa cột TT) và NV XLC là ai.
 2. Hồ sơ ĐANG MỞ: chuyển tiếp cả 2 tin (tin link + tin mô tả) cho NV XLC (nhắn riêng trên Vala), rồi bấm like tin gốc để báo đã tiếp nhận.
    Nếu chưa chia cho ai: chuyển cho 'Acc nhận mặc định' (tab Cấu hình).
 3. Hồ sơ ĐÃ ĐÓNG: NV đã xử lý xong -> không chuyển nữa, chỉ bấm like.
 3a. TIN REPLY NHẮC GẤP (reply vào tin link: 'Chưa có ai hỗ trợ, KH cần gấp'): tool lấy hồ sơ trong tin được reply, mở hồ sơ:
    - Đang mở: nhắn riêng cho NV XLC (chưa chia: acc nhận mặc định) 1 tin gồm LINK HỒ SƠ + NỘI DUNG NHẮC nguyên văn của người reply + dòng
      'A/E ưu tiên nhé' (sửa ở tab Cấu hình), rồi like tin reply. Cùng hồ sơ nhắc lại trong 10 phút (cấu hình được): chỉ like, không gửi trùng.
    - Đã đóng: chỉ like. Lỗi: chỉ ghi log. Câu nhắc không kèm link / reply vào tin text (không biết nhắc hồ sơ nào): tool CHỈ THẢ LIKE
      (không chuyển cho ai, không soạn / trả lời gì vào box) và ghi nhật ký, cột 'Cách tìm' = Tin nhắc.
 3b. TIN CHỈ CÓ TEXT (NV quên / chưa kịp chat link), dạng 'MST ..., SĐT ..., Vấn đề KH ...':
    - Tin vừa đăng thì chờ N phút (tab Cấu hình, mặc định 2) xem NV có chat link không. Link đến kịp -> xử lý theo link (chuyển link kèm tin text).
    - Hết hạn chờ: tra CCS bằng TẤT CẢ các số trong tin (không phân biệt SĐT / MST vì 2 loại số rất giống nhau: thử từng số theo SĐT, số 10 / 13 chữ số thử thêm theo MST) -> tìm ICD ĐANG MỞ có MST + SĐT khớp HẾT (trong trang hồ sơ khách) và nội dung vấn đề đúng ngữ cảnh so với cột 'Nội dung xử lý' (NKXL) của ICD
      (không cần giống từng chữ; ngưỡng ở tab Cấu hình). Nhiều ICD khớp: lấy ICD mới nhất.
    - Tìm được: nhắn riêng cho NV XLC (link ICD + text của NV chat) rồi like tin text. Cột 'Cách tìm' ghi SĐT.
    - Không ra hồ sơ / không có ICD khớp: ghi log, thử lại ở lượt sau (tối đa N lượt) rồi ghi 'Lỗi - cần xử lý tay'.
    - Link đến muộn, không liền kề tin text: tool so ICD của link với tin text trong box. Đã chuyển theo SĐT / khớp nội dung ->
      chỉ like tin link, KHÔNG chuyển lại (cột 'Cách tìm': Link (đã chuyển theo SĐT)). Chưa xử lý tin text -> gộp: chuyển link kèm tin text.
 4. Không mở được hồ sơ / không nhận ra trạng thái / lỗi: KHÔNG chuyển, KHÔNG like, chỉ ghi vào nhật ký (kết quả 'Lỗi - cần xử lý tay') để bạn tự xử lý.
Mọi hồ sơ được ghi vào tab 'Nhật ký chuyển' (Thời gian, Link hồ sơ, Acc nhận việc, Kết quả, Box, Ghi chú) và tab 'Thống kê'.

CÁCH DÙNG
 1. Tab ⚙ Cấu hình: nhập tên box chat (mỗi dòng 1 box, ĐÚNG NGUYÊN VĂN như trên Vala), các Work_Id, acc nhận mặc định -> 💾 Lưu.
 2. Dùng tài khoản CCS / mật khẩu ở ⚙ CÀI ĐẶT CHUNG của tool chính (cũng là tài khoản đăng nhập Vala).
 3. LẦN ĐẦU: để tick '🧪 Chạy thử', bấm ▶ Bắt đầu. Chrome hiện lên, đăng nhập Vala + nhập OTP 1 lần (profile Chrome riêng của Task 8 nhớ đăng nhập).
    Chạy thử chỉ GHI LOG 'sẽ làm gì' cho các tin đang có trong box, không chuyển, không like. Kiểm tra log và tab Nhật ký xem nhận diện đúng chưa.
 4. Đúng rồi thì bỏ tick 'Chạy thử' -> Lưu -> Bắt đầu để chạy thật.
 5. Chạy liên tục: quét xong nghỉ N phút (tab Cấu hình) rồi quét lại tới khi bấm ⏹ Dừng. Sửa cấu hình khi đang chạy: có tác dụng từ lượt quét sau.

LƯU Ý
 • Chạy thật lần đầu với 1 box: mặc định 'bỏ qua tin có sẵn' - chỉ xử lý tin MỚI từ lúc bắt đầu theo dõi (tránh chuyển lại đống tin cũ).
 • Mỗi tin chỉ xử lý 1 lần (nhớ trong vala_relay_state.json cạnh config.json).
 • Trước khi gửi, tool kiểm tra hộp Chuyển tiếp có đúng người 'Tên (acc)'. Không thấy -> KHÔNG gửi, ghi lỗi.
 • Bấm Gửi xong tool đợi vài giây rồi mới đóng hộp.
 • Task 8 dùng chung profile Chrome 'User Data PPC' với task báo cáo / KPI gửi Vala (đăng nhập + OTP 1 lần là đủ),
   nên không chạy cùng lúc với các task đó.
 • Nếu Vala đổi giao diện làm tool không thấy nút ('...', like): xem log, file HTML + ảnh chụp lưu trong thư mục logs (log có đường dẫn) và báo lại để chỉnh.
 • Số lần bấm like: mặc định 1. Nếu thử thấy chưa ra like, đặt 2 ở tab Cấu hình.
"""


class Tip:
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
            tk.Label(tw, text=self.text, justify="left", wraplength=460, bg="#1E293B", fg="#E2E8F0", relief="solid", bd=1,
                     font=("Segoe UI", 9), padx=8, pady=5).pack()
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


def tip(w, text):
    Tip(w, text)
    return w


class ValaRelayWindow(ctk.CTkToplevel):
    def __init__(self, master, icon_path=None):
        super().__init__(master)
        self.title("Task 8 - Tiếp nhận chat Vala → chuyển hồ sơ cho NV")
        self.geometry("1100x760")
        self.minsize(900, 600)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.worker = None
        # Thanh chọn mục: các nút riêng rời nhau, mục đang mở tô xanh đậm (thay cho thanh tab nhỏ của CTkTabview)
        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 4))
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self._pages, self._nav_btns = {}, {}
        for name, builder in (("Chạy", self._build_run), ("Cấu hình", self._build_cfg), ("Nhật ký chuyển", self._build_log),
                              ("Thống kê", self._build_stats), ("Hướng dẫn", self._build_help)):
            page = ctk.CTkFrame(body, fg_color="transparent")
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_columnconfigure(0, weight=1)
            page.grid_rowconfigure(0, weight=1)
            # Trang Cấu hình dài -> cho cuộn
            inner = (ctk.CTkScrollableFrame(page, fg_color="transparent") if name == "Cấu hình"
                     else ctk.CTkFrame(page, fg_color="transparent"))
            inner.grid(row=0, column=0, sticky="nsew")
            builder(inner)
            self._pages[name] = page
            b = ctk.CTkButton(nav, text=name, role="secondary", width=150, height=40, font=ctk.CTkFont(size=14, weight="bold"),
                              command=lambda n=name: self.show_page(n))
            b.pack(side="left", padx=(0, 10))
            self._nav_btns[name] = b
        self.show_page("Chạy")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._poll)
        if icon_path:
            self.after(250, lambda: self.winfo_exists() and self.iconbitmap(icon_path))
        self.after(150, self.focus_force)
        self.lift()
        self.load_cfg_to_ui()

    def show_page(self, name):
        self._pages[name].tkraise()
        for n, b in self._nav_btns.items():
            b.set_role("primary" if n == name else "secondary")
        if name == "Nhật ký chuyển":
            self.refresh_log()
        elif name == "Thống kê":
            self.refresh_stats()

    # ---------- chạy nền ----------
    def log(self, text):
        self.q.put(("log", str(text)))

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", f"{datetime.datetime.now():%H:%M:%S}  {data}\n", self._log_tag(data))
                    if int(self.log_box.index("end-1c").split(".")[0]) > 3000:
                        self.log_box.delete("1.0", "500.0")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                    if data.startswith("[Task 8] ") and ("[+]" in data or "[-]" in data):
                        self.refresh_log()
                elif kind == "done":
                    self._set_running(False)
                    self.refresh_log()
                    self.refresh_stats()
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(200, self._poll)

    @staticmethod
    def _log_tag(text) -> str:
        """Loại dòng log -> tên màu: cần xử lý tay / cảnh báo (cam), lỗi (đỏ), thành công (xanh lá), chạy thử / thông tin (xanh dương)"""
        low = text.lower()
        if "cần xử lý tay" in low or "thử lại" in low or "[!]" in low:
            return "manual"
        if "[-]" in text or "lỗi" in low or "dừng do lỗi" in low or "không mở được" in low:
            return "err"
        if "[+]" in text or "[✔]" in text:
            return "ok"
        if "[i]" in text or "chạy thử" in low or "chờ nv" in low or "chờ lượt" in low:
            return "info"
        if "lượt quét" in low or "bắt đầu theo dõi" in low or "nghỉ " in low:
            return "head"
        return ""

    def _set_running(self, running):
        self.btn_start.configure(state="disabled" if running else "normal")
        self.btn_once.configure(state="disabled" if running else "normal")
        self.btn_stop.configure(state="normal" if running else "disabled")
        self.lbl_state.configure(text="ĐANG CHẠY" if running else "Đang dừng", text_color="#2E9E57" if running else "#94A3B8")

    def _start(self, once):
        if self.worker and self.worker.is_alive():
            return
        user, pwd = read_config().get("ccs_user", "").strip(), load_secret("ccs_pass")
        if not user or not pwd:
            messagebox.showwarning("Thiếu tài khoản", "Chưa có tài khoản / mật khẩu CCS. Nhập ở ⚙ CÀI ĐẶT CHUNG của tool chính.", parent=self)
            return
        if not self.save_cfg_from_ui(silent=True):
            return
        cfg = vr.load_cfg()
        if not cfg["dry_run"] and not messagebox.askyesno(
                "Chạy thật", "Đang BỎ tick 'Chạy thử' -> tool sẽ CHUYỂN TIẾP tin cho NV và bấm like thật.\nTiếp tục chạy thật?", parent=self):
            return
        self.stop_event.clear()
        self.pause_event.set()
        self._set_running(True)

        def run():
            try:
                vr.run_vala_relay(user, pwd, cfg, self.log, self.stop_event, self.pause_event, once=once)
                self.log("[Task 8] [+] Đã kết thúc.")
            except InterruptedError:
                self.log("[Task 8] ⏹ Đã dừng theo yêu cầu.")
            except Exception as e:      # noqa: BLE001
                self.log(f"[Task 8] [-] Dừng do lỗi: {e}")
            finally:
                self.q.put(("done", None))
        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def _stop(self):
        self.stop_event.set()
        self.pause_event.set()
        self.log("[Task 8] ⏹ Đang dừng (chờ xong thao tác hiện tại)...")

    def _on_close(self):
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Đang chạy", "Task 8 đang chạy. Đóng cửa sổ sẽ DỪNG theo dõi. Đóng?", parent=self):
                return
            self.stop_event.set()
            self.pause_event.set()
        self.destroy()

    # ---------- tab Chạy ----------
    def _build_run(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)
        # --- Khung 1: chế độ chạy (chọn 1 trong 2) ---
        mode = ctk.CTkFrame(tab)
        mode.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(mode, text="Chế độ chạy", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=(14, 18), pady=12)
        self.var_dry_run = tk.BooleanVar(value=True)
        tip(ctk.CTkRadioButton(mode, text="Chạy thử  (chỉ ghi log, KHÔNG chuyển, KHÔNG like)", variable=self.var_dry_run, value=True,
                               command=lambda: self.save_cfg_from_ui(silent=True)),
            "Chỉ ghi vào nhật ký 'sẽ làm gì' cho từng tin. Dùng lần đầu để kiểm tra tool nhận diện đúng hồ sơ / NV chưa.").pack(side="left", padx=(0, 24))
        tip(ctk.CTkRadioButton(mode, text="Chạy thật  (chuyển tiếp cho NV + bấm like)", variable=self.var_dry_run, value=False,
                               command=lambda: self.save_cfg_from_ui(silent=True)),
            "Chuyển tiếp tin cho NV và bấm like thật. Chỉ chọn sau khi chạy thử thấy đúng.").pack(side="left")
        # --- Khung 2: nút điều khiển + trạng thái ---
        ctl = ctk.CTkFrame(tab)
        ctl.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.btn_start = tip(ctk.CTkButton(ctl, text="▶ Bắt đầu theo dõi", role="save", width=210, height=44,
                                           font=ctk.CTkFont(size=14, weight="bold"), command=lambda: self._start(False)),
                             "Chạy liên tục: quét các box -> xử lý tin mới -> nghỉ N phút -> quét lại, tới khi bấm Dừng.")
        self.btn_start.pack(side="left", padx=(14, 10), pady=12)
        self.btn_once = tip(ctk.CTkButton(ctl, text="Quét 1 lượt rồi dừng", role="primary", width=190, height=44,
                                          font=ctk.CTkFont(size=14, weight="bold"), command=lambda: self._start(True)),
                            "Chỉ quét đúng 1 lượt rồi dừng (dùng để thử).")
        self.btn_once.pack(side="left", padx=10)
        self.btn_stop = tip(ctk.CTkButton(ctl, text="⏹ Dừng", role="danger", width=130, height=44,
                                          font=ctk.CTkFont(size=14, weight="bold"), command=self._stop, state="disabled"),
                            "Dừng sau khi xong thao tác hiện tại.")
        self.btn_stop.pack(side="left", padx=10)
        self.lbl_state = ctk.CTkLabel(ctl, text="Đang dừng", text_color="#94A3B8", font=ctk.CTkFont(size=15, weight="bold"))
        self.lbl_state.pack(side="right", padx=18)
        ctk.CTkLabel(tab, text="Nhật ký chạy trực tiếp (kết quả từng hồ sơ cũng được ghi ở tab Nhật ký chuyển)", anchor="w").grid(
            row=2, column=0, sticky="ew", pady=(4, 2))
        self.log_box = ctk.CTkTextbox(tab, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=3, column=0, sticky="nsew")
        dark = ui_style.current_mode() == "dark"
        self.log_colors = {                     # màu từng loại dòng log (đọc được cả nền sáng / tối)
            "err": "#F87171" if dark else "#C62828",        # lỗi kỹ thuật
            "manual": "#FBBF24" if dark else "#D97706",     # cần xử lý tay / cảnh báo
            "ok": "#4ADE80" if dark else "#1B8A3E",         # thành công
            "info": "#60A5FA" if dark else "#1F6CB5",       # chạy thử / thông tin
            "head": "#E2E8F0" if dark else "#1F2937",       # đầu lượt quét
        }
        for name, color in self.log_colors.items():
            try:
                self.log_box.tag_config(name, foreground=color)
            except Exception:  # noqa: BLE001
                pass
        try:
            self.log_box.tag_config("head", foreground=self.log_colors["head"], underline=False)
        except Exception:  # noqa: BLE001
            pass
        self.log_box.configure(state="disabled")
        legend = ctk.CTkFrame(tab, fg_color="transparent")
        legend.grid(row=4, column=0, sticky="w", pady=(4, 0))
        for text, key in (("■ Lỗi", "err"), ("■ Cần xử lý tay / cảnh báo", "manual"), ("■ Thành công", "ok"), ("■ Chạy thử / thông tin", "info")):
            ctk.CTkLabel(legend, text=text, text_color=self.log_colors[key], font=ctk.CTkFont(size=12, weight="bold")).pack(
                side="left", padx=(0, 18))

    # ---------- tab Cấu hình ----------
    def _build_cfg(self, tab):
        tab.grid_columnconfigure(1, weight=1)

        def lbl(r, text, hint):
            l = ctk.CTkLabel(tab, text=text, anchor="nw", font=ctk.CTkFont(weight="bold"))
            l.grid(row=r, column=0, sticky="nw", padx=(4, 12), pady=8)
            tip(l, hint)

        lbl(0, "Box chat cần theo dõi", "Mỗi dòng 1 box, ĐÚNG NGUYÊN VĂN tên trên Vala (vd: VĐ HT/CS KH CA, eHD, IVAN). Thêm bao nhiêu box tùy ý.")
        self.t_boxes = ctk.CTkTextbox(tab, height=110, wrap="word")
        self.t_boxes.grid(row=0, column=1, sticky="ew", padx=4, pady=6)
        lbl(1, "Work_Id nhận diện", "Chỉ xử lý tin có link hồ sơ chứa Work_Id=... nằm trong danh sách này (cách nhau dấu phẩy). Mặc định 59, 439, 566, 170.")
        self.e_works = ctk.CTkEntry(tab, width=300)
        self.e_works.grid(row=1, column=1, sticky="w", padx=4, pady=6)
        lbl(2, "Acc nhận mặc định", "Hồ sơ đang mở nhưng chưa chia cho ai (NV XLC trống) -> chuyển cho acc này (vd HuyLV). Để trống: ghi lỗi, không chuyển.")
        self.e_default = ctk.CTkEntry(tab, width=200)
        self.e_default.grid(row=2, column=1, sticky="w", padx=4, pady=6)
        lbl(3, "Nghỉ giữa 2 lượt quét", "Số phút nghỉ sau mỗi lượt quét các box (1 - 60).")
        self.e_interval = ctk.CTkEntry(tab, width=80)
        self.e_interval.grid(row=3, column=1, sticky="w", padx=4, pady=6)
        lbl(4, "Số lần bấm like", "Số lần bấm vào biểu tượng like của tin. Mặc định 1. Nếu thử thấy 1 lần chưa ra like thì đặt 2 (codegen ghi lại bấm 2 lần).")
        self.e_clicks = ctk.CTkEntry(tab, width=80)
        self.e_clicks.grid(row=4, column=1, sticky="w", padx=4, pady=6)
        self.var_like = tk.BooleanVar(value=True)
        self.var_base = tk.BooleanVar(value=True)
        opts = ctk.CTkFrame(tab, fg_color="transparent")
        opts.grid(row=5, column=1, sticky="w", padx=4, pady=6)
        tip(ctk.CTkCheckBox(opts, text="Bấm like tin gốc khi đã tiếp nhận", variable=self.var_like),
            "Tắt: tool chỉ chuyển tiếp, không bấm like.").pack(anchor="w")
        tip(ctk.CTkCheckBox(opts, text="Lần đầu theo dõi 1 box: bỏ qua các tin có sẵn", variable=self.var_base),
            "Khuyên dùng: lần quét thật đầu tiên của mỗi box chỉ ghi nhận các tin đang có là 'đã thấy', chỉ xử lý tin mới từ đó về sau.").pack(anchor="w", pady=(4, 0))
        # --- Tin chỉ có text (NV chưa chat link): tra hồ sơ bằng SĐT ---
        lbl(6, "Tin chỉ có text (chưa link)", "NV chat 'MST ..., SĐT ..., Vấn đề KH ...' mà chưa chat link hồ sơ: tool tra CCS bằng SĐT, "
            "tìm ICD đang mở có MST + SĐT khớp và nội dung đúng ngữ cảnh rồi nhắn riêng cho NV XLC (link ICD + text), like tin text.")
        self.var_phone = tk.BooleanVar(value=True)
        tip(ctk.CTkCheckBox(tab, text="Tra hồ sơ bằng SĐT khi tin chỉ có text", variable=self.var_phone),
            "Tắt: tool chỉ xử lý tin có link hồ sơ, bỏ qua tin text.").grid(row=6, column=1, sticky="w", padx=4, pady=6)
        lbl(7, "Chờ link trước khi tra SĐT", "Tin text vừa đăng: chờ N phút xem NV có chat link không rồi mới tra SĐT (link đến kịp thì xử lý theo link). "
            "Đặt 0 để tra ngay.")
        self.e_wait = ctk.CTkEntry(tab, width=80)
        self.e_wait.grid(row=7, column=1, sticky="w", padx=4, pady=6)
        lbl(8, "Độ giống nội dung vấn đề (%)", "MST và SĐT phải khớp HẾT. Phần 'Vấn đề của KH' chỉ cần đúng ngữ cảnh: ít nhất bấy nhiêu % ý chính "
            "trong tin chat có trong 'Nội dung xử lý' (NKXL) của ICD. Mặc định 50.")
        self.e_percent = ctk.CTkEntry(tab, width=80)
        self.e_percent.grid(row=8, column=1, sticky="w", padx=4, pady=6)
        lbl(9, "Thử tra lại tối đa (lượt)", "Tra SĐT không ra hồ sơ / không có ICD khớp: thử lại ở các lượt quét sau, tối đa N lượt rồi ghi "
            "'cần xử lý tay' vào nhật ký. (Nếu link đến sau thì tool xử lý theo link.)")
        self.e_ptries = ctk.CTkEntry(tab, width=80)
        self.e_ptries.grid(row=9, column=1, sticky="w", padx=4, pady=6)
        # --- Reply nhắc gấp vào tin link ---
        lbl(10, "Reply nhắc gấp vào tin link", "Có người reply vào tin link hồ sơ kiểu 'Chưa có ai hỗ trợ, KH cần gấp': tool mở hồ sơ, nhắn riêng "
            "cho NV XLC (hoặc acc nhận mặc định nếu chưa chia) 1 tin gồm link hồ sơ + nội dung nhắc nguyên văn + dòng ưu tiên, rồi like tin reply. "
            "Hồ sơ đã đóng chỉ like.")
        self.var_reply = tk.BooleanVar(value=True)
        tip(ctk.CTkCheckBox(tab, text="Xử lý tin reply nhắc gấp", variable=self.var_reply),
            "Tắt: bỏ qua các tin reply vào tin link.").grid(row=10, column=1, sticky="w", padx=4, pady=6)
        lbl(11, "Dòng ưu tiên cuối tin", "Dòng cuối của tin nhắn gửi NV: link hồ sơ, nội dung nhắc của người reply, rồi dòng này. Mặc định: A/E ưu tiên nhé.")
        self.e_prio = ctk.CTkEntry(tab, width=360)
        self.e_prio.grid(row=11, column=1, sticky="w", padx=4, pady=6)
        lbl(12, "Không nhắc trùng trong (phút)", "Cùng 1 hồ sơ bị nhắc lại trong khoảng này thì chỉ like, không gửi thêm tin cho NV (tránh làm phiền). Đặt 0 để luôn gửi.")
        self.e_cool = ctk.CTkEntry(tab, width=80)
        self.e_cool.grid(row=12, column=1, sticky="w", padx=4, pady=6)
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.grid(row=13, column=1, sticky="w", padx=4, pady=14)
        ctk.CTkButton(row, text="💾 Lưu cấu hình", role="save", width=150, height=34, command=self.save_cfg_from_ui).pack(side="left")
        tip(ctk.CTkButton(row, text="🗑 Quên các tin đã xử lý", role="danger", width=190, height=34, command=self._forget_state),
            "Xóa bộ nhớ 'tin nào đã xử lý'. Lần chạy thật sau sẽ coi các box như mới (bỏ qua tin có sẵn nếu bật tùy chọn trên).").pack(side="left", padx=10)

    def load_cfg_to_ui(self):
        cfg = vr.load_cfg()
        self.t_boxes.delete("1.0", "end")
        self.t_boxes.insert("1.0", "\n".join(cfg["boxes"]))
        for ent, val in ((self.e_works, ", ".join(cfg["works"])), (self.e_default, cfg["default_acc"]),
                         (self.e_interval, str(cfg["interval_min"])), (self.e_clicks, str(cfg["like_clicks"])),
                         (self.e_wait, f"{cfg['wait_link_min']:g}"), (self.e_percent, str(cfg["match_percent"])),
                         (self.e_ptries, str(cfg["phone_tries"])), (self.e_prio, cfg["priority_line"]),
                         (self.e_cool, f"{cfg['reply_cooldown_min']:g}")):
            ent.delete(0, "end")
            ent.insert(0, val)
        self.var_reply.set(bool(cfg["reply_chase"]))
        self.var_phone.set(bool(cfg["phone_search"]))
        self.var_dry_run.set(bool(cfg["dry_run"]))
        self.var_like.set(bool(cfg["do_like"]))
        self.var_base.set(bool(cfg["baseline"]))

    def save_cfg_from_ui(self, silent=False):
        try:
            interval = int(self.e_interval.get().strip() or 3)
            clicks = int(self.e_clicks.get().strip() or 1)
            wait_min = float(self.e_wait.get().strip().replace(",", ".") or 2)
            percent = int(self.e_percent.get().strip() or 50)
            ptries = int(self.e_ptries.get().strip() or 3)
            cool = float(self.e_cool.get().strip().replace(",", ".") or 10)
            if not (0 <= cool <= 1440):
                raise ValueError("phone")
            if not (1 <= interval <= 60) or not (1 <= clicks <= 3):
                raise ValueError
            if not (0 <= wait_min <= 60) or not (10 <= percent <= 100) or not (1 <= ptries <= 10):
                raise ValueError("phone")
        except ValueError as e:
            if str(e) == "phone":
                messagebox.showwarning("Cấu hình", "Chờ link: 0 - 60 phút; độ giống: 10 - 100 %; số lượt thử lại: 1 - 10.", parent=self)
            else:
                messagebox.showwarning("Cấu hình", "Số phút nghỉ phải từ 1 - 60, số lần bấm like từ 1 - 3 (các ô phải là số).", parent=self)
            return False
        cfg = vr.load_cfg()
        cfg.update({
            "boxes": [b.strip() for b in self.t_boxes.get("1.0", "end").splitlines() if b.strip()],
            "works": [w.strip() for w in self.e_works.get().replace(";", ",").split(",") if w.strip()],
            "default_acc": self.e_default.get().strip(), "interval_min": interval, "like_clicks": clicks,
            "dry_run": bool(self.var_dry_run.get()), "do_like": bool(self.var_like.get()), "baseline": bool(self.var_base.get()),
            "phone_search": bool(self.var_phone.get()), "wait_link_min": wait_min, "match_percent": percent, "phone_tries": ptries,
            "reply_chase": bool(self.var_reply.get()), "priority_line": self.e_prio.get().strip() or "A/E ưu tiên nhé",
            "reply_cooldown_min": cool,
        })
        vr.save_cfg(cfg)
        if not silent:
            messagebox.showinfo("Cấu hình", "Đã lưu. Nếu đang chạy, cấu hình mới có tác dụng từ lượt quét sau.", parent=self)
        return True

    def _forget_state(self):
        if messagebox.askyesno("Xác nhận", "Quên toàn bộ tin đã xử lý? (không xóa nhật ký)", parent=self):
            try:
                import os
                if os.path.exists(vr.STATE_FILE):
                    os.remove(vr.STATE_FILE)
                self.log("[Task 8] Đã xóa bộ nhớ tin đã xử lý.")
            except OSError as e:
                messagebox.showerror("Lỗi", str(e), parent=self)

    # ---------- tab Nhật ký ----------
    def _make_tree(self, parent, cols, widths, height=14):
        fr = tk.Frame(parent)
        fr.grid_columnconfigure(0, weight=1)
        fr.grid_rowconfigure(0, weight=1)
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        dark = ui_style.current_mode() == "dark"
        st.configure("V8.Treeview", rowheight=26, font=("Segoe UI", 10), background="#0F172A" if dark else "#FFFFFF",
                     fieldbackground="#0F172A" if dark else "#FFFFFF", foreground="#E2E8F0" if dark else "#1F2937")
        st.configure("V8.Treeview.Heading", background="#1E3A5F" if dark else "#2D7DD2", foreground="#FFFFFF", font=("Segoe UI", 10, "bold"))
        tv = ttk.Treeview(fr, columns=cols, show="headings", style="V8.Treeview", height=height, selectmode="browse")
        for c, w in zip(cols, widths):
            tv.heading(c, text=c)
            tv.column(c, width=w, anchor="w", stretch=(c in ("Link hồ sơ", "Ghi chú")))
        vs = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vs.set)
        tv.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        return fr, tv

    RESULT_FILTERS = ["Tất cả kết quả", vr.R_FORWARD, vr.R_LIKE_ONLY, vr.R_ERROR, vr.R_DRY]

    def _build_log(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkButton(bar, text="Làm mới", role="primary", width=110, height=32, command=self.refresh_log).pack(side="left")
        tip(ctk.CTkButton(bar, text="📂 Mở file CSV", role="secondary", width=140, height=32, command=self._open_csv),
            "Mở file nhật ký bằng Excel (file CSV cạnh config.json). Nhớ đóng Excel khi tool đang chạy để tool ghi được tiếp.").pack(side="left", padx=8)
        self.var_hide_dry = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(bar, text="Ẩn dòng chạy thử", variable=self.var_hide_dry, command=self.refresh_log).pack(side="left", padx=8)
        self.lbl_logcount = ctk.CTkLabel(bar, text="", anchor="e")
        self.lbl_logcount.pack(side="right")
        # --- Lọc theo ngày + kết quả ---
        flt = ctk.CTkFrame(tab)
        flt.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkLabel(flt, text="Từ ngày").pack(side="left", padx=(12, 4), pady=8)
        self.lf_from = ctk.CTkEntry(flt, width=105, placeholder_text="dd/mm/yyyy")
        self.lf_from.pack(side="left")
        ctk.CTkLabel(flt, text="đến").pack(side="left", padx=(10, 4))
        self.lf_to = ctk.CTkEntry(flt, width=105, placeholder_text="dd/mm/yyyy")
        self.lf_to.pack(side="left")
        for w in (self.lf_from, self.lf_to):
            w.bind("<Return>", lambda _e: self.refresh_log())
        tip(ctk.CTkButton(flt, text="Lọc", role="primary", width=70, height=30, command=self.refresh_log),
            "Chỉ hiện các dòng có ngày trong khoảng đã nhập (gồm cả hai đầu). Để trống 1 ô = không giới hạn phía đó.").pack(side="left", padx=(10, 12))
        for text, days in (("Hôm nay", 0), ("Hôm qua", 1), ("7 ngày", 6), ("30 ngày", 29)):
            ctk.CTkButton(flt, text=text, role="secondary", width=80, height=30,
                          command=lambda d=days, t=text: self._log_range(d, t)).pack(side="left", padx=3)
        tip(ctk.CTkButton(flt, text="Tất cả ngày", role="secondary", width=100, height=30, command=self._log_all_days),
            "Bỏ lọc ngày, hiện toàn bộ nhật ký (tối đa 2000 dòng mới nhất).").pack(side="left", padx=3)
        self.lf_result = ctk.CTkComboBox(flt, values=self.RESULT_FILTERS, width=190, command=lambda _v: self.refresh_log())
        self.lf_result.set(self.RESULT_FILTERS[0])
        tip(self.lf_result, "Lọc theo kết quả: Đã chuyển, Chỉ like, Lỗi - cần xử lý tay, THỬ.").pack(side="right", padx=12)
        today = datetime.date.today().strftime("%d/%m/%Y")
        self.lf_from.insert(0, today)           # mặc định xem nhật ký HÔM NAY
        self.lf_to.insert(0, today)
        fr, self.log_tree = self._make_tree(tab, vr.LOG_COLS, (150, 400, 110, 150, 150, 330, 150))
        fr.grid(row=2, column=0, sticky="nsew")
        dark_t = ui_style.current_mode() == "dark"
        self.log_tree.tag_configure("err", foreground="#F87171" if dark_t else "#C62828")        # Lỗi - cần xử lý tay
        self.log_tree.tag_configure("dry", foreground="#94A3B8")                                 # chạy thử
        self.log_tree.tag_configure("like", foreground="#60A5FA" if dark_t else "#1F6CB5")       # chỉ like
        self.log_tree.tag_configure("ok", foreground="#4ADE80" if dark_t else "#1B8A3E")         # đã chuyển
        self.log_tree.bind("<Double-1>", self._open_link)

    def _open_link(self, _e=None):
        sel = self.log_tree.selection()
        if sel:
            import webbrowser
            webbrowser.open(self.log_tree.item(sel[0], "values")[1])

    def _open_csv(self):
        import os
        vr.flush_log()
        if os.path.exists(vr.LOG_FILE):
            os.startfile(vr.LOG_FILE)       # noqa: S606
        else:
            messagebox.showinfo("Nhật ký", "Chưa có nhật ký nào.", parent=self)

    def _log_range(self, back_days, label=""):
        """Đặt khoảng ngày = [hôm nay - back_days, hôm nay] ('Hôm qua' = đúng ngày hôm qua) rồi lọc"""
        today = datetime.date.today()
        d_to = today - datetime.timedelta(days=1) if label == "Hôm qua" else today
        d_from = today - datetime.timedelta(days=back_days)
        for ent, d in ((self.lf_from, d_from), (self.lf_to, d_to)):
            ent.delete(0, "end")
            ent.insert(0, d.strftime("%d/%m/%Y"))
        self.refresh_log()

    def _log_all_days(self):
        self.lf_from.delete(0, "end")
        self.lf_to.delete(0, "end")
        self.refresh_log()

    def _parse_day(self, text):
        text = (text or "").strip()
        if not text:
            return None, True
        try:
            return datetime.datetime.strptime(text, "%d/%m/%Y").date(), True
        except ValueError:
            return None, False

    def refresh_log(self):
        d_from, ok1 = self._parse_day(self.lf_from.get())
        d_to, ok2 = self._parse_day(self.lf_to.get())
        if not (ok1 and ok2):
            self.lbl_logcount.configure(text="⚠ Ngày phải có dạng dd/mm/yyyy")
            return
        want = self.lf_result.get()
        rows = vr.read_log()
        self.log_tree.delete(*self.log_tree.get_children())
        shown = 0
        for r in reversed(rows):                # mới nhất lên đầu
            if shown >= 2000:
                break
            res = r.get("Kết quả", "")
            if res == vr._R_LIKE_ONLY_OLD:
                res = vr.R_LIKE_ONLY
            if want != self.RESULT_FILTERS[0] and res != want:
                continue
            if d_from or d_to:
                dt = vr.parse_dt(r.get("Thời gian", ""))
                if not dt or (d_from and dt.date() < d_from) or (d_to and dt.date() > d_to):
                    continue
            if self.var_hide_dry.get() and res == vr.R_DRY:
                continue
            tag = ("err" if res == vr.R_ERROR else "dry" if res == vr.R_DRY else "like" if res in (vr.R_LIKE_ONLY, vr._R_LIKE_ONLY_OLD)
                   else "ok" if res == vr.R_FORWARD else "")
            self.log_tree.insert("", "end", tags=(tag,) if tag else (), values=tuple(r.get(c, "") for c in vr.LOG_COLS))
            shown += 1
        rng = (f"{d_from:%d/%m/%Y} - {d_to:%d/%m/%Y}" if d_from and d_to else "mọi ngày" if not (d_from or d_to)
               else (f"từ {d_from:%d/%m/%Y}" if d_from else f"đến {d_to:%d/%m/%Y}"))
        self.lbl_logcount.configure(text=f"{shown} dòng ({rng}) • bấm đúp 1 dòng để mở link hồ sơ")

    # ---------- tab Thống kê ----------
    def _build_stats(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkLabel(bar, text="Từ ngày").pack(side="left")
        self.s_from = ctk.CTkEntry(bar, width=100)
        self.s_from.insert(0, (datetime.date.today() - datetime.timedelta(days=6)).strftime("%d/%m/%Y"))
        self.s_from.pack(side="left", padx=6)
        ctk.CTkLabel(bar, text="đến").pack(side="left")
        self.s_to = ctk.CTkEntry(bar, width=100)
        self.s_to.insert(0, datetime.date.today().strftime("%d/%m/%Y"))
        self.s_to.pack(side="left", padx=6)
        ctk.CTkButton(bar, text="Xem thống kê", role="primary", width=130, height=32, command=self.refresh_stats).pack(side="left", padx=8)
        self.lbl_total = ctk.CTkLabel(tab, text="", anchor="w", font=ctk.CTkFont(size=13, weight="bold"))
        self.lbl_total.grid(row=1, column=0, sticky="ew", pady=4)
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure((0, 1), weight=1)
        body.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(body, text="Theo ngày", anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(body, text="Theo acc nhận việc (chỉ tính hồ sơ đã chuyển)", anchor="w").grid(row=0, column=1, sticky="w", padx=(10, 0))
        f1, self.day_tree = self._make_tree(body, ("Ngày", "Đã chuyển", "Chỉ like", "Lỗi"), (110, 90, 130, 70), 12)
        f1.grid(row=1, column=0, sticky="nsew")
        f2, self.acc_tree = self._make_tree(body, ("Acc", "Số hồ sơ"), (200, 90), 12)
        f2.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        self.after(300, self.refresh_stats)

    def refresh_stats(self):
        try:
            d1 = datetime.datetime.strptime(self.s_from.get().strip(), "%d/%m/%Y").date()
            d2 = datetime.datetime.strptime(self.s_to.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            self.lbl_total.configure(text="⚠ Ngày phải có dạng dd/mm/yyyy")
            return
        st = vr.compute_stats(vr.read_log(), d1, d2)
        t = st["total"]
        self.lbl_total.configure(text=f"Tổng: {t[vr.R_FORWARD]} hồ sơ đã chuyển • {t[vr.R_LIKE_ONLY]} chỉ like (đã đóng) • {t[vr.R_ERROR]} lỗi cần xử lý tay")
        self.day_tree.delete(*self.day_tree.get_children())
        for day in sorted(st["by_day"], key=lambda s: datetime.datetime.strptime(s, "%d/%m/%Y"), reverse=True):
            d = st["by_day"][day]
            self.day_tree.insert("", "end", values=(day, d[vr.R_FORWARD], d[vr.R_LIKE_ONLY], d[vr.R_ERROR]))
        self.acc_tree.delete(*self.acc_tree.get_children())
        for acc, n in sorted(st["by_acc"].items(), key=lambda kv: -kv[1]):
            self.acc_tree.insert("", "end", values=(acc, n))

    # ---------- tab Hướng dẫn ----------
    def _build_help(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)
        box = ctk.CTkTextbox(tab, wrap="word", font=ctk.CTkFont(size=13))
        box.grid(row=0, column=0, sticky="nsew")
        box.insert("1.0", HELP_TEXT)
        box.configure(state="disabled")


if __name__ == "__main__":
    root = ctk.CTk()
    root.withdraw()
    win = ValaRelayWindow(root)
    win.protocol("WM_DELETE_WINDOW", lambda: (win.destroy(), root.destroy()))
    root.mainloop()
