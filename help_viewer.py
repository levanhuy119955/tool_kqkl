"""
Cửa sổ hướng dẫn dùng chung (nút '❓ Hướng dẫn' ở góc các cửa sổ cấu hình).
Nội dung dạng chữ: '# ' = tiêu đề lớn, '## ' = tiêu đề nhỏ, dòng bắt đầu 'VD' / '➜' = ví dụ (tô xanh lá), '⚠' = lưu ý (đỏ).
"""
import tkinter as tk
import customtkinter as ctk

try:
    from ui_style import fsize as _fs       # cỡ chữ theo thiết lập 'Cỡ chữ' của tool
except Exception:
    _fs = lambda n: n                       # noqa: E731

_open_windows = {}


def open_help(parent, topics: list, content: dict, topic: str = None, title: str = "Hướng dẫn"):
    """Mở cửa sổ hướng dẫn: trái = danh sách mục, phải = nội dung mục 'topic'. Cửa sổ cha đang giữ quyền thao tác (grab)
    thì tạm nhả ra để vừa đọc hướng dẫn vừa sửa được cấu hình; đóng hướng dẫn thì trả lại cho cửa sổ cha"""
    old = _open_windows.get(id(parent))
    # Mở hướng dẫn lần 2 khi lần 1 còn mở: cửa sổ cha đã nhả quyền thao tác ở lần 1 -> phải nhớ lại để đóng hướng dẫn
    # thì trả quyền cho cha (không thì cửa sổ cấu hình mất chế độ khóa, mở được 2 cửa sổ sửa cùng 1 cấu hình)
    old_had_grab = bool(getattr(old, "_ppc_had_grab", False)) if old is not None else False
    if old is not None:
        try:
            if old.winfo_exists():
                old.destroy()
        except Exception:
            pass
    had_grab = old_had_grab
    try:
        if parent.grab_current() is parent:
            had_grab = True
            parent.grab_release()
    except Exception:
        pass
    win = ctk.CTkToplevel(parent)
    win._ppc_had_grab = had_grab
    _open_windows[id(parent)] = win
    win.title(title)
    win.geometry("1040x700")
    try:
        win.transient(parent)
    except Exception:
        pass

    def _close():
        try:
            win.destroy()
        finally:
            if had_grab:
                try:
                    if parent.winfo_exists():
                        parent.grab_set()
                except Exception:
                    pass
    win.protocol("WM_DELETE_WINDOW", _close)
    win.after(150, win.focus_force)

    left = ctk.CTkScrollableFrame(win, width=230, fg_color="#0F172A")
    left.pack(side="left", fill="y", padx=(10, 0), pady=10)
    right = ctk.CTkFrame(win, fg_color="#0F172A")
    right.pack(side="left", fill="both", expand=True, padx=10, pady=10)
    txt = tk.Text(right, wrap="word", bg="#0F172A", fg="#E2E8F0", insertbackground="#E2E8F0", relief="flat",
                  font=("Segoe UI", _fs(12)), padx=16, pady=12, spacing1=2, spacing3=4)
    sb = ctk.CTkScrollbar(right, command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    txt.pack(side="left", fill="both", expand=True)
    txt.tag_configure("h1", font=("Segoe UI", _fs(17), "bold"), foreground="#38BDF8", spacing1=4, spacing3=10)
    txt.tag_configure("h2", font=("Segoe UI", _fs(13), "bold"), foreground="#FCD34D", spacing1=12, spacing3=4)
    txt.tag_configure("ex", font=("Segoe UI", _fs(12), "italic"), foreground="#86EFAC", lmargin1=18, lmargin2=34)
    txt.tag_configure("warn", foreground="#FCA5A5", lmargin1=8, lmargin2=24)
    txt.tag_configure("item", lmargin1=8, lmargin2=26)
    buttons = {}

    def _show(name):
        for n, b in buttons.items():
            b.configure(fg_color="#2563EB" if n == name else "#334155")
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        for ln in content.get(name, "").strip("\n").splitlines():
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
    for name in topics:
        b = ctk.CTkButton(left, text=name, anchor="w", height=32, font=("Segoe UI", 12, "bold"), fg_color="#334155",
                          command=lambda n=name: _show(n))
        b.pack(fill="x", padx=6, pady=2)
        buttons[name] = b
    _show(topic if topic in content else topics[0])
    return win


def help_button(parent, on_click, text="❓ Hướng dẫn"):
    """Nút cam '❓ Hướng dẫn' (người gọi tự pack / grid)"""
    return ctk.CTkButton(parent, text=text, width=104, height=28, corner_radius=8,
                         font=ctk.CTkFont(size=12, weight="bold"), fg_color="#B45309", hover_color="#92400E",
                         command=on_click)
