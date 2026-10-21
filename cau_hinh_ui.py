"""
Giao diện "Cấu hình chấm" và "Lịch sử chấm" cho Task 7 / 7.1 (thiết kế: THIET_KE_BO_CHAM.md bản 2).
  - open_profile_editor: cửa sổ Sửa cấu hình chấm (Thông tin / Bối cảnh chung / Cột đánh giá / Cột hệ thống & điểm / Xem prompt)
  - open_history_window: tra cứu lịch sử theo ngày / NV / SĐT, xuất lại Excel, xóa lịch sử
Gọi từ main_app_v2 (app = cửa sổ chính: dùng app._new_popup, app._popup_header, app.log).
"""
import os
import copy
import datetime
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import ui_style
ui_style.install()      # nút theo vai trò (role=...) - main_app đã cài, gọi lại cho chắc khi mở riêng file này

import cau_hinh_cham as ch
import cau_hinh_excel
import lich_su_cham
from app_config import get_output_dir, save_output_file

SMALL = None        # font nhỏ, tạo khi đã có cửa sổ Tk


def _small():
    global SMALL
    if SMALL is None:
        SMALL = ctk.CTkFont(size=11)
    return SMALL


def _bold(size=11):
    return ctk.CTkFont(size=size, weight="bold")


def _restore_grab(win):
    try:
        if win.winfo_exists():
            win.grab_set()
    except Exception:
        pass


# ==================== THANH TAB DỄ NHÌN ====================
# Tên tab cửa sổ Sửa cấu hình (có biểu tượng cho dễ phân biệt) -> tên mục trợ giúp tương ứng
TAB_INFO, TAB_NV, TAB_CTX = "ⓘ  Thông tin", "👥  Nhân viên & nguồn gọi", "📘  Bối cảnh chung"
TAB_COLS, TAB_SYS, TAB_PROMPT = "🧩  Cột đánh giá", "⚙  Cột hệ thống & điểm", "🔍  Xem prompt & chấm thử"
TAB_TOPIC = {TAB_INFO: "Thông tin", TAB_NV: "Nhân viên & nguồn gọi", TAB_CTX: "Bối cảnh chung",
             TAB_COLS: "Cột đánh giá", TAB_SYS: "Cột hệ thống & điểm", TAB_PROMPT: "Xem prompt"}

def _styled_tabview(parent, tip=None, tips=None):
    """
    CTkTabview có thanh tab rõ ràng: chữ to đậm, mỗi tab 1 nút tách rời (có khe hở), tab đang mở màu xanh nổi bật,
    tab khác màu xám -> nhìn rõ đang ở tab nào, đỡ bấm nhầm. tips = {tên tab: tooltip}
    """
    tabs = ctk.CTkTabview(parent, segmented_button_fg_color=ui_style.TAB_BAR_BG,
                          segmented_button_selected_color=ui_style.ROLES["primary"]["fg"],
                          segmented_button_selected_hover_color=ui_style.ROLES["primary"]["hover"],
                          segmented_button_unselected_color=ui_style.TAB_UNSELECTED,
                          segmented_button_unselected_hover_color=ui_style.TAB_UNSELECTED_HOVER,
                          text_color="#FFFFFF", fg_color=ui_style.PANEL_BG, border_width=1,
                          border_color=ui_style.CARD_BORDER)
    tabs._ppc_tab_tips = (tip, tips or {})
    return tabs


def _finish_tabs(tabs):
    """Gọi sau khi đã add đủ tab: tăng cỡ chữ / chiều cao, tách các nút tab ra cho rõ, gắn tooltip"""
    tip, tips = getattr(tabs, "_ppc_tab_tips", (None, {}))
    seg = getattr(tabs, "_segmented_button", None)
    if seg is None:
        return
    try:
        seg.configure(font=ctk.CTkFont(size=13, weight="bold"), height=34)
    except Exception:
        pass
    for name, btn in getattr(seg, "_buttons_dict", {}).items():
        try:
            btn.configure(corner_radius=8, background_corner_colors=None)
        except Exception:
            pass
        try:
            btn.grid_configure(padx=3, pady=3)      # khe hở giữa các tab -> mỗi tab là 1 nút riêng
        except Exception:
            pass
        if tip and tips.get(name):
            try:
                tip(btn, tips[name])
            except Exception:
                pass


# ==================== BẢNG KẺ KHUNG ====================
GRID_LINE, HEAD_BG, ROW_BG = ui_style.GRID_LINE, ui_style.TABLE_HEAD_BG, ui_style.ROW_BG     # bảng kiểu IVAN


class _GridTable:
    """
    Bảng có kẻ khung: mọi ô (kể cả dòng tiêu đề) nằm chung 1 lưới nên cột luôn thẳng hàng; nền bảng = màu đường kẻ,
    các ô cách nhau 1px. cols = [(tiêu đề, độ rộng tối thiểu, căn lề "w"/"center")], n_rows = số dòng dữ liệu,
    stretch = chỉ số cột giãn theo chiều rộng cửa sổ, head_tips = {tiêu đề: tooltip}
    """
    def __init__(self, parent, cols, n_rows, stretch=None, head_tips=None, tip=None):
        self.cols, self.last_row, self.last_col = cols, n_rows, len(cols) - 1
        self.frame = ctk.CTkFrame(parent, fg_color=GRID_LINE, corner_radius=0)
        self.frame.pack(fill="x", anchor="n")
        for j, (_t, w, _a) in enumerate(cols):
            self.frame.grid_columnconfigure(j, minsize=w, weight=1 if j == stretch else 0)
        for j, (t, _w, _a) in enumerate(cols):
            hdr = self.text(0, j, HEAD_BG, t, font=_bold(), color="#FFFFFF")
            if tip and (head_tips or {}).get(t):
                tip(hdr, head_tips[t])

    @staticmethod
    def row_bg(i):
        return ROW_BG[i % 2]

    def cell(self, r, j, bg):
        """Ô trống (để đặt checkbox / nút vào); r = 0 là dòng tiêu đề, dữ liệu từ 1"""
        fr = ctk.CTkFrame(self.frame, fg_color=bg, corner_radius=0, width=self.cols[j][1], height=34)
        fr.grid(row=r, column=j, sticky="nsew", padx=(1, 1 if j == self.last_col else 0),
                pady=(1, 1 if r == self.last_row else 0))
        return fr

    def text(self, r, j, bg, text, font=None, color="#E2E8F0", wrap=0):
        lbl = ctk.CTkLabel(self.cell(r, j, bg), text=text, font=font or _small(), text_color=color,
                           anchor=self.cols[j][2], justify="left", wraplength=wrap)
        lbl.pack(fill="both", expand=True, padx=6, pady=3)
        return lbl

    def center(self, r, j, bg):
        """Khung con căn giữa ô (cho checkbox / nhóm nút)"""
        box = ctk.CTkFrame(self.cell(r, j, bg), fg_color="transparent")
        box.place(relx=0.5, rely=0.5, anchor="center")
        return box


