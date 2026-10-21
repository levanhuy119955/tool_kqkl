# import os
# import sys
# import json
# import math
# import random
# import threading
# import time
# import datetime
# import warnings
# import tkinter as tk
# from tkinter import filedialog

# warnings.filterwarnings("ignore", category=UserWarning)

# import customtkinter as ctk

# # Import các task PPC độc lập
# from task_check_cert import run_check_cert_ejbca
# from task_gia_han_cert import run_gia_han_cert
# from task_clean_junk import run_clean_system_junk
# from task_thong_ke_loi import run_thong_ke_loi_thang
# from task_bao_cao_kpi import run_tao_bao_cao_kpi
# from task_hau_kiem_icd import run_hau_kiem_icd
# from task_chuyen_viec_59 import run_chuyen_viec_59
# from task_ra_soat_log_nkxl import run_ra_soat_log_nkxl, EXT_MAP

# ctk.set_appearance_mode("Dark")
# ctk.set_default_color_theme("blue")

# def get_app_dir():
#     if getattr(sys, 'frozen', False):
#         return os.path.dirname(sys.executable)
#     return os.path.dirname(os.path.abspath(__file__))

# CONFIG_FILE = os.path.join(get_app_dir(), "config.json")
# DEFAULT_GEMINI_KEY = "AQ.Ab8RN6IZdmOW9anMPbUA7RMtlWnL_WrEGcA79U-Mz1rAscJSKg"

# AI_MODELS = [
#     "Gemini 1.5 Flash (Nhanh - Mặc định)",
#     "Gemini 1.5 Pro (Google - Chuyên sâu)",
#     "Gemini 2.0 Flash (Google - Thế hệ mới)",
#     "GPT-4o Audio Preview (OpenAI)"
# ]

# LIST_ALL_NV = [
#     "AnhNHv", "ChienMTc", "PhuLV", "HungNHH", "AnhBTVd", 
#     "ThanhTTb", "GiangNTLb", "ThuyTRT", "TuanTT", "VuNTe", 
#     "LongLQc", "DungNGTp", "DiepLTd", "TaoDV", "AnhLVb", "HuyLV"
# ]

# LIST_TASK7_NV = list(EXT_MAP.keys())

# def load_general_config():
#     cfg = {
#         "ccs_user": "",
#         "ccs_pass": "",
#         "ai_model": AI_MODELS[0],
#         "gemini_api_key": DEFAULT_GEMINI_KEY,
#         "openai_api_key": ""
#     }
#     if os.path.exists(CONFIG_FILE):
#         try:
#             with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                 data = json.load(f)
#                 cfg.update({k: data[k] for k in cfg if k in data})
#         except Exception:
#             pass
#     return cfg

# def save_general_config(cfg_dict):
#     try:
#         data = {}
#         if os.path.exists(CONFIG_FILE):
#             try:
#                 with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                     data = json.load(f)
#             except Exception:
#                 data = {}
#         data.update(cfg_dict)
#         with open(CONFIG_FILE, "w", encoding="utf-8") as f:
#             json.dump(data, f, ensure_ascii=False, indent=2)
#     except Exception:
#         pass

# def load_work59_config():
#     if os.path.exists(CONFIG_FILE):
#         try:
#             with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                 data = json.load(f)
#                 return data.get("work59_config", {
#                     "source_users": ["AnhLVb"],
#                     "target_users": ["AnhNHv", "ChienMTc", "PhuLV"],
#                     "interval_seconds": 60
#                 })
#         except Exception:
#             pass
#     return {
#         "source_users": ["AnhLVb"],
#         "target_users": ["AnhNHv", "ChienMTc"],
#         "interval_seconds": 60
#     }

# def save_work59_config(config_dict):
#     try:
#         data = {}
#         if os.path.exists(CONFIG_FILE):
#             try:
#                 with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                     data = json.load(f)
#             except Exception:
#                 data = {}
#         data["work59_config"] = config_dict
#         with open(CONFIG_FILE, "w", encoding="utf-8") as f:
#             json.dump(data, f, ensure_ascii=False, indent=2)
#     except Exception:
#         pass

# def load_task7_config():
#     if os.path.exists(CONFIG_FILE):
#         try:
#             with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                 data = json.load(f)
#                 return data.get("task7_config", {
#                     "selected_users": LIST_TASK7_NV
#                 })
#         except Exception:
#             pass
#     return {"selected_users": LIST_TASK7_NV}

# def save_task7_config(config_dict):
#     try:
#         data = {}
#         if os.path.exists(CONFIG_FILE):
#             try:
#                 with open(CONFIG_FILE, "r", encoding="utf-8") as f:
#                     data = json.load(f)
#             except Exception:
#                 data = {}
#         data["task7_config"] = config_dict
#         with open(CONFIG_FILE, "w", encoding="utf-8") as f:
#             json.dump(data, f, ensure_ascii=False, indent=2)
#     except Exception:
#         pass


# class ModernPPCTool(ctk.CTk):
#     def __init__(self):
#         super().__init__()

#         self.title("PPC AUTOMATION SUITE - ENTERPRISE EDITION")
#         self.geometry("1140x900")
#         self.minsize(1040, 780)

#         self.COLOR_BG = "#121824"
#         self.COLOR_SIDEBAR = "#1A2234"
#         self.COLOR_CARD = "#212D45"
#         self.COLOR_ACCENT = "#2563EB"
#         self.COLOR_SUCCESS = "#10B981"
#         self.COLOR_WARNING = "#F59E0B"
#         self.COLOR_DANGER = "#EF4444"

#         self.stop_event = threading.Event()
#         self.pause_event = threading.Event()
#         self.pause_event.set()
#         self.is_running = False

#         self.custom_cert_file_path = None

#         self.grid_rowconfigure(0, weight=1)
#         self.grid_columnconfigure(1, weight=1)

#         # ==================== 1. SIDEBAR ====================
#         self.sidebar_frame = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color=self.COLOR_SIDEBAR)
#         self.sidebar_frame.grid(row=0, column=0, sticky="nsew")

#         self.logo_label = ctk.CTkLabel(
#             self.sidebar_frame, text="🛡️ PPC OPS TOOL", font=ctk.CTkFont(size=20, weight="bold")
#         )
#         self.logo_label.pack(padx=20, pady=(20, 3), anchor="w")
        
