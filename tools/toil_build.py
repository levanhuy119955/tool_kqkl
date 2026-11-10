"""Cậu bé đẩy đá – nét vẽ hoạt hình đen trắng (viền đen dày, thân trắng, đội mũ). Ghi home.html + style.css + demo."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent / "web"


def _pt(p):
    return f"{p[0]:.1f} {p[1]:.1f}"


def _along(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _fat(a, b, w, cls=""):
    """đoạn 'béo' có viền: nét đen dày rồi nét trắng mảnh hơn đè lên"""
    d = f'M{_pt(a)} L{_pt(b)}'
    return (f'<path class="ol {cls}" d="{d}" style="stroke-width:{w + 3.2}"/>'
            f'<path class="fl {cls}" d="{d}" style="stroke-width:{w}"/>')


# đầu vẽ trong khung riêng, gốc = tâm đầu, mặt nhìn sang phải (nhìn trái thì lật)
HEAD = ('<circle class="skin" r="8"/>'
        '<path class="cap" d="M-7.9 -1.2 A8 8 0 0 1 7.6 -2.8 Z"/><path class="brim" d="M5.6 -2.9 L12.4 -1.6"/>'
        '<circle class="capdot" cx="-.6" cy="-8" r="1"/>'
        '<path class="ink" d="M1.6 -.4 L4.6 .7 M7.6 .4 L5.6 1"/>'                       # lông mày nhíu
        '<circle class="dot" cx="3.4" cy="2.2" r="1"/><circle class="dot" cx="6.8" cy="2" r=".9"/>'
        '<rect class="teeth" x="2.4" y="4.2" width="4.8" height="2.4" rx=".8"/><path class="ink thin" d="M4.8 4.2 V6.6"/>'
        '<path class="ink thin" d="M-5.6 1.8 q-1.6 1.2 0 2.8"/>'                         # tai
        '<path class="toil-sweat" d="M8.6 -1 q-1.4 2.2 0 2.9 q1.4 -.7 0 -2.9 Z"/>'
        '<path class="ink thin toil-effort" d="M10.4 -6 l2 -1.6 M11.4 -3.4 l2.4 -.4"/>')


LEG_CSS = []          # keyframes sinh ra cho từng tư thế (chân cong kiểu ống cao su)


def _leg_frames(idx, hip, knee, foot, face):
    """Bàn chân đi vòng: miết đất từ trước ra sau (60% nhịp) rồi nhấc cong về trước. Chân = đường cong bậc 2 hông -> bàn
    chân, điểm uốn đẩy về phía mặt, cong nhiều khi chân thu ngắn. Sinh 2 bộ keyframes: đường chân + chiếc giày"""
    import math
    L = math.dist(hip, knee) + math.dist(knee, foot)
    x0, x1, g = foot[0] + 3.4, foot[0] - 4.2, foot[1]
    legs, shoes = [], []
    n = 16
    for k in range(n + 1):
        t = k / n
        if t <= .6:
            fx, fy = x0 + (x1 - x0) * (t / .6), g
        else:
            u = (t - .6) / .4
            e = u * u * (3 - 2 * u)                       # nhanh dần rồi chậm dần
            fx, fy = x1 + (x0 - x1) * e, g - 3.4 * math.sin(math.pi * u)
        mx, my = (hip[0] + fx) / 2, (hip[1] + fy) / 2
        dx, dy = fx - hip[0], fy - hip[1]
        D = math.hypot(dx, dy)
        bend = math.sqrt(max(0.0, (L / 2) ** 2 - (D / 2) ** 2)) * 1.7 + .8
        px, py = -dy / D, dx / D
        if px * face < 0:
            px, py = -px, -py
        cx, cy = mx + px * bend, my + py * bend
        legs.append(f'{t * 100:.2f}% {{ d: path("M{hip[0]} {hip[1]} Q{cx:.2f} {cy:.2f} {fx:.2f} {fy:.2f}"); }}')
        shoes.append(f'{t * 100:.2f}% {{ d: path("M{fx - .6 * face:.2f} {fy:.2f} L{fx + 1.9 * face:.2f} {fy + .1:.2f}"); }}')
    LEG_CSS.append(f"@keyframes toil-lg-{idx} {{ {' '.join(legs)} }} @keyframes toil-sh-{idx} {{ {' '.join(shoes)} }}")
    first = legs[0].split('"')[1]
    return first, shoes[0].split('"')[1]


def boy(hip, knee, foot, neck, elbow_f, hand_f, elbow_b, hand_b, head, face, tilt, delay, idx=0):
    import math
    d_leg, d_shoe = _leg_frames(idx, hip, knee, foot, face)
    leg = (f'<path class="limb toil-legc" style="animation-name:toil-lg-{idx}" d="{d_leg}"/>'
           f'<path class="shoe toil-legc" style="animation-name:toil-sh-{idx}" d="{d_shoe}"/>')
    shoulder = _along(hip, neck, .82)

    def arm(cls, elbow, hand):
        return (f'<g class="{cls}"><path class="limb" d="M{_pt(shoulder)} Q{_pt(elbow)} {_pt(hand)}"/>'
                f'{_fat(shoulder, _along(shoulder, elbow, .32), 2.6)}'
                f'<circle class="hand" cx="{hand[0]}" cy="{hand[1]}" r="2"/></g>')

    ang = math.degrees(math.atan2(neck[1] - hip[1], neck[0] - hip[0]))
    ln = math.hypot(neck[0] - hip[0], neck[1] - hip[1])
    mid = _along(hip, neck, .5)
    shirt = (f'<ellipse class="shirt" cx="{mid[0]:.1f}" cy="{mid[1]:.1f}" rx="{ln / 2 + 2.6:.1f}" ry="4.8" '
             f'transform="rotate({ang:.0f} {mid[0]:.1f} {mid[1]:.1f})"/>')
    shorts = (f'<ellipse class="shorts" cx="{hip[0]}" cy="{hip[1]}" rx="4.6" ry="4" '
              f'transform="rotate({ang:.0f} {hip[0]} {hip[1]})"/>')
    fold = _along(hip, neck, .6)
    dust = (foot[0] - 3 * face, foot[1] - .4)
    return (f'<g class="toil-pose" style="animation-delay:calc(var(--el, 0) * -1s - {delay}s)">'
            f'<g class="toil-dust"><circle cx="{dust[0]:.1f}" cy="{dust[1]:.1f}" r="1.8"/>'
            f'<circle cx="{dust[0] - 3.2 * face:.1f}" cy="{dust[1] - 1.2:.1f}" r="1.2"/></g>'
            f'<g class="toil-leg-b">{leg}</g>'
            + arm("toil-arm-b", elbow_b, hand_b) +
            f'<g>{leg}</g>'
            f'<g class="toil-body">{shorts}{shirt}'
            f'<path class="ink thin" d="M{_pt(fold)} l{1.6 * face:.1f} 1.4"/>'
            f'<g transform="translate({head[0]} {head[1]}) rotate({tilt * face}) scale({face * .94} .94)">{HEAD}</g></g>'
            + arm("toil-arm", elbow_f, hand_f) + '</g>')


POSES = "".join((
    # 1. hai tay đẩy, người chúi tới
    boy((25, 29), (20.5, 33.6), (15.5, 39), (32, 21.5), (38, 25.5), (48, 23.5), (37, 28.4), (48.6, 28.6),
        (37.5, 14), 1, 8, 0, 0),
    # 2. quay lưng tựa đá, mặt nhìn trái, chân đạp lùi
    boy((39, 31), (33.5, 34), (28, 39.2), (45, 22), (41, 26.4), (48.4, 27.6), (42.4, 25), (48.2, 24.4),
        (43, 14.6), -1, -6, 20, 1),
    # 3. hạ thấp người, tì vai
    boy((24, 32), (19, 35.4), (13, 39.2), (34, 26), (40, 29.6), (49, 31), (38, 19.4), (50.4, 15.2),
        (40, 21.4), 1, 16, 10, 2),
))

ACTOR = f'''<span class="toil-actor"><span class="toil-lurch">
          <svg viewBox="0 0 84 42" width="72" height="36">
            <ellipse class="toil-shadow" cx="64" cy="40.7" rx="15" ry="1.6"/><ellipse class="toil-shadow" cx="28" cy="40.7" rx="10" ry="1.2"/>
            {POSES}
            <circle class="toil-stone" cx="64" cy="24" r="16"/>
            <g class="toil-roll"><path d="M56 14.5 l4.5 5.5 -2.4 5 M70 27 l-3.4 4.6 M66 11 l1.2 5 M72 16 l3 1.2 M57.5 30 l3 2"/></g>
            <path class="toil-shine" d="M53.5 18 A11.5 11.5 0 0 1 60 12"/>
          </svg>
        </span>'''

PYRAMID = ('<svg class="toil-pyramid" viewBox="0 0 34 22"><path class="p" d="M2 21 L17 3 L32 21 Z"/>'
           '<path class="b" d="M7.5 14.4 H26.5 M11.8 9.2 H22.2 M12 14.4 V21 M22 14.4 V21 M17 9.2 V14.4"/></svg>')

CSS = r'''
/* ===== Đang chạy: cậu bé đẩy đá xây kim tự tháp (11/11) – nét hoạt hình đen trắng =====
   Mỗi lượt 1 làn đường trong khoảng trống giữa tên task và 'Mở log'. Đi hết làn mất 48 giây rồi đi lại từ đầu;
   --el = số giây đã chạy (server) -> tải lại trang vẫn đứng đúng chỗ cũ. Trạng thái khác chạy = đứng lại + nói 1 câu. */
.ov-run { grid-template-columns: 12px minmax(0, max-content) minmax(0, 1fr) auto; }
.ov-run-toil { position: relative; height: 40px; margin: -6px 0; min-width: 0; container-type: inline-size; overflow: hidden; }
.toil-ground { position: absolute; left: 0; right: 0; bottom: 3px; height: 2px;
  background: repeating-linear-gradient(90deg, rgba(160, 160, 160, .55) 0 7px, transparent 7px 12px); }
.toil-pyramid { position: absolute; right: 2px; bottom: 4px; width: 32px; height: 21px; }
.toil-pyramid .p { fill: #f4f4f4; stroke: #111; stroke-width: 1.4; stroke-linejoin: round; }
.toil-pyramid .b { fill: none; stroke: #111; stroke-width: .8; }
.toil-actor { position: absolute; left: 0; bottom: 2px; width: 72px; height: 36px; will-change: transform;
  animation: toil-trek 48s linear infinite; animation-delay: calc(var(--el, 0) * -1s); }
.toil-lurch { display: block; will-change: transform; animation: toil-lurch 1.4s cubic-bezier(.45, 0, .55, 1) infinite; }
.toil-actor svg { display: block; overflow: visible; }
/* viền trắng kiểu sticker: nét đen vẫn rõ trên nền tối */
.toil-pose, .toil-stone { filter: drop-shadow(0 0 .5px #fff) drop-shadow(0 0 .5px #fff); }
/* nét vẽ: viền đen + thân trắng */
.toil-actor path, .toil-actor rect { stroke-linecap: round; stroke-linejoin: round; }
.toil-actor .ol { fill: none; stroke: #111; }
.toil-actor .fl { fill: none; stroke: #fff; }
.toil-actor .limb { fill: none; stroke: #111; stroke-width: 2.2; }
.toil-actor .shirt { fill: #fff; stroke: #111; stroke-width: 1.5; }
.toil-actor .shorts { fill: #333; stroke: #111; stroke-width: 1.3; }
.toil-actor .hand { fill: #fff; stroke: #111; stroke-width: 1.3; }
.toil-actor .shoe { fill: #111; }
.toil-actor .skin { fill: #fff; stroke: #111; stroke-width: 1.6; }
.toil-actor .cap { fill: #2a2a2a; stroke: #111; stroke-width: 1.2; }
.toil-actor .brim { fill: none; stroke: #111; stroke-width: 2.4; }
.toil-actor .capdot { fill: #111; }
.toil-actor .ink { fill: none; stroke: #111; stroke-width: 1.2; }
.toil-actor .ink.thin { stroke-width: .8; }
.toil-actor .dot { fill: #111; }
.toil-actor .teeth { fill: #fff; stroke: #111; stroke-width: .9; }
.toil-shadow { fill: #000; opacity: .3; }
/* 3 tư thế (2 tay / quay lưng / tì vai) thay nhau mỗi 10 giây, lệch theo --el để các dòng khác nhau */
.toil-pose { opacity: 0; animation: toil-pose 30s ease-in-out infinite; }
@keyframes toil-pose { 0%, 31% { opacity: 1; } 34.3%, 97% { opacity: 0; } 100% { opacity: 1; } }
/* chuyển động: 1 nhịp bước = 1,4 giây */
.toil-legc { animation-duration: 1.4s; animation-timing-function: linear; animation-iteration-count: infinite; }
.toil-leg-b .toil-legc { animation-delay: -.7s; }
.toil-leg-b .limb { stroke: #444; }
.toil-body, .toil-arm, .toil-arm-b { animation: toil-heave .7s ease-in-out infinite; }
.toil-sweat { fill: #fff; stroke: #111; stroke-width: .8; opacity: 0; animation: toil-sweat 2.3s ease-in infinite; }
.toil-effort { animation: toil-effort .7s steps(2) infinite; }
.toil-stone { fill: #d6d6d6; stroke: #111; stroke-width: 1.6; }
.toil-roll { transform-box: view-box; transform-origin: 64px 24px; animation: toil-roll 15s linear infinite; }
.toil-roll path { fill: none; stroke: #111; stroke-width: 1.1; stroke-linecap: round; }
.toil-shine { fill: none; stroke: #fff; stroke-width: 2; stroke-linecap: round; opacity: .8; }
.toil-dust circle { fill: none; stroke: #9a9a9a; stroke-width: .8; transform-box: fill-box; transform-origin: center;
  animation: toil-dust 1.4s ease-out infinite; }
.toil-dust circle + circle { animation-delay: -.7s; }
.toil-say { position: absolute; left: 26px; top: -4px; padding: 0 5px; border-radius: 6px; font-size: 10px; line-height: 14px;
  white-space: nowrap; color: #111; background: #fff; box-shadow: 0 0 0 1.3px #111; opacity: 0; }
.toil-say::after { content: "hự!"; }
.ov-run.st-running .toil-say { animation: toil-grunt 7s ease-out infinite; }

@keyframes toil-trek {
  0% { transform: translateX(0); opacity: 0; }
  4%, 94% { opacity: 1; }
  100% { transform: translateX(calc(100cqw - 110px)); opacity: 0; }
}
@keyframes toil-lurch { 0%, 100% { transform: translateX(0); } 50% { transform: translateX(1.6px); } }
@keyframes toil-heave { 0%, 100% { transform: translate(0, 0); } 50% { transform: translate(.4px, .7px); } }
@keyframes toil-roll { to { transform: rotate(360deg); } }
@keyframes toil-sweat { 0%, 30% { opacity: 0; transform: translate(0, 0); } 40% { opacity: 1; } 100% { opacity: 0; transform: translate(2px, 12px); } }
@keyframes toil-effort { 0% { opacity: 1; } 100% { opacity: .15; } }
@keyframes toil-dust { 0% { opacity: .9; transform: scale(.4); } 100% { opacity: 0; transform: translate(-6px, -2px) scale(1.8); } }
@keyframes toil-grunt { 0%, 80%, 100% { opacity: 0; transform: translateY(2px); } 84%, 92% { opacity: 1; transform: translateY(0); } }

/* Gió thổi ngược (phải -> trái): vệt gió cong + hạt cát. Lệch nhịp từng vệt để không đều tăm tắp */
.toil-wind { position: absolute; inset: 0; pointer-events: none; }
.toil-wind i { position: absolute; right: -50px; width: 42px; height: 6px; border-top: 1.4px solid rgba(190, 190, 190, .55);
  border-radius: 50% 50% 0 0; will-change: transform; animation: toil-wind 3.4s linear infinite; }
.toil-wind i:nth-child(1) { top: 9px; animation-delay: -.4s; }
.toil-wind i:nth-child(2) { top: 20px; width: 30px; animation-duration: 2.7s; animation-delay: -1.6s; }
.toil-wind i:nth-child(3) { top: 30px; width: 54px; animation-duration: 3.9s; animation-delay: -2.5s; }
.toil-wind i:nth-child(4) { top: 15px; width: 24px; animation-duration: 3.1s; animation-delay: -3s; }
.toil-wind b { position: absolute; right: -6px; width: 2px; height: 2px; border-radius: 50%; background: rgba(200, 200, 200, .75);
  will-change: transform; animation: toil-sand 2.6s linear infinite; }
.toil-wind b:nth-of-type(1) { bottom: 8px; animation-delay: -.3s; }
.toil-wind b:nth-of-type(2) { bottom: 14px; animation-duration: 2.2s; animation-delay: -1.2s; }
.toil-wind b:nth-of-type(3) { bottom: 6px; animation-duration: 3s; animation-delay: -2s; }
@keyframes toil-wind {
  0% { transform: translateX(0) scaleX(.6); opacity: 0; }
  12% { opacity: 1; }
  50% { transform: translateX(calc(-50cqw - 25px)) translateY(-2px) scaleX(1); }
  88% { opacity: 1; }
  100% { transform: translateX(calc(-100cqw - 50px)) translateY(1px) scaleX(.7); opacity: 0; }
}
@keyframes toil-sand {
  0% { transform: translate(0, 0); opacity: 0; }
  10% { opacity: 1; }
  30% { transform: translate(calc(-30cqw), -5px); }
  60% { transform: translate(calc(-60cqw), 1px); }
  100% { transform: translate(calc(-100cqw - 10px), -3px); opacity: 0; }
}

/* Không chạy: đứng lại (dừng mọi chuyển động) và nói theo trạng thái */
.ov-run:not(.st-running):not(.st-stopping) .ov-run-toil *,
.ov-run:not(.st-running):not(.st-stopping) .toil-actor { animation-play-state: paused; }
.ov-run:not(.st-running):not(.st-stopping) .toil-say { opacity: 1; }
.ov-run.st-queued .toil-actor { animation: none; }   /* chưa chạy: đứng sẵn ở vạch xuất phát */
.ov-run.st-queued .toil-pose { animation-delay: 0s !important; }
.ov-run.st-paused .toil-say::after { content: "nghỉ tí… 😮‍💨"; }
.ov-run.st-queued .toil-say::after { content: "chờ tới lượt…"; }
.ov-run.st-waiting_input .toil-say::after { content: "cần bạn nhập! 🔔"; }
.ov-run.st-stopping .toil-say { opacity: 1; animation: none; }
.ov-run.st-stopping .toil-say::after { content: "thả tay…"; }
/* Nghi treo: đá quá nặng – đứng một chỗ, gồng run bần bật, chân đạp trượt */
.ov-run.st-hung .toil-lurch { animation: toil-strain .16s linear infinite; animation-play-state: running; }
.ov-run.st-hung .toil-legc { animation-duration: .45s; animation-play-state: running; }
.ov-run.st-hung .toil-say::after { content: "kẹt rồi!!"; }
.ov-run:not(.st-running):not(.st-stopping):not(.st-hung) .toil-wind { display: none; }
.ov-run.st-hung .toil-wind * { animation-play-state: running; animation-duration: 1.6s; }
@keyframes toil-strain { 0%, 100% { transform: translateX(0); } 50% { transform: translateX(.8px); } }

@container (max-width: 130px) { .toil-actor, .toil-pyramid { display: none; } }
@media (max-width: 640px) { .ov-run { grid-template-columns: 12px minmax(0, 1fr) auto; } .ov-run-toil { display: none; } }
@media (prefers-reduced-motion: reduce) { .ov-run-toil *, .toil-actor { animation: none !important; } .toil-pose:first-of-type { opacity: 1; } }
'''

home = ROOT / "templates" / "home.html"
s = home.read_text(encoding="utf-8")
a, b = s.index('<span class="toil-actor">'), s.index('<span class="toil-say"></span>')
s = s[:a] + ACTOR + s[b:]
s = re.sub(r'<svg class="toil-pyramid".*?</svg>', PYRAMID, s, count=1, flags=re.S)
if 'toil-wind' not in s:
    WIND_HTML = '<span class="toil-ground"></span>' + chr(10) + '        <span class="toil-wind"><i></i><i></i><i></i><i></i><b></b><b></b><b></b></span>'
    s = s.replace('<span class="toil-ground"></span>', WIND_HTML, 1)
home.write_text(s, encoding="utf-8")

css = ROOT / "static" / "style.css"
c = css.read_text(encoding="utf-8")
c = c[:c.index("/* ===== Đang chạy: cậu bé đẩy đá")].rstrip() + "\n" + CSS + "/* chân cong: keyframes sinh tự động */" + chr(10) + chr(10).join(LEG_CSS) + chr(10)
css.write_text(c, encoding="utf-8")

toil = s[s.index('<span class="ov-run-toil"'):s.index('<span class="ov-run-go">')]
demo = ROOT / "static" / "_toil_demo.html"
if demo.exists():      # trang demo tạm (nếu có) cập nhật theo
    d = demo.read_text(encoding="utf-8")
    d = re.sub(r'<div class="ov-run st-running" style="display:block.*?(?=</main>)', "", d, flags=re.S)
    d = re.sub(r'<span class="ov-run-toil".*?(?=<span class="ov-run-go">)',
               lambda m: toil.replace("{{ run.elapsed_s|default(0) }}", re.search(r"--el: (\d+)", m.group(0)).group(1)), d, flags=re.S)
    big = '<div class="ov-run st-running" style="display:block;margin-top:24px;zoom:3.2;width:230px">{}</div>'

    demo.write_text(d, encoding="utf-8")
    print("ok")
