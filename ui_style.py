"""
Giao diện dùng chung cả tool: 2 chế độ SÁNG (phong cách Bkav IVAN, mặc định) / TỐI (giao diện cũ) + nút theo VAI TRÒ.

1) Lớp đổi màu: code giao diện cũ viết màu tối cứng ở hàng trăm chỗ (nền #0F172A, chữ #E2E8F0...). install() gắn lớp
   đổi màu vào mọi widget:
   - Widget CustomTkinter: mỗi màu cũ có trong bảng -> cặp (màu sáng, màu tối cũ). CustomTkinter tự hiện đúng màu theo
     chế độ đang bật và ĐỔI NGAY khi bấm chuyển sáng / tối (set_mode).
   - Widget tkinter thuần (bảng kéo thả Xếp lịch, khung Giải lao 2.2, tooltip, cửa sổ Hướng dẫn, màu chữ dòng log):
     không nhận cặp màu -> lấy màu theo chế độ LÚC TẠO (cửa sổ đang mở thì đóng / mở lại sau khi chuyển chế độ).
   Màu sáng tách riêng NỀN (BG_MAP) / CHỮ (TEXT_MAP) / VIỀN (BORDER_MAP). Màu ngoài bảng giữ nguyên ở cả 2 chế độ.

2) Nút theo vai trò (PPCButton thay ctk.CTkButton):
    primary   - hành động chính (⚙ Sửa, 🔍 Tìm, 🧪 Chấm thử...): nền xanh Bkav
    save      - lưu / chạy (💾 Lưu..., ▶ / 🚀 Bắt đầu...): nền xanh lá
    secondary - nút phụ (Mới, Nhập, Xuất, Lịch sử, Đóng...): sáng = nền trắng viền + chữ xanh; tối = nền xám viền xám
    danger    - xóa / dừng (🗑, ✖, ⏹, 🛑): chữ + viền đỏ (nút to: nền đỏ)
    warning   - khôi phục / tạm dừng (↩, ⏸): nền cam
   Vai trò tự nhận theo chữ trên nút + màu code cũ đặt; chỉ định rõ: ctk.CTkButton(..., role="primary").

install() gọi 1 lần lúc mở tool, TRƯỚC khi dựng giao diện. Màu dạng (sáng, tối). Đổi màu cả tool: sửa các bảng dưới.
"""
import tkinter
import customtkinter as ctk

import os

try:
    from app_config import read_config, update_config, find_resource
except Exception:                       # chạy riêng file không có app_config
    read_config = lambda: {}            # noqa: E731
    update_config = lambda patch: None  # noqa: E731
    find_resource = lambda *c: os.path.join(os.path.dirname(os.path.abspath(__file__)), c[0])  # noqa: E731

_BaseButton = ctk.CTkButton
THEME_KEY = "ui_theme"          # config.json: "light" (mặc định) / "dark"
_MODE = "light"

# ==================== BẢNG MÀU (sáng, tối) ====================
HEADER_BG = ("#1F6CB5", "#16233A")          # thanh tiêu đề trên cùng
TABLE_HEAD_BG = ("#2D7DD2", "#1E3A5F")      # tiêu đề bảng (chữ trắng)
GRID_LINE = ("#C9D3DE", "#475569")          # đường kẻ bảng
ROW_BG = (("#FFFFFF", "#0F172A"), ("#F7FAFD", "#16213A"))  # dòng bảng xen kẽ
CARD_BORDER = ("#D5DCE4", "#334155")        # viền card / khung
PANEL_BG = ("#FFFFFF", "#212D45")           # nền khung nội dung (vd thân thanh tab)
TAB_BAR_BG = ("#E3EAF2", "#0F172A")
TAB_UNSELECTED = ("#7D93AB", "#334155")
TAB_UNSELECTED_HOVER = ("#5B7A99", "#475569")
ACCENT = "#1F6CB5"                          # xanh Bkav (dùng cho tag chữ tkinter: 1 màu đọc được ở cả 2 nền)