#         self.sub_logo = ctk.CTkLabel(
#             self.sidebar_frame, text="Hệ thống tự động hóa định kỳ", font=ctk.CTkFont(size=12), text_color="#94A3B8"
#         )
#         self.sub_logo.pack(padx=20, pady=(0, 16), anchor="w")

#         # NÚT CÀI ĐẶT CHUNG (GOM TOÀN BỘ CREDENTIALS & KHÓA AI VÀO POPUP)
#         self.btn_general_settings = ctk.CTkButton(
#             self.sidebar_frame, text="⚙ CÀI ĐẶT CHUNG", height=38,
#             font=ctk.CTkFont(size=12, weight="bold"), fg_color="#334155", hover_color="#475569",
#             command=self.open_general_settings_popup
#         )
#         self.btn_general_settings.pack(padx=20, pady=(0, 15), fill="x")

#         self.btn_select_all = ctk.CTkButton(
#             self.sidebar_frame, text="✔ Chọn tất cả", fg_color="#1E293B", hover_color="#334155", height=32, command=self.select_all_tasks
#         )
#         self.btn_select_all.pack(padx=20, pady=4, fill="x")

#         self.btn_deselect_all = ctk.CTkButton(
#             self.sidebar_frame, text="✖ Bỏ chọn tất cả", fg_color="#1E293B", hover_color="#334155", height=32, command=self.deselect_all_tasks
#         )
#         self.btn_deselect_all.pack(padx=20, pady=4, fill="x")

#         self.btn_run = ctk.CTkButton(
#             self.sidebar_frame, text="🚀 BẮT ĐẦU CHẠY", height=44,
#             font=ctk.CTkFont(size=14, weight="bold"), fg_color=self.COLOR_ACCENT, hover_color="#1D4ED8",
#             command=self.start_tasks
#         )
#         self.btn_run.pack(padx=20, pady=(20, 8), fill="x")

#         self.btn_pause = ctk.CTkButton(
#             self.sidebar_frame, text="⏸ TẠM DỪNG", height=36,
#             font=ctk.CTkFont(size=13, weight="bold"), fg_color=self.COLOR_WARNING, hover_color="#D97706", text_color="#000000",
#             state="disabled", command=self.toggle_pause
#         )
#         self.btn_pause.pack(padx=20, pady=4, fill="x")

#         self.btn_stop = ctk.CTkButton(
#             self.sidebar_frame, text="🛑 DỪNG HẲN (STOP)", height=36,
#             font=ctk.CTkFont(size=13, weight="bold"), fg_color=self.COLOR_DANGER, hover_color="#DC2626",
#             state="disabled", command=self.stop_tasks
#         )
#         self.btn_stop.pack(padx=20, pady=4, fill="x")

#         self.lbl_version = ctk.CTkLabel(
#             self.sidebar_frame, text="Version 4.2 • Enterprise Suite\nMulti-Model AI & Key Pool", font=ctk.CTkFont(size=11), text_color="#64748B"
#         )
#         self.lbl_version.pack(side="bottom", padx=20, pady=15)

#         # ==================== 2. MAIN CONTENT ====================
#         self.main_frame = ctk.CTkFrame(self, fg_color=self.COLOR_BG, corner_radius=0)
#         self.main_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
#         self.main_frame.grid_rowconfigure(2, weight=1)
#         self.main_frame.grid_columnconfigure(0, weight=1)

#         self.top_box = ctk.CTkFrame(self.main_frame, fg_color="transparent")
#         self.top_box.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        
#         self.lbl_main_title = ctk.CTkLabel(
#             self.top_box, text="DANH SÁCH HẠNG MỤC CẦN KIỂM TRA & TỰ ĐỘNG HÓA", font=ctk.CTkFont(size=18, weight="bold")
#         )
#         self.lbl_main_title.pack(anchor="w")

#         self.progress_bar = ctk.CTkProgressBar(self.top_box, height=8, corner_radius=4)
#         self.progress_bar.set(0)
#         self.progress_bar.pack(fill="x", pady=(10, 0))

#         self.tasks_container = ctk.CTkScrollableFrame(self.main_frame, height=380, fg_color="transparent")
#         self.tasks_container.grid(row=1, column=0, sticky="nsew", pady=(0, 15))

#         self.task_vars = {}
#         self.task_badges = {}

#         today = datetime.date.today()
#         first_day_this_month = today.replace(day=1)
#         last_day_prev_month = first_day_this_month - datetime.timedelta(days=1)
#         default_month = f"Tháng {last_day_prev_month.month:02d}"
        
#         cur_year = today.year
#         self.years_list = [str(y) for y in range(cur_year - 1, cur_year + 5)]
#         self.months_list = [f"Tháng {i:02d}" for i in range(1, 13)]
#         default_year = str(last_day_prev_month.year)

#         # 1. Cert EJBCA
#         self.create_standard_card(
#             "task_cert", "1. Kiểm tra hạn chứng thư số EJBCA (30 ngày)",
#             "Tự động truy cập EJBCA qua SSL Client Cert, đọc hạn và xuất file .txt ra Desktop", False
#         )

#         # TASK GIA HẠN CERT
#         self.create_gia_han_cert_card()

#         # 2. Dọn rác
#         self.create_standard_card(
#             "task_clean", "2. Dọn dẹp rác máy tính & Bộ nhớ tạm",
#             "Xóa sạch Temp, Prefetch, Cache Chrome và làm trống Thùng rác để giải phóng ổ cứng", True
#         )

#         # 3. Thống kê lỗi
#         self.create_report_card(default_month, default_year)

#         # 4. KPI tháng
#         self.create_kpi_card(default_month, default_year, default_val=False)

#         # 5. Hậu kiểm ICD
#         self.create_hau_kiem_card(default_month, default_year, default_val=False)

#         # 6. Chuyển việc Work 59
#         self.create_work59_card(default_val=False)

#         # 7. Rà soát Log & NKXL
#         self.create_log_nkxl_card(default_month, default_year)