# ==================== CỬA SỔ SỬA CẤU HÌNH ====================
def open_profile_editor(app, pid: str = None, cfg: dict = None, is_new: bool = False, on_saved=None, tip=None):
    """
    pid: sửa cấu hình đã có; cfg + is_new: cấu hình mới (chưa lưu, vd bản sao). on_saved(cfg đã lưu) gọi sau khi Lưu.
    tip(widget, text): hàm gắn tooltip của app (không bắt buộc)
    """
    tip = tip or (lambda w, t: w)
    if cfg is None:
        cfg = ch.load_profile(pid) if pid else ch.new_profile()
    cfg = copy.deepcopy(ch.normalize(cfg))
    orig_id = None if is_new else cfg["id"]

    popup = app._new_popup()
    popup.title("Cấu hình chấm - Task 7 / 7.1")
    popup.geometry("1260x780")
    popup.minsize(1180, 640)
    popup.grab_set()
    app._popup_header(popup, "⚙ CẤU HÌNH CHẤM (CỘT ĐÁNH GIÁ & PROMPT)",
                      lambda: "Cấu hình chấm - " + TAB_TOPIC.get(tabs.get(), "Thông tin"), size=15, pady=(10, 4))

    tabs = _styled_tabview(popup, tip, {
        TAB_INFO: "Tên cấu hình, phòng ban, mô tả.",
        TAB_NV: "Danh sách NV, ca, dung lượng file, chiều gọi của riêng cấu hình này.",
        TAB_CTX: "Quy định / kiến thức dùng chung cho mọi cột (viết 1 lần).",
        TAB_COLS: "Các cột chấm tự thêm: tên, kiểu, prompt / điều kiện, điểm trừ, Bật / Tắt.",
        TAB_SYS: "Cột tool tự điền (chiều gọi, NKXL, điểm...) và thang xếp loại.",
        TAB_PROMPT: "Xem prompt đầy đủ gửi AI + 🧪 chấm thử 1 file theo cấu hình đang sửa."})
    tabs.pack(fill="both", expand=True, padx=12, pady=4)
    for name in (TAB_INFO, TAB_NV, TAB_CTX, TAB_COLS, TAB_SYS, TAB_PROMPT):
        tabs.add(name)
    _finish_tabs(tabs)

    # ---------- Thông tin ----------
    t1 = tabs.tab(TAB_INFO)
    grid1 = ctk.CTkFrame(t1, fg_color="transparent")
    grid1.pack(anchor="w", padx=8, pady=8, fill="x")
    ctk.CTkLabel(grid1, text="Tên cấu hình:", font=_bold(), width=140, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
    e_name = tip(ctk.CTkEntry(grid1, width=420, height=28),
                 "Tên hiện ở ô chọn trên card Task 7 / 7.1, vd 'HTKT Phòng 1', 'Gia hạn CKS'.")
    e_name.insert(0, cfg["ten"])
    e_name.grid(row=0, column=1, sticky="w", pady=4)
    ctk.CTkLabel(grid1, text="Phòng ban:", font=_bold(), width=140, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
    e_dept = tip(ctk.CTkEntry(grid1, width=420, height=28), "Ghi vào prompt ('nhân viên hậu kiểm của ...') và sheet Tổng hợp.")
    e_dept.insert(0, cfg["phong_ban"])
    e_dept.grid(row=1, column=1, sticky="w", pady=4)
    ctk.CTkLabel(grid1, text="Mô tả:", font=_bold(), width=140, anchor="nw").grid(row=2, column=0, sticky="nw", pady=4)
    t_desc = ctk.CTkTextbox(grid1, width=620, height=90, font=_small())
    t_desc.insert("1.0", cfg["mo_ta"])
    t_desc.grid(row=2, column=1, sticky="w", pady=4)
    ctk.CTkLabel(t1, text=("Cấu hình mới - chưa lưu." if is_new else
                           f"Phiên bản hiện tại: {cfg['phien_ban']} (tự tăng mỗi lần Lưu)"
                           + (f" · sửa lúc {cfg.get('sua_luc')}" if cfg.get("sua_luc") else "")),
                 font=_small(), text_color="#94A3B8").pack(anchor="w", padx=8, pady=(4, 0))
    owner_task = cfg.get("task") if cfg.get("task") in ch.TASK_KEYS else "task7"
    try:        # mỗi task có kho cấu hình RIÊNG: cấu hình này chỉ thuộc 1 task, sửa không ảnh hưởng task kia
        in_use = (not is_new) and ch.get_active_id(owner_task) == cfg["id"]
    except Exception:
        in_use = False
    ctk.CTkLabel(t1, text=f"Cấu hình của {ch.TASK_LABEL[owner_task]} (kho riêng, không ảnh hưởng task kia)"
                          + (" · đang được chọn." if in_use else "."),
                 font=_small(), text_color="#94A3B8").pack(anchor="w", padx=8)

    # ---------- Nhân viên & nguồn gọi ----------
    t_nv = tabs.tab(TAB_NV)
    ctk.CTkLabel(t_nv, text="Danh sách NV (acc, máy lẻ, số log, SĐT chỉ định) và nguồn cuộc gọi (ca, dung lượng file, chiều gọi) "
                            "của RIÊNG cấu hình này. Task 7 tự quét đúng các NV này; Task 7.1 dùng danh sách để nhận NV theo "
                            "máy lẻ trong tên file. Xuất cấu hình gửi phòng khác sẽ KHÔNG kèm danh sách NV.",
                 font=_small(), text_color="#94A3B8", wraplength=1100, justify="left").pack(anchor="w", padx=8, pady=(8, 6))
    lbl_nv = ctk.CTkLabel(t_nv, text="", font=ctk.CTkFont(size=12), justify="left", anchor="w")
    lbl_nv.pack(anchor="w", padx=8, pady=4)

    def _refresh_nv_summary():
        staff = cfg.get("nhan_vien") or []
        src = cfg.get("nguon") or {}
        on = [s for s in staff if s.get("bat", True)]
        lines = [f"• Nhân viên: {len(staff)} người ({len(on)} đang tick rà soát)"
                 + (f": {', '.join(s['acc'] for s in on[:12])}{' ...' if len(on) > 12 else ''}" if on else ""),
                 f"• Ca làm việc: {src.get('ca') or 'Cả ngày (mặc định)'}",
                 f"• Dung lượng file: {src.get('min_kb', 300)} - {src.get('max_kb', 1000)} KB",
                 f"• Chiều gọi: {ch.CHIEU_GOI.get(src.get('chieu'), ch.CHIEU_GOI['ca_hai'])}"]
        lbl_nv.configure(text="\n".join(lines), text_color="#E2E8F0" if staff else "#FCD34D")

    def _open_staff():
        if not hasattr(app, "open_config_task7_popup"):
            return
        popup.grab_release()
        try:
            app.open_config_task7_popup(cfg_obj=cfg, on_done=_refresh_nv_summary, parent=popup)
        except Exception as e:
            _restore_grab(popup)
            messagebox.showerror("Nhân viên & nguồn gọi", f"Không mở được bảng NV:\n{e}", parent=popup)
    tip(ctk.CTkButton(t_nv, text="✏ Sửa danh sách NV & nguồn gọi", width=230, height=32,
                      fg_color=getattr(app, "COLOR_ACCENT", "#2563EB"), command=_open_staff),
        "Mở bảng NV + ca / dung lượng / chiều gọi của cấu hình này. Sửa xong bấm 'Xong' rồi bấm 💾 Lưu cấu hình.").pack(
        anchor="w", padx=8, pady=8)
    _refresh_nv_summary()

    # ---------- Bối cảnh chung ----------
    t2 = tabs.tab(TAB_CTX)
    ctk.CTkLabel(t2, text="Quy định / kiến thức dùng chung cho MỌI cột (viết 1 lần, AI áp dụng khi chấm từng cột). Ví dụ: quy chuẩn "
                          "lời chào, danh sách dịch vụ, bảng giá, quy chuẩn ghi NKXL, các lưu ý nghiệp vụ. Không bắt buộc.\n"
                          "Tool đã tự thêm sẵn: chỉ dựa vào nội dung nghe được, KHÔNG ĐẠT phải có dẫn chứng + mốc thời gian, "
                          "không rõ -> CHƯA ĐỦ CĂN CỨ (không cần viết lại các ý này).",
                 font=_small(), text_color="#94A3B8", wraplength=1080, justify="left").pack(anchor="w", padx=8, pady=(4, 4))
    t_ctx = ctk.CTkTextbox(t2, font=ctk.CTkFont(size=12))
    t_ctx.insert("1.0", cfg["boi_canh"])
    t_ctx.pack(fill="both", expand=True, padx=8, pady=4)

    # ---------- Cột đánh giá ----------
    t3 = tabs.tab(TAB_COLS)
    bar3 = ctk.CTkFrame(t3, fg_color="transparent")
    bar3.pack(fill="x", padx=8, pady=(4, 2))
    ctk.CTkLabel(bar3, text="Cột cố định luôn có: Acc · Link log · Bóc băng. Các cột dưới đây do bạn tự thêm - mỗi cột 1 prompt / điều "
                            "kiện riêng; tắt ô Bật để tạm không chấm cột đó (không mất prompt).",
                 font=_small(), text_color="#94A3B8").pack(side="left")
    list3 = ctk.CTkScrollableFrame(t3, fg_color="transparent")
    list3.pack(fill="both", expand=True, padx=8, pady=4)

    COLS3 = (("#", 34, "center"), ("Bật", 60, "center"), ("Tên cột", 210, "w"), ("Kiểu", 82, "center"),
             ("Điểm trừ", 70, "center"), ("Nghiêm trọng", 96, "center"), ("Điều kiện / prompt", 420, "w"),
             ("Thao tác", 168, "center"))
    HEAD_TIPS = {
        "#": "Thứ tự cột trong file Excel (đổi bằng nút ↑ ↓).",
        "Bật": "Bật = AI chấm và xuất cột này (ở task nào chọn cấu hình này). Tắt = tạm bỏ cột, prompt vẫn giữ để bật lại sau.",
        "Tên cột": "Tiêu đề cột trong Excel. Không có prompt thì AI chấm dựa vào tên này.",
        "Kiểu": "Đánh giá = chấm đúng / sai (có điểm trừ) · Phân loại = xếp vào 1 nhóm trong danh sách · "
                "Nhận xét = đoạn văn tự do.",
        "Điểm trừ": "Số điểm bị trừ (từ 100) khi cột KHÔNG ĐẠT. Trống = không tính điểm. Chỉ kiểu Đánh giá.",
        "Nghiêm trọng": "KHÔNG ĐẠT cột này -> xếp loại 'KHÔNG ĐẠT' dù còn bao nhiêu điểm, và vào sheet 'Cần xem lại'.",
        "Điều kiện / prompt": "Hướng dẫn AI chấm cột này (bấm ✎ Sửa để xem / sửa đầy đủ). Trống = AI tự đánh giá "
                              "như nhân viên hậu kiểm.",
        "Thao tác": "✎ Sửa cột · ↑ ↓ đổi thứ tự · ✖ xóa cột. Nhớ bấm Lưu ở cuối cửa sổ để ghi lại thay đổi.",
    }

    def _render_cols():
        for w in list3.winfo_children():
            w.destroy()
        if not cfg["cot"]:
            ctk.CTkLabel(list3, text="Chưa có cột nào - bấm '＋ Thêm cột'.", font=_small(), text_color="#FCD34D").pack(anchor="w", padx=8, pady=8)
            return
        tbl = _GridTable(list3, COLS3, len(cfg["cot"]), stretch=6, head_tips=HEAD_TIPS, tip=tip)
        text_cell = tbl.text
        for i, c in enumerate(cfg["cot"]):
            r, bg = i + 1, tbl.row_bg(i)
            on = c.get("bat", True)
            dim = "#64748B"         # cột đang Tắt: chữ mờ
            text_cell(r, 0, bg, str(i + 1), color="#E2E8F0" if on else dim)
            v = ctk.BooleanVar(value=on)

            def _toggle(col=c, var=v):
                col["bat"] = bool(var.get())
                popup.after(1, _render_cols)        # vẽ lại sau khi công tắc xử lý xong (không hủy widget đang bấm)
            tip(ctk.CTkSwitch(tbl.center(r, 1, bg), text="", variable=v, width=40, switch_width=34, switch_height=16,
                              command=_toggle), "Bật / Tắt cột này").pack()
            text_cell(r, 2, bg, c["ten"] + ("" if on else "  (đang tắt)"), font=_bold(), color="#E2E8F0" if on else dim,
                      wrap=COLS3[2][1] - 14)
            text_cell(r, 3, bg, ch.KIEU_LABEL[c["kieu"]], color="#E2E8F0" if on else dim)
            text_cell(r, 4, bg, f"-{c['diem_tru']}" if c.get("diem_tru") else "", color="#E2E8F0" if on else dim)
            text_cell(r, 5, bg, "⚠ Có" if c.get("nghiem_trong") else "", color="#F87171" if on else dim)
            cond = (c.get("dieu_kien") or "").replace("\n", " ")
            if c["kieu"] == "phan_loai" and c.get("gia_tri"):
                cond = "Giá trị: " + " | ".join(c["gia_tri"]) + (f" · {cond}" if cond else "")
            text_cell(r, 6, bg, (cond[:170] + "…") if len(cond) > 170 else (cond or "(trống - AI tự đánh giá)"),
                      color=("#CBD5E1" if cond else "#94A3B8") if on else dim, wrap=COLS3[6][1] - 14)
            acts = tbl.center(r, 7, bg)
            for txt, cmd, color in (("✎ Sửa", lambda col=c: _edit_column(col), "#334155"),
                                    ("↑", lambda idx=i: _move(idx, -1), "#334155"),
                                    ("↓", lambda idx=i: _move(idx, 1), "#334155"),
                                    ("✖", lambda idx=i: _delete(idx), "#991B1B")):
                ctk.CTkButton(acts, text=txt, width=56 if len(txt) > 1 else 28, height=24, fg_color=color,
                              hover_color="#475569" if color == "#334155" else "#DC2626", command=cmd).pack(side="left", padx=2)

    def _move(idx, step):
        j = idx + step
        if 0 <= j < len(cfg["cot"]):
            cfg["cot"][idx], cfg["cot"][j] = cfg["cot"][j], cfg["cot"][idx]
            _render_cols()

    def _delete(idx):
        c = cfg["cot"][idx]
        if messagebox.askyesno("Xóa cột", f"Xóa cột '{c['ten']}'?", parent=popup):
            cfg["cot"].pop(idx)
            _render_cols()

    def _edit_column(col=None):
        is_add = col is None
        col = col if col is not None else {"id": ch.next_col_id(cfg), "ten": "", "kieu": "danh_gia", "dieu_kien": "",
                                            "gia_tri": [], "diem_tru": 0, "nghiem_trong": False, "bat": True}
        dlg = app._new_popup()
        dlg.title("Thêm cột" if is_add else f"Sửa cột: {col['ten']}")
        dlg.geometry("880x720")
        dlg.transient(popup)
        dlg.grab_set()

        def _close():
            dlg.destroy()
            _restore_grab(popup)
        dlg.protocol("WM_DELETE_WINDOW", _close)

        frm = ctk.CTkFrame(dlg, fg_color="transparent")
        frm.pack(fill="both", expand=True, padx=14, pady=10)
        ctk.CTkLabel(frm, text="Tên cột:", font=_bold(), anchor="w").pack(anchor="w")
        en = tip(ctk.CTkEntry(frm, height=28),
                 "Tên tiêu đề cột trong file Excel, vd 'Thái độ', 'Lời chào đầu'. Không có prompt thì AI dựa vào tên này để chấm, "
                 "nên đặt tên rõ nghĩa.")
        en.insert(0, col["ten"])
        en.pack(fill="x", pady=(0, 6))
        rowk = ctk.CTkFrame(frm, fg_color="transparent")
        rowk.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(rowk, text="Kiểu:", font=_bold()).pack(side="left")
        labels = {v: k for k, v in ch.KIEU_LABEL.items()}
        ck = tip(ctk.CTkComboBox(rowk, values=list(labels), width=150, height=28, state="readonly"),
                 "Đánh giá = chấm đúng / sai (có điểm trừ).\nPhân loại = xếp cuộc gọi vào 1 nhóm trong danh sách.\n"
                 "Nhận xét = AI viết đoạn văn tự do.")
        ck.set(ch.KIEU_LABEL[col["kieu"]])
        ck.pack(side="left", padx=8)
        ctk.CTkLabel(rowk, text="← đổi kiểu để xem giải thích bên dưới", font=_small(), text_color="#94A3B8").pack(side="left", padx=4)
        # Khung giải thích kiểu cột đang chọn: dùng khi nào, AI trả về gì, ô Excel trông thế nào
        info = ctk.CTkFrame(frm, fg_color="#1E293B", corner_radius=8, border_width=1, border_color="#334155")
        info.pack(fill="x", pady=(0, 8))
        lbl_info = ctk.CTkLabel(info, text="", font=_small(), text_color="#E2E8F0", wraplength=820, justify="left", anchor="w")
        lbl_info.pack(fill="x", padx=10, pady=8)
        lbl_prompt = ctk.CTkLabel(frm, text="", font=_bold(), anchor="w", wraplength=820, justify="left")
        lbl_prompt.pack(anchor="w")
        tc = tip(ctk.CTkTextbox(frm, height=130, font=_small()),
                 "Viết như dặn 1 nhân viên hậu kiểm: khi nào ĐẠT, khi nào KHÔNG ĐẠT, khi nào KHÔNG PHÁT SINH. "
                 "Quy định dùng chung cho nhiều cột thì viết 1 lần ở tab 'Bối cảnh chung'. Xem prompt hoàn chỉnh ở tab 'Xem prompt'.")
        tc.insert("1.0", col.get("dieu_kien", ""))
        tc.pack(fill="x", pady=(0, 4))
        lbl_ex = ctk.CTkLabel(frm, text="", font=_small(), text_color="#86EFAC", wraplength=820, justify="left", anchor="w")
        lbl_ex.pack(anchor="w", pady=(0, 6))
        # Các ô chỉ dùng cho 1 kiểu: Giá trị (Phân loại), Điểm trừ + Nghiêm trọng (Đánh giá) -> ẩn khi không dùng
        opt = ctk.CTkFrame(frm, fg_color="transparent")
        opt.pack(fill="x")
        rowv = ctk.CTkFrame(opt, fg_color="transparent")
        ctk.CTkLabel(rowv, text="Danh sách giá trị (cách nhau dấu ;):", font=_bold()).pack(side="left")
        ev_ = tip(ctk.CTkEntry(rowv, height=28, width=460, placeholder_text="vd: CKS; IVAN; Hóa đơn điện tử; Khác   (để trống = AI tự ghi)"),
                  "Các nhóm AI được chọn, cách nhau dấu chấm phẩy (;). Cần ít nhất 2 giá trị, nên có 'Khác' cho trường hợp ngoài "
                  "danh sách. Để trống = AI tự ghi ngắn gọn (thống kê sẽ kém gọn hơn).")
        if col.get("gia_tri"):
            ev_.insert(0, "; ".join(col["gia_tri"]))
        ev_.pack(side="left", padx=8)
        rowp = ctk.CTkFrame(opt, fg_color="transparent")
        ctk.CTkLabel(rowp, text="Điểm trừ nếu KHÔNG ĐẠT:", font=_bold()).pack(side="left")
        ep = tip(ctk.CTkEntry(rowp, width=60, height=28), "Số điểm bị trừ (từ 100) khi cột này KHÔNG ĐẠT. Để trống = không tính điểm.")
        ep.insert(0, str(col.get("diem_tru") or ""))
        ep.pack(side="left", padx=8)
        vs = ctk.BooleanVar(value=bool(col.get("nghiem_trong")))
        cs = tip(ctk.CTkCheckBox(rowp, text="Lỗi nghiêm trọng", variable=vs),
                 "Dính lỗi này (KHÔNG ĐẠT) thì xếp loại 'KHÔNG ĐẠT - <tên cột>' dù còn bao nhiêu điểm, và vào sheet 'Cần xem lại'.")
        cs.pack(side="left", padx=16)
        rowt = ctk.CTkFrame(frm, fg_color="transparent")
        rowt.pack(fill="x", pady=(4, 6))
        v_on = ctk.BooleanVar(value=bool(col.get("bat", True)))
        tip(ctk.CTkSwitch(rowt, text="Bật cột này (AI chấm và xuất ra Excel)", variable=v_on),
            "Tắt = tạm không chấm / không xuất cột này, prompt vẫn giữ nguyên để bật lại sau.").pack(side="left")

        KIND_HELP = {
            "danh_gia": (
                "ĐÁNH GIÁ - chấm NV làm ĐÚNG hay SAI 1 tiêu chí (thái độ, lời chào, chuyên môn, remote bảo mật...).\n"
                "AI trả 1 trong 4 kết luận:  ĐẠT  ·  KHÔNG ĐẠT  ·  KHÔNG PHÁT SINH (cuộc gọi không có tình huống để xét, vd không "
                "remote thì cột 'Remote bảo mật' = KHÔNG PHÁT SINH)  ·  CHƯA ĐỦ CĂN CỨ (nghe không rõ / không chắc chắn).\n"
                "Kèm nhận xét + dẫn chứng câu nói và mốc thời gian. Có thể đặt điểm trừ và đánh dấu lỗi nghiêm trọng. "
                "Sheet Tổng hợp tính tỷ lệ đạt của cột.\n"
                "Ô Excel ví dụ:  KHÔNG ĐẠT (-10) | NV ngắt lời KH 2 lần | Dẫn chứng: [01:12] \"Chị để em nói đã\"",
                "Prompt / điều kiện đánh giá (không bắt buộc - để trống thì AI tự đánh giá như nhân viên hậu kiểm, dựa vào tên cột):",
                "VD: KHÔNG ĐẠT khi NV cáu gắt, to tiếng, chen lời KH, đổ lỗi cho KH. ĐẠT khi lịch sự, kiên nhẫn. "
                "KH không bức xúc -> KHÔNG PHÁT SINH."),
            "phan_loai": (
                "PHÂN LOẠI - KHÔNG chấm đúng / sai, chỉ XẾP cuộc gọi vào 1 nhóm để thống kê.\n"
                "Ví dụ cột 'Dịch vụ' (CKS / IVAN / Hóa đơn điện tử...), 'Kết quả cuộc gọi' (Đồng ý gia hạn / Hẹn gọi lại / Từ chối), "
                "'Mức độ bức xúc của KH' (Thấp / Vừa / Cao).\n"
                "Nhập các nhóm vào ô 'Danh sách giá trị' bên dưới, cách nhau dấu ;  -> AI chỉ được chọn 1 trong danh sách "
                "(không chắc thì ghi CHƯA ĐỦ CĂN CỨ). Để trống danh sách -> AI tự ghi ngắn gọn.\n"
                "Không trừ điểm. Sheet Tổng hợp đếm số cuộc gọi theo từng giá trị.  Ô Excel ví dụ:  Hẹn gọi lại | KH nói cần hỏi sếp [03:40]",
                "Prompt / cách phân loại (không bắt buộc - dùng khi cần nói rõ chọn nhóm nào trong trường hợp nào):",
                "VD (cột 'Kết quả cuộc gọi', giá trị: Đồng ý gia hạn; Hẹn gọi lại; Từ chối; Không liên lạc được): chọn theo câu trả "
                "lời CUỐI CÙNG của KH. KH nói 'để chị hỏi sếp đã' -> Hẹn gọi lại."),
            "nhan_xet": (
                "NHẬN XÉT - AI viết 1 đoạn văn tự do theo yêu cầu, không kết luận đạt / không đạt, không điểm.\n"
                "Ví dụ cột 'Tóm tắt cuộc gọi', 'Đề xuất coaching cho NV', 'Ý kiến / phàn nàn của KH'.\n"
                "Chỉ hiện ở sheet Chi tiết cuộc gọi, không vào thống kê.",
                "Prompt / yêu cầu nhận xét (không bắt buộc - để trống thì AI tự viết theo tên cột):",
                "VD (cột 'Đề xuất coaching'): nêu tối đa 2 điểm NV cần cải thiện nhất, mỗi điểm 1 câu, kèm mốc thời gian."),
        }

        def _on_kind(_v=None):
            k = labels.get(ck.get(), "danh_gia")
            help_txt, prompt_lbl, example = KIND_HELP[k]
            lbl_info.configure(text=help_txt)
            lbl_prompt.configure(text=prompt_lbl)
            lbl_ex.configure(text=example)
            rowv.pack_forget()
            rowp.pack_forget()
            if k == "phan_loai":
                rowv.pack(fill="x", pady=(0, 6))
            elif k == "danh_gia":
                rowp.pack(fill="x", pady=(0, 6))
        ck.configure(command=_on_kind)
        _on_kind()

        def _save_col():
            name = en.get().strip()
            if not name:
                messagebox.showerror("Thiếu tên", "Nhập tên cột.", parent=dlg)
                return
            if any(c is not col and c["ten"].lower() == name.lower() for c in cfg["cot"]):
                messagebox.showerror("Trùng tên", f"Đã có cột '{name}'.", parent=dlg)
                return
            kind = labels.get(ck.get(), "danh_gia")
            pts_raw = ep.get().strip() if kind == "danh_gia" else ""
            if pts_raw and not (pts_raw.isdigit() and 0 <= int(pts_raw) <= 100):
                messagebox.showerror("Điểm trừ", "Điểm trừ là số từ 0 đến 100 (để trống = không tính điểm).", parent=dlg)
                return
            vals = [v.strip() for v in ev_.get().split(";") if v.strip()] if kind == "phan_loai" else []
            if len(vals) == 1:
                messagebox.showerror("Giá trị", "Danh sách giá trị cần ít nhất 2 giá trị (hoặc để trống để AI tự ghi).", parent=dlg)
                return
            col.update({"ten": name, "kieu": kind, "dieu_kien": tc.get("1.0", "end").strip(), "gia_tri": vals,
                        "diem_tru": int(pts_raw or 0), "nghiem_trong": bool(vs.get()) and kind == "danh_gia",
                        "bat": bool(v_on.get())})
            col.pop("task7", None)
            col.pop("task71", None)
            if is_add:
                cfg["cot"].append(col)
            _render_cols()
            _close()

        rowb = ctk.CTkFrame(dlg, fg_color="transparent")
        rowb.pack(pady=(0, 12))
        ctk.CTkButton(rowb, text="💾 Lưu cột", width=130, fg_color=getattr(app, "COLOR_SUCCESS", "#10B981"),
                      command=_save_col).pack(side="left", padx=6)
        ctk.CTkButton(rowb, text="Hủy", width=90, fg_color="#334155", command=_close).pack(side="left", padx=6)
        en.focus_set()

    ctk.CTkButton(bar3, text="＋ Thêm cột", width=120, height=28, fg_color=getattr(app, "COLOR_ACCENT", "#2563EB"),
                  command=lambda: _edit_column(None)).pack(side="right")
    _render_cols()

    # ---------- Cột hệ thống & điểm ----------
    t4 = tabs.tab(TAB_SYS)
    ctk.CTkLabel(t4, text="Cột hệ thống: tool tự điền, không cần prompt. Bật / tắt từng cột.",
                 font=_small(), text_color="#94A3B8").pack(anchor="w", padx=8, pady=(6, 2))
    g4 = ctk.CTkFrame(t4, fg_color="transparent")
    g4.pack(anchor="w", padx=8, pady=4)
    for j, txt in enumerate(("Cột", "Bật")):
        ctk.CTkLabel(g4, text=txt, font=_bold(), width=200 if j == 0 else 80, anchor="w").grid(row=0, column=j, sticky="w")
    sys_vars = {}
    SYS_TIPS = {
        "nkxl": "Nội dung Nhật ký xử lý (NKXL) tra được trên CCS cho cuộc gọi.",
        "link_ccs": "Link mở nhanh hồ sơ KH (nơi ghi NKXL) trên CCS.",
        "diem": "Điểm = 100 - tổng điểm trừ các cột KHÔNG ĐẠT. Chỉ có khi ít nhất 1 cột có điểm trừ.",
        "xep_loai": "Xếp loại theo thang bên dưới; dính lỗi nghiêm trọng -> 'KHÔNG ĐẠT - <tên cột>'.",
        "loi_tru": "Liệt kê các cột KHÔNG ĐẠT kèm số điểm bị trừ, vd 'Thái độ (-30); Lời chào đầu (-5)'.",
        "ket_luan": "AI tóm tắt 1-2 câu về cả cuộc gọi.",
        "chieu_goi": "Gọi ra (NV gọi cho KH) / Gọi vào (KH gọi tới) - tool tự nhận theo tên file ghi âm (máy lẻ đứng trước = "
                     "gọi ra). File đã đổi tên -> 'Không rõ'. Đặt ngay sau cột Link log.",
    }
    for i, (k, lab) in enumerate(ch.SYS_COLS, start=1):
        tip(ctk.CTkLabel(g4, text=lab, width=200, anchor="w", font=_small()), SYS_TIPS.get(k, lab)).grid(row=i, column=0, sticky="w")
        v = ctk.BooleanVar(value=ch.sys_on(cfg, None, k))
        sys_vars[k] = v
        ctk.CTkSwitch(g4, text="", variable=v, width=60, switch_width=34, switch_height=16).grid(row=i, column=1, sticky="w", pady=2)
    ctk.CTkLabel(t4, text="Điểm = 100 - tổng điểm trừ các cột KHÔNG ĐẠT (KHÔNG PHÁT SINH và CHƯA ĐỦ CĂN CỨ không trừ). "
                          "Không cột nào có điểm trừ -> file không có Điểm / Xếp loại.\nThang xếp loại (từ trên xuống, mốc cuối = 0):",
                 font=_small(), text_color="#94A3B8", justify="left").pack(anchor="w", padx=8, pady=(12, 2))
    # Thang xếp loại: thêm / xóa mốc tùy ý (2-10 mốc). Lưu tự sắp giảm dần nên thêm mốc ở cuối cũng được
    SCALE_MIN, SCALE_MAX = 2, 10
    g5 = ctk.CTkFrame(t4, fg_color="transparent")
    g5.pack(anchor="w", padx=8, pady=4)
    head5 = ctk.CTkFrame(g5, fg_color="transparent")
    head5.pack(anchor="w")
    tip(ctk.CTkLabel(head5, text="Từ điểm", font=_bold(), width=70, anchor="w"),
        "Điểm tối thiểu để được xếp loại ở dòng đó, vd 90 -> từ 90 điểm trở lên. Phải có 1 mốc 0 điểm.").pack(side="left")
    tip(ctk.CTkLabel(head5, text="Xếp loại", font=_bold(), width=200, anchor="w"),
        "Tên xếp loại ghi vào Excel. Cuộc gọi dưới mốc thứ 2 từ trên xuống (vd dưới 75) sẽ vào sheet 'Cần xem lại' "
        "(thang chỉ 2 mốc: dưới mốc trên cùng).").pack(
        side="left", padx=6)
    rows5 = ctk.CTkFrame(g5, fg_color="transparent")
    rows5.pack(anchor="w")
    scale_rows = []         # [(ô từ điểm, ô xếp loại, khung dòng)]

    def _add_scale_row(lo="", name=""):
        if len(scale_rows) >= SCALE_MAX:
            messagebox.showinfo("Thang xếp loại", f"Tối đa {SCALE_MAX} mốc.", parent=popup)
            return
        fr = ctk.CTkFrame(rows5, fg_color="transparent")
        fr.pack(anchor="w", pady=1)
        e1 = ctk.CTkEntry(fr, width=70, height=26, placeholder_text="vd 50")
        if lo != "":
            e1.insert(0, str(lo))
        e1.pack(side="left")
        e2 = ctk.CTkEntry(fr, width=200, height=26, placeholder_text="vd TRUNG BÌNH")
        if name:
            e2.insert(0, str(name))
        e2.pack(side="left", padx=6)
        item = (e1, e2, fr)
        tip(ctk.CTkButton(fr, text="✖", width=28, height=24, fg_color="#991B1B", hover_color="#DC2626",
                          command=lambda: _del_scale_row(item)), "Xóa mốc này").pack(side="left")
        scale_rows.append(item)
        return item

    def _del_scale_row(item):
        if len(scale_rows) <= SCALE_MIN:
            messagebox.showinfo("Thang xếp loại", f"Thang cần ít nhất {SCALE_MIN} mốc (vd 80 ĐẠT · 0 KHÔNG ĐẠT).", parent=popup)
            return
        scale_rows.remove(item)
        item[2].destroy()

    for lo, name in cfg["thang"]:
        _add_scale_row(lo, name)

    def _add_new_scale_row():
        item = _add_scale_row()
        if item:
            item[0].focus_set()
    tip(ctk.CTkButton(g5, text="＋ Thêm mốc", width=110, height=26, fg_color="#334155", hover_color="#475569",
                      command=_add_new_scale_row),
        "Thêm 1 mốc xếp loại. Nhập ở dòng cuối cũng được - khi Lưu tool tự sắp xếp từ điểm cao xuống thấp.").pack(
        anchor="w", pady=(4, 0))

    # ---------- Xem prompt ----------
    t5 = tabs.tab(TAB_PROMPT)
    bar5 = ctk.CTkFrame(t5, fg_color="transparent")
    bar5.pack(fill="x", padx=8, pady=4)
    lbl5 = tip(ctk.CTkLabel(bar5, text="", font=_small(), text_color="#94A3B8"),
               "Độ dài prompt: càng dài thì mỗi log tốn thêm chi phí và AI trả lời chậm hơn. Phần ghi âm tính riêng "
               "(~32 token / giây). Muốn gọn: viết điều kiện từng cột ngắn, tắt cột không cần.")
    t_prompt = ctk.CTkTextbox(t5, font=ctk.CTkFont(family="Consolas", size=11))

    def _collect():
        """Đọc các ô đang nhập vào cfg (dùng cho Xem prompt và Lưu)"""
        cfg["ten"] = e_name.get().strip()
        cfg["phong_ban"] = e_dept.get().strip()
        cfg["mo_ta"] = t_desc.get("1.0", "end").strip()
        cfg["boi_canh"] = t_ctx.get("1.0", "end").strip()
        cfg["cot_he_thong"] = {k: bool(sys_vars[k].get()) for k, _ in ch.SYS_COLS}
        scale, bad = [], False
        for e1, e2, _fr in scale_rows:
            lo, name = e1.get().strip(), e2.get().strip()
            if not lo and not name:
                continue
            if not lo.isdigit() or not name:
                bad = True
                continue
            scale.append([int(lo), name])
        cfg["thang"] = sorted(scale, key=lambda s: -s[0])
        return bad

    def _show_prompt(_v=None):
        _collect()
        text = ch.build_prompt(ch.normalize(cfg), None, "(Nội dung NKXL của cuộc gọi sẽ chèn vào đây)",
                               {"acc": "<acc NV>", "phone": "<SĐT KH>", "time": "<thời điểm gọi>"})
        t_prompt.configure(state="normal")
        t_prompt.delete("1.0", "end")
        t_prompt.insert("1.0", text)
        t_prompt.configure(state="disabled")
        n_chars, n_tok = f"{len(text):,}".replace(",", "."), f"{len(text) // 3:,}".replace(",", ".")
        lbl5.configure(text=f"{n_chars} ký tự ≈ {n_tok} token chữ (chưa tính audio ~32 token / giây ghi âm). "
                            "Prompt càng dài, mỗi log càng tốn hơn.")
    tip(ctk.CTkButton(bar5, text="🧪 Chấm thử 1 file", width=150, height=28, role="primary",
                      command=lambda: _open_test_dialog()),
        "Kiểm tra cấu hình trước khi dùng thật:\n"
        "1. Bấm nút -> chọn 1 file ghi âm trên máy (NV / SĐT / ngày giờ tự điền theo tên file).\n"
        "2. Dán NKXL nếu muốn chấm cả cột về NKXL (không bắt buộc).\n"
        "3. Bấm ▶ Chấm thử -> AI chấm theo cấu hình ĐANG SỬA (chưa cần Lưu), hiện kết quả từng cột + bóc băng.\n"
        "4. Cột nào chấm chưa đúng ý: đóng cửa sổ, sửa prompt cột đó, chấm thử lại.\n"
        "Không ghi Excel / Lịch sử; có tính phí AI như 1 log bình thường.").pack(side="left")
    tip(ctk.CTkLabel(bar5, text="ⓘ Prompt tự cập nhật mỗi khi mở tab này.", font=_small(), text_color="#94A3B8"),
        "Nội dung bên dưới là prompt đầy đủ tool sẽ gửi AI cho mỗi cuộc gọi, dựng từ: phòng ban, bối cảnh chung, các cột "
        "đang Bật, quy tắc cố định và cấu trúc kết quả. Sửa ở các tab khác rồi quay lại tab này là thấy prompt mới.").pack(
        side="left", padx=10)
    lbl5.pack(side="left", padx=8)
    t_prompt.pack(fill="both", expand=True, padx=8, pady=4)

    def _on_tab():
        if tabs.get() == TAB_PROMPT:
            _show_prompt()
    tabs.configure(command=_on_tab)

    # ---------- 🧪 Chấm thử 1 file ----------
    def _open_test_dialog():
        import queue
        import threading
        bad_scale = _collect()
        errs = ch.validate(cfg) + (["Thang xếp loại: mỗi dòng cần đủ 'Từ điểm' (số) và 'Xếp loại' (chữ)."] if bad_scale else [])
        if errs:
            messagebox.showerror("Cấu hình chưa hợp lệ", "Sửa các lỗi sau rồi chấm thử:\n" + "\n".join(f"• {e}" for e in errs),
                                 parent=popup)
            return
        snapshot = copy.deepcopy(ch.normalize(cfg))
        popup.grab_release()
        dlg = app._new_popup()
        dlg.title(f"🧪 Chấm thử 1 file - cấu hình '{snapshot['ten']}' (bản đang sửa)")
        dlg.geometry("980x760")
        dlg.minsize(860, 600)
        try:
            dlg.transient(popup)
        except Exception:
            pass
        dlg.grab_set()
        state = {"path": "", "running": False, "stop": None}
        msgs = queue.Queue()

        def _close():
            if state["stop"]:
                state["stop"].set()
            dlg.destroy()
            _restore_grab(popup)
        dlg.protocol("WM_DELETE_WINDOW", _close)

        top = ctk.CTkFrame(dlg, fg_color="#1E293B", corner_radius=8)
        top.pack(fill="x", padx=12, pady=(10, 4))
        r1 = ctk.CTkFrame(top, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))
        lbl_file = ctk.CTkLabel(r1, text="Chưa chọn file", font=_small(), text_color="#FCD34D", anchor="w")
        fields = {}

        def _choose():
            p = filedialog.askopenfilename(parent=dlg, title="Chọn 1 file ghi âm để chấm thử",
                                           filetypes=[("Audio files", "*.wav;*.mp3;*.aac;*.ogg;*.flac"), ("All files", "*.*")])
            if not p:
                return
            state["path"] = p
            size_kb = os.path.getsize(p) / 1024 if os.path.exists(p) else 0
            lbl_file.configure(text=f"{os.path.basename(p)} ({size_kb:.0f} KB)", text_color="#E2E8F0")
            # Tự điền NV / SĐT / ngày giờ theo tên file (sửa lại được)
            try:
                from task_ra_soat_log_nkxl import parse_filename_info, filename_ext
                acc, phone, dt = parse_filename_info(os.path.basename(p))
                rev = {e: a for a, e in ch.staff_ext_map(snapshot).items()}
                acc = rev.get(filename_ext(os.path.basename(p))) or ("" if acc.startswith(("Manual", "Ext_")) else acc)
                for key, val in (("acc", acc), ("phone", "" if phone == "Không rõ" else phone),
                                 ("time", dt.strftime("%d/%m/%Y %H:%M") if dt else "")):
                    fields[key].delete(0, "end")
                    if val:
                        fields[key].insert(0, val)
            except Exception:
                pass
        tip(ctk.CTkButton(r1, text="📂 Chọn file ghi âm", width=150, height=28, fg_color="#334155", command=_choose),
            ".wav, .mp3, .aac, .ogg, .flac (OpenAI chỉ đọc .wav / .mp3).").pack(side="left")
        lbl_file.pack(side="left", padx=10, fill="x", expand=True)
        r2 = ctk.CTkFrame(top, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=4)
        for key, label, width, ph, tip_txt in (
                ("acc", "NV:", 130, "không bắt buộc", "Acc NV (tự điền theo máy lẻ trong tên file nếu có)."),
                ("phone", "SĐT KH:", 130, "không bắt buộc", "Chỉ để ghi vào prompt; chấm thử không tra CCS."),
                ("time", "Ngày giờ gọi:", 140, "dd/mm/yyyy hh:mm", "Không bắt buộc.")):
            ctk.CTkLabel(r2, text=label, font=_bold()).pack(side="left", padx=(0, 4))
            e = tip(ctk.CTkEntry(r2, width=width, height=28, placeholder_text=ph), tip_txt)
            e.pack(side="left", padx=(0, 14))
            fields[key] = e
        ctk.CTkLabel(top, text="NKXL (không bắt buộc - dán nội dung nhật ký xử lý nếu muốn chấm cả các cột về NKXL; để trống thì "
                               "AI không tính thiếu NKXL là lỗi NV):", font=_bold(), anchor="w").pack(anchor="w", padx=10)
        t_nk = ctk.CTkTextbox(top, height=80, font=_small())
        t_nk.pack(fill="x", padx=10, pady=(2, 8))

        rbtn = ctk.CTkFrame(dlg, fg_color="transparent")
        rbtn.pack(fill="x", padx=12, pady=4)
        out = ctk.CTkTextbox(dlg, font=ctk.CTkFont(size=12), wrap="word")
        out.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        out.insert("1.0", "Chọn file ghi âm rồi bấm ▶ Chấm thử. Kết quả từng cột sẽ hiện ở đây.\n"
                          "Chấm thử dùng đúng API key / model như khi chạy thật và có tính phí như 1 log bình thường.")
        out.configure(state="disabled")

        def _write(text, clear=False):
            out.configure(state="normal")
            if clear:
                out.delete("1.0", "end")
            out.insert("end", text + "\n")
            out.see("end")
            out.configure(state="disabled")

        def _render(ev, usage):
            lines = ["", "=" * 70, f"KẾT QUẢ CHẤM THỬ - cấu hình '{snapshot['ten']}' (bản đang sửa)", "=" * 70]
            if ev.get("direction"):
                lines.append(f"Chiều gọi: {ev['direction']}")
            if ev.get("score") is not None or ev.get("grade"):
                lines += [f"ĐIỂM: {ev.get('score', '')}    XẾP LOẠI: {ev.get('grade', '')}", ch.errors_text(ev)]
            lines.append("")
            for c in ch.task_columns(snapshot):
                r = (ev.get("cols") or {}).get(c["id"])
                if r:
                    lines += [f"■ {c['ten']} ({ch.KIEU_LABEL[c['kieu']]})", r.get("text", ""), ""]
            if ev.get("ket_luan"):
                lines += ["■ Kết luận chung", ev["ket_luan"], ""]
            lines += ["■ Bóc băng hội thoại", ev.get("transcript", ""), "",
                      f"Chi phí ước tính lần chấm thử: ~{usage.get('cost_vnd', 0):,.0f} đ".replace(",", ".")]
            _write("\n".join(l for l in lines if l is not None))

        def _poll():
            try:
                while True:
                    kind, payload = msgs.get_nowait()
                    if kind == "log":
                        _write(str(payload))
                    elif kind == "done":
                        try:
                            _render(*payload)
                        except Exception as e_render:      # lỗi hiển thị kết quả không được làm kẹt nút Chấm thử
                            _write(f"\n[✖] Không hiển thị được kết quả: {e_render}")
                        _finish()
                    elif kind == "error":
                        _write(f"\n[✖] Chấm thử lỗi: {payload}")
                        _finish()
            except queue.Empty:
                pass
            if dlg.winfo_exists() and state["running"]:
                dlg.after(200, _poll)

        def _finish():
            state["running"] = False
            state["stop"] = None
            btn_run.configure(state="normal")
            btn_stop.configure(state="disabled")

        def _run():
            if state["running"]:
                return
            if not state["path"] or not os.path.exists(state["path"]):
                messagebox.showinfo("Chấm thử", "Chọn 1 file ghi âm trước.", parent=dlg)
                return
            t_raw = fields["time"].get().strip()
            dt = None
            if t_raw:
                for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
                    try:
                        dt = datetime.datetime.strptime(t_raw, fmt)
                        break
                    except ValueError:
                        continue
                if dt is None:
                    messagebox.showerror("Ngày giờ", "Ngày giờ gọi phải có dạng dd/mm/yyyy hh:mm (hoặc để trống).", parent=dlg)
                    return
            acc, phone, nk = fields["acc"].get().strip(), fields["phone"].get().strip(), t_nk.get("1.0", "end").strip()
            path = state["path"]
            stop = threading.Event()
            state.update(running=True, stop=stop)
            btn_run.configure(state="disabled")
            btn_stop.configure(state="normal")
            _write(f"▶ Bắt đầu chấm thử: {os.path.basename(path)}", clear=True)

            def _worker():
                try:
                    from task_ra_soat_log_nkxl import test_evaluate_file
                    ev, usage = test_evaluate_file(snapshot, path, acc, phone, dt, nk,
                                                   log_cb=lambda m: msgs.put(("log", m)), stop_event=stop)
                    msgs.put(("done", (ev, usage)))
                except InterruptedError:
                    msgs.put(("error", "đã hủy"))
                except Exception as e:
                    msgs.put(("error", e))
            threading.Thread(target=_worker, daemon=True).start()
            dlg.after(200, _poll)

        btn_run = tip(ctk.CTkButton(rbtn, text="▶ Chấm thử", width=130, height=32,
                                    fg_color=getattr(app, "COLOR_SUCCESS", "#10B981"), command=_run),
                      "AI chấm file đã chọn theo cấu hình đang sửa. Sửa prompt xong muốn thử lại: đóng cửa sổ này, "
                      "sửa cột, bấm 🧪 Chấm thử lần nữa.")
        btn_run.pack(side="left")
        btn_stop = ctk.CTkButton(rbtn, text="⏹ Hủy", width=90, height=32, role="danger",
                                 state="disabled", command=lambda: state["stop"] and state["stop"].set())
        btn_stop.pack(side="left", padx=8)
        ctk.CTkButton(rbtn, text="Đóng", width=90, height=32, fg_color="#334155", command=_close).pack(side="right")

    # ---------- Lưu ----------
    def _save():
        bad_scale = _collect()
        if bad_scale:
            messagebox.showerror("Thang xếp loại", "Mỗi dòng thang xếp loại cần đủ 'Từ điểm' (số) và 'Xếp loại' (chữ).", parent=popup)
            return
        others = [p["ten"] for p in ch.list_profiles(owner_task) if p["id"] != orig_id]       # trùng tên chỉ tính trong cùng task
        errs = ch.validate(cfg, others)
        if errs:
            messagebox.showerror("Cấu hình chưa hợp lệ", "\n".join(f"• {e}" for e in errs), parent=popup)
            return
        if orig_id is None:
            cfg["id"] = ch.unique_id(cfg["ten"])
            cfg["phien_ban"] = 0
        try:
            saved = ch.save_profile(cfg, bump=True)
        except Exception as e:
            messagebox.showerror("Lỗi lưu", f"Không lưu được cấu hình:\n{e}", parent=popup)
            return
        app.log(f"[Cấu hình chấm] Đã lưu '{saved['ten']}' (phiên bản {saved['phien_ban']}, "
                f"{len(saved['cot'])} cột đánh giá).")
        popup.destroy()
        if on_saved:
            on_saved(saved)

    rowb = ctk.CTkFrame(popup, fg_color="transparent")
    rowb.pack(pady=8)
    tip(ctk.CTkButton(rowb, text="💾 Lưu cấu hình", height=38, width=180, fg_color=getattr(app, "COLOR_SUCCESS", "#10B981"),
                      hover_color="#059669", font=_bold(13), command=_save),
        "Lưu mọi thay đổi ở các tab. Mỗi lần Lưu phiên bản tăng 1 và tool giữ lại 1 bản trong 🕘 Phiên bản để xem / "
        "khôi phục sau.").pack(side="left", padx=8)
    if orig_id:
        def _on_restored(saved):
            popup.destroy()             # nội dung đang mở là bản cũ -> đóng để mở lại thấy bản vừa khôi phục
            if on_saved:
                on_saved(saved)
            messagebox.showinfo("Khôi phục phiên bản",
                                f"Đã khôi phục: cấu hình '{saved['ten']}' giờ là phiên bản v{saved['phien_ban']}.\n"
                                "Bấm ⚙ Sửa để xem / sửa tiếp.", parent=app)
        tip(ctk.CTkButton(rowb, text="🕘 Phiên bản", height=38, width=140, fg_color="#334155", hover_color="#475569",
                          command=lambda: open_versions_window(app, orig_id, popup, tip, _on_restored)),
            "Xem các bản đã lưu trước đây của cấu hình này: lưu lúc nào, thay đổi gì; 👁 Xem đầy đủ từng bản (tô màu chỗ "
            "khác bản đang dùng) và ↩ Khôi phục khi cần quay lại bản cũ.").pack(side="left", padx=8)
    ctk.CTkButton(rowb, text="Đóng (không lưu)", height=38, width=150, fg_color="#334155", hover_color="#475569",
                  command=popup.destroy).pack(side="left", padx=8)
    if is_new:
        tabs.set(TAB_INFO)
        e_name.focus_set()


# ==================== CỬA SỔ LỊCH SỬ CHẤM ====================
def _parse_date(text: str):
    return datetime.datetime.strptime(text.strip(), "%d/%m/%Y").date()


def _fmt(ts: str, with_time=True) -> str:
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16)):
        try:
            dt = datetime.datetime.strptime(str(ts)[:n], fmt)
            return dt.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")
        except Exception:
            continue
    return str(ts or "")