ROLES = {
    "primary":   {"fg": ("#1F6CB5", "#2563EB"), "hover": ("#185A99", "#1D4ED8"), "border": ("#1F6CB5", "#3B82F6"),
                  "text": ("#FFFFFF", "#FFFFFF")},
    "save":      {"fg": ("#2E9E57", "#059669"), "hover": ("#26864A", "#047857"), "border": ("#2E9E57", "#10B981"),
                  "text": ("#FFFFFF", "#FFFFFF")},
    "secondary": {"fg": ("#FFFFFF", "#1E293B"), "hover": ("#EAF2FB", "#334155"), "border": ("#B8CDE3", "#475569"),
                  "text": ("#1F6CB5", "#E2E8F0")},
    "danger":    {"fg": ("#FFFFFF", "#1E293B"), "hover": ("#FDECEA", "#7F1D1D"), "border": ("#E3A8A1", "#DC2626"),
                  "text": ("#C0392B", "#FCA5A5")},
    "warning":   {"fg": ("#F5A623", "#B45309"), "hover": ("#DB8F12", "#92400E"), "border": ("#F5A623", "#D97706"),
                  "text": ("#FFFFFF", "#FFFFFF")},
}
# Nút to (cao >= 36: nút điều khiển chính, nút Lưu cuối cửa sổ): nút nguy hiểm dùng nền đỏ đặc cho nổi bật
BIG_SOLID = {"danger": {"fg": ("#C0392B", "#B91C1C"), "hover": ("#A93226", "#DC2626"), "border": ("#C0392B", "#EF4444"),
                        "text": ("#FFFFFF", "#FFFFFF")}}
DISABLED_FG = ("#C9D3DE", "#475569")        # nền nút bị khóa (vd BẮT ĐẦU khi đang chạy)
DISABLED_TEXT = ("#8A99AB", "#94A3B8")

# Màu tối cũ -> màu sáng (NỀN). Khóa viết hoa
BG_MAP = {
    "#121824": "#EEF2F6", "#1A2234": "#FFFFFF", "#212D45": "#FFFFFF",
    "#0F172A": "#F7FAFD", "#0B132B": "#F7FAFD", "#16213A": "#F7FAFD",
    "#0B1220": "#F3F6FA", "#111827": "#F3F6FA", "#172033": "#F3F6FA",
    "#1E293B": "#F1F5F9", "#334155": "#E3EAF2", "#475569": "#C9D3DE",
    "#1F2D1F": "#E8F5EA", "#1F3D33": "#E3F4EE", "#2A2333": "#F1ECF8", "#3B2F5C": "#ECE6F8",
    "#3A1F1F": "#FBEAEA", "#1E3A5F": "#E1EDFA", "#14532D": "#DFF3E4", "#713F12": "#FFF1D6",
    "#7F1D1D": "#FDECEA",
    # màu nhấn (ô tick, nhãn trạng thái...) -> tông Bkav
    "#2563EB": "#1F6CB5", "#1D4ED8": "#185A99", "#3B82F6": "#2D7DD2",
    "#10B981": "#2E9E57", "#059669": "#26864A", "#047857": "#2E7D4F",
    "#F59E0B": "#F5A623", "#D97706": "#DB8F12", "#B45309": "#E08A00", "#92400E": "#C27400",
    "#EF4444": "#C0392B", "#DC2626": "#C0392B", "#991B1B": "#C0392B", "#B91C1C": "#A93226",
    "#8B5CF6": "#6D4FC2", "#7C3AED": "#6D4FC2", "#6D28D9": "#5B3FB0",
    "#0E7490": "#1A8299", "#0891B2": "#1A8299",
}
# Màu chữ sáng cũ (đọc được trên nền tối) -> màu chữ đậm đọc được trên nền sáng
TEXT_MAP = {
    "#E2E8F0": "#1F2D3D", "#F8FAFC": "#1F2D3D", "#F1F5F9": "#1F2D3D", "#CBD5E1": "#334A5E",
    "#94A3B8": "#6B7A8C", "#64748B": "#8A99AB", "#475569": "#A3B0BF",
    "#38BDF8": ACCENT, "#93C5FD": ACCENT, "#A78BFA": "#6D4FC2",
    "#FCD34D": "#B26A00", "#FCA5A5": "#C0392B", "#F87171": "#C0392B",
    "#86EFAC": "#2E7D32", "#4ADE80": "#2E7D32", "#34D399": "#2E7D32",
}
BORDER_MAP = {"#475569": "#C9D3DE", "#334155": "#D5DCE4", "#1E293B": "#D5DCE4", "#DC2626": "#C0392B"}