#         # ==================== 3. CONSOLE LOG ====================
#         self.console_box = ctk.CTkFrame(self.main_frame, fg_color=self.COLOR_CARD, corner_radius=8)
#         self.console_box.grid(row=2, column=0, sticky="nsew")
#         self.console_box.grid_rowconfigure(1, weight=1)
#         self.console_box.grid_columnconfigure(0, weight=1)

#         self.console_header = ctk.CTkFrame(self.console_box, fg_color="#172033", height=34, corner_radius=8)
#         self.console_header.grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        
#         self.lbl_console = ctk.CTkLabel(
#             self.console_header, text="  💻 Console Logs / Nhật ký thực thi", font=ctk.CTkFont(size=12, weight="bold"), text_color="#38BDF8"
#         )
#         self.lbl_console.pack(side="left", padx=10)

#         self.btn_clear_log = ctk.CTkButton(
#             self.console_header, text="Xóa Log", width=60, height=24, fg_color="#334155", hover_color="#475569", 
#             font=ctk.CTkFont(size=11), command=self.clear_log
#         )
#         self.btn_clear_log.pack(side="right", padx=(4, 10))

#         self.btn_export_log = ctk.CTkButton(
#             self.console_header, text="📥 Xuất Log", width=68, height=24, fg_color="#334155", hover_color="#475569", 
#             font=ctk.CTkFont(size=11), command=self.export_log
#         )
#         self.btn_export_log.pack(side="right", padx=4)

#         self.btn_copy_log = ctk.CTkButton(
#             self.console_header, text="📋 Sao chép", width=68, height=24, fg_color="#334155", hover_color="#475569", 
#             font=ctk.CTkFont(size=11), command=self.copy_log
#         )
#         self.btn_copy_log.pack(side="right", padx=4)

#         self.textbox_log = ctk.CTkTextbox(
#             self.console_box, font=ctk.CTkFont(family="Consolas", size=12), fg_color="#0F172A", text_color="#E2E8F0", corner_radius=6
#         )
#         self.textbox_log.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)

#         self.fireworks_canvas = None
#         self.firework_particles = []
#         self.fireworks_end_time = 0

#     def open_general_settings_popup(self):
#         """Cửa sổ Cài đặt chung tập trung toàn bộ tài khoản và cấu hình AI đa mô hình + đa key dự phòng"""
#         cfg = load_general_config()
#         popup = ctk.CTkToplevel(self)
#         popup.title("Cài Đặt Chung Hệ Thống")
#         popup.geometry("560x580")
#         popup.minsize(520, 520)
#         popup.grab_set()

#         ctk.CTkLabel(
#             popup, text="⚙ CÀI ĐẶT CẤU HÌNH HỆ THỐNG & POOL KHÓA AI", 
#             font=ctk.CTkFont(size=16, weight="bold"), text_color="#38BDF8"
#         ).pack(pady=(15, 8))

#         scroll_box = ctk.CTkScrollableFrame(popup, fg_color="#1E293B", corner_radius=10)
#         scroll_box.pack(fill="both", expand=True, padx=20, pady=(0, 15))

#         # 1. Tài khoản Bkav
#         ctk.CTkLabel(scroll_box, text="1. Tài khoản nội bộ Bkav (CCS / Vala):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(10, 2))
#         entry_user = ctk.CTkEntry(scroll_box, placeholder_text="Tài khoản", height=30)
#         entry_user.insert(0, cfg.get("ccs_user", ""))
#         entry_user.pack(fill="x", padx=10, pady=(0, 6))

#         entry_pwd = ctk.CTkEntry(scroll_box, placeholder_text="Mật khẩu", show="•", height=30)
#         entry_pwd.insert(0, cfg.get("ccs_pass", ""))
#         entry_pwd.pack(fill="x", padx=10, pady=(0, 10))

#         # 2. Chọn mô hình AI ưu tiên
#         ctk.CTkLabel(scroll_box, text="2. Lựa chọn Mô hình AI ưu tiên (Task 7):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(4, 2))
#         combo_model = ctk.CTkComboBox(scroll_box, values=AI_MODELS, height=30)
#         saved_model = cfg.get("ai_model", AI_MODELS[0])
#         if saved_model in AI_MODELS:
#             combo_model.set(saved_model)
#         combo_model.pack(fill="x", padx=10, pady=(0, 10))

#         # 3. Google Gemini API Keys (Hỗ trợ nhiều key)
#         ctk.CTkLabel(
#             scroll_box, text="3. Danh sách Google Gemini API Keys (Tự động xoay tua):", 
#             font=ctk.CTkFont(weight="bold", size=12), text_color="#38BDF8"
#         ).pack(anchor="w", padx=10, pady=(4, 2))
#         ctk.CTkLabel(scroll_box, text="* Có thể nhập nhiều Key, cách nhau bởi dấu phẩy (,) hoặc xuống dòng", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w", padx=10)
        
#         txt_gemini = ctk.CTkTextbox(scroll_box, height=75, font=ctk.CTkFont(family="Consolas", size=11))
#         txt_gemini.insert("1.0", cfg.get("gemini_api_key", DEFAULT_GEMINI_KEY))
#         txt_gemini.pack(fill="x", padx=10, pady=(4, 10))

#         # 4. OpenAI API Keys (Hỗ trợ nhiều key)
#         ctk.CTkLabel(
#             scroll_box, text="4. Danh sách OpenAI API Keys (Dùng cho GPT-4o Audio / Dự phòng):", 
#             font=ctk.CTkFont(weight="bold", size=12), text_color="#34D399"
#         ).pack(anchor="w", padx=10, pady=(4, 2))
#         ctk.CTkLabel(scroll_box, text="* Có thể nhập nhiều Key, cách nhau bởi dấu phẩy (,) hoặc xuống dòng", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w", padx=10)
        
#         txt_openai = ctk.CTkTextbox(scroll_box, height=75, font=ctk.CTkFont(family="Consolas", size=11))
#         txt_openai.insert("1.0", cfg.get("openai_api_key", ""))
#         txt_openai.pack(fill="x", padx=10, pady=(4, 15))

