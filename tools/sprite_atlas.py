"""Dựng sprite game cho nhân vật linh vật PPC Web (tháp anh hùng) từ sprite sheet nền trong suốt (vd Marvel vs. Capcom 2
tải ở spriters-resource.com). Làm mẫu: Iron Man (web/static/heroes_img/sprites/ironman.png + bảng SPRITES trong heroes.js).

Bước 1 – tách khung, xuất trang ảnh có đánh số để chọn:
    python tools/sprite_atlas.py list "<sheet.png>" <thư mục làm việc>
    -> <thư mục>/boxes.json + page_0.png, page_1.png... (mỗi khung 1 ô, số thứ tự góc trái)

Bước 2 – ghép các khung đã chọn thành atlas + in dòng khai báo cho SPRITES:
    python tools/sprite_atlas.py build "<sheet.png>" <thư mục làm việc> <id> "<json động tác>" [--flip dash,punch] [--v 1]
    json động tác: {"idle":[..], "walk":[..], "dash":[..], "up":[..], "jump":[..], "punch":[..], "shoot":[..], "hurt":[..], "down":[..]}
    (số = số thứ tự khung ở bước 1; 'idle' bắt buộc, động tác thiếu thì engine dùng idle)
    -> web/static/heroes_img/sprites/<id>.png + <thư mục>/preview_<id>.png (mỗi động tác 1 hàng, căn theo mốc chân)
    Mỗi khung được làm sạch: chỉ giữ cụm hình chính, xóa mảnh khung bên cạnh / lửa / tia bay tách rời.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "web" / "static" / "heroes_img" / "sprites"
MIN_PIXELS = 400        # cụm nhỏ hơn = chữ / mảnh vụn trong sheet, bỏ
ANIMS = ("idle", "walk", "dash", "up", "jump", "punch", "shoot", "hurt", "down")


def _load(sheet):
    """sheet nền màu đặc (vd xanh lá, xanh mòng két của sheet Sega / custom) -> màu ở góc trái trên coi là nền, xóa"""
    a = np.array(Image.open(sheet).convert("RGBA"))
    if a[0, 0, 3] == 255:
        a[(a[:, :, :3] == a[0, 0, :3]).all(axis=2)] = 0
    im = Image.fromarray(a)
    return im, a


def cmd_list(sheet, work):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    im, a = _load(sheet)
    mask = a[:, :, 3] > 0
    lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=3), structure=np.ones((3, 3)))
    boxes = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        ys, xs = sl
        if (mask[sl] & (lab[sl] == i)).sum() < MIN_PIXELS:
            continue
        boxes.append([xs.start, ys.start, xs.stop, ys.stop])
    # thứ tự đọc: theo hàng (sai lệch đỉnh < 40px coi là cùng hàng) rồi trái -> phải
    boxes.sort(key=lambda b: (b[1] // 40, b[0]))
    (work / "boxes.json").write_text(json.dumps(boxes), encoding="utf-8")
    cell, cols, per_page = 150, 10, 60
    for p in range(0, len(boxes), per_page):
        chunk = boxes[p:p + per_page]
        rows = (len(chunk) + cols - 1) // cols
        page = Image.new("RGBA", (cols * cell, rows * cell), (30, 41, 59, 255))
        d = ImageDraw.Draw(page)
        for k, b in enumerate(chunk):
            fr = im.crop(b)
            s = min(1.0, (cell - 18) / max(fr.width, fr.height))
            fr = fr.resize((max(1, int(fr.width * s)), max(1, int(fr.height * s))), Image.NEAREST)
            x, y = (k % cols) * cell, (k // cols) * cell
            page.alpha_composite(fr, (x + (cell - fr.width) // 2, y + cell - 4 - fr.height))
            d.rectangle([x, y, x + cell - 1, y + cell - 1], outline=(71, 85, 105, 255))
            d.text((x + 3, y + 2), str(p + k), fill=(250, 204, 21, 255))
        page.save(work / f"page_{p // per_page}.png")
    print(f"{len(boxes)} khung -> {work} (boxes.json, page_0..{(len(boxes) - 1) // per_page}.png)")


def _clean(fr):
    """giữ cụm hình chính (nhiều điểm ảnh nhất, nối nhau trong 3px), xóa mảnh tách rời"""
    a = np.array(fr)
    mask = a[:, :, 3] > 0
    lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=3), structure=np.ones((3, 3)))
    if n > 1:
        keep = int(np.argmax(ndimage.sum(mask, lab, range(1, n + 1)))) + 1
        a[mask & (lab != keep)] = 0
    return Image.fromarray(a)


def _anchor(fr):
    """mốc chân (ax, ay) + đỉnh đầu: bỏ điểm ảnh hiệu ứng sáng (lửa trắng, tia xanh) rồi lấy đáy thân, giữa thân"""
    a = np.array(fr).astype(int)
    solid = a[:, :, 3] > 0
    effect = (a[:, :, :3].min(axis=2) > 190) | ((a[:, :, 2] > 150) & (a[:, :, 1] > 150) & (a[:, :, 0] < 120))
    body = solid & ~effect
    if not body.any():
        body = solid
    ys, xs = np.nonzero(body)
    bottom = int(ys.max())
    feet = xs[ys >= bottom - 6]
    return round(float((feet.min() + feet.max()) / 2), 1), float(bottom), int(ys.min())


def cmd_build(sheet, work, hid, anims_json, flip="", v="1"):
    work = Path(work)
    im, _a = _load(sheet)
    boxes = json.loads((work / "boxes.json").read_text(encoding="utf-8"))
    anims = json.loads(anims_json)
    if "idle" not in anims:
        sys.exit("Thiếu động tác 'idle'.")
    crops, meta, x, height = [], {}, 0, 0
    for name, idx in anims.items():
        if name not in ANIMS:
            sys.exit(f"Động tác '{name}' không hợp lệ – dùng: {', '.join(ANIMS)}")
        meta[name] = []
        for i in idx:
            fr = _clean(im.crop(boxes[i]))
            bb = fr.getbbox()
            fr = fr.crop(bb) if bb else fr
            ax, ay, top = _anchor(fr)
            crops.append((x, fr))
            meta[name].append([x, fr.width, fr.height, ax, ay, top])
            x += fr.width + 2
            height = max(height, fr.height)
    atlas = Image.new("RGBA", (x, height))
    for px, fr in crops:
        atlas.paste(fr, (px, 0))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    atlas.save(OUT_DIR / f"{hid}.png", optimize=True)
    idle = meta["idle"][0]
    body_h = idle[4] - idle[5]
    # xem thử: mỗi động tác 1 hàng, căn theo mốc chân (đường kẻ = mặt đất)
    rows, cw, ch = list(meta.items()), 170, 230
    pv = Image.new("RGBA", (cw * max(len(v_) for _, v_ in rows) + 90, ch * len(rows)), (30, 41, 59, 255))
    d = ImageDraw.Draw(pv)
    for r, (name, frs) in enumerate(rows):
        base = r * ch + ch - 20
        d.text((4, r * ch + 4), name, fill=(250, 204, 21, 255))
        d.line([(90, base), (pv.width, base)], fill=(100, 116, 139, 255))
        for k, (fx, w, h, ax, ay, _t) in enumerate(frs):
            pv.alpha_composite(atlas.crop((fx, 0, fx + w, h)), (int(90 + k * cw + cw / 2 - ax), int(base - ay)))
            d.text((90 + k * cw + 4, r * ch + 4), str(anims[name][k]), fill=(148, 163, 184, 255))
    pv.save(work / f"preview_{hid}.png")
    flips = [f for f in flip.split(",") if f]
    js = ", ".join(f"{n}: [" + ", ".join(f"[{fx},{w},{h},{ax:g},{ay:g}]" for fx, w, h, ax, ay, _t in frs) + "]"
                   for n, frs in meta.items())
    print(f"atlas {atlas.size} -> {OUT_DIR / (hid + '.png')} · preview -> {work / ('preview_' + hid + '.png')}")
    print("Dòng thêm vào SPRITES trong web/static/heroes.js (sửa 'shoot' = các id chiêu bắn của nhân vật):")
    print(f"    {hid}: {{ v: {v}, bodyH: {body_h:g}, shoot: [], flip: {json.dumps(flips)}, anims: {{ {js} }} }},")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")      # cửa sổ lệnh Windows (cp1252) không in được tiếng Việt
    args = sys.argv[1:]
    opts = {}
    for key in ("--flip", "--v"):
        if key in args:
            i = args.index(key)
            opts[key[2:]] = args[i + 1]
            del args[i:i + 2]
    if args[:1] == ["list"] and len(args) == 3:
        cmd_list(args[1], args[2])
    elif args[:1] == ["build"] and len(args) == 5:
        cmd_build(args[1], args[2], args[3], args[4], **opts)
    else:
        sys.exit(__doc__)