# Khung card / cột trái cũ (nền tối) -> nền trắng + viền xám nhạt như card IVAN
_CARD_COLORS = {"#212D45", "#1A2234"}

_BG_KEYS = {"fg_color", "bg_color", "hover_color", "button_color", "button_hover_color", "scrollbar_button_color",
            "scrollbar_button_hover_color", "progress_color", "dropdown_fg_color", "dropdown_hover_color",
            "label_fg_color", "segmented_button_fg_color", "segmented_button_selected_color",
            "segmented_button_selected_hover_color", "segmented_button_unselected_color",
            "segmented_button_unselected_hover_color", "selected_color", "selected_hover_color",
            "unselected_color", "unselected_hover_color",
            # tkinter
            "bg", "background", "highlightbackground", "activebackground", "selectbackground", "troughcolor"}
_TEXT_KEYS = {"text_color", "placeholder_text_color", "dropdown_text_color", "label_text_color", "text_color_disabled",
              "fg", "foreground", "insertbackground", "activeforeground", "selectforeground", "disabledforeground"}
_BORDER_KEYS = {"border_color", "highlightcolor"}


def _light_of(key, value):
    """Màu sáng tương ứng màu tối cũ (None = không có trong bảng)"""
    if not isinstance(value, str):
        return None
    v = value.upper()
    if key in _BG_KEYS:
        return BG_MAP.get(v)
    if key in _TEXT_KEYS:
        return TEXT_MAP.get(v)
    if key in _BORDER_KEYS:
        return BORDER_MAP.get(v) or BG_MAP.get(v)
    return None


def translate(kwargs: dict) -> dict:
    """Widget CustomTkinter: màu tối cũ -> cặp (sáng, tối cũ) để đổi chế độ không cần dựng lại giao diện"""
    if not kwargs:
        return kwargs
    out = dict(kwargs)
    for k, v in kwargs.items():
        light = _light_of(k, v)
        if light:
            out[k] = (light, v)
    return out


def translate_tk(kwargs: dict) -> dict:
    """Widget tkinter thuần (không nhận cặp màu): lấy màu theo chế độ hiện tại"""
    if not kwargs or _MODE == "dark":
        return kwargs
    out = dict(kwargs)
    for k, v in kwargs.items():
        light = _light_of(k, v)
        if light:
            out[k] = light
    return out


def _themed(cls, card_border=False):
    """Lớp con của 1 widget CustomTkinter: đổi màu ở __init__ và configure.
    card_border: khung nền card cũ -> thêm viền nhạt"""
    class Themed(cls):
        def __init__(self, *args, **kwargs):
            if card_border and isinstance(kwargs.get("fg_color"), str) and kwargs["fg_color"].upper() in _CARD_COLORS:
                kwargs.setdefault("border_width", 1)
                kwargs.setdefault("border_color", CARD_BORDER)
            super().__init__(*args, **translate(kwargs))

        def configure(self, *args, **kwargs):
            return super().configure(*args, **translate(kwargs))
    Themed.__name__ = cls.__name__
    Themed.__qualname__ = cls.__qualname__
    return Themed


def _patch_tk_class(cls):
    """
    Widget tkinter thuần: bọc __init__ / configure NGAY TRÊN LỚP GỐC (không thay lớp mới - CustomTkinter gọi thẳng
    tkinter.Frame.__init__(self, ...) cho widget của nó, thay lớp sẽ lỗi 'not an instance or subtype').
    Lớp con của CustomTkinter tự định nghĩa configure riêng nên không bị ảnh hưởng.
    """
    orig_init, orig_conf = cls.__init__, cls.configure

    def __init__(self, master=None, cnf=None, **kw):
        orig_init(self, master, translate_tk(dict(cnf)) if isinstance(cnf, dict) else {}, **translate_tk(kw))

    def configure(self, cnf=None, **kw):
        return orig_conf(self, translate_tk(dict(cnf)) if isinstance(cnf, dict) else cnf, **translate_tk(kw))
    cls.__init__ = __init__
    cls.configure = configure
    cls.config = configure