#         def _save():
#             new_cfg = {
#                 "ccs_user": entry_user.get().strip(),
#                 "ccs_pass": entry_pwd.get().strip(),
#                 "ai_model": combo_model.get().strip(),
#                 "gemini_api_key": txt_gemini.get("1.0", "end-1c").strip(),
#                 "openai_api_key": txt_openai.get("1.0", "end-1c").strip()
#             }
#             save_general_config(new_cfg)
#             self.log("[Cài Đặt Chung] Đã lưu thành công hồ chứa khóa API và cấu hình AI dự phòng.")
#             popup.destroy()

#         ctk.CTkButton(
#             popup, text="💾 Lưu Cài Đặt & Cập Nhật Pool Khóa", height=40, fg_color=self.COLOR_SUCCESS, hover_color="#059669",
#             font=ctk.CTkFont(size=13, weight="bold"), command=_save
#         ).pack(pady=(0, 15))

#     def choose_cert_list_file(self):
#         desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
#         fpath = filedialog.askopenfilename(
#             initialdir=desktop_dir, title="Chọn file danh sách cert hết hạn",
#             filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
#         )
#         if fpath:
#             self.custom_cert_file_path = fpath
#             fname = os.path.basename(fpath)
#             self.btn_choose_cert.configure(text=f"📄 {fname[:18]}...", fg_color=self.COLOR_SUCCESS)
#             self.log(f"[Gia Hạn Cert] Đã chọn file danh sách: {fpath}")

#     def create_gia_han_cert_card(self):
#         task_id = "task_gia_han_cert"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)

#         var = ctk.BooleanVar(value=False)
#         self.task_vars[task_id] = var

#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))

#         cb = ctk.CTkCheckBox(
#             top_row, text="★ Tự động gia hạn chứng thư số (EJBCA & Gen Cert)", variable=var,
#             font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
#         )
#         cb.pack(side="left")

#         self.btn_choose_cert = ctk.CTkButton(
#             top_row, text="📂 File danh sách", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
#             fg_color="#334155", hover_color="#475569", command=self.choose_cert_list_file
#         )
#         self.btn_choose_cert.pack(side="left", padx=15)

#         lbl_desc = ctk.CTkLabel(
#             card, text="Cấp mới 3 năm (.1, .2), tải .p12, gen .cer & .key (DES-CBC) nén zip, và tự động xóa cert cũ trên EJBCA",
#             font=ctk.CTkFont(size=11), text_color="#94A3B8"
#         )
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))

#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def open_config_task7_popup(self):
#         cfg = load_task7_config()
#         popup = ctk.CTkToplevel(self)
#         popup.title("Cấu hình Nhân viên Rà soát Log (Task 7)")
#         popup.geometry("480x560")
#         popup.minsize(440, 500)
#         popup.grab_set()

#         ctk.CTkLabel(
#             popup, text="⚙ CHỌN NHÂN VIÊN RÀ SOÁT LOG CUỘC GỌI", 
#             font=ctk.CTkFont(size=15, weight="bold"), text_color="#38BDF8"
#         ).pack(pady=(12, 6))

#         box = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
#         box.pack(fill="both", expand=True, padx=15, pady=6)

#         header = ctk.CTkFrame(box, fg_color="transparent")
#         header.pack(fill="x", padx=10, pady=(8, 4))
        
#         entry_search = ctk.CTkEntry(header, placeholder_text="🔍 Tìm nhân viên...", width=160, height=26, font=ctk.CTkFont(size=11))
#         entry_search.pack(side="left")

#         btn_all = ctk.CTkButton(header, text="Tất cả", width=55, height=26, font=ctk.CTkFont(size=11), fg_color="#334155")
#         btn_all.pack(side="right", padx=2)
#         btn_none = ctk.CTkButton(header, text="Bỏ chọn", width=60, height=26, font=ctk.CTkFont(size=11), fg_color="#334155")
#         btn_none.pack(side="right", padx=2)

#         frame_scroll = ctk.CTkScrollableFrame(box, fg_color="#0F172A")
#         frame_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 8))

#         checkboxes = {}
#         vars_map = {}
#         saved_selected = cfg.get("selected_users", LIST_TASK7_NV)

#         for nv, ext in EXT_MAP.items():
#             v = ctk.BooleanVar(value=(nv in saved_selected))
#             vars_map[nv] = v
#             cb = ctk.CTkCheckBox(frame_scroll, text=f"{nv}  (Máy lẻ: {ext})", variable=v, font=ctk.CTkFont(size=12))
#             cb.pack(anchor="w", padx=10, pady=4)
#             checkboxes[nv] = cb

#         def filter_list(*args):
#             q = entry_search.get().strip().lower()
#             for nv, cb in checkboxes.items():
#                 if q in nv.lower() or q in EXT_MAP[nv]:
#                     cb.pack(anchor="w", padx=10, pady=4)
#                 else:
#                     cb.pack_forget()

#         entry_search.bind("<KeyRelease>", filter_list)
#         btn_all.configure(command=lambda: [v.set(True) for v in vars_map.values()])
#         btn_none.configure(command=lambda: [v.set(False) for v in vars_map.values()])

#         def _save():
#             sel = [nv for nv, v in vars_map.items() if v.get()]
#             save_task7_config({"selected_users": sel})
#             self.log(f"[Task 7] Đã lưu cấu hình rà soát cho {len(sel)} nhân viên.")
#             popup.destroy()

#         ctk.CTkButton(
#             popup, text="💾 Lưu Danh Sách Nhân Viên", height=38, fg_color=self.COLOR_SUCCESS, hover_color="#059669", 
#             font=ctk.CTkFont(size=13, weight="bold"), command=_save
#         ).pack(pady=10)

#     def open_config_work59_popup(self):
#         cfg = load_work59_config()
#         popup = ctk.CTkToplevel(self)
#         popup.title("Cấu hình Phân công Work 59")
#         popup.geometry("560x700")
#         popup.minsize(520, 640)
#         popup.grab_set()

#         ctk.CTkLabel(
#             popup, text="⚙ CẤU HÌNH PHÂN CÔNG WORK 59", 
#             font=ctk.CTkFont(size=16, weight="bold"), text_color="#38BDF8"
#         ).pack(pady=(12, 6))