def _save_and_open(app, wb, filename: str):
    path = save_output_file(wb.save, os.path.join(get_output_dir(), filename), app.log)
    app.log(f"[Lịch sử chấm] [+] Đã xuất lại Excel: {path}")
    try:
        os.startfile(path)
    except Exception:
        pass
    return path


# ==================== LỊCH SỬ PHIÊN BẢN CẤU HÌNH ====================
VER_COLORS = {"only_old": ("#DFF3E4", "#14532D"), "changed": ("#FFF1D6", "#713F12"),       # nền dòng khác bản
              "only_cur": ("#E1EDFA", "#1E3A5F")}                                         # so sánh (sáng, tối)


def _modal(app, parent, title, size, minsize):
    """Cửa sổ con nằm trên parent, giữ quyền thao tác; trả về (cửa sổ, hàm đóng trả quyền về parent)"""
    try:
        parent.grab_release()
    except Exception:
        pass
    win = app._new_popup()
    win.title(title)
    win.geometry(size)
    win.minsize(*minsize)
    try:
        win.transient(parent)
    except Exception:
        pass
    win.grab_set()

    def _close():
        win.destroy()
        _restore_grab(parent)
    win.protocol("WM_DELETE_WINDOW", _close)
    win.after(150, lambda: win.winfo_exists() and (win.lift(), win.focus_force()))
    return win, _close