def _patch_text_tags():
    """tkinter.Text: đổi màu cả tag (vd màu chữ dòng log, tiêu đề trong cửa sổ Hướng dẫn)"""
    orig = tkinter.Text.tag_configure

    def tag_configure(self, tagName, cnf=None, **kw):
        return orig(self, tagName, translate_tk(dict(cnf)) if isinstance(cnf, dict) else cnf, **translate_tk(kw))
    tkinter.Text.tag_configure = tag_configure
    tkinter.Text.tag_config = tag_configure


# ==================== NÚT THEO VAI TRÒ ====================
_COLOR_ROLE = {}
for _role, _colors in (("secondary", ("#334155", "#475569", "#1E293B", "#FFFFFF")),
                       ("primary", ("#2563EB", "#1D4ED8", "#3B82F6", "#1F6CB5")),
                       ("save", ("#10B981", "#059669", "#047857", "#2E9E57")),
                       ("danger", ("#991B1B", "#DC2626", "#EF4444", "#7F1D1D", "#B91C1C", "#C0392B")),
                       ("warning", ("#F59E0B", "#B45309", "#D97706", "#F5A623"))):
    for _c in _colors:
        _COLOR_ROLE[_c.upper()] = _role

_DANGER_WORDS = ("🗑", "✖", "xóa", "⏹", "🛑", "dừng hẳn")
_WARNING_WORDS = ("khôi phục", "tạm dừng", "⏸", "↩")
_SAVE_WORDS = ("💾", "lưu", "bắt đầu", "▶", "✔ xong", "🚀")
_NEUTRAL_WORDS = ("không lưu", "bỏ chọn", "hủy")      # chứa từ khóa trên nhưng là nút phụ


def classify(text, fg_color=None):
    """Vai trò của nút theo chữ + màu code đặt; None = giữ màu riêng (ngoài bảng / trong suốt / cặp màu tự đặt)"""
    if isinstance(fg_color, (tuple, list)):
        return None
    fg = fg_color.upper() if isinstance(fg_color, str) else None
    if fg == "TRANSPARENT" or (fg and fg not in _COLOR_ROLE):
        return None
    t = str(text or "").lower()
    if any(w in t for w in _NEUTRAL_WORDS):
        return "secondary"
    if any(w in t for w in _DANGER_WORDS):
        return "danger"
    if any(w in t for w in _WARNING_WORDS):
        return "warning"
    if any(w in t for w in _SAVE_WORDS):
        return "save"
    return _COLOR_ROLE.get(fg, "secondary") if fg else "secondary"


def role_colors(role: str, big: bool = False) -> dict:
    return (BIG_SOLID.get(role) if big else None) or ROLES[role]


# ==================== ICON TRÊN NÚT ====================
# Ảnh PNG MỘT MÀU (bộ Tabler Icons, bản Outline) trong assets\icon\. Tool TÔ LẠI icon theo màu chữ của nút (trắng trên
# nút xanh / xanh lá / cam, xanh trên nút trắng, đỏ trên nút Xóa) và theo chế độ sáng / tối -> 1 file dùng cho mọi nút.
# Nút bắt đầu bằng ký tự ở cột 1 -> ký tự được thay bằng icon. Không có file -> giữ ký tự cũ.
# (các ký tự đầu nút, các tên file chấp nhận - lấy file đầu tiên có trong thư mục)
ICON_RULES = (
    (("✎", "✏"), ("edit.png",)),
    (("＋", "➕", "+"), ("add.png", "plus.png")),
    (("📥",), ("import.png", "file-import.png", "download.png")),
    (("📤",), ("export.png", "file-export.png", "upload.png")),
    (("📜", "🕘"), ("history.png",)),
    (("🗑",), ("delete.png", "trash.png")),
    (("💾",), ("save.png", "device-floppy.png")),
    (("▶", "🚀"), ("play.png", "player-play.png")),
    (("⏸",), ("pause.png", "player-pause.png")),
    (("⏹", "🛑"), ("stop.png", "player-stop.png")),
    (("🔍",), ("search.png", "seach.png")),
    (("⚙",), ("setting.png", "settings.png")),
    (("👁",), ("view.png", "eye.png")),
    (("↩",), ("restore.png", "arrow-back-up.png")),
    (("📂", "📁"), ("folder.png",)),
    (("🧪",), ("test.png", "flask.png")),
    (("✔", "✓"), ("check.png",)),
    (("✖",), ("close.png", "x.png")),
    (("❓",), ("help.png", "help-circle.png")),
    (("↑",), ("up.png", "arrow-up.png")),
    (("↓",), ("down.png", "arrow-down.png")),
)
_ICON_CACHE = {}


