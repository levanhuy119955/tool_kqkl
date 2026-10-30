/* Nhện PPC Web – linh vật làm màu, KHÔNG ảnh hưởng luồng chạy hay số liệu task.
   Bật/tắt bằng nút tổ nhện cạnh chuông (lưu theo tài khoản trên trình duyệt này), chọn kiểu trong menu tài khoản.
   app.js báo sự kiện qua window.ppcSpider: tap(nút) · watch(khung log) · running(true/false) · result(dòng, ô đếm, kind) · finish(kind) · bell().
   Lúc rảnh: bắt đom đóm, đu tơ từ thanh trên, ghé soi thẻ lỗi ở Tổng quan; chọc vào nhện thì nó giật mình chạy (chọc 3 lần liền thì nổi cáu); ngủ thì ngáy z z z. */
(() => {
  const nestBtn = document.querySelector('[data-spider-nest]');
  if (!nestBtn || !window.CanvasRenderingContext2D) return;
  const canvas = document.createElement('canvas');
  canvas.className = 'spider-canvas';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.append(canvas);
  const ctx = canvas.getContext('2d');
  const KEY = 'ppc-spider:' + (document.body.dataset.userAcc || '');
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { saved = {}; }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ on, style })); } catch (e) { /* chế độ riêng tư */ } };
  let on = saved.on === true, style = ['cyber', 'mecha', 'holo'].includes(saved.style) ? saved.style : 'cyber';
  let looping = false;
  function wakeLoop() { if (!looping) { looping = true; last = performance.now(); requestAnimationFrame(frame); } }

  // ---------- canvas ----------
  let W = 0, H = 0;
  function resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    W = innerWidth; H = innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  addEventListener('resize', () => { resize(); wakeLoop(); });

  const TAU = Math.PI * 2, S = 0.95;
  const v = (x, y) => ({ x, y });
  const add = (a, b) => v(a.x + b.x, a.y + b.y), sub = (a, b) => v(a.x - b.x, a.y - b.y), mul = (a, k) => v(a.x * k, a.y * k);
  const len = a => Math.hypot(a.x, a.y), dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const lerp = (a, b, t) => v(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t);
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const wrap = a => { while (a > Math.PI) a -= TAU; while (a < -Math.PI) a += TAU; return a; };
  const ease = t => t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  const isDark = () => {
    const t = document.documentElement.dataset.theme;
    return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  };
  const COL = { idle: [56, 189, 248], run: [167, 139, 250], ok: [34, 197, 94], err: [239, 68, 68], chk: [245, 158, 11], sleep: [100, 116, 139] };
  // màu phụ pha cùng màu chính cho từng trạng thái
  const COL2 = { idle: [167, 139, 250], run: [236, 72, 153], ok: [34, 211, 238], err: [249, 115, 22], chk: [250, 204, 21], sleep: [71, 85, 105] };
  const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;

  // ---------- con nhện ----------
  const sp = { p: v(0, 0), h: Math.PI / 2, speed: 0, curl: 1, mode: 'nest', carry: null, tap: null, thread: null, hop: 0, chomp: 0, flash: 0, flashCol: null, scan: 0, col: COL.sleep.slice(), col2: COL2.sleep.slice() };
  const R0 = 19 * S, ANG = [32, 70, 115, 155].map(d => d * Math.PI / 180), ATT = [2.6, 1.0, -0.6, -2.1], RM = [1.12, 1, .95, 1.1];
  const legs = [];
  for (let i = 0; i < 4; i++) for (const side of [-1, 1]) {
    legs.push({ i, side, R: R0 * RM[i], group: (i + (side > 0 ? 1 : 0)) % 2, foot: v(0, 0), from: v(0, 0), to: v(0, 0),
      t: 0, dur: .1, stepping: false, lift: 0, attach: v(0, 0), knee: v(0, 0), tip: v(0, 0), bend: 1 });
  }
  const fwd = () => v(Math.cos(sp.h), Math.sin(sp.h));
  const right = () => v(-Math.sin(sp.h), Math.cos(sp.h));
  function restOf(l, f, r) {
    const attach = add(add(sp.p, mul(f, ATT[l.i] * S)), mul(r, l.side * 1.8 * S));
    const dir = add(mul(f, Math.cos(ANG[l.i])), mul(r, l.side * Math.sin(ANG[l.i])));
    return { attach, rest: add(attach, mul(dir, l.R * 0.8 * (1 - 0.62 * sp.curl))) };
  }
  const nestPoint = () => { const r = nestBtn.getBoundingClientRect(); return v(r.left + r.width / 2, r.top + r.height / 2 + 1); };
  let area = null;
  const areaRect = () => {
    if (!area || !area.isConnected) return null;
    const r = area.getBoundingClientRect();
    return r.width > 60 && r.height > 60 && r.bottom > 0 && r.top < H ? r : null;
  };
  const visible = el => { if (!el || !el.isConnected) return null; const r = el.getBoundingClientRect(); return r.width && r.bottom > 0 && r.top < H ? r : null; };
  const spinneret = () => sub(sp.p, mul(fwd(), 12 * S));
  const topEdge = () => { const t = document.querySelector('.topbar'); return t ? Math.max(0, t.getBoundingClientRect().bottom) : 0; };
  sp.p = nestPoint();
  for (const l of legs) l.foot = restOf(l, fwd(), right()).rest;

  let DT = 0, time = 0, job = null, web = null, running = false;
  const queue = [];
  const mouse = { p: v(-999, -999), t: -99 };
  let lastAct = performance.now();
  const wander = { t: null, pause: 0 }, pat = { t: null, timer: 0 };
  const fun = { timer: 12 + Math.random() * 8, pokes: [], shy: 0 };
  let bug = null;

  function brake() { sp.speed *= Math.max(0, 1 - DT * 10); }
  function face(a) { const d = wrap(a - sp.h); sp.h += clamp(d, -9 * DT, 9 * DT); return Math.abs(d) < .08; }
  function steer(t, maxSp, arrive = 4) {
    const d = sub(t, sp.p), dd = len(d);
    if (dd < arrive) { brake(); return true; }
    const diff = wrap(Math.atan2(d.y, d.x) - sp.h);
    sp.h += clamp(diff, -8 * DT, 8 * DT);
    const ts = Math.min(maxSp, dd * 5) * Math.max(.12, Math.cos(diff));
    sp.speed += (ts - sp.speed) * Math.min(1, DT * 9);
    return false;
  }

  function runJob(j) {
    j.t += DT;
    if (j.type === 'tap') {
      const r = visible(j.el);
      if (!r) return true;
      const c = v(r.left + r.width / 2, r.top + r.height / 2);
      if (j.phase === 0) { if (steer(v(c.x, r.bottom + 11 * S), 270, 3)) { j.phase = 1; j.t = 0; } return false; }
      brake();
      const ok = face(-Math.PI / 2);
      if (j.phase === 1) { if (ok || j.t > .4) { j.phase = 2; j.t = 0; j.press && j.press(); } return false; }
      sp.tap = v(c.x, r.bottom - 5 * S);
      return j.t > .6;
    }
    if (j.type === 'deliver') {
      const pr = areaRect();
      if (!pr || !visible(j.tile)) return true;
      if (j.phase === 0) {
        const lr = j.line.isConnected ? j.line.getBoundingClientRect() : null;
        const y = clamp(lr ? lr.top + lr.height / 2 : pr.bottom - 20, pr.top + 14, pr.bottom - 14);
        if (steer(v(pr.right - 34, y), 290, 4)) { j.phase = 1; j.t = 0; }
        return false;
      }
      if (j.phase === 1) { brake(); face(Math.PI); if (j.t > .18) { sp.carry = j.col; j.phase = 2; j.t = 0; } return false; }
      if (j.phase === 2) {
        const tr = j.tile.getBoundingClientRect();
        if (steer(v(tr.left + tr.width / 2, tr.top + tr.height / 2 + 4), 290, 5)) {
          j.phase = 3; j.t = 0; sp.carry = null; sp.flash = .7; sp.flashCol = j.col;
          j.tile.classList.remove('spider-pulse'); void j.tile.offsetWidth; j.tile.classList.add('spider-pulse');
        }
        return false;
      }
      brake();
      return j.t > .12;
    }
    if (j.type === 'startle') {
      // nảy lên, (cáu thì xoay đỏ), rồi chạy khỏi chỗ bị chọc
      if (j.phase === 0) { brake(); sp.hop = Math.sin(Math.PI * Math.min(1, j.t / .3)); if (j.t >= .3) { sp.hop = 0; j.phase = j.angry ? 1 : 2; j.t = 0; } return false; }
      if (j.phase === 1) { brake(); sp.h += DT * 16; sp.flash = .25; sp.flashCol = COL.err; if (j.t > .9) { j.phase = 2; j.t = 0; } return false; }
      if (!j.to) {
        const a = Math.atan2(sp.p.y - j.from.y, sp.p.x - j.from.x) + (Math.random() - .5) * .8;
        j.to = v(clamp(sp.p.x + Math.cos(a) * 140, 30, W - 30), clamp(sp.p.y + Math.sin(a) * 140, topEdge() + 20, H - 30));
      }
      return steer(j.to, 380, 8);
    }
    if (j.type === 'dangle') {
      // bò lên mép thanh trên, thả tơ đu xuống, đung đưa rồi leo lên
      if (!j.a) j.a = v(clamp(sp.p.x + (Math.random() - .5) * 240, 60, W - 60), topEdge() + 3);
      if (j.phase === 0) { if (steer(add(j.a, v(0, 12 * S)), 230, 4)) { j.phase = 1; j.t = 0; } return false; }
      if (j.phase === 1) { brake(); if (face(Math.PI / 2) || j.t > .5) { j.phase = 2; j.t = 0; j.len = 0; j.max = 90 + Math.random() * 140; sp.thread = j.a; } return false; }
      sp.speed = 0;
      sp.curl += (.5 - sp.curl) * Math.min(1, DT * 4);
      if (j.phase === 2) { j.len = Math.min(j.max, j.len + 75 * DT); if (j.len >= j.max) { j.phase = 3; j.t = 0; } }
      else if (j.phase === 3) { if (j.t > 2.6) { j.phase = 4; j.t = 0; } }
      else { j.len = Math.max(0, j.len - 95 * DT); if (j.len <= 0) { sp.thread = null; return true; } }
      const sw = Math.sin(time * 2.1) * Math.min(1, j.len / 70) * .22;
      sp.h = Math.PI / 2 - sw;
      sp.p = add(j.a, mul(v(Math.sin(sw), Math.cos(sw)), j.len + 12 * S));
      return false;
    }
    if (j.type === 'inspect') {
      // ghé thẻ cần chú ý ở Tổng quan, soi tia quét rồi gõ nhẹ cho thẻ nảy
      const r = visible(j.el);
      if (!r) return true;
      if (j.phase === 0) { if (steer(v(r.left + r.width / 2, Math.max(r.top + 4, topEdge() + 14)), 260, 5)) { j.phase = 1; j.t = 0; } return false; }
      brake(); face(Math.PI / 2);
      if (j.t > 1.6) {
        sp.flash = .6; sp.flashCol = j.col;
        j.el.classList.remove('spider-pulse'); void j.el.offsetWidth; j.el.classList.add('spider-pulse');
        return true;
      }
      return false;
    }
    if (j.type === 'web') {
      if (!j.c) { const pr = areaRect(); j.c = pr ? v(pr.right - 80, pr.top + Math.min(80, pr.height / 2)) : v(W / 2, H / 2); }
      if (j.phase === 0) {
        if (steer(j.c, 250, 3)) { j.phase = 1; j.t = 0; web = { c: j.c, t0: time, trail: [], fadeAt: null, rot: Math.random() * TAU, col: j.col, col2: sp.col2.slice() }; }
        return false;
      }
      sp.flash = .3; sp.flashCol = j.col;
      if (j.phase === 1) { brake(); sp.h += DT * 7; if (j.t > 1) { j.phase = 2; j.t = 0; } return false; }
      if (j.phase === 2) {
        const s = Math.min(1, j.t / 3.6), rad = 5 + 30 * s, th = web.rot + s * TAU * 3.3;
        steer(add(j.c, v(Math.cos(th) * rad, Math.sin(th) * rad)), 200, 0);
        const sn = spinneret(), lp = web.trail[web.trail.length - 1];
        if (!lp || dist(lp, sn) > 1.5) web.trail.push(sn);
        if (s >= 1) { web.fadeAt = time; return true; }
        return false;
      }
    }
    return true;
  }

  function spawnBug() {
    const left = Math.random() < .5;
    bug = { p: v(left ? -10 : W + 10, topEdge() + 60 + Math.random() * Math.max(40, H - topEdge() - 140)), v: v(left ? 70 : -70, 0), t0: time, wob: Math.random() * TAU };
  }
  function updateBug() {
    if (!bug) return;
    // bay lượn, né khi nhện tới gần; quá 18 giây hoặc tắt nhện thì bay mất
    const leaving = time - bug.t0 > 18 || !active();
    let want = leaving ? v(bug.v.x >= 0 ? 170 : -170, -60) : v(Math.cos(time * 1.3 + bug.wob) * 70, Math.sin(time * 2.1 + bug.wob) * 50);
    if (!leaving) {
      const d = dist(bug.p, sp.p);
      if (d < 70) want = add(want, mul(sub(bug.p, sp.p), 95 / Math.max(d, 1)));
      if (bug.p.x < 30) want.x += 90; if (bug.p.x > W - 30) want.x -= 90;
      if (bug.p.y < topEdge() + 30) want.y += 90; if (bug.p.y > H - 30) want.y -= 90;
    }
    bug.v = lerp(bug.v, want, Math.min(1, DT * 3));
    bug.p = add(bug.p, mul(bug.v, DT));
    if (leaving && (bug.p.x < -30 || bug.p.x > W + 30 || bug.p.y < -30)) bug = null;
  }
  function eatBug() {
    for (let k = 0; k < 14 && fx.sparks.length < 60; k++) {
      const a = Math.random() * TAU;
      fx.sparks.push({ p: bug.p, v: v(Math.cos(a) * 45, Math.sin(a) * 45), t0: time, col: [250, 204, 21] });
    }
    bug = null; sp.chomp = .5; sp.flash = .5; sp.flashCol = COL.ok;
  }
  function funTime() {
    const cards = [...document.querySelectorAll('.attention-item, .result-card.state-err, .result-card.state-run')].filter(visible);
    const r = Math.random();
    if (cards.length && r < .35) {
      const el = cards[Math.floor(Math.random() * cards.length)];
      queue.push({ type: 'inspect', el, col: el.matches('.tone-err, .state-err') ? COL.err : el.matches('.state-run') ? COL.run : COL.chk });
    } else if (r < .7 && !bug) spawnBug();
    else queue.push({ type: 'dangle', limit: 20 });
  }

  function idle() {
    if (bug && time - bug.t0 > 1) {
      steer(bug.p, 250, 0);
      if (dist(add(sp.p, mul(fwd(), 5 * S)), bug.p) < 8) eatBug();
      return;
    }
    fun.timer -= DT;
    if (fun.timer <= 0) { fun.timer = 25 + Math.random() * 30; funTime(); return; }
    const md = dist(mouse.p, sp.p);
    if (time > fun.shy && time - mouse.t < 1.2 && md < 180 && md > 34) {
      steer(sub(mouse.p, mul(sub(mouse.p, sp.p), 28 / md)), 110, 6);
      return;
    }
    if (wander.pause > 0) { wander.pause -= DT; brake(); return; }
    if (!wander.t) wander.t = v(40 + Math.random() * (W - 80), 80 + Math.random() * (H - 120));
    const burst = .55 + .45 * Math.max(0, Math.sin(time * 3.1) + .3);
    if (steer(wander.t, 85 * burst, 6)) { wander.t = null; wander.pause = .6 + Math.random() * 2.4; }
  }
  function patrol() {
    const pr = areaRect();
    if (!pr) { idle(); return; }
    pat.timer -= DT;
    if (!pat.t || pat.timer <= 0) {
      const top = Math.max(pr.top, 70), bottom = Math.min(pr.bottom, H);
      pat.t = v(pr.left + 40 + Math.random() * Math.max(0, pr.width - 80), top + 20 + Math.random() * Math.max(0, bottom - top - 40));
      pat.timer = 1.5 + Math.random() * 2;
    }
    steer(pat.t, 70, 6);
  }

  function behave() {
    if (sp.mode === 'nest') {
      sp.curl = Math.min(1, sp.curl + DT * 3); sp.p = lerp(sp.p, nestPoint(), Math.min(1, DT * 8)); brake(); face(Math.PI / 2);
      return;
    }
    if (sp.mode === 'home') {
      sp.curl = Math.max(0, sp.curl - DT * 3);
      if (steer(nestPoint(), 200, 3)) sp.mode = 'nest';
      return;
    }
    if (sp.mode === 'sleep') {
      if (steer(v(W - 46, H - 46), 70, 4)) sp.curl = Math.min(1, sp.curl + DT * 2);
      return;
    }
    if (sp.curl > 0) { sp.curl = Math.max(0, sp.curl - DT * 2.2); brake(); if (sp.curl > .35) return; }
    if (!job && queue.length) { job = queue.shift(); job.phase = 0; job.t = 0; job.age = 0; }
    if (job) {
      job.age += DT;
      if (runJob(job) || job.age > (job.limit || 9)) { job = null; sp.tap = null; sp.carry = null; sp.thread = null; sp.hop = 0; }
      return;
    }
    if (running) patrol(); else idle();
    if (!running && performance.now() - lastAct > 45000) sp.mode = 'sleep';
  }

  function ik(l) {
    const k = 1 - .45 * sp.curl, L1 = l.R * .5 * k, L2 = l.R * .56 * k;
    const d0 = sub(l.foot, l.attach), base = Math.atan2(d0.y, d0.x);
    const d = clamp(len(d0), Math.abs(L1 - L2) + .5, L1 + L2 - .3);
    const b = Math.acos(clamp((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1));
    const r = right();
    let best = null, bestScore = -1e9;
    for (const sgn of [1, -1]) {
      const kn = add(l.attach, v(Math.cos(base + sgn * b) * L1, Math.sin(base + sgn * b) * L1));
      const score = (kn.x - l.attach.x) * r.x * l.side + (kn.y - l.attach.y) * r.y * l.side + (sgn === l.bend ? 1.5 : 0);
      if (score > bestScore) { bestScore = score; best = [kn, sgn]; }
    }
    if (best) { l.knee = best[0]; l.bend = best[1]; }
    l.tip = add(l.attach, v(Math.cos(base) * d, Math.sin(base) * d));
  }

  function updateLegs() {
    const f = fwd(), r = right(), vel = mul(f, sp.speed);
    const busy = [false, false];
    for (const l of legs) if (l.stepping) busy[l.group] = true;
    for (const l of legs) {
      const { attach, rest } = restOf(l, f, r);
      l.attach = attach;
      if (sp.tap && l.i === 0) {
        l.lift = .5 + .5 * Math.sin(time * 24 + (l.side > 0 ? Math.PI : 0));
        l.foot = add(add(sp.tap, mul(r, l.side * 3 * S)), mul(f, -l.lift * 4 * S));
        l.stepping = false;
      } else if (sp.curl > .3) {
        l.foot = lerp(l.foot, rest, Math.min(1, DT * 10)); l.lift = 0; l.stepping = false;
      } else if (l.stepping) {
        l.to = add(rest, mul(vel, .11));
        l.t += DT / l.dur;
        const t = Math.min(1, l.t);
        l.foot = lerp(l.from, l.to, ease(t)); l.lift = Math.sin(Math.PI * t);
        if (t >= 1) { l.stepping = false; l.lift = 0; if (style !== 'mecha' && fx.ripples.length < 40) fx.ripples.push({ p: l.foot, t0: time, col: sp.col2.slice() }); }
      } else {
        const want = add(rest, mul(vel, .11)), err = dist(l.foot, want);
        const thresh = sp.speed > 8 ? .36 * l.R : .14 * l.R;
        if (err > 2 * l.R) l.foot = want;
        else if (err > thresh && !busy[1 - l.group]) {
          l.stepping = true; l.t = 0; l.from = l.foot; l.to = want; l.dur = clamp(.13 - sp.speed * .00025, .06, .13);
          busy[l.group] = true;
        }
      }
      ik(l);
    }
  }

  function update() {
    behave();
    const f = fwd();
    sp.p = add(sp.p, mul(f, sp.speed * DT));
    if (sp.mode !== 'nest') sp.p = v(clamp(sp.p.x, 10, W - 10), clamp(sp.p.y, 10, H - 10));
    updateLegs();
    updateBug();
    sp.chomp = Math.max(0, sp.chomp - DT);
    if (sp.speed > 150 && fx.sparks.length < 60 && Math.random() < DT * 45) {
      const a = sp.h + Math.PI + (Math.random() - .5) * 1.2;
      fx.sparks.push({ p: sub(sp.p, mul(f, 12 * S)), v: v(Math.cos(a) * 30, Math.sin(a) * 30), t0: time, col: (Math.random() < .5 ? sp.col : sp.col2).slice() });
    }
    const scanning = sp.mode === 'active' && ((job && (job.type === 'deliver' || job.type === 'inspect') && job.phase === 1) || (running && !job));
    sp.scan += ((scanning ? 1 : 0) - sp.scan) * Math.min(1, DT * 5);
    sp.flash = Math.max(0, sp.flash - DT);
    const tgt = (sp.mode === 'sleep' || sp.mode === 'nest') ? COL.sleep : sp.carry ? sp.carry
      : sp.flash > 0 ? sp.flashCol : running ? COL.run : COL.idle;
    const tgt2 = COL2[Object.keys(COL).find(k => COL[k] === tgt) || 'idle'];
    for (let i = 0; i < 3; i++) {
      sp.col[i] += (tgt[i] - sp.col[i]) * Math.min(1, DT * 6);
      sp.col2[i] += (tgt2[i] - sp.col2[i]) * Math.min(1, DT * 6);
    }
  }

  // ---------- vẽ ----------
  const fx = { ripples: [], sparks: [] };
  function poly(pts) {
    ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
    ctx.closePath();
  }
  // đa giác cắt vát quanh tâm c, trục dọc theo thân
  function facet(c, along, across, n, f, r, rot) {
    const pts = [];
    for (let k = 0; k < n; k++) {
      const a = rot + k / n * TAU;
      pts.push(add(c, add(mul(f, Math.cos(a) * along), mul(r, Math.sin(a) * across))));
    }
    return pts;
  }
  // đoạn chân thuôn dần từ p0 tới p1
  function shard(p0, p1, w0, w1) {
    const d = sub(p1, p0), L = len(d) || 1, n = v(-d.y / L, d.x / L);
    poly([add(p0, mul(n, w0)), add(p1, mul(n, w1)), sub(p1, mul(n, w1)), sub(p0, mul(n, w0))]);
  }
  function line(...pts) { ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y); for (const p of pts.slice(1)) ctx.lineTo(p.x, p.y); ctx.stroke(); }
  function ellipse(c, rx, ry, a) { ctx.beginPath(); ctx.ellipse(c.x, c.y, rx, ry, a, 0, TAU); }
  function glow(c, b) { ctx.shadowColor = c; ctx.shadowBlur = b; }
  function noGlow() { ctx.shadowBlur = 0; }
  function dot(p, rad) { ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, TAU); ctx.fill(); }

  function drawWeb() {
    if (!web) return;
    let a = 1;
    if (web.fadeAt !== null) { a = 1 - (time - web.fadeAt - 3) / 2.5; if (a <= 0) { web = null; return; } a = Math.min(1, a); }
    const RW = 42, grow = clamp((time - web.t0) / .9, 0, 1);
    ctx.save();
    ctx.lineCap = 'round';
    ctx.strokeStyle = rgba(web.col, .8 * a); ctx.lineWidth = .8;
    glow(rgba(web.col, a), 5);
    ctx.beginPath();
    for (let k = 0; k < 8; k++) {
      const an = web.rot + k * TAU / 8;
      ctx.moveTo(web.c.x, web.c.y);
      ctx.lineTo(web.c.x + Math.cos(an) * RW * grow, web.c.y + Math.sin(an) * RW * grow);
    }
    ctx.stroke();
    const tr = web.trail;
    if (tr.length > 1) {
      ctx.beginPath(); ctx.moveTo(tr[0].x, tr[0].y);
      for (const p of tr) ctx.lineTo(p.x, p.y);
      ctx.stroke();
      // xung năng lượng chạy dọc sợi tơ
      if (web.fadeAt !== null) {
        const q = tr[Math.floor((time * 140) % tr.length)];
        ctx.fillStyle = `rgba(255,255,255,${a})`; glow(rgba(web.col2, a), 12); dot(q, 1.8);
      }
    }
    ctx.restore();
  }

  function drawBug() {
    if (!bug) return;
    const flap = .5 + .5 * Math.sin(time * 60);
    ctx.save();
    ctx.fillStyle = `rgba(200,230,255,${.3 + .35 * flap})`;
    for (const sd of [-1, 1]) { ellipse(add(bug.p, v(sd * 2.2, -.6 - 1.6 * flap)), 2.3, 1.1, sd * .5); ctx.fill(); }
    glow('rgba(250,204,21,1)', 8 + 4 * Math.sin(time * 7)); ctx.fillStyle = '#fde047'; dot(bug.p, 1.6);
    ctx.restore();
  }

  function drawFx() {
    fx.ripples = fx.ripples.filter(q => time - q.t0 < .5);
    ctx.lineWidth = .7;
    for (const q of fx.ripples) {
      const k = (time - q.t0) / .5;
      ctx.strokeStyle = rgba(q.col, (1 - k) * .5);
      ctx.beginPath(); ctx.arc(q.p.x, q.p.y, (1.5 + 6 * k) * S, 0, TAU); ctx.stroke();
    }
    fx.sparks = fx.sparks.filter(q => time - q.t0 < .6);
    for (const q of fx.sparks) {
      const age = time - q.t0, p = add(q.p, mul(q.v, age));
      ctx.fillStyle = rgba(q.col, (1 - age / .6) * .9);
      ctx.fillRect(p.x - .8, p.y - .8, 1.6, 1.6);
    }
  }

  function draw() {
    ctx.clearRect(0, 0, W, H);
    const dark = isDark(), col = sp.col, cs = a => rgba(col, a), cs2 = a => rgba(sp.col2, a);
    // dải màu từ màu chính (p0) sang màu phụ (p1)
    const grad = (p0, p1, a) => { const g = ctx.createLinearGradient(p0.x, p0.y, p1.x, p1.y); g.addColorStop(0, cs(a)); g.addColorStop(1, cs2(a)); return g; };
    const holo = style === 'holo', mecha = style === 'mecha';
    drawWeb();
    drawFx();
    drawBug();
    if (sp.thread) {
      ctx.save(); ctx.strokeStyle = cs2(.7); ctx.lineWidth = .7; glow(cs2(1), 4);
      line(sp.thread, spinneret()); ctx.fillStyle = cs(.9); dot(sp.thread, 1.4); ctx.restore();
    }
    const f = fwd(), r = right();
    const sway = Math.sin(time * 9) * Math.min(1, sp.speed / 120) * .6 * S;
    const breathe = 1 + .04 * Math.sin(time * 2.2) * sp.curl;
    const A = add(sub(sp.p, mul(f, 6.4 * S)), mul(r, sway)), C = add(sp.p, mul(f, .4 * S)), Hd = add(sp.p, mul(f, 4.3 * S));
    const flick = holo ? .8 + .2 * Math.sin(time * 37) * Math.sin(time * 11) : 1;
    const docked = sp.mode === 'nest' || sp.mode === 'sleep';
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.save();
    if (sp.hop > 0) { const z = 1 + .35 * sp.hop; ctx.translate(sp.p.x, sp.p.y - 6 * sp.hop); ctx.scale(z, z); ctx.translate(-sp.p.x, -sp.p.y); }

    // tia quét phía trước khi đọc log
    if (sp.scan > .02) {
      const tip = add(Hd, mul(f, 46 * S)), g = ctx.createLinearGradient(Hd.x, Hd.y, tip.x, tip.y);
      g.addColorStop(0, cs(.3 * sp.scan)); g.addColorStop(1, cs(0));
      ctx.fillStyle = g; poly([Hd, add(tip, mul(r, 15 * S)), sub(tip, mul(r, 15 * S))]); ctx.fill();
    }

    // bóng đổ
    if (!holo) {
      const o = v(2.2 * S, 3.2 * S);
      ctx.save();
      ctx.globalAlpha = dark ? .4 : .16; ctx.strokeStyle = ctx.fillStyle = '#000'; ctx.lineWidth = 1.2 * S;
      for (const l of legs) line(add(l.attach, o), add(l.knee, mul(o, 1.5)), add(l.tip, mul(o, .25 + l.lift * 1.8)));
      ellipse(add(A, o), 6.4 * S * breathe, 4.8 * S * breathe, sp.h); ctx.fill();
      ellipse(add(C, o), 4.3 * S, 3.5 * S, sp.h); ctx.fill();
      ctx.restore();
    }
    // quầng sáng theo trạng thái
    const gg = ctx.createRadialGradient(sp.p.x, sp.p.y, 0, sp.p.x, sp.p.y, 26 * S);
    gg.addColorStop(0, cs((dark ? .3 : .16) * (docked ? .4 : 1))); gg.addColorStop(.55, cs2((dark ? .12 : .07) * (docked ? .4 : 1))); gg.addColorStop(1, cs2(0));
    ctx.fillStyle = gg; ctx.beginPath(); ctx.arc(sp.p.x, sp.p.y, 26 * S, 0, TAU); ctx.fill();

    // chân
    for (const l of legs) {
      const w = 1 + l.lift * .3;
      if (holo) {
        ctx.globalAlpha = flick;
        ctx.strokeStyle = grad(l.attach, l.tip, .9); ctx.lineWidth = .75 * S; glow(cs(1), 4 * S);
        line(l.attach, l.knee, l.tip); noGlow();
        ctx.globalAlpha = 1;
      } else {
        ctx.fillStyle = mecha ? '#b4bcc8' : '#121826';
        ctx.strokeStyle = mecha ? '#323946' : 'rgba(0,0,0,0)'; ctx.lineWidth = .45;
        shard(l.attach, l.knee, 1.05 * S * w, .75 * S * w); ctx.fill(); if (mecha) ctx.stroke();
        shard(l.knee, l.tip, .7 * S * w, .2 * S * w); ctx.fill(); if (mecha) ctx.stroke();
        ctx.lineWidth = .4 * S;
        if (mecha) ctx.strokeStyle = 'rgba(255,255,255,.8)';
        else { ctx.strokeStyle = grad(l.attach, l.tip, .95); glow(cs(1), 3 * S); }
        line(l.attach, l.knee, l.tip); noGlow();
      }
      // khớp gối và mũi chân
      ctx.fillStyle = '#0b0f17';
      if (!holo) dot(l.knee, .85 * S);
      const jc = l.i % 2 ? cs2 : cs;
      ctx.fillStyle = jc(.95); glow(jc(1), 4 * S); dot(l.knee, .45 * S);
      ctx.fillStyle = cs2(.95);
      if (l.lift < .1 && !docked) dot(l.tip, .4 * S);
      noGlow();
    }

    // thân
    const abd = facet(A, 6.4 * S * breathe, 4.8 * S * breathe, 8, f, r, Math.PI / 8);
    const ceph = facet(C, 4.3 * S, 3.5 * S, 6, f, r, 0);
    const chevron = (c, s) => [add(sub(c, mul(f, 1.2 * s)), mul(r, 3.6 * s)), add(c, mul(f, .8 * s)), sub(sub(c, mul(f, 1.2 * s)), mul(r, 3.6 * s))];
    if (holo) {
      ctx.globalAlpha = flick;
      for (const pts of [abd, ceph]) {
        poly(pts); ctx.fillStyle = cs(.12); ctx.fill();
        ctx.strokeStyle = grad(add(sp.p, mul(f, 6 * S)), sub(sp.p, mul(f, 13 * S)), .95); ctx.lineWidth = .7 * S; glow(cs(1), 5 * S); ctx.stroke(); noGlow();
      }
      ctx.strokeStyle = cs2(.5); ctx.lineWidth = .4 * S;
      for (let k = -2; k <= 2; k++) {
        const c = add(A, mul(f, k * 1.9 * S)), half = Math.sqrt(Math.max(0, 1 - (k * 1.9 / 6.4) ** 2)) * 4.6 * S;
        line(add(c, mul(r, half)), sub(c, mul(r, half)));
      }
      ctx.globalAlpha = 1;
    } else {
      for (const [pts, c, rad] of [[abd, A, 7.5 * S], [ceph, C, 5 * S]]) {
        const g = ctx.createRadialGradient(c.x - 1.6 * S, c.y - 1.8 * S, .3, c.x, c.y, rad);
        if (mecha) { g.addColorStop(0, '#f8fafc'); g.addColorStop(.45, '#aeb7c4'); g.addColorStop(1, '#4b5462'); }
        else { g.addColorStop(0, '#34405a'); g.addColorStop(.5, '#141b2a'); g.addColorStop(1, '#06080d'); }
        poly(pts); ctx.fillStyle = g; ctx.fill();
        if (mecha) { ctx.strokeStyle = '#2b313c'; ctx.lineWidth = .5; ctx.stroke(); }
        else { ctx.strokeStyle = grad(add(c, mul(f, rad)), sub(c, mul(f, rad)), .8); ctx.lineWidth = .5 * S; glow(cs(1), 3 * S); ctx.stroke(); noGlow(); }
      }
      ctx.strokeStyle = mecha ? 'rgba(43,49,60,.6)' : cs2(.55); ctx.lineWidth = .4 * S;
      line(add(A, mul(f, 5.4 * S)), sub(A, mul(f, 6 * S)));
      line(...chevron(sub(A, mul(f, 2.4 * S)), .8 * S));
      line(...chevron(add(A, mul(f, 2.6 * S)), .6 * S));
    }
    // lõi năng lượng
    const pulse = docked ? .8 : 1 + .2 * Math.sin(time * 4.2), core = sub(A, mul(f, .4 * S));
    glow(cs(1), 10 * S); ctx.fillStyle = cs(docked ? .5 : .95); dot(core, 1.7 * S * pulse); noGlow();
    ctx.fillStyle = `rgba(255,255,255,${docked ? .4 : .9})`; dot(core, .6 * S);
    ctx.strokeStyle = cs2(docked ? .3 : .85); ctx.lineWidth = .4 * S; glow(cs2(1), 5 * S);
    ctx.beginPath(); ctx.arc(core.x, core.y, 2.5 * S * pulse, time * 2, time * 2 + TAU * .7); ctx.stroke(); noGlow();

    // răng nanh
    ctx.fillStyle = holo ? cs(.5) : mecha ? '#8a93a1' : '#1b2232';
    const gape = .8 + (sp.chomp > 0 ? 1.1 * Math.abs(Math.sin(sp.chomp * 28)) : 0);
    for (const s of [-1, 1]) { shard(add(Hd, mul(r, s * gape * S)), add(add(Hd, mul(f, 2.4 * S)), mul(r, s * .45 * S)), .5 * S, .12 * S); ctx.fill(); }
    // kính mắt quét
    const vb = add(Hd, mul(f, -.5 * S)), vm = add(Hd, mul(f, .6 * S));
    ctx.strokeStyle = cs(docked ? .45 : 1); ctx.lineWidth = .85 * S; glow(cs(1), 6 * S);
    ctx.beginPath(); ctx.moveTo(vb.x + r.x * 1.6 * S, vb.y + r.y * 1.6 * S);
    ctx.quadraticCurveTo(vm.x, vm.y, vb.x - r.x * 1.6 * S, vb.y - r.y * 1.6 * S); ctx.stroke();
    // điểm sáng chạy qua lại trên kính
    if (!docked) {
      const k = Math.sin(time * 5) * 1.3 * S, sp1 = add(add(vb, mul(f, .45 * S)), mul(r, k));
      ctx.fillStyle = 'rgba(255,255,255,.95)'; dot(sp1, .38 * S);
    }
    noGlow();

    // khối dữ liệu đang tha
    if (sp.carry) {
      const b = add(Hd, mul(f, 3.6 * S)), cc = rgba(sp.carry, 1);
      ctx.strokeStyle = rgba(sp.carry, .55); ctx.lineWidth = .4;
      for (const l of legs) if (l.i === 0) line(l.tip, b);
      ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(time * 3);
      glow(cc, 10); ctx.fillStyle = rgba(sp.carry, .9); ctx.fillRect(-1.7 * S, -1.7 * S, 3.4 * S, 3.4 * S);
      noGlow(); ctx.strokeStyle = 'rgba(255,255,255,.85)'; ctx.lineWidth = .4; ctx.strokeRect(-1.7 * S, -1.7 * S, 3.4 * S, 3.4 * S);
      ctx.restore();
    }
    ctx.restore();
    // ngủ thì ngáy
    if (sp.mode === 'sleep' && sp.curl > .8) {
      for (let k = 0; k < 3; k++) {
        const ph = (time * .45 + k / 3) % 1;
        ctx.font = `600 ${7 + ph * 5}px system-ui, sans-serif`; ctx.fillStyle = cs((1 - ph) * .9);
        ctx.fillText('z', sp.p.x + 8 + ph * 10 + Math.sin(ph * 6) * 2, sp.p.y - 10 - ph * 22);
      }
    }
  }

  let last = performance.now();
  function frame(now) {
    let acc = clamp((now - last) / 1000, 0, .25); last = now;
    while (acc > 0) {
      DT = Math.min(acc, 1 / 60); acc -= DT; time += DT;
      if (!Number.isFinite(sp.p.x + sp.p.y + sp.h + sp.speed + sp.curl)) { sp.p = nestPoint(); sp.h = Math.PI / 2; sp.speed = 0; sp.curl = 1; for (const l of legs) { l.foot = sp.p; l.stepping = false; } }
      update();
    }
    draw();
    if (!on && sp.mode === 'nest' && sp.curl >= 1 && dist(sp.p, nestPoint()) < .5) { looping = false; return; }
    requestAnimationFrame(frame);
  }
  document.addEventListener('visibilitychange', () => { last = performance.now(); });

  // ---------- bật / tắt ở tổ ----------
  function render() {
    nestBtn.classList.toggle('is-on', on);
    nestBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    nestBtn.title = on ? 'Tắt nhện: nhện bò về tổ nằm.' : 'Bật nhện: nhện bò ra làm màu (không ảnh hưởng task).';
    document.querySelectorAll('[data-spider-style]').forEach(b => b.setAttribute('aria-pressed', b.dataset.spiderStyle === style ? 'true' : 'false'));
  }
  function setOn(val) {
    on = val;
    if (on) { sp.mode = 'active'; lastAct = performance.now(); }
    else { queue.length = 0; job = null; sp.tap = null; sp.carry = null; sp.thread = null; sp.hop = 0; bug = null; sp.mode = 'home'; }
    save(); render(); wakeLoop();
  }
  nestBtn.addEventListener('click', () => setOn(!on));
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-spider-style]');
    if (!b) return;
    style = b.dataset.spiderStyle; save(); render(); wakeLoop();
  });
  // giữ chỗ nhện khi chuyển trang trong web -> không bị bật về tổ mỗi lần tải trang
  addEventListener('pagehide', () => {
    if (!active()) return;
    try { sessionStorage.setItem('ppc-spider-pos', JSON.stringify({ x: sp.p.x, y: sp.p.y, h: sp.h, at: Date.now() })); } catch (e) { /* bỏ qua */ }
  });
  if (on) {
    sp.mode = 'active';
    let pos = null;
    try { pos = JSON.parse(sessionStorage.getItem('ppc-spider-pos') || 'null'); } catch (e) { pos = null; }
    if (pos && Date.now() - pos.at < 15000 && Number.isFinite(pos.x + pos.y + pos.h)) {
      sp.p = v(clamp(pos.x, 10, W - 10), clamp(pos.y, 10, H - 10)); sp.h = pos.h; sp.curl = 0;
      for (const l of legs) l.foot = restOf(l, fwd(), right()).rest;
    }
  }
  render();
  wakeLoop();

  const active = () => on && sp.mode !== 'home' && sp.mode !== 'nest';
  function wake() { lastAct = performance.now(); if (on && sp.mode === 'sleep') sp.mode = 'active'; }
  addEventListener('mousemove', e => { mouse.p = v(e.clientX, e.clientY); mouse.t = time; wake(); }, { passive: true });
  addEventListener('keydown', wake);
  function urgent(j) { wake(); queue.unshift(j); job = null; sp.tap = null; sp.carry = null; sp.thread = null; sp.hop = 0; }
  // chọc vào nhện (canvas không chặn chuột nên bắt ở document, không cản cú bấm thật)
  addEventListener('pointerdown', e => {
    const at = v(e.clientX, e.clientY);
    if (!active() || dist(at, sp.p) > 24) return;
    fun.pokes = fun.pokes.filter(t => time - t < 2.5); fun.pokes.push(time);
    const angry = fun.pokes.length >= 3;
    if (angry) fun.pokes = [];
    fun.shy = time + 4;
    urgent({ type: 'startle', from: at, angry });
  }, { passive: true, capture: true });
  const KIND = { ok: COL.ok, err: COL.err, chk: COL.chk };

  window.ppcSpider = {
    // trả về Promise xong khi nhện gõ trúng nút (tối đa 1,2 giây) để trang có thể chờ rồi mới chuyển
    tap(el) {
      if (!active() || !el) return Promise.resolve();
      return new Promise(resolve => {
        setTimeout(resolve, 1200);
        urgent({ type: 'tap', el, press: () => { el.classList.add('spider-press'); setTimeout(() => el.classList.remove('spider-press'), 220); resolve(); } });
      });
    },
    watch(el) { area = el || null; },
    running(val) { running = Boolean(val); if (running) wake(); },
    result(line, tile, kind) {
      if (!active() || !line || !tile || !KIND[kind]) return;
      wake();
      // tối đa 3 lượt tha đang chờ, dòng mới thay dòng cũ nhất để nhện không bị dồn việc
      const ds = queue.filter(j => j.type === 'deliver');
      if (ds.length >= 3) queue.splice(queue.indexOf(ds[0]), 1);
      queue.push({ type: 'deliver', line, tile, col: KIND[kind] });
    },
    finish(kind) {
      running = false;
      if (!active()) return;
      wake();
      for (let i = queue.length - 1; i >= 0; i--) if (queue[i].type === 'web') queue.splice(i, 1);
      queue.push({ type: 'web', col: KIND[kind] || COL.ok });
    },
    bell() {
      const bell = document.querySelector('[data-prompt-open]');
      if (!active() || !bell) return;
      urgent({ type: 'tap', el: bell, press: () => { bell.classList.remove('spider-shake'); void bell.offsetWidth; bell.classList.add('spider-shake'); } });
    },
  };
})();