def open_versions_window(app, pid: str, parent, tip=None, on_restored=None):
    """
    🕘 Danh sách phiên bản của 1 cấu hình: mỗi lần Lưu 1 dòng (phiên bản, lưu lúc, thay đổi so với bản trước), nút 👁 Xem
    (xem đầy đủ + so với bản đang dùng) và ↩ Khôi phục. on_restored(cấu hình đã lưu) gọi sau khi khôi phục.
    """
    tip = tip or (lambda w, t: w)
    try:
        cur = ch.load_profile(pid)
    except Exception as e:
        messagebox.showerror("Phiên bản", f"Không đọc được cấu hình:\n{e}", parent=parent)
        return
    win, close = _modal(app, parent, f"🕘 Lịch sử phiên bản - {cur['ten']}", "1180x700", (980, 520))
    app._popup_header(win, f"🕘 LỊCH SỬ PHIÊN BẢN - {cur['ten']}", "Cấu hình chấm - Lịch sử phiên bản",
                      size=15, pady=(10, 4))
    ctk.CTkLabel(win, text="Mỗi lần bấm 💾 Lưu cấu hình, tool giữ lại 1 bản đầy đủ (tối đa "
                           f"{ch.KEEP_VERSIONS} bản gần nhất). Bấm 👁 Xem để xem đầy đủ bản đó và chỗ nào khác bản đang dùng, "
                           "thấy đúng thì ↩ Khôi phục. Khôi phục không xóa bản nào: bản cũ được chép thành phiên bản mới.",
                 font=_small(), text_color="#94A3B8", wraplength=1120, justify="left").pack(anchor="w", padx=14, pady=(0, 6))
    box = ctk.CTkScrollableFrame(win, fg_color="transparent")
    box.pack(fill="both", expand=True, padx=12, pady=4)

    def _render():
        for w in box.winfo_children():
            w.destroy()
        try:
            cur_now = ch.load_profile(pid)
            vers = ch.list_versions(pid)
        except Exception as e:
            ctk.CTkLabel(box, text=f"Không đọc được lịch sử phiên bản: {e}", text_color="#FCA5A5").pack(anchor="w")
            return
        if not vers:
            ctk.CTkLabel(box, text="Chưa có phiên bản nào được lưu. Từ lần bấm 💾 Lưu cấu hình tới, tool sẽ bắt đầu giữ "
                                   "các bản để xem lại / khôi phục.", font=_small(), text_color="#FCD34D",
                         wraplength=1100, justify="left").pack(anchor="w", padx=8, pady=8)
            return
        cols = (("Phiên bản", 120, "center"), ("Lưu lúc", 130, "center"), ("Thay đổi so với bản trước", 560, "w"),
                ("Thao tác", 220, "center"))
        tips = {"Phiên bản": "Số phiên bản tự tăng mỗi lần Lưu. 'đang dùng' = bản tool đang chấm.",
                "Lưu lúc": "Thời điểm bấm Lưu.",
                "Thay đổi so với bản trước": "Tool tự ghi lại: thêm / xóa / sửa cột nào, đổi điểm trừ, sửa bối cảnh chung, "
                                             "thang xếp loại... so với bản lưu ngay trước đó.",
                "Thao tác": "👁 Xem: xem đầy đủ bản này + tô màu chỗ khác (bản cũ so với bản đang dùng, bản đang dùng so "
                            "với bản liền trước). ↩ Khôi phục: dùng lại bản này "
                            "(chép thành phiên bản mới, các bản khác vẫn giữ)."}
        tbl = _GridTable(box, cols, len(vers), stretch=2, head_tips=tips, tip=tip)
        for i, v in enumerate(vers):
            r, bg = i + 1, tbl.row_bg(i)
            is_cur = v["phien_ban"] == cur_now["phien_ban"]
            tbl.text(r, 0, bg, f"v{v['phien_ban']}" + ("\n(đang dùng)" if is_cur else ""),
                     font=_bold() if is_cur else None, color="#86EFAC" if is_cur else "#E2E8F0")
            tbl.text(r, 1, bg, _fmt(v["luu_luc"]))
            note = v["ghi_chu"] or ""
            tbl.text(r, 2, bg, note if len(note) <= 400 else note[:400] + "…", wrap=cols[2][1] - 14)
            acts = tbl.center(r, 3, bg)
            tip(ctk.CTkButton(acts, text="👁 Xem", width=80, height=24, fg_color="#334155", hover_color="#475569",
                              command=lambda ver=v["phien_ban"]: _open_version_view(app, pid, ver, win, tip, _after_restore)),
                "Xem đầy đủ bản này: các cột + prompt, bối cảnh chung, cột hệ thống, thang xếp loại; tô màu chỗ khác "
                "bản so sánh (bản cũ -> so với bản đang dùng; bản đang dùng -> so với bản liền trước; đổi được).").pack(
                side="left", padx=2)
            if not is_cur:
                tip(ctk.CTkButton(acts, text="↩ Khôi phục", width=100, height=24, fg_color="#B45309", hover_color="#D97706",
                                  command=lambda ver=v["phien_ban"]: _restore(ver)),
                    "Dùng lại bản này. Tool chép bản này thành phiên bản mới (các bản khác vẫn giữ để quay lại được). "
                    "Danh sách NV & nguồn gọi hiện tại giữ nguyên.").pack(side="left", padx=2)

    def _after_restore(saved):
        app.log(f"[Cấu hình chấm] Đã khôi phục '{saved['ten']}' -> phiên bản mới v{saved['phien_ban']}.")
        close()
        if on_restored:
            on_restored(saved)

    def _restore(ver):
        saved = _confirm_restore(app, pid, ver, win)
        if saved:
            _after_restore(saved)

    ctk.CTkButton(win, text="Đóng", width=100, height=32, fg_color="#334155", command=close).pack(pady=8)
    _render()