def _icon_dir():
    return find_resource(os.path.join("assets", "icon"), os.path.join("assets", "icons"))


def _hex_rgb(color: str):
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else (31, 108, 181)


def _tint(pil, color: str):
    """Tô icon 1 màu: giữ hình (độ trong suốt), thay màu. Ảnh không có nền trong suốt -> lấy hình theo độ đậm của nét"""
    from PIL import Image, ImageOps
    alpha = pil.getchannel("A")
    if alpha.getextrema() == (255, 255):
        alpha = ImageOps.invert(pil.convert("L"))
    out = Image.new("RGBA", pil.size, _hex_rgb(color) + (255,))
    out.putalpha(alpha)
    return out


def _load_icon(files: tuple, size: int, colors):
    """CTkImage của icon đã tô theo màu (sáng, tối); không có file -> None"""
    light, dark = colors if isinstance(colors, (tuple, list)) else (colors, colors)
    key = (files, size, light, dark)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    img = None
    try:
        base = _icon_dir()
        path = next((os.path.join(base, f) for f in files if os.path.exists(os.path.join(base, f))), None)
        if path:
            from PIL import Image
            pil = Image.open(path).convert("RGBA")
            img = ctk.CTkImage(light_image=_tint(pil, light), dark_image=_tint(pil, dark), size=(size, size))
    except Exception:
        img = None
    _ICON_CACHE[key] = img
    return img


def _icon_for(text: str, height: int, colors):
    """(ảnh icon, chữ còn lại sau khi bỏ ký tự đầu) theo chữ trên nút; không khớp / thiếu file -> (None, chữ cũ)"""
    t = str(text or "")
    stripped = t.lstrip()
    for symbols, files in ICON_RULES:
        sym = next((s for s in symbols if stripped.startswith(s)), None)
        if sym is None:
            continue
        size = 14 if height <= 24 else (18 if height >= 36 else 16)
        img = _load_icon(files, size, colors)
        if img is None:
            return None, t
        return img, stripped[len(sym):].strip()
    return None, t


