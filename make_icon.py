"""
Chuyển ảnh PNG (logo) thành file .ico nhiều kích thước cho exe / cửa sổ tool.
Dùng khi build (build.ps1) và khi chạy từ code mà mới chỉ có assets\\app.png.
    python make_icon.py assets\\app.png assets\\app.ico
"""
import sys
from PIL import Image

# Đủ cỡ để sắc nét ở taskbar (16-32), Explorer (48-64) và Desktop / màn hình độ phân giải cao (128-256)
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _resize(img, size: int):
    """
    Phóng to ảnh nhỏ (vd logo 16x16) theo kiểu giữ ô vuông pixel (NEAREST) -> sắc nét, không nhòe.
    Thu nhỏ ảnh lớn thì làm mượt (LANCZOS). Đúng cỡ gốc -> giữ nguyên.
    """
    src = img.size[0]
    if size == src:
        return img.copy()
    if size > src:
        # Phóng theo bội số nguyên rồi mới chỉnh về đúng cỡ -> các ô pixel đều nhau
        factor = max(1, size // src)
        big = img.resize((src * factor, src * factor), Image.NEAREST)
        return big if big.size[0] == size else big.resize((size, size), Image.NEAREST)
    return img.resize((size, size), Image.LANCZOS)


def png_to_ico(src: str, dst: str):
    img = Image.open(src).convert("RGBA")
    w, h = img.size
    if w != h:
        # Ảnh không vuông: đặt vào giữa nền trong suốt hình vuông (biểu tượng không bị méo)
        side = max(w, h)
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(img, ((side - w) // 2, (side - h) // 2))
        img = canvas
    # Tự dựng ảnh cho TỪNG cỡ (Pillow tự thu nhỏ sẽ làm nhòe logo pixel)
    frames = [_resize(img, s[0]) for s in ICO_SIZES]
    largest = frames[-1]
    largest.save(dst, format="ICO", sizes=ICO_SIZES, append_images=frames[:-1])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Cách dùng: python make_icon.py <ảnh.png> <biểu_tượng.ico>")
        sys.exit(2)
    png_to_ico(sys.argv[1], sys.argv[2])
    print(f"Đã tạo {sys.argv[2]}")