def _confirm_restore(app, pid, ver, parent):
    """Hỏi xác nhận rồi khôi phục bản ver. Trả về cấu hình đã lưu hoặc None"""
    if not messagebox.askyesno(
            "Khôi phục phiên bản",
            f"Khôi phục cấu hình về bản v{ver}?\n\n"
            "• Nội dung bản v{0} được chép thành PHIÊN BẢN MỚI - các bản khác vẫn giữ, lỡ tay vẫn quay lại được.\n"
            "• Danh sách NV & nguồn gọi hiện tại giữ nguyên.\n"
            "• Cửa sổ Sửa cấu hình sẽ đóng; thay đổi CHƯA LƯU trong đó sẽ mất.".format(ver), parent=parent):
        return None
    try:
        return ch.restore_version(pid, ver)
    except Exception as e:
        messagebox.showerror("Khôi phục phiên bản", f"Không khôi phục được:\n{e}", parent=parent)
        return None


def _open_version_view(app, pid, ver, parent, tip, on_restored, base_ver=None):
    """
    👁 Xem đầy đủ 1 phiên bản và tô màu chỗ khác 1 bản khác để so sánh:
      - xem bản cũ -> mặc định so với bản ĐANG DÙNG (để biết khôi phục thì thay đổi gì)
      - xem bản đang dùng -> mặc định so với bản LIỀN TRƯỚC (để biết lần lưu gần nhất đã sửa gì)
    Ô 'So sánh với' đổi sang bản bất kỳ. base_ver: 'cur' = bản đang dùng, số = phiên bản trong lịch sử
    """
    try:
        old = ch.load_version(pid, ver)
        cur = ch.load_profile(pid)
        vers = [v["phien_ban"] for v in ch.list_versions(pid)]
    except Exception as e:
        messagebox.showerror("Xem phiên bản", f"Không đọc được phiên bản v{ver}:\n{e}", parent=parent)
        return
    cur_ver = cur["phien_ban"]
    is_cur = ver == cur_ver
    if base_ver is None:
        older = [v for v in vers if v < ver]
        base_ver = (max(older) if older else None) if is_cur else "cur"
    if base_ver == "cur" and is_cur:
        base_ver = None
    other, other_name = None, ""
    try:
        if base_ver == "cur":
            other, other_name = cur, f"bản đang dùng v{cur_ver}"
        elif base_ver is not None:
            other, other_name = ch.load_version(pid, base_ver), f"v{base_ver}" + (" (đang dùng)" if base_ver == cur_ver else "")
    except Exception:
        other, other_name = None, ""
    this_name = f"v{ver}"
    has_cmp = other is not None

    win, close = _modal(app, parent, f"👁 Phiên bản v{ver} - {old['ten']}", "1240x820", (1040, 600))
    head = ctk.CTkFrame(win, fg_color="#1E293B", corner_radius=8)
    head.pack(fill="x", padx=12, pady=(10, 4))
    r_head = ctk.CTkFrame(head, fg_color="transparent")
    r_head.pack(fill="x", padx=10, pady=(8, 2))
    ctk.CTkLabel(r_head, text=f"Phiên bản v{ver}" + (" (đang dùng)" if is_cur else "")
                 + f"  ·  lưu lúc {_fmt(old.get('sua_luc', ''))}", font=_bold(13)).pack(side="left")
    # Chọn bản để so sánh: đổi -> mở lại cửa sổ với bản so sánh mới
    prev_ver = max([v for v in vers if v < ver], default=None)
    choices = {} if is_cur else {f"Bản đang dùng (v{cur_ver})": "cur"}
    for v in vers:
        if v == ver or v == cur_ver:        # bản đang xem / bản đang dùng (đã có dòng riêng ở trên)
            continue
        choices[f"v{v}" + (" - bản liền trước" if v == prev_ver else "")] = v
    if choices:
        cur_label = next((k for k, v in choices.items() if v == base_ver), "")
        cb = tip(ctk.CTkComboBox(r_head, values=list(choices), width=230, height=28, state="readonly"),
                 "Chọn phiên bản để so sánh với bản đang xem. Mặc định: bản cũ so với bản đang dùng; bản đang dùng so với "
                 "bản liền trước.")
        cb.set(cur_label or list(choices)[0])

        def _change_base(label):
            nb = choices.get(label)
            if nb == base_ver:
                return
            close()
            _open_version_view(app, pid, ver, parent, tip, on_restored, base_ver=nb)
        cb.configure(command=_change_base)
        cb.pack(side="right")
        ctk.CTkLabel(r_head, text="So sánh với:", font=_bold()).pack(side="right", padx=6)
    if has_cmp:
        # Tóm tắt luôn viết theo chiều cũ -> mới cho dễ đọc
        other_num = cur_ver if base_ver == "cur" else base_ver
        if other_num < ver:
            summary = f"Thay đổi từ {other_name} → {this_name}: " + "; ".join(ch.diff_summary(other, old))
        else:
            summary = f"Thay đổi từ {this_name} → {other_name}: " + "; ".join(ch.diff_summary(old, other))
        ctk.CTkLabel(head, text=summary, font=_small(), text_color="#FCD34D", wraplength=1180,
                     justify="left").pack(anchor="w", padx=10, pady=(0, 8))
    else:
        ctk.CTkLabel(head, text="Chưa có bản nào khác để so sánh (đây là bản đầu tiên trong lịch sử).", font=_small(),
                     text_color="#94A3B8").pack(anchor="w", padx=10, pady=(0, 8))
    cmp_ = other if has_cmp else old       # bản so sánh (không có -> so với chính nó = không tô màu)
    status_txt = {"same": "Không đổi", "changed": "🟨 Có sửa", "only_old": f"🟩 Chỉ có ở {this_name}",
                  "only_cur": f"🟦 Chỉ có ở {other_name}"}

    body = ctk.CTkScrollableFrame(win, fg_color="transparent")
    body.pack(fill="both", expand=True, padx=12, pady=4)

    def _section(title):
        ctk.CTkLabel(body, text=title, font=_bold(13), text_color="#38BDF8").pack(anchor="w", pady=(10, 4))

    # --- Thông tin ---
    _section("1. Thông tin")
    for label, key in (("Tên", "ten"), ("Phòng ban", "phong_ban"), ("Mô tả", "mo_ta")):
        differ = has_cmp and old[key] != cmp_[key]
        ctk.CTkLabel(body, text=f"{label}: {old[key] or '(trống)'}"
                     + (f"   |   {other_name}: {cmp_[key] or '(trống)'}" if differ else ""),
                     font=_small(), text_color="#FCD34D" if differ else "#E2E8F0", wraplength=1150,
                     justify="left").pack(anchor="w", padx=8)

    # --- Cột đánh giá ---
    _section("2. Cột đánh giá")
    rows = ch.compare_columns(old, cmp_) if has_cmp else [
        {"status": "same", "old": c, "cur": c, "changes": [], "fields": set()} for c in old["cot"]]
    if has_cmp and (cur_ver if base_ver == "cur" else base_ver) < ver:
        # Bản so sánh CŨ hơn bản đang xem -> mô tả thay đổi theo chiều cũ -> mới (vd 'điểm trừ 30 → 25')
        fwd = {r2["cur"]["id"]: r2["changes"] for r2 in ch.compare_columns(cmp_, old) if r2["status"] == "changed"}
        for row in rows:
            if row["status"] == "changed":
                row["changes"] = fwd.get(row["old"]["id"], row["changes"])
    if not rows:
        ctk.CTkLabel(body, text="(không có cột nào)", font=_small(), text_color="#94A3B8").pack(anchor="w", padx=8)
    else:
        cols = (("Trạng thái", 150, "w"), ("Bật", 64, "center"), ("Tên cột", 170, "w"), ("Kiểu", 84, "center"),
                ("Điểm trừ", 76, "center"), ("Nghiêm trọng", 92, "center"), ("Prompt / điều kiện", 520, "w"))
        tips = {"Trạng thái": f"So {this_name} (bản đang xem) với {other_name or 'bản khác'}: Không đổi / Có sửa / "
                              f"Chỉ có ở {this_name} / Chỉ có ở {other_name or 'bản so sánh'}.",
                "Prompt / điều kiện": f"Prompt đầy đủ của cột. Cột có sửa prompt thì hiện cả {this_name} và "
                                      f"{other_name or 'bản so sánh'} để so."}
        tbl = _GridTable(body, cols, len(rows), stretch=6, head_tips=tips, tip=tip)
        for i, row in enumerate(rows):
            r = i + 1
            bg = VER_COLORS.get(row["status"]) or tbl.row_bg(i)
            o, n, f = row["old"], row["cur"], row["fields"]
            base = o or n

            def val(key, fmt=lambda x: x):
                """Ô thường: giá trị bản đang xem; khác bản so sánh -> thêm dòng '(vX: giá trị)'"""
                if row["status"] == "only_cur":
                    return fmt(n[key])
                if key in f:
                    return f"{fmt(o[key]) or '(trống)'}\n({other_name.split(' (')[0]}: {fmt(n[key]) or '(trống)'})"
                return fmt(o[key])
            tbl.text(r, 0, bg, status_txt[row["status"]] + (("\n" + ", ".join(row["changes"])) if row["changes"] else ""),
                     wrap=cols[0][1] - 14)
            tbl.text(r, 1, bg, val("bat", lambda x: "Bật" if x else "Tắt"))
            tbl.text(r, 2, bg, val("ten"), font=_bold(), wrap=cols[2][1] - 14)
            tbl.text(r, 3, bg, val("kieu", lambda x: ch.KIEU_LABEL.get(x, x)))
            tbl.text(r, 4, bg, val("diem_tru", lambda x: f"-{x}" if x else ""))
            tbl.text(r, 5, bg, val("nghiem_trong", lambda x: "⚠ Có" if x else ""))

            def prompt_text(c):
                t = c.get("dieu_kien") or "(trống - AI tự đánh giá)"
                if c["kieu"] == "phan_loai" and c.get("gia_tri"):
                    t = "Giá trị: " + " | ".join(c["gia_tri"]) + "\n" + t
                return t
            if row["status"] == "changed" and ("dieu_kien" in f or "gia_tri" in f):
                ptxt = f"▸ {this_name.upper()} (bản đang xem):\n{prompt_text(o)}\n\n▸ {other_name.upper()}:\n{prompt_text(n)}"
            else:
                ptxt = prompt_text(base)
            tbl.text(r, 6, bg, ptxt, wrap=cols[6][1] - 14)

    # --- Bối cảnh chung ---
    ctx_diff = has_cmp and old["boi_canh"] != cmp_["boi_canh"]
    _section("3. Bối cảnh chung" + (f"  (🟨 khác {other_name})" if ctx_diff else ""))
    ctx_frame = ctk.CTkFrame(body, fg_color="transparent")
    ctx_frame.pack(fill="x")
    panes = [(f"{this_name} (bản đang xem)", old["boi_canh"])]
    if ctx_diff:
        panes.append((other_name, cmp_["boi_canh"]))
    for j, (label, text) in enumerate(panes):
        pf = ctk.CTkFrame(ctx_frame, fg_color="transparent")
        pf.pack(side="left", fill="both", expand=True, padx=(0, 6))
        ctk.CTkLabel(pf, text=label, font=_bold()).pack(anchor="w")
        tb = ctk.CTkTextbox(pf, height=160, font=_small(), wrap="word")
        tb.insert("1.0", text or "(trống)")
        tb.configure(state="disabled")
        tb.pack(fill="x")

    # --- Cột hệ thống, thang, NV & nguồn ---
    _section("4. Cột hệ thống · Thang xếp loại · NV & nguồn gọi")
    lines = []
    for k, lab in ch.SYS_COLS:
        a, b = old["cot_he_thong"].get(k, True), cmp_["cot_he_thong"].get(k, True)
        lines.append((f"• {lab}: {'Bật' if a else 'Tắt'}" + (f"   |   {other_name}: {'Bật' if b else 'Tắt'}" if a != b else ""),
                      a != b))
    differ = old["thang"] != cmp_["thang"]
    lines.append((f"• Thang xếp loại: {ch._fmt_scale(old['thang'])}"
                  + (f"   |   {other_name}: {ch._fmt_scale(cmp_['thang'])}" if differ else ""), differ))
    src = old["nguon"]
    lines.append((f"• NV lúc lưu bản này: {len(old['nhan_vien'])} người · Ca: {src.get('ca') or 'Cả ngày'} · "
                  f"Dung lượng {src['min_kb']}-{src['max_kb']} KB · {ch.CHIEU_GOI.get(src['chieu'], '')}  "
                  "(khôi phục KHÔNG đổi NV & nguồn gọi hiện tại)", False))
    for text, diff in lines:
        ctk.CTkLabel(body, text=text, font=_small(), text_color="#FCD34D" if diff else "#E2E8F0",
                     wraplength=1150, justify="left").pack(anchor="w", padx=8)

    # Ghi chú màu: luôn hiện ở cuối cửa sổ (cạnh nút Khôi phục) để đối chiếu khi cuộn bảng
    legend = ctk.CTkFrame(win, fg_color="#1E293B", corner_radius=8)
    legend.pack(fill="x", padx=12, pady=(4, 0))
    ctk.CTkLabel(legend, text="Ghi chú màu:", font=_bold()).pack(side="left", padx=(10, 8), pady=6)
    if not has_cmp:
        ctk.CTkLabel(legend, text="Chưa có bản nào khác để so sánh - không tô màu.", font=_small(),
                     text_color="#94A3B8").pack(side="left", pady=6)
    else:
        for color, text, tip_txt in (
                (VER_COLORS["changed"], "🟨 Có sửa", f"Cột có ở cả {this_name} và {other_name} nhưng khác nhau: ô khác có "
                                                     f"thêm dòng '({other_name.split(' (')[0]}: ...)'; prompt có sửa thì "
                                                     "hiện cả 2 bản."),
                (VER_COLORS["only_old"], status_txt["only_old"], f"Cột có ở {this_name} (bản đang xem) nhưng {other_name} "
                                                                 "không có."),
                (VER_COLORS["only_cur"], status_txt["only_cur"], f"Cột có ở {other_name} nhưng {this_name} (bản đang xem) "
                                                                 "không có."),
                (ROW_BG[0], "Không đổi", "Cột giống hệt ở 2 bản.")):
            tip(ctk.CTkLabel(legend, text=f"  {text}  ", fg_color=color, corner_radius=4, font=_small()),
                tip_txt).pack(side="left", padx=(0, 8), pady=6)
        tip(ctk.CTkLabel(legend, text="Chữ vàng", font=_bold(), text_color="#FCD34D"),
            f"Ở mục Thông tin / Bối cảnh / Cột hệ thống / Thang xếp loại: dòng chữ vàng = khác {other_name}.").pack(
            side="left", padx=(8, 4))
        ctk.CTkLabel(legend, text=f"= khác {other_name}", font=_small(), text_color="#94A3B8").pack(side="left")

    btns = ctk.CTkFrame(win, fg_color="transparent")
    btns.pack(pady=8)
    if not is_cur:
        def _restore():
            saved = _confirm_restore(app, pid, ver, win)
            if saved:
                close()
                on_restored(saved)
        tip(ctk.CTkButton(btns, text=f"↩ Khôi phục bản v{ver}", width=170, height=34, fg_color="#B45309",
                          hover_color="#D97706", command=_restore),
            "Dùng lại bản này (chép thành phiên bản mới, các bản khác vẫn giữ). NV & nguồn gọi hiện tại giữ nguyên.").pack(
            side="left", padx=6)
    ctk.CTkButton(btns, text="Đóng", width=100, height=34, fg_color="#334155", command=close).pack(side="left", padx=6)