class PPCButton(_BaseButton):
    """CTkButton có vai trò (role) -> màu nền / viền / chữ / bo góc thống nhất cả tool, đổi theo chế độ sáng / tối"""

    def __init__(self, master=None, *args, role: str = None, **kwargs):
        role = role if role in ROLES else classify(kwargs.get("text", ""), kwargs.get("fg_color"))
        self._ppc_role = role
        if role:
            c = role_colors(role, (kwargs.get("height") or 28) >= 36)
            kwargs.update(fg_color=c["fg"], hover_color=c["hover"], border_color=c["border"], text_color=c["text"])
            kwargs["border_width"] = kwargs.get("border_width") or 1
            kwargs.setdefault("text_color_disabled", DISABLED_TEXT)
            kwargs.setdefault("corner_radius", 6)
        else:
            kwargs = translate(kwargs)
        self._ppc_text = kwargs.get("text", "")         # chữ gốc (còn ký tự đầu) để đổi icon khi đổi vai trò / chữ
        if role and "image" not in kwargs:
            img, text = _icon_for(self._ppc_text, kwargs.get("height") or 28, kwargs["text_color"])
            if img is not None:
                kwargs.update(image=img, text=text, compound="left")
        super().__init__(master, *args, **kwargs)

    def _with_icon(self, kwargs: dict, text_color) -> dict:
        """Gắn / tô lại icon theo chữ gốc + màu chữ mới"""
        if self._ppc_role:
            img, text = _icon_for(self._ppc_text, self.cget("height") or 28, text_color)
            if img is not None:
                kwargs.update(image=img, text=text, compound="left")
            else:
                if "text" in kwargs:
                    kwargs["text"] = self._ppc_text
                # Chữ mới không có icon (vd '✔ Đã copy' -> '📋 Sao chép'): bỏ icon cũ, không để icon thừa cạnh ký tự
                try:
                    if self.cget("image") is not None:
                        kwargs["image"] = None
                except Exception:
                    pass
        return kwargs

    def configure(self, require_redraw=False, **kwargs):
        # Code cũ đổi màu nền lúc chạy (vd nút 'Đã chọn N file' -> xanh lá): đổi luôn chữ / viền / hover theo vai trò
        # tương ứng để chữ không bị chìm (vd chữ xanh trên nền xanh lá)
        fg = kwargs.get("fg_color")
        retint = False
        if isinstance(fg, str) and "text_color" not in kwargs:
            role = _COLOR_ROLE.get(fg.upper())
            if role:
                c = role_colors(role, (self.cget("height") or 28) >= 36)
                kwargs.update(fg_color=c["fg"], hover_color=c["hover"], border_color=c["border"], text_color=c["text"])
                self._ppc_role = role
                retint = True
        if "text" in kwargs:            # đổi chữ lúc chạy (vd '⏸ TẠM DỪNG' <-> '▶ TIẾP TỤC') -> đổi icon theo
            self._ppc_text = kwargs["text"]
            retint = True
        if retint and "image" not in kwargs:
            kwargs = self._with_icon(kwargs, kwargs.get("text_color") or self.cget("text_color"))
        return super().configure(require_redraw, **translate(kwargs))

    def set_role(self, role: str):
        """Đổi vai trò lúc đang chạy (vd nút Tạm dừng <-> Tiếp tục)"""
        if role not in ROLES:
            return
        self._ppc_role = role
        c = role_colors(role, (self.cget("height") or 28) >= 36)
        super().configure(**self._with_icon(dict(fg_color=c["fg"], hover_color=c["hover"], border_color=c["border"],
                                                 text_color=c["text"]), c["text"]))


def separator(parent, height=24, padx=6):
    """Vạch mảnh dọc ngăn các nhóm nút trên cùng 1 hàng (pack side='left')"""
    sep = ctk.CTkFrame(parent, width=1, height=height, fg_color=GRID_LINE, corner_radius=0)
    sep.pack(side="left", padx=padx)
    return sep


# ==================== CỠ CHỮ (thu phóng giao diện) ====================
SCALE_KEY = "ui_scale"          # config.json: hệ số phóng (1.0 = 100%)
SCALES = {"90%": 0.9, "100%": 1.0, "110%": 1.1, "125%": 1.25, "140%": 1.4, "160%": 1.6}
_SCALE = 1.0


def current_scale() -> float:
    return _SCALE


def scale_label(value: float = None) -> str:
    value = _SCALE if value is None else value
    return min(SCALES, key=lambda k: abs(SCALES[k] - value))


def fsize(size: int) -> int:
    """Cỡ chữ cho widget tkinter thuần (tooltip, cửa sổ Hướng dẫn) theo hệ số phóng hiện tại"""
    return max(8, int(round(size * _SCALE)))


def set_scale(value: float, save: bool = True):
    """Phóng to / thu nhỏ chữ + nút + ô nhập của mọi widget CustomTkinter, áp dụng ngay"""
    global _SCALE
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 1.0
    _SCALE = min(max(value, 0.8), 2.0)
    ctk.set_widget_scaling(_SCALE)
    if save:
        try:
            update_config({SCALE_KEY: _SCALE})
        except Exception:
            pass


# ==================== CHẾ ĐỘ SÁNG / TỐI ====================
def current_mode() -> str:
    return _MODE