#         box_src = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
#         box_src.pack(fill="x", padx=15, pady=6)
#         header_src = ctk.CTkFrame(box_src, fg_color="transparent")
#         header_src.pack(fill="x", padx=10, pady=(8, 4))
#         ctk.CTkLabel(header_src, text="1. Acc MỞ NHẬN VIỆC (Nguồn)", font=ctk.CTkFont(size=13, weight="bold"), text_color="#FCD34D").pack(side="left")
#         entry_search_src = ctk.CTkEntry(header_src, placeholder_text="🔍 Tìm acc nguồn...", width=160, height=26, font=ctk.CTkFont(size=11))
#         entry_search_src.pack(side="right")
#         frame_src = ctk.CTkScrollableFrame(box_src, height=140, fg_color="#0F172A")
#         frame_src.pack(fill="x", padx=10, pady=(0, 8))

#         src_checkboxes = {}
#         src_vars = {}
#         for nv in LIST_ALL_NV:
#             v = ctk.BooleanVar(value=(nv in cfg.get("source_users", [])))
#             src_vars[nv] = v
#             cb = ctk.CTkCheckBox(frame_src, text=nv, variable=v, font=ctk.CTkFont(size=12))
#             cb.pack(anchor="w", padx=10, pady=2)
#             src_checkboxes[nv] = cb

#         entry_search_src.bind("<KeyRelease>", lambda e: [
#             cb.pack(anchor="w", padx=10, pady=2) if entry_search_src.get().strip().lower() in nv.lower() else cb.pack_forget()
#             for nv, cb in src_checkboxes.items()
#         ])

#         box_tgt = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
#         box_tgt.pack(fill="x", padx=15, pady=6)
#         header_tgt = ctk.CTkFrame(box_tgt, fg_color="transparent")
#         header_tgt.pack(fill="x", padx=10, pady=(8, 4))
#         ctk.CTkLabel(header_tgt, text="2. Acc NHẬN VIỆC CHUYỂN ĐẾN (Đích)", font=ctk.CTkFont(size=13, weight="bold"), text_color="#34D399").pack(side="left")
#         entry_search_tgt = ctk.CTkEntry(header_tgt, placeholder_text="🔍 Tìm acc đích...", width=160, height=26, font=ctk.CTkFont(size=11))
#         entry_search_tgt.pack(side="right")
#         frame_tgt = ctk.CTkScrollableFrame(box_tgt, height=180, fg_color="#0F172A")
#         frame_tgt.pack(fill="x", padx=10, pady=(0, 8))

#         tgt_checkboxes = {}
#         tgt_vars = {}
#         for nv in LIST_ALL_NV:
#             v = ctk.BooleanVar(value=(nv in cfg.get("target_users", [])))
#             tgt_vars[nv] = v
#             cb = ctk.CTkCheckBox(frame_tgt, text=nv, variable=v, font=ctk.CTkFont(size=12))
#             cb.pack(anchor="w", padx=10, pady=2)
#             tgt_checkboxes[nv] = cb

#         entry_search_tgt.bind("<KeyRelease>", lambda e: [
#             cb.pack(anchor="w", padx=10, pady=2) if entry_search_tgt.get().strip().lower() in nv.lower() else cb.pack_forget()
#             for nv, cb in tgt_checkboxes.items()
#         ])

#         def _save():
#             sel_src = [nv for nv, v in src_vars.items() if v.get()]
#             sel_tgt = [nv for nv, v in tgt_vars.items() if v.get()]
#             save_work59_config({"source_users": sel_src, "target_users": sel_tgt, "interval_seconds": 60})
#             self.log(f"[Work 59] Đã lưu cấu hình: {len(sel_src)} acc nguồn, {len(sel_tgt)} acc đích.")
#             popup.destroy()

#         ctk.CTkButton(
#             popup, text="💾 Lưu Cấu Hình", height=38, fg_color=self.COLOR_SUCCESS, hover_color="#059669", 
#             font=ctk.CTkFont(size=13, weight="bold"), command=_save
#         ).pack(pady=12)

#     def create_standard_card(self, task_id, title, desc, default_val):
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=65)
#         card.pack(fill="x", pady=4, padx=2)
#         var = ctk.BooleanVar(value=default_val)
#         self.task_vars[task_id] = var
#         cb = ctk.CTkCheckBox(card, text=title, variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
#         cb.pack(anchor="w", padx=15, pady=(8, 2))
#         lbl_desc = ctk.CTkLabel(card, text=desc, font=ctk.CTkFont(size=11), text_color="#94A3B8")
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 8))
#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def create_report_card(self, default_month, default_year):
#         task_id = "task_report"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)
#         var = ctk.BooleanVar(value=False)
#         self.task_vars[task_id] = var
#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))
#         cb = ctk.CTkCheckBox(top_row, text="3. Thống kê lỗi CKS, IVAN, TVAN theo tháng", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
#         cb.pack(side="left")
#         self.combo_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12))
#         self.combo_month.set(default_month)
#         self.combo_month.pack(side="left", padx=(15, 5))
#         self.combo_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12))
#         self.combo_year.set(default_year)
#         self.combo_year.pack(side="left", padx=5)
#         lbl_desc = ctk.CTkLabel(card, text="Lọc dữ liệu Google Sheet, tự động định dạng chuẩn báo cáo Excel", font=ctk.CTkFont(size=11), text_color="#94A3B8")
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def create_kpi_card(self, default_month, default_year, default_val=False):
#         task_id = "task_kpi"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)
#         var = ctk.BooleanVar(value=default_val)
#         self.task_vars[task_id] = var
#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))
#         cb = ctk.CTkCheckBox(top_row, text="4. Tự động lập Báo cáo KPI tháng (Vala & OCR Thứ 7)", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
#         cb.pack(side="left")
#         self.combo_kpi_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12))
#         self.combo_kpi_month.set(default_month)
#         self.combo_kpi_month.pack(side="left", padx=(15, 5))
#         self.combo_kpi_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12))
#         self.combo_kpi_year.set(default_year)
#         self.combo_kpi_year.pack(side="left", padx=5)
#         lbl_desc = ctk.CTkLabel(card, text="Quét Vala theo tháng đã chọn, OCR ảnh Thứ 7, đối chiếu template và xuất Excel KPI", font=ctk.CTkFont(size=11), text_color="#94A3B8")
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def create_hau_kiem_card(self, default_month, default_year, default_val=False):
#         task_id = "task_hau_kiem"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)
#         var = ctk.BooleanVar(value=default_val)
#         self.task_vars[task_id] = var
#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))
#         cb = ctk.CTkCheckBox(top_row, text="5. Hậu kiểm trạng thái/tình huống KT ICD HTKH Phòng 1", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
#         cb.pack(side="left")
#         self.combo_hk_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12))
#         self.combo_hk_month.set(default_month)
#         self.combo_hk_month.pack(side="left", padx=(15, 5))
#         self.combo_hk_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12))
#         self.combo_hk_year.set(default_year)
#         self.combo_hk_year.pack(side="left", padx=5)
#         lbl_desc = ctk.CTkLabel(card, text="Cào CCS3, bốc ngẫu nhiên 6 NV (30 ICD), AI đối soát ngữ nghĩa vi phạm và xuất Excel", font=ctk.CTkFont(size=11), text_color="#94A3B8")
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def create_work59_card(self, default_val=False):
#         task_id = "task_chuyen_viec_59"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)
#         var = ctk.BooleanVar(value=default_val)
#         self.task_vars[task_id] = var
#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))
#         cb = ctk.CTkCheckBox(top_row, text="6. Tự động mở nhận việc & phân chia hồ sơ Work 59", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
#         cb.pack(side="left")
#         btn_cfg = ctk.CTkButton(top_row, text="⚙ Cài đặt Acc", width=95, height=26, font=ctk.CTkFont(size=11, weight="bold"), fg_color="#334155", hover_color="#475569", command=self.open_config_work59_popup)
#         btn_cfg.pack(side="left", padx=15)
#         lbl_desc = ctk.CTkLabel(card, text="Mở nhận việc 100% cho acc nguồn, quét hàng đợi mỗi 60s và gom nhóm chia đều cho acc đích", font=ctk.CTkFont(size=11), text_color="#94A3B8")
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
#         badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def create_log_nkxl_card(self, default_month, default_year):
#         task_id = "task_ra_soat_log"
#         card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
#         card.pack(fill="x", pady=4, padx=2)

