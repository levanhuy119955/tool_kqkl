/* Cua PPC Web – linh vật thứ 2, chạy SONG SONG với nhện, chỉ làm màu: KHÔNG ảnh hưởng luồng chạy hay số liệu task.
   Bật/tắt bằng nút hang cua cạnh tổ nhện (lưu theo tài khoản trên trình duyệt này), chọn kiểu trong menu tài khoản.
   Kiểu: Ngân hà + Cua Đồng hồ (bộ máy lộ bánh răng) 4 bộ màu. Dựng từ demo static/_mock/crab_demo.html.
   app.js báo sự kiện qua window.ppcCrab (cùng bộ với ppcSpider): tap(nút) · watch(khung log) · running(true/false) ·
   result(dòng, ô đếm, kind) · finish(kind) · bell().
   Lúc rảnh: rình kẹp phù du, bấm càng, múa ngang, thổi bong bóng, ghé soi thẻ lỗi; chọc thì giật mình (3 lần = nổi giận
   rượt con trỏ); để yên lâu thì vùi cát ngủ. */
(() => {
  const burrowBtn = document.querySelector('[data-crab-burrow]');
  if (!burrowBtn || !window.CanvasRenderingContext2D) return;
  const canvas = document.createElement('canvas');
  canvas.className = 'spider-canvas crab-canvas';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.append(canvas);
  const c = canvas.getContext('2d');
  const KEY = 'ppc-crab:' + (document.body.dataset.userAcc || '');
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { saved = {}; }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ on, style })); } catch (e) { /* chế độ riêng tư */ } };
  const STYLES = ['cosmic', 'brass', 'rose', 'rainbow', 'blue'];
  let on = saved.on === true, style = STYLES.includes(saved.style) ? saved.style : 'cosmic';

  // ---------- canvas ----------
  let W = 0, H = 0, DPR = 1;
  function resize() {
    DPR = Math.min(2, window.devicePixelRatio || 1);
    W = innerWidth; H = innerHeight;
    canvas.width = W * DPR; canvas.height = H * DPR;
  }
  resize();
  addEventListener('resize', () => { resize(); wakeLoop(); });

  // ---------- toán ----------
  const TAU = Math.PI * 2, S = 0.95;
  const v = (x, y) => ({ x, y });
  const add = (a, b) => v(a.x + b.x, a.y + b.y), sub = (a, b) => v(a.x - b.x, a.y - b.y), mul = (a, k) => v(a.x * k, a.y * k);
  const len = a => Math.hypot(a.x, a.y), dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const lerp = (a, b, t) => v(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t);
  const rot = (d, a) => v(d.x * Math.cos(a) - d.y * Math.sin(a), d.x * Math.sin(a) + d.y * Math.cos(a));
  const norm = a => mul(a, 1 / (len(a) || 1));
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const wrap = a => { while (a > Math.PI) a -= TAU; while (a < -Math.PI) a += TAU; return a; };
  const ease = t => t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const pick = a => a[Math.floor(Math.random() * a.length)];
  const isDark = () => {
    const t = document.documentElement.dataset.theme;
    return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  };
  const COL = { idle: [56, 189, 248], run: [167, 139, 250], ok: [34, 197, 94], err: [239, 68, 68], chk: [245, 158, 11], sleep: [100, 116, 139] };
  const COL2 = { idle: [167, 139, 250], run: [236, 72, 153], ok: [34, 211, 238], err: [249, 115, 22], chk: [250, 204, 21], sleep: [71, 85, 105] };
  const rgba = (k, a) => `rgba(${k[0] | 0},${k[1] | 0},${k[2] | 0},${a})`;
  const WHITE = [255, 255, 255];

  // ---------- vẽ cơ bản ----------
  function poly(pts) { c.beginPath(); c.moveTo(pts[0].x, pts[0].y); for (let i = 1; i < pts.length; i++) c.lineTo(pts[i].x, pts[i].y); c.closePath(); }
  function shard(p0, p1, w0, w1) { const d = sub(p1, p0), L = len(d) || 1, n = v(-d.y / L, d.x / L); poly([add(p0, mul(n, w0)), add(p1, mul(n, w1)), sub(p1, mul(n, w1)), sub(p0, mul(n, w0))]); }
  function line(...pts) { c.beginPath(); c.moveTo(pts[0].x, pts[0].y); for (const p of pts.slice(1)) c.lineTo(p.x, p.y); c.stroke(); }
  function ell(x, y, rx, ry, a = 0) { c.beginPath(); c.ellipse(x, y, Math.max(.01, rx), Math.max(.01, ry), a, 0, TAU); }
  function dot(p, rad) { c.beginPath(); c.arc(p.x, p.y, Math.max(.01, rad), 0, TAU); c.fill(); }
  function glow(col, b) { c.shadowColor = col; c.shadowBlur = b * 1.6 * DPR; }
  function noGlow() { c.shadowBlur = 0; }
  function sparkle(p, s, col) {
    if (s <= 0) return;
    c.fillStyle = col; c.beginPath();
    c.moveTo(p.x, p.y - s); c.quadraticCurveTo(p.x, p.y, p.x + s, p.y); c.quadraticCurveTo(p.x, p.y, p.x, p.y + s);
    c.quadraticCurveTo(p.x, p.y, p.x - s, p.y); c.quadraticCurveTo(p.x, p.y, p.x, p.y - s); c.fill();
  }
  // ngón càng: cong về phía nb
  function finger(b, d, nb, L, w) {
    const n = v(-d.y, d.x), tip = add(add(b, mul(d, L)), mul(nb, L * .22)), ctl = add(add(b, mul(d, L * .6)), mul(nb, L * .16));
    c.beginPath(); c.moveTo(b.x + n.x * w, b.y + n.y * w);
    c.quadraticCurveTo(ctl.x + n.x * w * .8, ctl.y + n.y * w * .8, tip.x, tip.y);
    c.quadraticCurveTo(ctl.x - n.x * w * .8, ctl.y - n.y * w * .8, b.x - n.x * w, b.y - n.y * w); c.closePath();
  }
  // viền mai cua (toạ độ thân: x = phía trước, y = sang phải)
  function caraPath() {
    c.beginPath(); c.moveTo(5.6, 0);
    c.bezierCurveTo(5.8, 3.5, 4.2, 7.2, 1.2, 8.6); c.bezierCurveTo(-1.5, 8.9, -4.6, 6.2, -5.8, 3.0);
    c.bezierCurveTo(-6.6, 1.2, -6.6, -1.2, -5.8, -3.0); c.bezierCurveTo(-4.6, -6.2, -1.5, -8.9, 1.2, -8.6);
    c.bezierCurveTo(4.2, -7.2, 5.8, -3.5, 5.6, 0); c.closePath();
  }

  // ---------- bộ màu Cua Đồng hồ: mỗi màu kim loại = [sáng, gốc, tối] ----------
  const GOLD = ['#fff3b0', '#e0b13a', '#7d5a10'], COPPER = ['#ffd0a8', '#c8743a', '#6b3212'], STEEL = ['#f8fafc', '#a3afbf', '#3f4a5a'],
    ROSE = ['#ffe4dc', '#e7a091', '#8a4a3e'], BLUED = ['#c7dcff', '#2f5fd0', '#0f2a6b'], TEAL = ['#b5f5e0', '#14b8a6', '#0f4f4a'],
    PURPLE = ['#ecdcff', '#9b5cf6', '#3b1a78'], MAGENTA = ['#fdd5ec', '#e0479e', '#6b1043'];
  const PALS = {
    brass: { rim: GOLD, leg: GOLD, gears: [GOLD, COPPER, STEEL, COPPER, GOLD], plate: '#26180c', plate2: '#4a2f14', screw: BLUED },
    rose: { rim: ROSE, leg: ROSE, gears: [ROSE, GOLD, STEEL, GOLD, ROSE], plate: '#2b141c', plate2: '#5a2433', screw: BLUED },
    rainbow: { rim: STEEL, leg: STEEL, gears: [BLUED, PURPLE, TEAL, MAGENTA, GOLD], plate: '#0f1424', plate2: '#24304a', screw: MAGENTA },
    blue: { rim: STEEL, leg: STEEL, gears: [STEEL, BLUED, STEEL, BLUED, STEEL], plate: '#0b1530', plate2: '#1d3366', screw: BLUED },
  };
  // bộ máy trong mai (toạ độ thân); w = tỉ lệ tốc độ để các bánh ăn khớp
  const GEARS = [
    { x: -2.4, y: 3.2, r: 3.6, w: 1, holes: 5 },
    { x: -2.89, y: -2.36, r: 2.6, w: -3.6 / 2.6, holes: 4 },
    { x: .83, y: -3.71, r: 1.8, w: 3.6 / 1.8, holes: 3 },
    { x: 2.3, y: 4.03, r: 1.7, w: -3.6 / 1.7, holes: 3 },
  ];
  // bánh răng: viền răng + ô khoét giữa các nan (evenodd)
  function gearPath(x, y, r, n, a, holes) {
    const ri = r * .8, tw = Math.PI / n;
    c.beginPath();
    for (let i = 0; i < n; i++) {
      const a0 = a + i * 2 * tw;
      const pts = [[ri, a0 - tw * .55], [r, a0 - tw * .3], [r, a0 + tw * .3], [ri, a0 + tw * .55]];
      pts.forEach(([rr, aa], j) => { const px = x + Math.cos(aa) * rr, py = y + Math.sin(aa) * rr; i === 0 && j === 0 ? c.moveTo(px, py) : c.lineTo(px, py); });
    }
    c.closePath();
    if (holes) {
      const ro = r * .64, rh = r * .3, step = TAU / holes, w = r * .11, dO = w / ro, dI = w / rh;
      for (let k = 0; k < holes; k++) {
        const b = a + k * step;
        c.moveTo(x + Math.cos(b + dO) * ro, y + Math.sin(b + dO) * ro);
        c.arc(x, y, ro, b + dO, b + step - dO); c.arc(x, y, rh, b + step - dI, b + dI, true); c.closePath();
      }
    }
  }
  function drawGear(x, y, r, a, C3, holes, jewel) {
    gearPath(x, y, r, Math.max(7, Math.round(r * 4.2)), a, holes);
    const g = c.createLinearGradient(x - r, y - r, x + r, y + r);
    g.addColorStop(0, C3[0]); g.addColorStop(.5, C3[1]); g.addColorStop(1, C3[2]);
    c.fillStyle = g; c.fill('evenodd');
    c.strokeStyle = C3[2]; c.lineWidth = Math.min(.22, r * .07); c.stroke();
    c.fillStyle = C3[2]; dot(v(x, y), r * .24);
    if (jewel) { glow(rgba(jewel, 1), 3); c.fillStyle = rgba(jewel, 1); dot(v(x, y), r * .14); noGlow(); c.fillStyle = 'rgba(255,255,255,.85)'; dot(v(x - r * .05, y - r * .05), r * .05); }
    else { c.fillStyle = C3[0]; dot(v(x, y), r * .1); }
  }
  function screw(p, r, C3, a) {
    c.fillStyle = C3[1]; dot(p, r); c.strokeStyle = C3[2]; c.lineWidth = r * .35;
    line(add(p, v(Math.cos(a) * r * .7, Math.sin(a) * r * .7)), sub(p, v(Math.cos(a) * r * .7, Math.sin(a) * r * .7)));
  }
  function material(cr) {
    if (cr.style === 'clock') { const L = cr.pal.leg; return { fill: L[1], light: L[0], dark: L[2], tip: '#64748b', stroke: L[2], lw: .25 }; }
    return { fill: '#1e1b4b', light: '#a78bfa', dark: '#0b0726', tip: rgba(cr.col2, 1), stroke: rgba(cr.col, .8), lw: .35, glow: rgba(cr.col, .7) };
  }
  function seg(p0, p1, w0, w1, M) {
    c.fillStyle = M.fill; dot(p0, w0 * .95);
    shard(p0, p1, w0, w1); c.fill();
    if (M.glow) glow(M.glow, 3);
    c.strokeStyle = M.stroke; c.lineWidth = M.lw; c.stroke(); noGlow();
    if (!M.glow) {
      const d = sub(p1, p0), L = len(d) || 1, n = v(-d.y / L, d.x / L);
      c.save(); c.globalAlpha *= .55; c.strokeStyle = M.light; c.lineWidth = Math.min(w0, w1) * .4;
      line(add(lerp(p0, p1, .15), mul(n, w0 * .35)), add(lerp(p0, p1, .8), mul(n, w1 * .35))); c.restore();
    }
  }

  // ---------- trang web ----------
  const burrowPoint = () => { const r = burrowBtn.getBoundingClientRect(); return v(r.left + r.width / 2, r.top + r.height / 2 + 1); };
  let area = null, running = false;
  const areaRect = () => {
    if (!area || !area.isConnected) return null;
    const r = area.getBoundingClientRect();
    return r.width > 60 && r.height > 60 && r.bottom > 0 && r.top < H ? r : null;
  };
  const visible = el => { if (!el || !el.isConnected) return null; const r = el.getBoundingClientRect(); return r.width && r.bottom > 0 && r.top < H ? r : null; };
  const topEdge = () => { const t = document.querySelector('.topbar'); return t ? Math.max(0, t.getBoundingClientRect().bottom) : 0; };
  const pulse = el => { if (!el || !el.isConnected) return; el.classList.remove('spider-pulse'); void el.offsetWidth; el.classList.add('spider-pulse'); };
  const mouse = { p: v(-999, -999) };
  let lastAct = performance.now();

  // ---------- con cua ----------
  const LEG_ATT = [[2.7, 6.0], [1.0, 6.8], [-0.8, 6.8], [-2.5, 6.0]];
  const LEG_ANG = [58, 82, 104, 126].map(d => d * Math.PI / 180);
  const LEG_R = [13, 14.2, 14, 12.5];

  class Crab {
    constructor() {
      this.setStyle(style);
      this.p = burrowPoint(); this.bp = this.p; this.vel = v(0, 0); this.h = Math.PI / 2; this.t = 0;
      this.col = COL.sleep.slice(); this.col2 = COL2.sleep.slice();
      this.claw = [{ raise: 0, open: .15 }, { raise: 0, open: .15 }];
      this.eye = 1; this.tuck = 1; this.sink = 0; this.hide = 1; this.dance = 0; this.shake = 0;
      this.gearA = 0; this.gw = 0; this.keyA = 0; this.tick = 0;
      this.jobs = []; this.job = null; this.carry = null; this.fx = []; this.mode = 'burrow';
      this.goal = null; this.pause = 1; this.funT = rnd(15, 25);
      this.pokes = []; this.angry = 0; this.startle = 0; this.plank = null; this.look = null;
      this.blink = rnd(2, 5); this.zT = 0;
      this.stars = Array.from({ length: 34 }, () => ({ x: rnd(-6, 5.6), y: rnd(-8.6, 8.6), s: rnd(.15, .45), ph: rnd(0, TAU), sp: rnd(1.5, 5) }));
      this.legs = [];
      for (let i = 0; i < 4; i++) for (const side of [-1, 1]) this.legs.push({ i, side, R: LEG_R[i] * S, group: (i + (side > 0 ? 1 : 0)) % 2,
        foot: v(0, 0), from: v(0, 0), to: v(0, 0), t: 0, dur: .1, stepping: false, lift: 0, attach: v(0, 0), knee: v(0, 0) });
      this.resetLegs();
    }
    setStyle(s) { this.style = s === 'cosmic' ? 'cosmic' : 'clock'; this.pal = PALS[s] || PALS.brass; }
    resetLegs() { for (const l of this.legs) { l.foot = this.restOf(l).rest; l.stepping = false; } }
    fwd() { return v(Math.cos(this.h), Math.sin(this.h)); }
    right() { return v(-Math.sin(this.h), Math.cos(this.h)); }
    toW(x, y) { const f = this.fwd(), r = this.right(); return add(this.bp, add(mul(f, x * S), mul(r, y * S))); }
    toL(p) { const d = sub(p, this.bp), f = this.fwd(), r = this.right(); return v((d.x * f.x + d.y * f.y) / S, (d.x * r.x + d.y * r.y) / S); }
    restOf(l) {
      const [ax, ay] = LEG_ATT[l.i], f = this.fwd(), r = this.right();
      const attach = this.toW(ax, ay * l.side);
      const an = LEG_ANG[l.i], dir = add(mul(f, Math.cos(an)), mul(r, l.side * Math.sin(an)));
      return { attach, rest: add(attach, mul(dir, l.R * .8 * (1 - .5 * this.tuck))) };
    }
    clawGeo(i) {
      const s = i ? 1 : -1, cw = this.claw[i], R = cw.raise, O = cw.open, k = 1;
      const sh = v(4.2, 3.4 * s);
      const el = add(sh, mul(sub(lerp(v(6.2, 9 * s), v(8.2, 12.6 * s), R), sh), k));
      const wr = add(sh, mul(sub(lerp(v(10.2, 6.6 * s), v(14.2, 12.2 * s), R), sh), k));
      const dir = norm(lerp(v(.72, -.69 * s), v(.96, .28 * s), R));
      let nIn = v(-dir.y, dir.x); if (nIn.y * s > 0) nIn = mul(nIn, -1);
      const pc = add(wr, mul(dir, 2.3 * k)), rx = 3.6 * k, ry = 2.55 * k, fl = 3.6 * k;
      const fb = add(add(pc, mul(dir, rx * .72)), mul(nIn, ry * .42));
      const db = add(add(pc, mul(dir, rx * .6)), mul(nIn, -ry * .5));
      const sg = Math.sign(dir.x * (-nIn.y) - dir.y * (-nIn.x)) || 1;
      const dd = rot(dir, sg * O * .85);
      const tip = add(add(fb, mul(dir, fl)), mul(nIn, -fl * .22));
      return { s, k, sh, el, wr, dir, nIn, pc, rx, ry, fb, db, dd, fl, tip };
    }
    clawTipW(i) { const g = this.clawGeo(i), m = lerp(g.tip, add(g.db, mul(g.dd, g.fl)), .5); return this.toW(m.x, m.y); }

    // ----- di chuyển -----
    steer(t, maxSp, dt, arrive = 3) {
      this.steered = true;
      const d = sub(t, this.p), dd = len(d);
      const want = dd < arrive ? v(0, 0) : mul(d, Math.min(maxSp, dd * 5) / dd);
      this.vel = lerp(this.vel, want, Math.min(1, dt * 7));
      return dd < arrive;
    }
    face(a, dt) { const d = wrap(a - this.h); this.h += clamp(d, -7 * dt, 7 * dt); return Math.abs(d) < .1; }

    // ----- sự kiện -----
    poke(at) {
      const now = performance.now();
      this.pokes = this.pokes.filter(t => now - t < 2500); this.pokes.push(now);
      if (this.pokes.length >= 3) {
        this.pokes = []; this.angry = 3.2; this.dropJob(); this.jobs = this.jobs.filter(j => j.type === 'deliver');
        this.fx.push({ k: 'text', p: add(this.p, v(0, -22)), v: v(0, -14), t: 0, life: 1.2, txt: '💢', s: 12 });
      } else {
        this.startle = .7; this.vel = mul(norm(sub(this.p, at)), 220);
        this.fx.push({ k: 'text', p: add(this.p, v(0, -20)), v: v(0, -16), t: 0, life: .9, txt: '!', s: 13, col: COL.chk });
      }
    }
    dropJob() { this.job = null; this.carry = null; }

    // ----- hiệu ứng -----
    burst(kind) {
      const P = this.bp, fx = this.fx, col = COL[kind], col2 = COL2[kind], clock = this.style === 'clock';
      fx.push({ k: 'text', p: add(P, v(0, -22)), v: v(0, -14), t: 0, life: 1.3, txt: { ok: '✓', err: '✕', chk: '?' }[kind], s: 13, col });
      fx.push({ k: 'ring', p: P, t: 0, life: .9, s: 30, col });
      if (kind === 'err') {
        for (let i = 0; i < 6; i++) fx.push({ k: 'smoke', p: add(P, v(rnd(-6, 6), rnd(-4, 2))), v: v(rnd(-6, 6), rnd(-22, -10)), t: -i * .06, life: 1.2, s: rnd(2.5, 4) });
        if (clock) {
          fx.push({ k: 'spring', p: this.toW(-8, 0), t: 0, life: 1.4, C3: this.pal.rim });
          for (let i = 0; i < 8; i++) { const a = rnd(0, TAU), sp = rnd(40, 80); fx.push({ k: 'spark', p: P, v: v(Math.cos(a) * sp, Math.sin(a) * sp), t: 0, life: rnd(.3, .6), col: [255, 150, 60] }); }
        }
        return;
      }
      if (kind === 'chk') return;
      if (clock) {
        const G = this.pal.gears;
        for (let i = 0; i < 14; i++) fx.push({ k: 'gearp', p: add(P, v(rnd(-4, 4), rnd(-4, 2))), v: v(rnd(-50, 50), rnd(-110, -55)), t: -i * .03, life: 1.5, s: rnd(1.6, 2.8), spin: rnd(-12, 12), C3: G[i % G.length], grav: 1 });
        for (let i = 0; i < 6; i++) fx.push({ k: 'steam', p: this.toW(-9, rnd(-2, 2)), v: v(rnd(-8, 8), rnd(-24, -12)), t: -i * .1, life: 1.3, s: rnd(2, 3.2) });
      } else {
        for (let i = 0; i < 30; i++) { const a = i / 30 * TAU + rnd(-.1, .1), sp = rnd(40, 90); fx.push({ k: 'star', p: P, v: v(Math.cos(a) * sp, Math.sin(a) * sp), t: 0, life: rnd(.9, 1.5), s: rnd(.8, 1.6), col: Math.random() < .5 ? WHITE : col2 }); }
      }
    }
    bubble(p, s, t = 0) { this.fx.push({ k: 'bubble', p, v: v(rnd(-6, 6), rnd(-34, -18)), t, life: rnd(1.1, 1.8), s, ph: rnd(0, TAU) }); }
    sandSpray() { for (let i = 0; i < 16; i++) { const a = rnd(-Math.PI, 0), sp = rnd(25, 70); this.fx.push({ k: 'sand', p: add(this.bp, v(rnd(-6, 6), rnd(-3, 3))), v: v(Math.cos(a) * sp, Math.sin(a) * sp), t: 0, life: rnd(.5, .9), s: rnd(.7, 1.3) }); } }
    onStep(foot) {
      if (this.style === 'cosmic' && Math.random() < .5 && this.fx.length < 150) this.fx.push({ k: 'star', p: foot, v: v(rnd(-3, 3), rnd(-3, 3)), t: 0, life: rnd(.7, 1.3), s: rnd(.5, .9), col: Math.random() < .5 ? WHITE : this.col2 });
    }

    // ----- não -----
    think(dt, st) {
      const now = performance.now();
      if (!on) {   // về hang: bò về nút hang rồi chui xuống
        if (this.job || this.jobs.length) { this.dropJob(); this.jobs.length = 0; }
        this.angry = 0; this.plank = null; this.sink = Math.max(0, this.sink - dt * 3); st.col = 'sleep';
        if (this.mode !== 'burrow') {
          if (this.steer(burrowPoint(), 280, dt, 4)) {
            st.tuck = 1; this.hide = Math.min(1, this.hide + dt * 2.2);
            if (this.hide >= 1) this.mode = 'burrow';
          }
        } else { st.tuck = 1; this.vel = v(0, 0); this.p = burrowPoint(); this.steered = true; }
        return;
      }
      if (this.mode === 'burrow' || this.hide > 0) {   // chui lên từ hang
        if (this.mode === 'burrow') { this.mode = 'emerge'; this.p = this.bp = burrowPoint(); this.h = Math.PI / 2; this.resetLegs(); }
        st.tuck = this.hide; this.vel = v(0, 0); this.steered = true; st.eye = 1.2;
        this.hide -= dt * 1.8;
        if (this.hide <= 0) { this.hide = 0; this.mode = 'out'; this.sandSpray(); }
        return;
      }
      if (this.mode === 'sleep') {   // vùi cát, chỉ thò 2 mắt
        st.tuck = 1; st.eye = .3; st.col = 'sleep'; st.cl = [0, 0, 0, 0];
        this.sink = Math.min(1, this.sink + dt * .9);
        if ((this.zT -= dt) <= 0) { this.zT = 1.2; this.fx.push({ k: 'text', p: this.toW(7, 3), v: v(9, -14), t: 0, life: 1.8, txt: 'z', s: 8 + Math.random() * 3, col: [148, 163, 184] }); }
        if (running || this.jobs.length) this.mode = 'waking';
        return;
      }
      if (this.mode === 'waking') {
        st.tuck = this.sink; st.eye = 1.3;
        this.sink -= dt * 2.2;
        if (this.sink <= 0) { this.sink = 0; this.mode = 'out'; this.sandSpray(); }
        return;
      }
      if (this.angry > 0) {   // nổi giận: rượt con trỏ, bấm càng
        this.angry -= dt; const tgt = mouse.p.x > -500 ? mouse.p : this.p;
        this.steer(tgt, 260, dt, 14); this.look = tgt;
        const sn = .5 + .5 * Math.sin(this.t * 26);
        st.cl = [1, sn, 1, 1 - sn]; st.col = 'err'; st.eye = 1.35;
        if (dist(tgt, this.p) < 30 && Math.random() < dt * 8) this.fx.push({ k: 'click', p: this.clawTipW(Math.random() < .5 ? 0 : 1), t: 0, life: .25 });
        return;
      }
      if (!this.job && this.jobs.length) { this.job = this.jobs.shift(); this.job.t = 0; this.job.phase = 0; this.job.age = 0; }
      if (this.job) {
        this.job.age += dt;
        if (this.runJob(this.job, dt, st) || this.job.age > (this.job.limit || 9)) this.dropJob();
        return;
      }
      if (running && areaRect()) return this.work(dt, st);
      this.idle(dt, st, now);
    }
    work(dt, st) {
      const pr = areaRect(), T = this.t;
      st.col = 'run'; st.eye = 1.25;
      st.cl = [.35, .1 + .4 * Math.max(0, Math.sin(T * 7)), .35, .1 + .4 * Math.max(0, Math.sin(T * 7 + Math.PI))];
      const top = Math.max(pr.top, topEdge() + 20), bottom = Math.min(pr.bottom, H);
      this.look = v(pr.left + pr.width * (.5 + .4 * Math.sin(T * 1.3)), top + (bottom - top) * (.5 + .4 * Math.sin(T * .7)));
      if (this.pause > 0) { this.pause -= dt; return; }
      if (!this.goal || this.goal.kind !== 'work') this.goal = { kind: 'work', p: v(pr.left + 40 + Math.random() * Math.max(0, pr.width - 80), top + 20 + Math.random() * Math.max(0, bottom - top - 40)) };
      if (this.steer(this.goal.p, 80, dt, 5)) { this.goal = null; this.pause = rnd(.6, 1.8); }
    }
    idle(dt, st, now) {
      st.col = 'idle';
      if (now - lastAct > 45000) { this.mode = 'sleep'; this.zT = .4; this.goal = null; return; }
      if (dist(mouse.p, this.p) < 160) this.look = mouse.p;
      this.funT -= dt;
      if (this.funT <= 0) { this.funT = rnd(22, 40); this.funTime(); return; }
      if (this.pause > 0) { this.pause -= dt; return; }
      if (!this.goal || this.goal.kind !== 'wander') this.goal = { kind: 'wander', p: v(40 + Math.random() * (W - 80), topEdge() + 40 + Math.random() * Math.max(20, H - topEdge() - 80)) };
      if (this.steer(this.goal.p, 95, dt, 6)) { this.goal = null; this.pause = rnd(1.2, 4); }
    }
    funTime() {
      const cards = [...document.querySelectorAll('.attention-item, .result-card.state-err, .result-card.state-run')].filter(visible);
      if (cards.length && Math.random() < .3) {
        const el = pick(cards);
        this.jobs.push({ type: 'inspect', el, kind: el.matches('.tone-err, .state-err') ? 'err' : el.matches('.state-run') ? 'run' : 'chk' });
      } else this.jobs.push({ type: pick(['snap', 'bubbles', 'dance', 'hunt', 'hunt']), limit: 14 });
    }
    runJob(j, dt, st) {
      j.t += dt; const T = this.t;
      switch (j.type) {
        case 'tap': {   // bò tới dưới nút, giơ càng kẹp vào nút
          const r = visible(j.el); if (!r) return true;
          const cx = r.left + r.width / 2;
          if (j.phase === 0) { if (this.steer(v(cx - 4, r.bottom + 14), 320, dt, 4)) { j.phase = 1; j.t = 0; } return false; }
          st.cl[2] = .75; st.cl[3] = j.phase === 1 ? .85 : 0; st.eye = 1.3; this.look = v(cx, r.top);
          if (j.phase === 1) { if (this.face(-Math.PI / 2, dt) || j.t > .4) { j.phase = 2; j.t = 0; j.press && j.press(); j.press = null; } return false; }
          return j.t > .45;
        }
        case 'deliver': {   // kẹp hạt ở dấu ✓ đầu dòng log, bò ngang mang tới ô đếm
          const pr = areaRect();
          if (!pr || !visible(j.tile)) return true;
          st.col = this.carry ? j.kind : running ? 'run' : 'idle';
          if (j.phase === 0) {
            const mk = j.line.isConnected ? j.line.querySelector('.log-line-marker') : null;
            const mr = mk ? mk.getBoundingClientRect() : (j.line.isConnected ? j.line.getBoundingClientRect() : null);
            j.m = v(mr ? mr.left + mr.width / 2 : pr.left + 40, clamp(mr ? mr.top + mr.height / 2 : pr.bottom - 20, pr.top + 14, pr.bottom - 14));
            const x = clamp(j.m.x + 17, pr.left + 14, pr.right - 14);
            if (this.steer(v(x, j.m.y), 320, dt, 4) && this.face(Math.PI, dt)) { j.phase = 1; j.t = 0; }
            return false;
          }
          if (j.phase === 1) {
            st.eye = 1.3; this.look = j.m; st.cl[2] = .5; st.cl[3] = j.t < .22 ? .85 : .08;
            if (j.t >= .22 && !this.carry) this.carry = j.kind;
            if (j.t > .38) { j.phase = 2; j.t = 0; }
            return false;
          }
          const tr = j.tile.getBoundingClientRect(), tc = v(tr.left + tr.width / 2, tr.top + tr.height / 2);
          if (j.phase === 2) {
            st.cl[2] = .3; st.cl[3] = .05; this.look = tc;
            if (this.steer(v(tc.x - 4, tr.bottom + 16), 320, dt, 5) && this.face(-Math.PI / 2, dt)) { j.phase = 3; j.t = 0; }
            return false;
          }
          st.cl = [.9, .3, 1, j.t > .15 ? .7 : .05]; this.look = tc;
          if (j.t > .15 && this.carry) {
            const tile = j.tile;
            this.fx.push({ k: 'fly', a: this.clawTipW(1), b: tc, t: 0, life: .28, col: COL[j.kind], done: () => pulse(tile) });
            this.carry = null;
          }
          return j.t > .4;
        }
        case 'react': {
          if (!j.fired) { j.fired = true; this.burst(j.kind); }
          st.col = j.kind;
          if (j.kind === 'ok') { const o = .5 + .5 * Math.sin(T * 22); st.cl = [1, o, 1, 1 - o]; st.eye = 1.25; st.dance = 1; }
          else if (j.kind === 'err') { st.tuck = .6; st.eye = .3; st.cl = [0, 0, 0, 0]; if (j.t < .8) st.shake = 1; }
          else { st.cl = [.1, .2, .9, .35]; st.eye = 1.5; this.look = add(this.bp, v(Math.cos(T * 2.6) * 60, -40)); }
          return j.t > 1.9;
        }
        case 'bubbles': {
          st.col = j.kind || 'ok'; st.cl = [.25, .35, .25, .35]; st.eye = 1.1;
          if ((j.b = (j.b || 0) - dt) <= 0 && j.t < 2) { j.b = .09; this.bubble(this.toW(7, rnd(-1.5, 1.5)), rnd(1, 2.8)); }
          return j.t > 2.6;
        }
        case 'snap': {
          const a = (j.t % .36) < .18, b = ((j.t + .18) % .36) < .18;
          st.cl = [.65, a ? .85 : .02, .65, b ? .85 : .02];
          if ((j.c = (j.c || 0) - dt) <= 0) { j.c = .18; this.fx.push({ k: 'click', p: this.clawTipW(Math.floor(j.t / .18) % 2), t: 0, life: .22 }); }
          return j.t > 1.45;
        }
        case 'dance': {
          this.steered = true; this.vel = mul(this.right(), Math.cos(T * 5) * 70);
          const o = .5 + .5 * Math.sin(T * 12); st.cl = [1, o, 1, 1 - o]; st.eye = 1.2;
          return j.t > 2.6;
        }
        case 'hunt': {
          if (!this.plank && !j.got) { const left = Math.random() < .5; this.plank = { p: v(left ? -8 : W + 8, topEdge() + 60 + Math.random() * Math.max(40, H - topEdge() - 140)), ph: rnd(0, TAU), t0: T }; }
          if (j.got) { st.cl[2] = .7; st.cl[3] = 0; return j.t - j.got > .45; }
          const q = this.plank; this.look = q.p; st.eye = 1.3; st.cl[2] = .6; st.cl[3] = .75;
          this.steer(q.p, 210, dt, 1);
          if (dist(this.clawTipW(1), q.p) < 7 || dist(this.p, q.p) < 11) {
            j.got = j.t; this.plank = null;
            for (let i = 0; i < 9; i++) { const a = rnd(0, TAU), sp = rnd(20, 45); this.fx.push({ k: 'star', p: q.p, v: v(Math.cos(a) * sp, Math.sin(a) * sp), t: 0, life: .6, s: rnd(.8, 1.4), col: [110, 231, 183] }); }
          }
          if (j.t > 12) { this.plank = null; return true; }
          return false;
        }
        case 'inspect': {   // ghé thẻ cần chú ý ở Tổng quan, giơ càng chỉ vào rồi gõ cho thẻ nảy
          const r = visible(j.el); if (!r) return true;
          if (j.phase === 0) { if (this.steer(v(r.left + r.width / 2, Math.max(r.top + 16, topEdge() + 16)), 260, dt, 5)) { j.phase = 1; j.t = 0; } return false; }
          this.face(-Math.PI / 2, dt); st.cl[2] = .85; st.cl[3] = .4; st.eye = 1.45; st.col = j.kind;
          this.look = v(r.left + r.width / 2 + Math.sin(T * 3) * r.width * .3, r.top + r.height / 2);
          if (j.t > 1.6) { pulse(j.el); return true; }
          return false;
        }
      }
      return true;
    }

    update(dt) {
      this.t += dt; const T = this.t;
      this.steered = false; this.look = null;
      const st = { cl: [0, .15 + .08 * Math.sin(T * 2.2), 0, .15 + .08 * Math.sin(T * 2.2 + 1)], eye: 1, tuck: 0, col: 'idle', shake: 0, dance: 0 };
      this.think(dt, st);
      if (this.startle > 0) { this.startle -= dt; st.cl = [1, .7, 1, .7]; st.eye = 1.45; }
      if (!this.steered) this.vel = mul(this.vel, Math.max(0, 1 - dt * 8));
      const k1 = Math.min(1, dt * 10), k2 = Math.min(1, dt * 18);
      for (let i = 0; i < 2; i++) { this.claw[i].raise += (st.cl[i * 2] - this.claw[i].raise) * k1; this.claw[i].open += (st.cl[i * 2 + 1] - this.claw[i].open) * k2; }
      this.eye += (st.eye - this.eye) * k1; this.tuck += (st.tuck - this.tuck) * Math.min(1, dt * 7);
      this.dance += (st.dance - this.dance) * Math.min(1, dt * 6); this.shake = st.shake;
      const tc = COL[st.col] || COL.idle, tc2 = COL2[st.col] || COL2.idle;
      for (let i = 0; i < 3; i++) { this.col[i] += (tc[i] - this.col[i]) * Math.min(1, dt * 5); this.col2[i] += (tc2[i] - this.col2[i]) * Math.min(1, dt * 5); }
      // bộ máy đồng hồ: tốc độ quay theo trạng thái (lỗi = kẹt, kiểm tra = nhích từng tích tắc)
      const rk = this.job && this.job.type === 'react' ? this.job.kind : null;
      const asleep = this.mode === 'sleep' || this.mode === 'burrow' || !on;
      const gwT = asleep ? 0 : rk === 'ok' ? 14 : rk === 'err' || rk === 'chk' ? 0 : this.angry > 0 ? 9 : running ? 4 : 1.2 + len(this.vel) * .02;
      this.gw += (gwT - this.gw) * Math.min(1, dt * (rk === 'err' ? 20 : 3));
      this.gearA += this.gw * dt + (rk === 'chk' && (T % .5) < dt ? .35 : 0);
      this.keyA += this.gw * dt * 1.6;
      this.tick = rk === 'chk' ? 1 : 0;
      if (this.style === 'clock' && !asleep && (running || this.angry > 0) && Math.random() < dt * 2.5 && this.fx.length < 150)
        this.fx.push({ k: 'steam', p: this.toW(-9, rnd(-1, 1)), v: v(rnd(-6, 6), rnd(-18, -9)), t: 0, life: 1.1, s: rnd(1.4, 2.4) });
      // cua bò ngang: xoay thân cho hướng đi nằm ngang thân
      const spd = len(this.vel);
      if (spd > 12 && this.angry <= 0) {
        const a = Math.atan2(this.vel.y, this.vel.x), c1 = a - Math.PI / 2, c2 = a + Math.PI / 2;
        const want = Math.abs(wrap(c1 - this.h)) < Math.abs(wrap(c2 - this.h)) ? c1 : c2;
        this.h += clamp(wrap(want - this.h), -3 * dt, 3 * dt);
      } else if (this.angry > 0 && mouse.p.x > -500) this.face(Math.atan2(mouse.p.y - this.p.y, mouse.p.x - this.p.x), dt);
      this.p = add(this.p, mul(this.vel, dt));
      if (this.mode !== 'burrow' && this.mode !== 'emerge') this.p = v(clamp(this.p.x, 12, W - 12), clamp(this.p.y, 12, H - 12));
      let off = mul(this.right(), Math.sin(T * 13) * 2.4 * this.dance);
      if (this.shake) off = add(off, mul(this.right(), Math.sin(T * 48) * 1));
      this.bp = add(this.p, off);
      this.updateLegs(dt);
      if ((this.blink -= dt) < -.13) this.blink = rnd(2.5, 6);
      if (this.plank) {
        const q = this.plank, a = T - q.t0, inward = q.p.x < W / 2 ? 1 : -1;
        q.p = add(q.p, mul(v(inward * (a < 2 ? 60 : 12) + Math.cos(T * 1.4 + q.ph) * 40, Math.sin(T * 2.1 + q.ph) * 35), dt));
        q.p = v(clamp(q.p.x, -10, W + 10), clamp(q.p.y, topEdge() + 20, H - 20));
      }
      for (const q of this.fx) {
        q.t += dt; if (q.t < 0) continue;
        if (q.v) q.p = add(q.p, mul(q.v, dt));
        if (q.k === 'bubble') q.p.x += Math.sin(T * 5 + q.ph) * dt * 8;
        if (q.k === 'sand' || q.grav) q.v.y += 240 * dt;
        if (q.k === 'fly' && q.t >= q.life && q.done) { q.done(); q.done = null; }
      }
      this.fx = this.fx.filter(q => q.t < q.life);
    }
    ik(l) {
      const k = 1 - .4 * this.tuck, L1 = l.R * .52 * k, L2 = l.R * .6 * k;
      const d0 = sub(l.foot, l.attach), base = Math.atan2(d0.y, d0.x);
      const d = clamp(len(d0), Math.abs(L1 - L2) + .4, L1 + L2 - .25);
      const b = Math.acos(clamp((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1));
      const f = this.fwd(), pref = l.i < 2 ? 1 : -1;   // đầu gối chân trước hướng ra trước, chân sau hướng ra sau
      let best = null, bs = -1e9;
      for (const sg of [1, -1]) {
        const kn = add(l.attach, v(Math.cos(base + sg * b) * L1, Math.sin(base + sg * b) * L1));
        const sc = ((kn.x - l.attach.x) * f.x + (kn.y - l.attach.y) * f.y) * pref;
        if (sc > bs) { bs = sc; best = kn; }
      }
      l.knee = best;
    }
    updateLegs(dt) {
      const spd = len(this.vel), busy = [false, false];
      // chân đặt trước theo hướng đi, giới hạn để chạy nhanh không bị "dịch chân" giật
      const lead = l => { const m = mul(this.vel, .1), L = len(m), cap = .6 * l.R; return L > cap ? mul(m, cap / L) : m; };
      for (const l of this.legs) if (l.stepping) busy[l.group] = true;
      for (const l of this.legs) {
        const { attach, rest } = this.restOf(l); l.attach = attach;
        if (this.tuck > .3 || this.hide > 0) { l.foot = lerp(l.foot, rest, Math.min(1, dt * 10)); l.lift = 0; l.stepping = false; }
        else if (l.stepping) {
          l.to = add(rest, lead(l)); l.t += dt / l.dur;
          const t = Math.min(1, l.t); l.foot = lerp(l.from, l.to, ease(t)); l.lift = Math.sin(Math.PI * t);
          if (t >= 1) { l.stepping = false; l.lift = 0; this.onStep(l.foot); }
        } else {
          const want = add(rest, lead(l)), err = dist(l.foot, want), th = spd > 12 ? .3 * l.R : .13 * l.R;
          if (err > 2 * l.R) l.foot = want;
          else if (err > th && !busy[1 - l.group]) { l.stepping = true; l.t = 0; l.from = l.foot; l.to = want; l.dur = clamp(.11 - spd * .00015, .05, .11); busy[l.group] = true; }
        }
        this.ik(l);
      }
    }

    // ---------- vẽ ----------
    draw() {
      c.setTransform(DPR, 0, 0, DPR, 0, 0);
      c.clearRect(0, 0, W, H);
      c.lineCap = 'round'; c.lineJoin = 'round';
      this.drawFx(false);
      if (this.plank) this.drawPlank();
      if (!(this.mode === 'burrow' && this.hide >= 1)) {
        c.save();
        if (this.hide > 0) {
          const b = burrowPoint(), k = 1 - .65 * this.hide;
          c.globalAlpha = 1 - this.hide; c.translate(b.x, b.y); c.scale(k, k); c.translate(-b.x, -b.y);
        }
        this.drawCrab();
        c.restore();
        if (this.sink > 0) this.drawSand();
      }
      this.drawFx(true);
    }
    drawSand() {
      const s = ease(clamp(this.sink, 0, 1)), P = this.bp, dark = isDark();
      c.save(); c.globalAlpha = s;
      const g = c.createRadialGradient(P.x - 3, P.y - 3, 1, P.x, P.y, 15);
      g.addColorStop(0, dark ? 'rgba(138,118,80,.95)' : 'rgba(243,226,184,.95)'); g.addColorStop(.45, dark ? 'rgba(107,91,62,.9)' : 'rgba(225,200,143,.9)'); g.addColorStop(1, dark ? 'rgba(107,91,62,0)' : 'rgba(225,200,143,0)');
      c.fillStyle = g; ell(P.x, P.y, 18 * S, 15 * S, this.h); c.fill();
      c.fillStyle = dark ? 'rgba(255,240,200,.25)' : 'rgba(150,120,60,.35)';
      for (let i = 0; i < 9; i++) dot(add(P, v(Math.cos(i * 2.4) * (3 + i), Math.sin(i * 2.4) * (2 + i * .8))), .35);
      c.restore();
      if (s > .5) { c.save(); c.translate(P.x, P.y); c.rotate(this.h); c.scale(S, S); this.drawEyes(.3 + .1 * Math.sin(this.t * 1.3)); c.restore(); }
    }
    drawPlank() {
      const q = this.plank, a = .7 + .3 * Math.sin(this.t * 7);
      const g = c.createRadialGradient(q.p.x, q.p.y, 0, q.p.x, q.p.y, 7);
      g.addColorStop(0, `rgba(110,231,183,${.55 * a})`); g.addColorStop(1, 'rgba(110,231,183,0)');
      c.fillStyle = g; dot(q.p, 7);
      c.fillStyle = '#ecfdf5'; dot(q.p, 1.1);
      c.strokeStyle = 'rgba(110,231,183,.8)'; c.lineWidth = .4;
      for (let i = 0; i < 4; i++) { const an = i * 1.57 + this.t * 2; line(q.p, add(q.p, v(Math.cos(an) * 2.6, Math.sin(an) * 2.6))); }
    }
    drawCrab() {
      const M = material(this), bp = this.bp, dark = isDark();
      // bóng
      c.save(); c.globalAlpha *= dark ? .45 : .16; c.fillStyle = '#000'; c.strokeStyle = '#000'; c.lineWidth = 1.2 * S;
      const o = v(1.8 * S, 2.8 * S);
      ell(bp.x + o.x, bp.y + o.y, 9 * S, 7 * S, this.h); c.fill();
      for (const l of this.legs) line(add(l.attach, o), add(l.knee, mul(o, 1.4)), add(l.foot, mul(o, .3 + l.lift * 1.6)));
      c.restore();
      // quầng màu trạng thái
      const hg = c.createRadialGradient(bp.x, bp.y, 2, bp.x, bp.y, 20 * S);
      hg.addColorStop(0, rgba(this.col, dark ? .22 : .14)); hg.addColorStop(1, rgba(this.col, 0));
      c.fillStyle = hg; dot(bp, 20 * S);
      for (const l of this.legs) this.drawLeg(l, M);
      c.save(); c.translate(bp.x, bp.y); c.rotate(this.h); c.scale(S, S);
      for (let i = 0; i < 2; i++) this.drawClaw(this.clawGeo(i), M);
      BODY[this.style].call(this, M);
      this.drawEyes(this.eye);
      c.restore();
      if (this.carry) this.drawBead(this.clawTipW(1), COL[this.carry]);
    }
    drawBead(p, col) {
      glow(rgba(col, 1), 4); c.fillStyle = rgba(col, 1); dot(p, 2.4); noGlow();
      c.fillStyle = 'rgba(255,255,255,.85)'; dot(add(p, v(-.7, -.7)), .75);
    }
    drawLeg(l, M) {
      const w = S, foot = l.foot, clock = this.style === 'clock';
      seg(l.attach, l.knee, (clock ? .95 : 1.15) * w, (clock ? .8 : .95) * w, M);
      const mid = lerp(l.knee, foot, .62);
      seg(l.knee, mid, (clock ? .75 : .95) * w, .55 * w, M);
      seg(mid, foot, .55 * w, .12 * w, Object.assign({}, M, { fill: M.tip }));
      if (!clock) { sparkle(l.knee, .7 + .3 * Math.sin(this.t * 4 + l.i), 'rgba(255,255,255,.85)'); return; }
      // bánh răng nhỏ ở khớp gối, quay ngược chiều nhau hai bên
      const G = this.pal.gears;
      drawGear(l.knee.x, l.knee.y, 1.25 * w, this.gearA * 2.6 * l.side + l.i, G[(l.i + (l.side > 0 ? 1 : 0)) % G.length], 0, null);
      c.fillStyle = M.fill; dot(mid, .45 * w); c.fillStyle = M.dark; dot(mid, .2 * w);
    }
    drawClaw(g, M) {
      seg(g.sh, g.el, 1.45 * g.k, 1.3 * g.k, M); seg(g.el, g.wr, 1.3 * g.k, 1.5 * g.k, M);
      const glowy = this.style === 'cosmic';
      const fingerFill = (b, d) => {
        if (glowy) { c.fillStyle = M.fill; c.fill(); glow(M.tip, 4); c.strokeStyle = M.tip; c.lineWidth = .45; c.stroke(); noGlow(); return; }
        const gr = c.createLinearGradient(b.x, b.y, b.x + d.x * g.fl, b.y + d.y * g.fl);
        gr.addColorStop(0, '#e2e8f0'); gr.addColorStop(.6, '#94a3b8'); gr.addColorStop(1, '#334155');
        c.fillStyle = gr; c.fill(); c.strokeStyle = '#334155'; c.lineWidth = M.lw; c.stroke();
      };
      finger(g.db, g.dd, g.nIn, g.fl * 1.05, .85 * g.k); fingerFill(g.db, g.dd);
      finger(g.fb, g.dir, mul(g.nIn, -1), g.fl, .95 * g.k); fingerFill(g.fb, g.dir);
      const an = Math.atan2(g.dir.y, g.dir.x);
      if (glowy) {
        ell(g.pc.x, g.pc.y, g.rx, g.ry, an); c.fillStyle = M.fill; c.fill();
        c.save(); c.clip();
        const ng = c.createRadialGradient(g.pc.x, g.pc.y, 0, g.pc.x, g.pc.y, g.rx);
        ng.addColorStop(0, rgba(this.col2, .7)); ng.addColorStop(1, rgba(this.col, .1)); c.fillStyle = ng; c.fillRect(g.pc.x - 5, g.pc.y - 5, 10, 10);
        for (let i = 0; i < 4; i++) { c.fillStyle = `rgba(255,255,255,${.5 + .5 * Math.sin(this.t * 3 + i * 2)})`; dot(add(g.pc, v(Math.cos(i * 1.9) * 1.6, Math.sin(i * 1.9) * 1.1)), .25); }
        c.restore(); ell(g.pc.x, g.pc.y, g.rx, g.ry, an);
        glow(M.glow, 4); c.strokeStyle = M.stroke; c.lineWidth = .55; c.stroke(); noGlow();
        return;
      }
      // càng đồng hồ: vỏ kim loại + ô kính lộ bánh răng quay + ốc vít
      const pg = c.createRadialGradient(g.pc.x - g.nIn.x * .6 - 1, g.pc.y - g.nIn.y * .6 - 1, .3, g.pc.x, g.pc.y, g.rx * 1.1);
      pg.addColorStop(0, M.light); pg.addColorStop(.45, M.fill); pg.addColorStop(1, M.dark);
      ell(g.pc.x, g.pc.y, g.rx, g.ry, an); c.fillStyle = pg; c.fill(); c.strokeStyle = M.stroke; c.lineWidth = M.lw; c.stroke();
      const gc = sub(g.pc, mul(g.dir, g.rx * .12));
      c.fillStyle = this.pal.plate; dot(gc, g.ry * .72);
      drawGear(gc.x, gc.y, g.ry * .66, this.gearA * 3 * g.s, this.pal.gears[g.s > 0 ? 1 : 3], 3, this.col);
      c.strokeStyle = M.dark; c.lineWidth = .3; c.beginPath(); c.arc(gc.x, gc.y, g.ry * .74, 0, TAU); c.stroke();
      screw(add(g.pc, mul(g.dir, g.rx * .78)), .32, this.pal.screw, an + .6);
      screw(sub(g.pc, mul(g.dir, g.rx * .78)), .32, this.pal.screw, an - .4);
      c.save(); c.globalAlpha *= .45; c.fillStyle = '#fff'; ell(g.pc.x - g.nIn.x * .4 + g.dir.x * .3, g.pc.y - g.nIn.y * .4 + g.dir.y * .3 - .3, g.rx * .45, g.ry * .18, an); c.fill(); c.restore();
    }
    drawEyes(ext) {
      const look = this.look ? norm(this.toL(this.look)) : v(.4, 0), blink = this.blink < 0;
      for (const s of [-1, 1]) {
        const base = v(5.0, 1.8 * s), tip = add(base, v(2.4 * ext, .7 * s * ext + look.y * .5 * ext));
        const r = 1.15 * (.75 + .25 * Math.min(1, ext));
        if (this.style === 'clock') {   // mắt kính lúp viền kim loại, tròng sáng theo trạng thái
          const R = this.pal.rim;
          c.strokeStyle = R[2]; c.lineWidth = .85; line(base, tip); c.strokeStyle = R[1]; c.lineWidth = .4; line(base, tip);
          c.fillStyle = R[2]; dot(tip, r * 1.25); c.fillStyle = R[1]; dot(tip, r * 1.08);
          c.fillStyle = '#0b1220'; dot(tip, r * .82);
          if (!blink) {
            glow(rgba(this.col, 1), 3); c.fillStyle = rgba(this.col, 1); dot(add(tip, mul(look, r * .25)), r * .42); noGlow();
            c.fillStyle = 'rgba(255,255,255,.9)'; dot(add(tip, v(-r * .35, -r * .35)), r * .2);
          } else { c.strokeStyle = R[0]; c.lineWidth = .3; line(add(tip, v(-r * .6, 0)), add(tip, v(r * .6, 0))); }
          continue;
        }
        c.strokeStyle = '#312e81'; c.lineWidth = .75; line(base, tip);
        glow(rgba(this.col2, 1), 4); c.fillStyle = '#f8fafc'; dot(tip, blink ? r * .35 : r); noGlow();
        if (!blink) { c.fillStyle = rgba(this.col, 1); dot(add(tip, mul(look, r * .35)), r * .45); }
      }
    }
    drawFx(top) {
      const dark = isDark();
      for (const q of this.fx) {
        if (q.t < 0) continue;
        const k = q.t / q.life, a = 1 - k;
        if ((q.k !== 'ring' && q.k !== 'sand') !== top) continue;
        switch (q.k) {
          case 'ring': c.strokeStyle = rgba(q.col, a * .9); c.lineWidth = 1.4 * a + .3; glow(rgba(q.col, 1), 3); c.beginPath(); c.arc(q.p.x, q.p.y, 5 + q.s * ease(k), 0, TAU); c.stroke(); noGlow(); break;
          case 'bubble': {
            const r = q.s * (1 + k * .4);
            if (k > .9) { c.strokeStyle = `rgba(186,230,253,${(1 - k) * 8})`; c.lineWidth = .4; for (let i = 0; i < 5; i++) { const an = i * 1.26; line(add(q.p, v(Math.cos(an) * r, Math.sin(an) * r)), add(q.p, v(Math.cos(an) * r * 1.6, Math.sin(an) * r * 1.6))); } break; }
            c.fillStyle = dark ? 'rgba(125,211,252,.12)' : 'rgba(186,230,253,.25)'; dot(q.p, r);
            c.strokeStyle = dark ? 'rgba(186,230,253,.75)' : 'rgba(56,150,220,.6)'; c.lineWidth = .4; c.beginPath(); c.arc(q.p.x, q.p.y, r, 0, TAU); c.stroke();
            c.fillStyle = 'rgba(255,255,255,.9)'; dot(add(q.p, v(-r * .4, -r * .4)), r * .25);
            break;
          }
          case 'spark': { const t2 = add(q.p, mul(q.v, -.035)); c.strokeStyle = rgba(q.col, a); c.lineWidth = .7; glow(rgba(q.col, 1), 3); line(t2, q.p); noGlow(); break; }
          case 'star': glow('rgba(255,255,255,.9)', 3); sparkle(q.p, q.s * (k < .2 ? k * 5 : a), rgba(q.col, Math.min(1, a * 1.5))); noGlow(); break;
          case 'gearp': c.save(); c.globalAlpha *= Math.min(1, a * 2); drawGear(q.p.x, q.p.y, q.s, q.spin * q.t, q.C3, q.s > 2.2 ? 3 : 0, null); c.restore(); break;
          case 'steam': c.fillStyle = dark ? `rgba(226,232,240,${.35 * a})` : `rgba(203,213,225,${.55 * a})`; dot(q.p, q.s * (1 + k * 1.6)); break;
          case 'smoke': c.fillStyle = dark ? `rgba(148,163,184,${.3 * a})` : `rgba(100,116,139,${.28 * a})`; dot(q.p, q.s * (1 + k * 1.4)); break;
          case 'sand': c.fillStyle = dark ? `rgba(180,150,100,${a})` : `rgba(180,140,70,${a})`; dot(q.p, q.s * .6); break;
          case 'spring': {   // lò xo bật lên rồi rung, sau đó mờ đi
            const h = 13 * (k < .25 ? ease(k / .25) : 1) * (1 + .15 * Math.sin(q.t * 30) * Math.max(0, 1 - k * 2));
            c.save(); c.globalAlpha *= k > .7 ? (1 - k) / .3 : 1;
            c.strokeStyle = q.C3[1]; c.lineWidth = .6; c.beginPath();
            for (let i = 0; i <= 40; i++) { const t = i / 40, px = q.p.x + Math.sin(t * TAU * 6) * 1.8, py = q.p.y - t * h; i ? c.lineTo(px, py) : c.moveTo(px, py); }
            c.stroke(); c.fillStyle = q.C3[2]; dot(v(q.p.x, q.p.y - h), .9);
            c.font = '700 9px system-ui, sans-serif'; c.textAlign = 'center'; c.fillStyle = `rgba(239,68,68,${a})`; c.fillText('boing!', q.p.x, q.p.y - h - 3); c.textAlign = 'left';
            c.restore(); break;
          }
          case 'click': {
            c.strokeStyle = `rgba(255,255,255,${a})`; c.lineWidth = .5; glow('rgba(253,224,71,1)', 3);
            for (let i = 0; i < 3; i++) { const an = -Math.PI / 2 + (i - 1) * .7, r0 = 2 + k * 3; line(add(q.p, v(Math.cos(an) * r0, Math.sin(an) * r0)), add(q.p, v(Math.cos(an) * (r0 + 2.2), Math.sin(an) * (r0 + 2.2)))); }
            noGlow(); break;
          }
          case 'text': {
            c.font = `700 ${q.s}px system-ui, sans-serif`; c.textAlign = 'center';
            c.fillStyle = q.col ? rgba(q.col, a) : `rgba(239,68,68,${a})`; c.fillText(q.txt, q.p.x, q.p.y); c.textAlign = 'left'; break;
          }
          case 'fly': { const t = ease(clamp(k, 0, 1)), p = lerp(q.a, q.b, t); p.y -= Math.sin(t * Math.PI) * 14; this.drawBead(p, q.col); break; }
        }
      }
    }
  }

  // ---------- mai từng kiểu (toạ độ thân, đã nhân S) ----------
  const BODY = {
    clock() {
      const P = this.pal, T = this.t, A = this.gearA, col = this.col;
      // chìa lên dây cót sau lưng (nhìn từ trên xuống: tai chìa xoay quanh trục nên lúc rộng lúc hẹp)
      const kc = Math.cos(this.keyA);
      c.strokeStyle = P.rim[2]; c.lineWidth = 1.1; line(v(-5.4, 0), v(-8.9, 0));
      c.strokeStyle = P.rim[0]; c.lineWidth = .35; line(v(-5.6, -.2), v(-8.7, -.2));
      for (const s of [-1, 1]) {
        const cy = s * 1.75 * kc, ry = 1.5 * Math.abs(kc) + .3;
        const kg = c.createLinearGradient(-11.6, cy - ry, -8.6, cy + ry);
        kg.addColorStop(0, P.rim[0]); kg.addColorStop(.5, P.rim[1]); kg.addColorStop(1, P.rim[2]);
        ell(-10.1, cy, 1.55, ry); c.fillStyle = kg; c.fill(); c.strokeStyle = P.rim[2]; c.lineWidth = .25; c.stroke();
        c.fillStyle = P.plate; ell(-10.2, cy, .6, ry * .4); c.fill();
      }
      c.fillStyle = P.rim[1]; dot(v(-8.8, 0), .75); c.fillStyle = P.rim[2]; dot(v(-8.8, 0), .35);
      // mặt máy: nền + hoa văn vân tròn (perlage)
      caraPath();
      const pg = c.createRadialGradient(0, 0, 1, 0, 0, 9);
      pg.addColorStop(0, P.plate2); pg.addColorStop(1, P.plate);
      c.fillStyle = pg; c.fill();
      c.save(); c.clip();
      c.strokeStyle = 'rgba(255,255,255,.07)'; c.lineWidth = .15;
      for (let x = -6; x <= 6; x += 1.5) for (let y = -9; y <= 9; y += 1.5) { c.beginPath(); c.arc(x + (Math.round(y / 1.5) % 2 ? .75 : 0), y, .7, 0, TAU); c.stroke(); }
      GEARS.forEach((g, i) => drawGear(g.x, g.y, g.r, A * g.w + i * .5, P.gears[i % P.gears.length], g.holes, i === 0 ? col : null));
      // cầu máy bắt vít, đè lên trục bánh lớn
      const bg = c.createLinearGradient(-5, 5, 1, -1);
      bg.addColorStop(0, P.rim[0]); bg.addColorStop(.5, P.rim[1]); bg.addColorStop(1, P.rim[2]);
      shard(v(-5.6, 5.4), v(-.2, -.8), .75, .6); c.fillStyle = bg; c.fill(); c.strokeStyle = P.rim[2]; c.lineWidth = .2; c.stroke();
      screw(v(-5.1, 4.8), .45, P.screw, .7); screw(v(-.6, -.3), .45, P.screw, -.4);
      // bánh lắc + dây tóc
      const bx = 2.4, by = .1, br = 2.0, ba = Math.sin(T * 10) * 1.5 * Math.min(1, this.gw / 1.2) + (this.tick ? Math.sin(T * 40) * .3 : 0);
      c.strokeStyle = 'rgba(255,255,255,.35)'; c.lineWidth = .12; c.beginPath();
      for (let a = 0; a < TAU * 3; a += .2) { const rr = .3 + a * .075 * (1 + .08 * Math.sin(ba)); const px = bx + Math.cos(a + ba) * rr, py = by + Math.sin(a + ba) * rr; a === 0 ? c.moveTo(px, py) : c.lineTo(px, py); }
      c.stroke();
      const R = P.gears[4] || P.rim;
      c.strokeStyle = R[1]; c.lineWidth = .5; c.beginPath(); c.arc(bx, by, br, 0, TAU); c.stroke();
      c.strokeStyle = R[0]; c.lineWidth = .15; c.beginPath(); c.arc(bx, by, br - .05, -2.4, -.8); c.stroke();
      c.strokeStyle = R[2]; c.lineWidth = .35;
      for (const k of [0, 1]) { const a = ba + k * Math.PI / 2; line(v(bx + Math.cos(a) * br, by + Math.sin(a) * br), v(bx - Math.cos(a) * br, by - Math.sin(a) * br)); }
      c.fillStyle = R[1]; for (let k = 0; k < 6; k++) { const a = ba + k * TAU / 6 + .26; dot(v(bx + Math.cos(a) * br, by + Math.sin(a) * br), .22); }
      glow(rgba(col, 1), 3); c.fillStyle = rgba(col, 1); dot(v(bx, by), .42); noGlow();
      c.fillStyle = 'rgba(255,255,255,.85)'; dot(v(bx - .12, by - .12), .13);
      c.restore();
      // vành mai như vành mặt đồng hồ: kim loại + vạch giờ
      caraPath();
      const rg = c.createLinearGradient(-6, -8, 5, 8);
      rg.addColorStop(0, P.rim[0]); rg.addColorStop(.45, P.rim[1]); rg.addColorStop(1, P.rim[2]);
      c.strokeStyle = rg; c.lineWidth = 1.25; c.stroke();
      c.strokeStyle = P.rim[2]; c.lineWidth = .15; c.save(); c.translate(-.2, 0); c.scale(.87, .9); caraPath(); c.restore(); c.stroke();
      for (let i = 0; i < 12; i++) {
        const a = i / 12 * TAU, ex = Math.cos(a) * (Math.cos(a) > 0 ? 5.5 : 5.9), ey = Math.sin(a) * 8.45, n = norm(v(Math.cos(a) / 5.7, Math.sin(a) / 8.4));
        c.strokeStyle = i % 3 ? P.rim[2] : rgba(col, .95); c.lineWidth = i % 3 ? .2 : .32;
        line(v(ex - n.x * .15, ey - n.y * .15), v(ex - n.x * (i % 3 ? .55 : .8), ey - n.y * (i % 3 ? .55 : .8)));
      }
      // kính mặt: phản chiếu cong + ánh màu trạng thái rất nhẹ
      caraPath(); c.fillStyle = rgba(col, .07); c.fill();
      c.save(); c.globalAlpha *= .4; c.strokeStyle = '#fff'; c.lineWidth = .7;
      c.beginPath(); c.ellipse(.3, 0, 4.6, 7.2, 0, -2.5, -1.5); c.stroke();
      c.lineWidth = .3; c.beginPath(); c.ellipse(.3, 0, 3.6, 6.2, 0, -2.3, -1.9); c.stroke(); c.restore();
    },
    cosmic() {
      const col = this.col, col2 = this.col2, T = this.t;
      caraPath(); c.save(); c.clip();
      c.fillStyle = '#0b0726'; c.fillRect(-8, -10, 16, 20);
      const n1 = c.createRadialGradient(-1 + Math.sin(T * .7) * 1.5, -2.6, 0, -1, -2.6, 6.5);
      n1.addColorStop(0, rgba(col, .8)); n1.addColorStop(1, rgba(col, 0)); c.fillStyle = n1; c.fillRect(-8, -10, 16, 20);
      const n2 = c.createRadialGradient(1.5, 3 + Math.cos(T * .9) * 1.5, 0, 1.5, 3, 6);
      n2.addColorStop(0, rgba(col2, .7)); n2.addColorStop(1, rgba(col2, 0)); c.fillStyle = n2; c.fillRect(-8, -10, 16, 20);
      for (const s of this.stars) { c.fillStyle = `rgba(255,255,255,${.35 + .65 * (.5 + .5 * Math.sin(T * s.sp + s.ph))})`; dot(v(s.x, s.y), s.s * .6); }
      // thiên hà xoắn nhỏ giữa mai
      c.save(); c.translate(-.4, 0); c.rotate(T * .8);
      for (let arm = 0; arm < 2; arm++) for (let i = 0; i < 9; i++) { const a = arm * Math.PI + i * .42, r = i * .32; c.fillStyle = `rgba(255,255,255,${.9 - i * .08})`; dot(v(Math.cos(a) * r, Math.sin(a) * r * .8), .28 - i * .02); }
      c.restore();
      c.restore();
      caraPath(); glow(rgba(col, 1), 5); c.strokeStyle = rgba(col, .9); c.lineWidth = .5; c.stroke(); noGlow();
    },
  };

  const cr = new Crab();

  // ---------- vòng lặp ----------
  let looping = false, last = performance.now();
  function wakeLoop() { if (!looping) { looping = true; last = performance.now(); requestAnimationFrame(frame); } }
  function frame(now) {
    let acc = clamp((now - last) / 1000, 0, .25); last = now;
    while (acc > 0) {
      const dt = Math.min(acc, 1 / 60); acc -= dt;
      if (!Number.isFinite(cr.p.x + cr.p.y + cr.h + cr.vel.x + cr.vel.y)) { cr.p = cr.bp = burrowPoint(); cr.h = Math.PI / 2; cr.vel = v(0, 0); cr.resetLegs(); }
      cr.update(dt);
    }
    cr.draw();
    if (!on && cr.mode === 'burrow' && !cr.fx.length) { c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, canvas.width, canvas.height); looping = false; return; }
    requestAnimationFrame(frame);
  }
  document.addEventListener('visibilitychange', () => { last = performance.now(); });

  // ---------- bật / tắt ở hang ----------
  function render() {
    burrowBtn.classList.toggle('is-on', on);
    burrowBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    burrowBtn.title = on ? 'Tắt cua: cua bò về hang.' : 'Bật cua: cua chui ra làm màu cùng nhện (không ảnh hưởng task).';
    document.querySelectorAll('[data-crab-style]').forEach(b => b.setAttribute('aria-pressed', b.dataset.crabStyle === style ? 'true' : 'false'));
  }
  function setOn(val) { on = val; if (on) lastAct = performance.now(); save(); render(); wakeLoop(); }
  burrowBtn.addEventListener('click', () => setOn(!on));
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-crab-style]');
    if (!b || !STYLES.includes(b.dataset.crabStyle)) return;
    style = b.dataset.crabStyle; cr.setStyle(style); save(); render(); wakeLoop();
  });
  // giữ chỗ cua khi chuyển trang trong web -> không bị chui lại hang mỗi lần tải trang
  addEventListener('pagehide', () => {
    if (!active()) return;
    try { sessionStorage.setItem('ppc-crab-pos', JSON.stringify({ x: cr.p.x, y: cr.p.y, h: cr.h, at: Date.now() })); } catch (e) { /* bỏ qua */ }
  });
  if (on) {
    let pos = null;
    try { pos = JSON.parse(sessionStorage.getItem('ppc-crab-pos') || 'null'); } catch (e) { pos = null; }
    if (pos && Date.now() - pos.at < 15000 && Number.isFinite(pos.x + pos.y + pos.h)) {
      cr.p = cr.bp = v(clamp(pos.x, 12, W - 12), clamp(pos.y, 12, H - 12)); cr.h = pos.h; cr.hide = 0; cr.tuck = 0; cr.mode = 'out'; cr.resetLegs();
    }
  }
  render();
  wakeLoop();

  const active = () => on && cr.mode !== 'burrow';
  function wake() { lastAct = performance.now(); if (on && cr.mode === 'sleep') cr.mode = 'waking'; }
  addEventListener('mousemove', e => { mouse.p = v(e.clientX, e.clientY); wake(); }, { passive: true });
  addEventListener('keydown', wake);
  // chọc vào cua (canvas không chặn chuột nên bắt ở document, không cản cú bấm thật)
  addEventListener('pointerdown', e => {
    const at = v(e.clientX, e.clientY);
    if (!active() || cr.mode !== 'out' || dist(at, cr.p) > 20) return;
    wake(); cr.poke(at);
  }, { passive: true, capture: true });
  const KIND = { ok: 1, err: 1, chk: 1 };
  function urgent(j) { wake(); cr.dropJob(); cr.angry = 0; cr.jobs.unshift(j); }

  window.ppcCrab = {
    // trả về Promise xong khi cua kẹp trúng nút (tối đa 1,2 giây) để trang có thể chờ rồi mới chuyển
    tap(el) {
      if (!active() || !el) return Promise.resolve();
      return new Promise(resolve => {
        setTimeout(resolve, 1200);
        urgent({ type: 'tap', el, limit: 2, press: () => { el.classList.add('spider-press'); setTimeout(() => el.classList.remove('spider-press'), 220); resolve(); } });
      });
    },
    watch(el) { area = el || null; },
    running(val) { running = Boolean(val); if (running) wake(); },
    result(line, tile, kind) {
      if (!active() || !line || !tile || !KIND[kind]) return;
      wake();
      // tối đa 3 lượt mang đang chờ, dòng mới thay dòng cũ nhất để cua không bị dồn việc
      const ds = cr.jobs.filter(j => j.type === 'deliver');
      if (ds.length >= 3) cr.jobs.splice(cr.jobs.indexOf(ds[0]), 1);
      cr.jobs.push({ type: 'deliver', line, tile, kind });
    },
    finish(kind) {
      running = false;
      if (!active()) return;
      wake();
      cr.jobs = cr.jobs.filter(j => j.type !== 'react' && j.type !== 'bubbles');
      if (KIND[kind]) cr.jobs.push({ type: 'react', kind });
      cr.jobs.push({ type: 'bubbles', kind: KIND[kind] ? kind : 'ok' });
    },
    bell() {
      const bell = document.querySelector('[data-prompt-open]');
      if (!active() || !bell) return;
      urgent({ type: 'tap', el: bell, limit: 3, press: () => { bell.classList.remove('spider-shake'); void bell.offsetWidth; bell.classList.add('spider-shake'); } });
    },
  };
})();