def set_mode(mode: str, save: bool = True):
    """Chuyển sáng / tối: widget CustomTkinter đổi ngay; widget tkinter thuần dùng màu mới khi tạo lại (mở lại cửa sổ)"""
    global _MODE
    _MODE = "dark" if mode == "dark" else "light"
    ctk.set_appearance_mode("Dark" if _MODE == "dark" else "Light")
    if save:
        try:
            update_config({THEME_KEY: _MODE})
        except Exception:
            pass


# ==================== NÚT PHÓNG TO CHO CỬA SỔ PHỤ ====================
def _enable_maximize(win):
    """Windows: cửa sổ phụ gọi transient(cửa sổ cha) (để luôn nằm trên cửa sổ chính) bị MẤT nút phóng to / thu nhỏ trên thanh
    tiêu đề. Bật lại 2 style WS_MAXIMIZEBOX | WS_MINIMIZEBOX của cửa sổ (vẫn giữ quan hệ cha - con, vẫn nằm trên cửa sổ cha).
    Chạy trễ 250 ms để cửa sổ đã được tạo xong; lỗi gì cũng bỏ qua (chỉ mất nút phóng to, không ảnh hưởng chức năng)."""
    import sys
    if sys.platform != "win32":
        return

    def apply():
        try:
            if not win.winfo_exists() or win.overrideredirect():
                return                      # đã đóng, hoặc là cửa sổ không viền (tooltip...)
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            style = user32.GetWindowLongW(hwnd, -16)                    # GWL_STYLE
            new = style | 0x00010000 | 0x00020000                       # WS_MAXIMIZEBOX | WS_MINIMIZEBOX
            if new != style:
                user32.SetWindowLongW(hwnd, -16, new)
                # SWP_NOSIZE | NOMOVE | NOZORDER | NOACTIVATE | FRAMECHANGED: vẽ lại khung để nút hiện ra
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
        except Exception:
            pass
    try:
        win.after(250, apply)
    except Exception:
        pass


# ==================== CÀI ĐẶT ====================
_installed = False


def install():
    """Bật chế độ đã lưu (mặc định sáng) + lớp đổi màu cho mọi widget + nút theo vai trò. Gọi 1 lần trước khi dựng
    giao diện"""
    global _installed
    if _installed:
        return
    _installed = True
    try:
        cfg = read_config()
    except Exception:
        cfg = {}
    set_mode(str(cfg.get(THEME_KEY) or "light"), save=False)
    set_scale(cfg.get(SCALE_KEY) or 1.0, save=False)
    ctk.CTkButton = PPCButton
    for name in ("CTkLabel", "CTkEntry", "CTkTextbox", "CTkComboBox", "CTkCheckBox", "CTkSwitch", "CTkRadioButton",
                 "CTkOptionMenu", "CTkProgressBar", "CTkSlider", "CTkSegmentedButton", "CTkTabview", "CTkToplevel"):
        if hasattr(ctk, name):
            setattr(ctk, name, _themed(getattr(ctk, name)))
    ctk.CTkFrame = _themed(ctk.CTkFrame, card_border=True)
    ctk.CTkScrollableFrame = _themed(ctk.CTkScrollableFrame, card_border=True)
    # Widget tkinter thuần (bảng kéo thả Xếp lịch, khung Giải lao 2.2, tooltip, cửa sổ Hướng dẫn, ô nhật ký...)
    for cls in (tkinter.Frame, tkinter.Label, tkinter.Canvas, tkinter.Toplevel, tkinter.Listbox, tkinter.Text):
        _patch_tk_class(cls)
    _patch_text_tags()
    # Mọi cửa sổ phụ gọi win.transient(cha) tự có lại nút phóng to / thu nhỏ (xem _enable_maximize)
    _orig_wm_transient = tkinter.Wm.wm_transient

    def _wm_transient(self, master=None):
        result = _orig_wm_transient(self, master)
        if master is not None:              # transient() không đối số chỉ là đọc cửa sổ cha
            _enable_maximize(self)
        return result
    tkinter.Wm.wm_transient = _wm_transient
    tkinter.Wm.transient = _wm_transient