#         var = ctk.BooleanVar(value=False)
#         self.task_vars[task_id] = var

#         top_row = ctk.CTkFrame(card, fg_color="transparent")
#         top_row.pack(fill="x", padx=15, pady=(6, 0))

#         cb = ctk.CTkCheckBox(
#             top_row, text="7. Rà soát Log cuộc gọi & NKXL", variable=var,
#             font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
#         )
#         cb.pack(side="left")

#         self.combo_log_month = ctk.CTkComboBox(top_row, values=self.months_list, width=95, height=26, font=ctk.CTkFont(size=12))
#         self.combo_log_month.set(default_month)
#         self.combo_log_month.pack(side="left", padx=(15, 4))

#         self.combo_log_year = ctk.CTkComboBox(top_row, values=self.years_list, width=75, height=26, font=ctk.CTkFont(size=12))
#         self.combo_log_year.set(default_year)
#         self.combo_log_year.pack(side="left", padx=4)

#         days_options = ["Cả tháng (Random)"] + [f"Ngày {i:02d}" for i in range(1, 32)]
#         self.combo_log_day = ctk.CTkComboBox(top_row, values=days_options, width=130, height=26, font=ctk.CTkFont(size=11))
#         self.combo_log_day.set("Cả tháng (Random)")
#         self.combo_log_day.pack(side="left", padx=4)

#         btn_cfg_nv = ctk.CTkButton(
#             top_row, text="⚙ Chọn NV", width=80, height=26, font=ctk.CTkFont(size=11, weight="bold"),
#             fg_color="#334155", hover_color="#475569", command=self.open_config_task7_popup
#         )
#         btn_cfg_nv.pack(side="left", padx=6)

#         lbl_desc = ctk.CTkLabel(
#             card, text="Quét voiprecord theo tháng/ngày, AI nghe audio của NV được chọn, cào CCS và đối soát xuất Excel",
#             font=ctk.CTkFont(size=11), text_color="#94A3B8"
#         )
#         lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))

#         badge = ctk.CTkLabel(
#             card, text="SẴN SÀNG", width=105, height=24, corner_radius=12,
#             fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold")
#         )
#         badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
#         self.task_badges[task_id] = badge

#     def set_task_badge(self, task_id, status_type, text):
#         colors = {
#             "ready": ("#334155", "#E2E8F0"),
#             "running": (self.COLOR_WARNING, "#000000"),
#             "paused": ("#6366F1", "#FFFFFF"),
#             "stopped": ("#94A3B8", "#000000"),
#             "success": (self.COLOR_SUCCESS, "#FFFFFF"),
#             "failed": (self.COLOR_DANGER, "#FFFFFF"),
#         }
#         bg_col, text_col = colors.get(status_type, ("#334155", "#E2E8F0"))
#         def _update():
#             badge = self.task_badges.get(task_id)
#             if badge:
#                 badge.configure(fg_color=bg_col, text_color=text_col, text=text)
#         self.after(0, _update)

#     def log(self, text):
#         cur_time = time.strftime("%H:%M:%S")
#         log_line = f"[{cur_time}] {text}\n"
#         def _append():
#             self.textbox_log.insert("end", log_line)
#             self.textbox_log.see("end")
#         self.after(0, _append)

#     def clear_log(self):
#         self.textbox_log.delete("1.0", "end")

#     def copy_log(self):
#         log_content = self.textbox_log.get("1.0", "end-1c").strip()
#         if not log_content:
#             return
#         self.clipboard_clear()
#         self.clipboard_append(log_content)
#         self.update()
#         self.btn_copy_log.configure(text="✔ Đã Copy", fg_color=self.COLOR_SUCCESS)
#         self.after(1500, lambda: self.btn_copy_log.configure(text="📋 Sao chép", fg_color="#334155"))