class _PagerBar:
    """Thanh phân trang đặt dưới bảng: ◀ Trước · Trang x / y (N dòng) · Sau ▶. on_turn(-1 / +1)"""
    def __init__(self, parent, on_turn):
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.frame.pack(side="bottom", fill="x", padx=4, pady=(0, 2))
        inner = ctk.CTkFrame(self.frame, fg_color="transparent")
        inner.pack()
        self.btn_prev = ctk.CTkButton(inner, text="◀ Trang trước", width=110, height=26, role="secondary",
                                      command=lambda: on_turn(-1))
        self.btn_prev.pack(side="left", padx=4)
        self.lbl = ctk.CTkLabel(inner, text="", font=_small(), width=260)
        self.lbl.pack(side="left", padx=4)
        self.btn_next = ctk.CTkButton(inner, text="Trang sau ▶", width=110, height=26, role="secondary",
                                      command=lambda: on_turn(1))
        self.btn_next.pack(side="left", padx=4)

    def update(self, page, total, page_size, unit):
        pages = max(1, -(-total // page_size))
        lo, hi = (page * page_size + 1, min(total, (page + 1) * page_size)) if total else (0, 0)
        self.lbl.configure(text=f"Trang {page + 1} / {pages}  ·  dòng {lo}-{hi} / {total} {unit}")
        self.btn_prev.configure(state="normal" if page > 0 else "disabled")
        self.btn_next.configure(state="normal" if page < pages - 1 else "disabled")


PAGE_SIZE = 100         # số dòng mỗi trang trong Lịch sử chấm (mỗi dòng ~20 ô giao diện, nhiều quá cửa sổ chậm)


def open_history_window(app, tip=None, task=None):
    """task: 'task7' / 'task71' -> lọc sẵn theo task (mở từ card tương ứng); None = tất cả task"""
    tip = tip or (lambda w, t: w)
    win = app._new_popup()
    win.title("Lịch sử chấm - Task 7 / 7.1")
    win.geometry("1240x760")
    win.minsize(1160, 600)
    try:
        win.transient(app)          # luôn nằm trên cửa sổ chính (không bị chìm xuống dưới)
    except Exception:
        pass
    app._popup_header(win, "📜 LỊCH SỬ CHẤM - TRA CỨU & XUẤT LẠI EXCEL", "Lịch sử chấm", size=15, pady=(10, 4))

    # ---------- Bộ lọc ----------
    bar = ctk.CTkFrame(win, fg_color="#1E293B", corner_radius=8)
    bar.pack(fill="x", padx=12, pady=4)
    today = datetime.date.today()
    fields = {}
    for key, label, width, default in (("from", "Từ ngày", 100, (today - datetime.timedelta(days=6)).strftime("%d/%m/%Y")),
                                       ("to", "Đến ngày", 100, today.strftime("%d/%m/%Y")),
                                       ("acc", "NV", 120, ""), ("phone", "SĐT", 120, "")):
        ctk.CTkLabel(bar, text=label + ":", font=_small()).pack(side="left", padx=(10, 2), pady=8)
        e = ctk.CTkEntry(bar, width=width, height=28, font=_small())
        if default:
            e.insert(0, default)
        e.pack(side="left")
        fields[key] = e
    cb_task = ctk.CTkComboBox(bar, values=["Tất cả task", "Task 7", "Task 7.1"], width=120, height=28, state="readonly")
    cb_task.set({"task7": "Task 7", "task71": "Task 7.1"}.get(task, "Tất cả task"))
    cb_task.pack(side="left", padx=(10, 2))
    cb_by = tip(ctk.CTkComboBox(bar, values=["Theo ngày chấm", "Theo ngày gọi"], width=140, height=28, state="readonly"),
                "Tab 'Cuộc gọi' lọc theo ngày tool chấm hay ngày diễn ra cuộc gọi. Tab 'Lần chạy' luôn lọc theo ngày chạy.")
    cb_by.set("Theo ngày chấm")
    cb_by.pack(side="left", padx=4)

    tabs = _styled_tabview(win, tip, {"Lần chạy": "Mỗi lần chạy Task 7 / 7.1 là 1 dòng: xuất lại Excel, mở file gốc, xóa.",
                                      "Cuộc gọi": "Từng cuộc đã chấm: xem chi tiết, tick nhiều cuộc để xuất Excel."})
    tabs.pack(fill="both", expand=True, padx=12, pady=4)
    tabs.add("Lần chạy")
    tabs.add("Cuộc gọi")
    _finish_tabs(tabs)

    # ---------- Tab Lần chạy ----------
    tr = tabs.tab("Lần chạy")
    RUN_COLS = (("Thời gian chạy", 130, "center"), ("Task", 70, "center"), ("Cấu hình (phiên bản)", 230, "w"),
                ("Kỳ chấm", 170, "w"), ("Số log", 64, "center"), ("Chấm tay", 76, "center"), ("Thao tác", 290, "center"))
    RUN_TIPS = {
        "Thời gian chạy": "Lúc bắt đầu chạy Task 7 / 7.1.",
        "Cấu hình (phiên bản)": "Cấu hình chấm đã dùng và phiên bản lúc chạy. Xuất lại Excel luôn dùng đúng phiên bản này "
                                "(sửa cấu hình sau đó không làm đổi kết quả cũ).",
        "Kỳ chấm": "Ngày / tháng được chấm (Task 7) hoặc số file chọn tay (Task 7.1).",
        "Số log": "Số cuộc gọi có trong kết quả của lần chạy.",
        "Chấm tay": "Số cuộc AI lỗi, chưa chấm được - cần nghe và chấm tay.",
        "Thao tác": "📤 Xuất lại Excel = tạo file mới từ lịch sử · 📂 Mở file gốc = mở file Excel đã xuất lúc chạy (chỉ hiện khi file "
                    "còn ở chỗ cũ) · 🗑 xóa lần chạy khỏi lịch sử.",
    }
    nav_r = _PagerBar(tr, lambda step: _turn("runs", step))
    list_runs = ctk.CTkScrollableFrame(tr, fg_color="transparent")
    list_runs.pack(fill="both", expand=True, padx=4, pady=4)

    # ---------- Tab Cuộc gọi ----------
    tc = tabs.tab("Cuộc gọi")
    bar_c = ctk.CTkFrame(tc, fg_color="transparent")
    bar_c.pack(fill="x", padx=4, pady=(0, 2))
    CALL_COLS = (("Chọn", 46, "center"), ("Ngày chấm", 124, "center"), ("Ngày gọi", 124, "center"), ("NV", 110, "w"),
                 ("SĐT", 112, "center"), ("Điểm", 58, "center"), ("Xếp loại", 170, "w"), ("Cấu hình", 190, "w"),
                 ("Task", 66, "center"), ("Xem", 86, "center"))
    CALL_TIPS = {
        "Chọn": "Tick các cuộc cần xuất Excel (nút 'Xuất Excel các cuộc đã chọn' phía trên).",
        "Ngày chấm": "Lúc tool chấm cuộc gọi.",
        "Ngày gọi": "Thời điểm diễn ra cuộc gọi (lấy từ tên file ghi âm).",
        "Điểm": "100 - tổng điểm trừ. Trống = cấu hình không tính điểm hoặc AI lỗi.",
        "Xếp loại": "Theo thang xếp loại của cấu hình; dòng chữ đỏ = AI lỗi, cần chấm tay.",
        "Cấu hình": "Cấu hình chấm (phiên bản) đã dùng.",
        "Xem": "Xem toàn bộ kết quả: từng cột, kết luận, NKXL, bóc băng.",
    }
    nav_c = _PagerBar(tc, lambda step: _turn("calls", step))
    list_calls = ctk.CTkScrollableFrame(tc, fg_color="transparent")
    list_calls.pack(fill="both", expand=True, padx=4, pady=4)
    # Kết quả tìm kiếm giữ trong bộ nhớ (chỉ các trường nhẹ), bảng chỉ dựng ô cho 1 trang -> nhiều dòng vẫn mở nhanh.
    # selected: id các cuộc đã tick (giữ khi chuyển trang)
    state = {"runs": [], "calls": [], "page": {"runs": 0, "calls": 0}}
    selected = set()

    # ---------- Chân cửa sổ: dung lượng + xóa ----------
    foot = ctk.CTkFrame(win, fg_color="transparent")
    foot.pack(fill="x", padx=12, pady=(2, 10))
    lbl_size = ctk.CTkLabel(foot, text="", font=_small(), text_color="#94A3B8")
    lbl_size.pack(side="left")

    def _update_size():
        mb = lich_su_cham.db_size_bytes() / 1024 / 1024
        lbl_size.configure(text=f"Dung lượng lịch sử: {mb:.1f} MB · tự xóa lịch sử cũ hơn {lich_su_cham.KEEP_MONTHS} tháng "
                                f"· lưu tại {lich_su_cham.db_path()}")

    def _filters():
        try:
            d1, d2 = _parse_date(fields["from"].get()), _parse_date(fields["to"].get())
        except ValueError:
            messagebox.showerror("Ngày", "Ngày phải có dạng dd/mm/yyyy.", parent=win)
            return None
        task = {"Task 7": "task7", "Task 7.1": "task71"}.get(cb_task.get())
        return d1, d2, task, fields["acc"].get().strip(), fields["phone"].get().strip()

    def _search():
        f = _filters()
        if not f:
            return
        d1, d2, task_f, acc, phone = f
        try:
            runs = lich_su_cham.list_runs(d1, d2, task_f, acc or None, phone or None)
            calls = lich_su_cham.list_calls(d1, d2, "call" if cb_by.get() == "Theo ngày gọi" else "eval", task_f,
                                            acc or None, phone or None)
        except Exception as e:
            messagebox.showerror("Lịch sử", f"Không đọc được lịch sử:\n{e}", parent=win)
            return
        state.update(runs=runs, calls=calls, page={"runs": 0, "calls": 0})
        selected.clear()
        _render_runs()
        _render_calls()
        _update_size()

    def _turn(which, step):
        total = len(state[which])
        pages = max(1, -(-total // PAGE_SIZE))
        state["page"][which] = min(max(0, state["page"][which] + step), pages - 1)
        (_render_runs if which == "runs" else _render_calls)()

    def _page_rows(which, scroll_frame):
        """Các dòng của trang hiện tại; xóa bảng cũ + cuộn về đầu"""
        for w in scroll_frame.winfo_children():
            w.destroy()
        try:
            scroll_frame._parent_canvas.yview_moveto(0)
        except Exception:
            pass
        page = state["page"][which]
        return state[which][page * PAGE_SIZE:(page + 1) * PAGE_SIZE], page

    def _render_runs():
        runs, page = _page_rows("runs", list_runs)
        nav_r.update(page, len(state["runs"]), PAGE_SIZE, "lần chạy")
        if not runs:
            ctk.CTkLabel(list_runs, text="Không có lần chạy nào trong khoảng ngày / bộ lọc này.", font=_small(),
                         text_color="#FCD34D").pack(anchor="w", padx=8, pady=8)
            return
        tbl_r = _GridTable(list_runs, RUN_COLS, len(runs), stretch=2, head_tips=RUN_TIPS, tip=tip)
        for i, r in enumerate(runs):
            row_i, bg = i + 1, tbl_r.row_bg(i)
            n_fail = r.get("n_fail") or 0
            for j, txt in enumerate((_fmt(r["started_at"]), ch.TASK_LABEL.get(r["task"], r["task"]),
                                     f"{r['profile_name']} (v{r['profile_version']})", r.get("period") or "",
                                     str(r.get("n_logs") or 0), str(n_fail))):
                tbl_r.text(row_i, j, bg, txt, color="#FCA5A5" if j == 5 and n_fail else "#E2E8F0",
                           wrap=RUN_COLS[j][1] - 14 if j in (2, 3) else 0)
            fr = tbl_r.center(row_i, 6, bg)
            tip(ctk.CTkButton(fr, text="📤 Xuất lại Excel", width=120, height=24, fg_color="#2563EB",
                              command=lambda rid=r["id"]: _export_run(rid)),
                "Tạo file Excel MỚI từ dữ liệu đã lưu trong lịch sử (đủ 3 sheet, đúng cấu hình lúc chạy). "
                "Dùng được cả khi file gốc đã bị xóa; không có các chỉnh sửa tay trên file gốc.").pack(side="left", padx=2)
            if r.get("excel_path") and os.path.exists(r["excel_path"]):
                tip(ctk.CTkButton(fr, text="📂 Mở file gốc", width=104, height=24, fg_color="#334155",
                                  command=lambda p=r["excel_path"]: _open_file(p)),
                    f"Mở đúng file Excel tool đã xuất lúc chạy (giữ cả ghi chú / chỉnh sửa tay nếu có):\n{r['excel_path']}\n"
                    "Nút chỉ hiện khi file còn ở chỗ cũ. File đã xóa / chuyển đi -> dùng 📤 Xuất lại Excel.").pack(side="left", padx=2)
            tip(ctk.CTkButton(fr, text="🗑", width=32, height=24, fg_color="#991B1B", hover_color="#DC2626",
                              command=lambda rid=r["id"], when=r["started_at"]: _delete_run(rid, when)),
                "Xóa lần chạy này khỏi lịch sử (file Excel đã xuất không bị xóa).").pack(side="left", padx=2)

    def _render_calls():
        calls, page = _page_rows("calls", list_calls)
        nav_c.update(page, len(state["calls"]), PAGE_SIZE, "cuộc gọi")
        _update_selected()
        if not calls:
            ctk.CTkLabel(list_calls, text="Không có cuộc gọi nào trong khoảng ngày / bộ lọc này.", font=_small(),
                         text_color="#FCD34D").pack(anchor="w", padx=8, pady=8)
            return
        tbl_c = _GridTable(list_calls, CALL_COLS, len(calls), stretch=7, head_tips=CALL_TIPS, tip=tip)
        for i, c in enumerate(calls):
            row_i, bg = i + 1, tbl_c.row_bg(i)
            v = ctk.BooleanVar(value=c["id"] in selected)

            def _tick(cid=c["id"], var=v):
                (selected.add if var.get() else selected.discard)(cid)
                _update_selected()
            ctk.CTkCheckBox(tbl_c.center(row_i, 0, bg), text="", variable=v, width=18, checkbox_width=18,
                            checkbox_height=18, command=_tick).pack()
            grade = c.get("grade") or ("AI lỗi - chấm tay" if c.get("status") == "AI_FAIL" else "")
            color = "#FCA5A5" if c.get("status") == "AI_FAIL" else "#E2E8F0"
            for j, txt in enumerate((_fmt(c["evaluated_at"]), _fmt(c["call_time"]) if c.get("call_time") else "",
                                     c.get("acc") or "", c.get("phone") or "",
                                     "" if c.get("score") is None else str(c["score"]), grade,
                                     f"{c['profile_name']} (v{c['profile_version']})", ch.TASK_LABEL.get(c["task"], "")),
                                    start=1):
                tbl_c.text(row_i, j, bg, txt, color=color, wrap=CALL_COLS[j][1] - 14 if j in (6, 7) else 0)
            ctk.CTkButton(tbl_c.center(row_i, 9, bg), text="👁 Xem", width=70, height=24, fg_color="#334155",
                          command=lambda cid=c["id"]: _view_call(cid)).pack()

    def _update_selected():
        lbl_sel.configure(text=f"Đã chọn {len(selected)} / {len(state['calls'])} cuộc (giữ nguyên khi chuyển trang)"
                          if selected else "")

    def _export_run(run_id):
        try:
            run, profile, rows = lich_su_cham.get_run(run_id)
            meta = {"started_at": _fmt(run["started_at"]), "period": run.get("period") or "", "model": run.get("model") or "",
                    "cost_vnd": run.get("cost_vnd")}
            wb = cau_hinh_excel.build_workbook(profile, run["task"], rows, meta)
            stamp = str(run["started_at"]).replace("-", "").replace(":", "").replace(" ", "_")[:15]
            _save_and_open(app, wb, f"Xuat_lai_{'Task7' if run['task'] == 'task7' else 'Task7_1'}_{stamp}.xlsx")
        except Exception as e:
            messagebox.showerror("Xuất lại", f"Không xuất được:\n{e}", parent=win)

    def _export_selected():
        ids = [c["id"] for c in state["calls"] if c["id"] in selected]
        if not ids:
            messagebox.showinfo("Xuất Excel", "Tick chọn ít nhất 1 cuộc gọi ở danh sách.", parent=win)
            return
        try:
            items = lich_su_cham.get_calls(ids)
        except Exception as e:
            messagebox.showerror("Xuất Excel", f"Không đọc được lịch sử:\n{e}", parent=win)
            return
        # So theo NỘI DUNG phần quyết định cột Excel (cột, cột hệ thống, thang) - không chỉ mã + số phiên bản: cấu hình xóa
        # rồi tạo lại cùng tên sẽ đánh số lại từ v1; còn đổi NV / nguồn gọi thì không ảnh hưởng cột
        import json as _json

        def _cols_key(p, task):
            n = ch.normalize(ch.snapshot_for_task(p, task))
            cols = [(c["id"], c["ten"], c["kieu"], c.get("bat", True)) for c in n["cot"]]   # sửa prompt không đổi cột
            return _json.dumps({"cot": cols, "sys": n["cot_he_thong"], "thang": n["thang"]}, sort_keys=True,
                               ensure_ascii=False)
        groups = {(task, _cols_key(p, task)) for _row, task, p, _key in items}
        if len(groups) > 1:
            messagebox.showerror("Xuất Excel", "Các cuộc đã chọn thuộc nhiều task / cấu hình có bộ cột khác nhau - chỉ xuất chung "
                                               "được các cuộc cùng 1 task và cùng bộ cột (cùng cấu hình, cột không đổi). "
                                               "Hãy lọc theo Task / chọn lại.", parent=win)
            return
        task, profile = items[0][1], items[0][2]
        meta = {"started_at": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
                "period": f"{len(items)} cuộc chọn từ Lịch sử chấm", "model": ""}
        try:
            wb = cau_hinh_excel.build_workbook(profile, task, [it[0] for it in items], meta)
            _save_and_open(app, wb, f"Xuat_lai_chon_loc_{datetime.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        except Exception as e:
            messagebox.showerror("Xuất Excel", f"Không xuất được:\n{e}", parent=win)

    def _view_call(call_id):
        try:
            row, task, profile, _key = lich_su_cham.get_calls([call_id])[0]
        except Exception as e:
            messagebox.showerror("Xem", f"Không đọc được:\n{e}", parent=win)
            return
        profile = ch.normalize(ch.snapshot_for_task(profile, task))
        lines = [f"NV: {row.get('acc', '')}    SĐT: {row.get('phone', '')}    Ngày gọi: {_fmt(row.get('call_time'))}"
                 + (f"    Chiều gọi: {row['direction']}" if row.get("direction") else ""),
                 f"Link log / file: {row.get('url', '')}",
                 f"Link hồ sơ CCS: {row.get('ccs_link', '')}" if row.get("ccs_link") else "",
                 f"Cấu hình: {profile.get('ten', '')} (v{profile.get('phien_ban', '')}) - {ch.TASK_LABEL.get(task, task)}", ""]
        if row.get("status") == "AI_FAIL":
            lines += [f"⚠ AI LỖI - CHƯA ĐÁNH GIÁ: {row.get('reason', '')}", ""]
        if row.get("score") is not None or row.get("grade"):
            lines += [f"ĐIỂM: {row.get('score', '')}    XẾP LOẠI: {row.get('grade', '')}", ch.errors_text(row), ""]
        for c in ch.task_columns(profile, task):
            r = (row.get("cols") or {}).get(c["id"])
            if r:
                lines += [f"■ {c['ten']}", r.get("text", ""), ""]
        if row.get("ket_luan"):
            lines += ["■ Kết luận chung", row["ket_luan"], ""]
        if row.get("nkxl"):
            lines += ["■ NKXL (CCS)", row["nkxl"], ""]
        lines += ["■ Bóc băng hội thoại", row.get("transcript", "")]
        dlg = app._new_popup()
        dlg.title(f"Kết quả chấm - {row.get('acc', '')} {_fmt(row.get('call_time'))}")
        dlg.geometry("900x700")
        dlg.transient(win)
        box = ctk.CTkTextbox(dlg, font=ctk.CTkFont(size=12), wrap="word")
        box.insert("1.0", "\n".join(l for l in lines if l is not None))
        box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=10, pady=10)
        url = str(row.get("url") or "")
        if url.startswith("http"):
            import webbrowser
            ctk.CTkButton(dlg, text="🔊 Mở file ghi âm", width=150, command=lambda: webbrowser.open(url)).pack(pady=(0, 10))

    def _delete_run(run_id, when):
        if not messagebox.askyesno("Xóa lịch sử", f"Xóa lần chạy lúc {_fmt(when)} khỏi lịch sử? (File Excel đã xuất không bị xóa)",
                                   parent=win):
            return
        try:
            lich_su_cham.delete_runs([run_id])
        except Exception as e:
            messagebox.showerror("Xóa lịch sử", f"Không xóa được (có thể Task 7 / 7.1 đang ghi lịch sử - thử lại sau):\n{e}",
                                 parent=win)
            return
        _search()

    def _open_file(path):
        try:
            os.startfile(path)
        except Exception as e:
            messagebox.showerror("Mở file gốc", f"Không mở được file (có thể đã bị xóa / chuyển đi - dùng 📤 Xuất lại "
                                                f"Excel):\n{path}\n\n{e}", parent=win)

    def _delete_old():
        raw = e_months.get().strip()
        if not raw.isdigit() or int(raw) < 1:
            messagebox.showerror("Xóa lịch sử", "Nhập số tháng (≥ 1).", parent=win)
            return
        if not messagebox.askyesno("Xóa lịch sử", f"Xóa mọi lần chạy cũ hơn {raw} tháng?", parent=win):
            return
        try:
            n = lich_su_cham.delete_older_than(int(raw))
        except Exception as e:
            messagebox.showerror("Xóa lịch sử", f"Không xóa được (có thể Task 7 / 7.1 đang ghi lịch sử - thử lại sau):\n{e}",
                                 parent=win)
            return
        messagebox.showinfo("Xóa lịch sử", f"Đã xóa {n} lần chạy.", parent=win)
        _search()

    def _select_all(value):
        """Chọn / bỏ chọn TẤT CẢ cuộc trong kết quả tìm (mọi trang), rồi vẽ lại trang đang xem"""
        selected.clear()
        if value:
            selected.update(c["id"] for c in state["calls"])
        _render_calls()

    ctk.CTkButton(bar, text="🔍 Tìm", width=80, height=28, fg_color="#2563EB", command=_search).pack(side="left", padx=10)
    ctk.CTkButton(bar_c, text="📤 Xuất Excel các cuộc đã chọn", width=210, height=28, fg_color="#2563EB",
                  command=_export_selected).pack(side="left")
    tip(ctk.CTkButton(bar_c, text="Chọn hết", width=80, height=28, fg_color="#334155",
                      command=lambda: _select_all(True)), "Chọn tất cả cuộc gọi trong kết quả tìm (mọi trang).").pack(side="left", padx=6)
    ctk.CTkButton(bar_c, text="Bỏ hết", width=70, height=28, fg_color="#334155",
                  command=lambda: _select_all(False)).pack(side="left")
    lbl_sel = ctk.CTkLabel(bar_c, text="", font=_small(), text_color="#93C5FD")
    lbl_sel.pack(side="left", padx=12)
    ctk.CTkButton(foot, text="🗑 Xóa", width=70, height=26, fg_color="#991B1B", hover_color="#DC2626",
                  command=_delete_old).pack(side="right")
    e_months = ctk.CTkEntry(foot, width=50, height=26)
    e_months.insert(0, "6")
    e_months.pack(side="right", padx=4)
    ctk.CTkLabel(foot, text="Xóa lịch sử cũ hơn (tháng):", font=_small()).pack(side="right")
    for e in fields.values():
        e.bind("<Return>", lambda _e: _search())

    def _bring_front():
        try:
            if win.winfo_exists():
                win.lift()
                win.focus_force()
        except Exception:
            pass
    # Hiện cửa sổ trước rồi mới nạp dữ liệu (dựng bảng mất một chút), sau đó đưa cửa sổ lên trên cùng
    win.after(50, _bring_front)
    win.after(120, lambda: (_search(), _bring_front()) if win.winfo_exists() else None)