#     def export_log(self):
#         log_content = self.textbox_log.get("1.0", "end-1c").strip()
#         if not log_content:
#             return
#         timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
#         desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
#         file_path = filedialog.asksaveasfilename(
#             initialdir=desktop_path, initialfile=f"PPC_Log_{timestamp}.txt", defaultextension=".txt"
#         )
#         if file_path:
#             try:
#                 with open(file_path, "w", encoding="utf-8") as f:
#                     f.write(log_content)
#                 self.btn_export_log.configure(text="✔ Đã Lưu", fg_color=self.COLOR_SUCCESS)
#                 self.after(1500, lambda: self.btn_export_log.configure(text="📥 Xuất Log", fg_color="#334155"))
#             except Exception as e:
#                 self.log(f"[-] Lỗi lưu file log: {e}")

#     def trigger_celebration_fireworks(self):
#         if self.fireworks_canvas is not None:
#             return
#         w = self.winfo_width()
#         h = self.winfo_height()
#         self.fireworks_canvas = tk.Canvas(self, width=w, height=h, bg="#0F172A", highlightthickness=0)
#         self.fireworks_canvas.place(x=0, y=0, relwidth=1, relheight=1)
#         self.fireworks_canvas.create_text(
#             w // 2, h // 2 - 40, text="🎉 HOÀN TẤT TIẾN TRÌNH PPC THÀNH CÔNG! 🎉",
#             fill="#38BDF8", font=("Helvetica", 22, "bold")
#         )
#         self.fireworks_canvas.create_text(
#             w // 2, h // 2 + 10, text="Toàn bộ các tác vụ định kỳ đã được xử lý chuẩn xác 100%",
#             fill="#94A3B8", font=("Helvetica", 14)
#         )
#         colors = ["#EF4444", "#F59E0B", "#10B981", "#3B82F6", "#8B5CF6", "#EC4899", "#FCD34D", "#34D399"]
#         self.firework_particles = []
#         burst_points = [(w * 0.25, h * 0.4), (w * 0.5, h * 0.35), (w * 0.75, h * 0.4)]
#         for bx, by in burst_points:
#             for _ in range(45):
#                 angle = random.uniform(0, 2 * math.pi)
#                 speed = random.uniform(3, 11)
#                 size = random.randint(4, 9)
#                 color = random.choice(colors)
#                 self.firework_particles.append({
#                     "x": bx, "y": by, "vx": math.cos(angle) * speed, "vy": math.sin(angle) * speed,
#                     "size": size, "color": color, "gravity": 0.22,
#                     "id": self.fireworks_canvas.create_oval(bx, by, bx + size, by + size, fill=color, outline="")
#                 })
#         self.fireworks_end_time = time.time() + 5.0
#         self.animate_fireworks()

#     def animate_fireworks(self):
#         if time.time() > self.fireworks_end_time:
#             if self.fireworks_canvas:
#                 self.fireworks_canvas.destroy()
#                 self.fireworks_canvas = None
#                 self.firework_particles = []
#             return
#         for p in self.firework_particles:
#             p["x"] += p["vx"]
#             p["y"] += p["vy"]
#             p["vy"] += p["gravity"]
#             p["vx"] *= 0.985
#             self.fireworks_canvas.coords(p["id"], p["x"], p["y"], p["x"] + p["size"], p["y"] + p["size"])
#         self.after(25, self.animate_fireworks)

#     def select_all_tasks(self):
#         for var in self.task_vars.values():
#             var.set(True)

#     def deselect_all_tasks(self):
#         for var in self.task_vars.values():
#             var.set(False)

#     def toggle_pause(self):
#         if self.pause_event.is_set():
#             self.pause_event.clear()
#             self.btn_pause.configure(text="▶ TIẾP TỤC", fg_color=self.COLOR_SUCCESS)
#             self.log("[!] Đã tạm dừng tiến trình.")
#         else:
#             self.pause_event.set()
#             self.btn_pause.configure(text="⏸ TẠM DỪNG", fg_color=self.COLOR_WARNING)
#             self.log("[!] Đã tiếp tục tiến trình.")

#     def stop_tasks(self):
#         self.log("[!] Yêu cầu dừng toàn bộ tiến trình...")
#         self.stop_event.set()
#         self.pause_event.set()
#         self.btn_stop.configure(state="disabled")

#     def start_tasks(self):
#         selected_tasks = [t_id for t_id, var in self.task_vars.items() if var.get()]
#         if not selected_tasks:
#             self.log("[!] Vui lòng chọn ít nhất một công việc để bắt đầu!")
#             return

#         cfg = load_general_config()
#         ccs_user = cfg.get("ccs_user", "").strip()
#         ccs_pass = cfg.get("ccs_pass", "").strip()
#         gemini_key = cfg.get("gemini_api_key", "").strip()
#         openai_key = cfg.get("openai_api_key", "").strip()
#         ai_model = cfg.get("ai_model", AI_MODELS[0])

#         need_login_tasks = {"task_kpi", "task_hau_kiem", "task_chuyen_viec_59", "task_ra_soat_log"}
#         if any(t in selected_tasks for t in need_login_tasks) and (not ccs_user or not ccs_pass):
#             self.log("[!] Vui lòng bấm vào '⚙ CÀI ĐẶT CHUNG' để nhập Tài khoản và Mật khẩu!")
#             return

#         if "task_ra_soat_log" in selected_tasks:
#             if "openai" in ai_model.lower() and not openai_key and not gemini_key:
#                 self.log("[!] Bạn đang chọn GPT-4o Audio nhưng chưa nhập API Key trong '⚙ CÀI ĐẶT CHUNG'!")
#                 return
#             elif "gemini" in ai_model.lower() and not gemini_key and not openai_key:
#                 self.log("[!] Vui lòng nhập ít nhất một Gemini API Key hoặc OpenAI Key trong '⚙ CÀI ĐẶT CHUNG'!")
#                 return

#         for t_id in selected_tasks:
#             self.set_task_badge(t_id, "ready", "SẴN SÀNG")

#         self.stop_event.clear()
#         self.pause_event.set()
#         self.is_running = True

#         self.btn_run.configure(state="disabled", fg_color="#475569")
#         self.btn_pause.configure(state="normal", text="⏸ TẠM DỪNG", fg_color=self.COLOR_WARNING)
#         self.btn_stop.configure(state="normal")

#         t3_month = int(self.combo_month.get().replace("Tháng ", ""))
#         t3_year = int(self.combo_year.get())

#         t4_month = int(self.combo_kpi_month.get().replace("Tháng ", ""))
#         t4_year = int(self.combo_kpi_year.get())

#         t5_month = int(self.combo_hk_month.get().replace("Tháng ", ""))
#         t5_year = int(self.combo_hk_year.get())

#         t7_month = int(self.combo_log_month.get().replace("Tháng ", ""))
#         t7_year = int(self.combo_log_year.get())
#         day_val = self.combo_log_day.get()
#         t7_day = int(day_val.replace("Ngày ", "")) if "Ngày " in day_val else None

#         t = threading.Thread(
#             target=self.run_execution_flow, 
#             args=(selected_tasks, t3_month, t3_year, t4_month, t4_year, t5_month, t5_year, t7_year, t7_month, t7_day, ccs_user, ccs_pass, gemini_key, openai_key, ai_model),
#             daemon=True
#         )
#         t.start()

#     def run_execution_flow(self, selected_tasks, t3_month, t3_year, t4_month, t4_year, t5_month, t5_year, t7_year, t7_month, t7_day, ccs_user, ccs_pass, gemini_key, openai_key, ai_model):
#         self.clear_log()
#         self.log("================ KHỞI ĐỘNG TIẾN TRÌNH PPC ================")
#         total = len(selected_tasks)
#         self.after(0, lambda: self.progress_bar.set(0))
#         has_failure = False

#         for index, task_id in enumerate(selected_tasks, start=1):
#             if self.stop_event.is_set():
#                 self.set_task_badge(task_id, "stopped", "ĐÃ BỎ QUA")
#                 continue

#             self.set_task_badge(task_id, "running", "ĐANG CHẠY...")
            
#             try:
#                 # 1. Check Cert EJBCA
#                 if task_id == "task_cert":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Kiểm tra Cert EJBCA...")
#                     run_check_cert_ejbca(log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # ★ TASK GIA HẠN CERT
#                 elif task_id == "task_gia_han_cert":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Tự động gia hạn chứng thư số & Đóng gói Zip...")
#                     run_gia_han_cert(
#                         input_file_path=self.custom_cert_file_path,
#                         log_callback=self.log,
#                         stop_event=self.stop_event,
#                         pause_event=self.pause_event
#                     )
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # 2. Dọn rác
#                 elif task_id == "task_clean":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Dọn dẹp rác hệ thống & Thùng rác...")
#                     run_clean_system_junk(log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # 3. Thống kê lỗi
#                 elif task_id == "task_report":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Thống kê lỗi Tháng {t3_month:02d}/{t3_year}...")
#                     run_thong_ke_loi_thang(target_month=t3_month, target_year=t3_year, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # 4. KPI tháng
#                 elif task_id == "task_kpi":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Lập Báo cáo KPI Tháng {t4_month:02d}/{t4_year}...")
#                     run_tao_bao_cao_kpi(target_month=t4_month, target_year=t4_year, vala_user=ccs_user, vala_pass=ccs_pass, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # 5. Hậu kiểm ICD
#                 elif task_id == "task_hau_kiem":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Hậu kiểm ICD HTKH Phòng 1 Tháng {t5_month:02d}/{t5_year}...")
#                     run_hau_kiem_icd(target_month=t5_month, target_year=t5_year, ccs_user=ccs_user, ccs_pass=ccs_pass, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#                 # 6. Chuyển việc 59
#                 elif task_id == "task_chuyen_viec_59":
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Tự động điều phối Work 59...")
#                     cfg_59 = load_work59_config()
#                     run_chuyen_viec_59(ccs_user=ccs_user, ccs_pass=ccs_pass, config=cfg_59, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
#                     self.set_task_badge(task_id, "success", "HOÀN TẤT")

#                 # 7. Rà soát Log & NKXL
#                 elif task_id == "task_ra_soat_log":
#                     t7_cfg = load_task7_config()
#                     allowed_users = t7_cfg.get("selected_users", LIST_TASK7_NV)
#                     date_display = f"Ngày {t7_day:02d}/{t7_month:02d}/{t7_year}" if t7_day else f"Tháng {t7_month:02d}/{t7_year}"
#                     self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Rà soát Log & NKXL ({date_display}) cho {len(allowed_users)} NV...")
#                     run_ra_soat_log_nkxl(
#                         target_year=t7_year,
#                         target_month=t7_month,
#                         target_day=t7_day,
#                         allowed_accs=allowed_users,
#                         ccs_user=ccs_user,
#                         ccs_pass=ccs_pass,
#                         gemini_api_key=gemini_key,
#                         openai_api_key=openai_key,
#                         ai_model_name=ai_model,
#                         log_callback=self.log,
#                         stop_event=self.stop_event,
#                         pause_event=self.pause_event
#                     )
#                     self.set_task_badge(task_id, "success", "THÀNH CÔNG")

#             except InterruptedError:
#                 self.log(f"[!] {task_id} đã dừng theo yêu cầu.")
#                 self.set_task_badge(task_id, "stopped", "ĐÃ DỪNG")
#                 has_failure = True
#                 break
#             except Exception as e:
#                 self.log(f"[-] Thất bại tại {task_id}: {e}")
#                 self.set_task_badge(task_id, "failed", "THẤT BẠI")
#                 has_failure = True

#             curr_progress = index / total
#             self.after(0, lambda p=curr_progress: self.progress_bar.set(p))

#         if self.stop_event.is_set():
#             self.log("\n================ TIẾN TRÌNH ĐÃ BỊ DỪNG HẲN ================")
#         else:
#             self.log("\n================ ĐÃ HOÀN TẤT TOÀN BỘ TIẾN TRÌNH ================")
#             if not has_failure:
#                 self.after(200, self.trigger_celebration_fireworks)

#         def _reset_ui_state():
#             self.is_running = False
#             self.btn_run.configure(state="normal", fg_color=self.COLOR_ACCENT)
#             self.btn_pause.configure(state="disabled", text="⏸ TẠM DỪNG", fg_color=self.COLOR_WARNING)
#             self.btn_stop.configure(state="disabled")

#         self.after(0, _reset_ui_state)

# if __name__ == "__main__":
#     app = ModernPPCTool()
#     app.mainloop()