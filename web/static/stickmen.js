/* Người que PPC Web – linh vật làm màu, KHÔNG ảnh hưởng luồng chạy hay số liệu task.
   Bật/tắt bằng ngôi nhà cạnh tổ nhện: mở cửa -> tối đa 5 người que chạy ra, tắt -> chạy về nhà, đóng cửa.
   Đứng / chạy / nhảy trên mép trên các nút, ô, thẻ; quăng dây kéo người lên chỗ cao, đu dây qua các ô.
   Hòa bình (đang chạy task): thả dây xuống khung log kéo "kết quả" lên, chuyền nhau rồi đập vào ô đếm.
   Đại chiến (lúc rảnh): về nhà lấy vũ khí, nhặt nút trên giao diện ném nhau (chỉ là hình vẽ, nút thật không bị bấm);
   chết thì để lại bia mộ, 5 phút sau hồi sinh từ nhà.
   Nhóm anh hùng (static/heroes.js -> window.ppcHeroDefs, bật/tắt bằng tháp cạnh ngôi nhà): dùng chung thân thể / di chuyển /
   máu / hồi sinh với người que nhưng đánh bằng chiêu riêng (def.skills), có thể bay (def.fly); đánh tự do với mọi người.
   Thêm nhân vật mới = thêm 1 mục vào heroes.js (không phải sửa file này).
   app.js báo sự kiện qua window.ppcStick: tap(nút) · watch(khung log) · running(true/false) · result(dòng, ô đếm, kind) · finish(kind) · bell(). */
(() => {
  const towerBtn = document.querySelector('[data-hero-tower]');
  if (!towerBtn || !window.CanvasRenderingContext2D) return;
  const canvas = document.createElement('canvas');
  canvas.className = 'stick-canvas';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.append(canvas);
  const ctx = canvas.getContext('2d');
  const KEY = 'ppc-stick:' + (document.body.dataset.userAcc || '');
  const MODES = ['auto', 'peace', 'war'];
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { saved = {}; }
  const on = false;   // người que đã bỏ (03/11) – giữ biến cho các chỗ engine dùng chung 'on || heroOn'
  let mode = MODES.includes(saved.mode) ? saved.mode : 'auto';
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ mode })); } catch (e) { /* chế độ riêng tư */ } };
  // anh hùng: danh sách nhân vật từ heroes.js; bật/tắt + chọn ai ra lưu riêng
  const HEROES = (Array.isArray(window.ppcHeroDefs) ? window.ppcHeroDefs : []).filter(d => d && d.id && Array.isArray(d.skills));
  const HKEY = 'ppc-hero:' + (document.body.dataset.userAcc || '');
  let hsaved = {};
  try { hsaved = JSON.parse(localStorage.getItem(HKEY) || '{}') || {}; } catch (e) { hsaved = {}; }
  let heroOn = hsaved.on === true;
  let picks = Array.isArray(hsaved.picks) ? hsaved.picks.filter(id => HEROES.some(d => d.id === id)) : HEROES.filter(d => d.pick).map(d => d.id);
  const saveHero = () => { try { localStorage.setItem(HKEY, JSON.stringify({ on: heroOn, picks })); } catch (e) { /* chế độ riêng tư */ } };

  // ---------- canvas ----------
  let W = 0, H = 0;
  function resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    W = innerWidth; H = innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  addEventListener('resize', () => { resize(); platAt = 0; wakeLoop(); });

  const TAU = Math.PI * 2, G = 1500, RESPAWN = 5 * 60 * 1000, DMG = .22;   // DMG: hệ số sát thương để trận đấu kéo dài vài phút
  const v = (x, y) => ({ x, y });
  const add = (a, b) => v(a.x + b.x, a.y + b.y), sub = (a, b) => v(a.x - b.x, a.y - b.y), mul = (a, k) => v(a.x * k, a.y * k);
  const len = a => Math.hypot(a.x, a.y), dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const lerp = (a, b, t) => v(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t);
  const polar = (a, r) => v(Math.cos(a) * r, Math.sin(a) * r);
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const rnd = (a, b) => a + Math.random() * (b - a);
  const pick = arr => arr[Math.floor(Math.random() * arr.length)];
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
  const isDark = () => {
    const t = document.documentElement.dataset.theme;
    return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  };
  const COL = { ok: [34, 197, 94], err: [239, 68, 68], chk: [245, 158, 11], run: [167, 139, 250] };

  // 5 người que: màu + phụ kiện riêng
  const STYLES = [
    { col: [239, 68, 68], acc: 'band' },
    { col: [59, 130, 246], acc: 'cap' },
    { col: [34, 197, 94], acc: 'spiky' },
    { col: [234, 179, 8], acc: 'crown' },
    { col: [168, 85, 247], acc: 'cape' },
  ];
  // kind: melee (cận chiến) | shot (bắn đạn) | ray (tia tức thì) | flame (phun lửa) | throw (ném) | trap (đặt mìn)
  const FIST = { name: 'Tay không', kind: 'melee', range: 20, dmg: 7, cd: .45, knock: 170, swing: 'stab' };
  const WEAPONS = {
    sword: { name: 'Kiếm', kind: 'melee', range: 30, dmg: 20, cd: .55, uses: 12, knock: 230, swing: 'arc' },
    saber: { name: 'Kiếm laser', kind: 'melee', range: 34, dmg: 24, cd: .5, uses: 14, knock: 260, swing: 'arc' },
    katana: { name: 'Katana', kind: 'melee', range: 32, dmg: 17, cd: .35, uses: 16, knock: 200, swing: 'arc' },
    axe: { name: 'Rìu', kind: 'melee', range: 28, dmg: 28, cd: .85, uses: 9, knock: 330, swing: 'arc' },
    hammer: { name: 'Búa tạ', kind: 'melee', range: 27, dmg: 32, cd: .95, uses: 8, knock: 440, swing: 'arc' },
    bat: { name: 'Gậy bóng chày', kind: 'melee', range: 28, dmg: 15, cd: .6, uses: 12, knock: 540, swing: 'arc' },
    pan: { name: 'Chảo gang', kind: 'melee', range: 24, dmg: 14, cd: .5, uses: 14, knock: 300, swing: 'arc', bonk: true },
    spear: { name: 'Giáo', kind: 'melee', range: 44, dmg: 16, cd: .6, uses: 12, knock: 240, swing: 'stab' },
    scythe: { name: 'Lưỡi hái', kind: 'melee', range: 38, dmg: 26, cd: .9, uses: 9, knock: 280, swing: 'arc' },
    nunchaku: { name: 'Côn nhị khúc', kind: 'melee', range: 26, dmg: 8, cd: .22, uses: 30, knock: 120, swing: 'spin' },
    chainsaw: { name: 'Cưa máy', kind: 'melee', range: 26, dmg: 5, cd: .12, uses: 50, knock: 60, swing: 'stab' },
    gloves: { name: 'Găng đấm bốc', kind: 'melee', range: 22, dmg: 11, cd: .3, uses: 25, knock: 260, swing: 'stab' },
    bow: { name: 'Cung', kind: 'shot', proj: 'arrow', range: 380, dmg: 16, cd: 1.1, uses: 6, speed: 560, g: .5 },
    crossbow: { name: 'Nỏ', kind: 'shot', proj: 'bolt', range: 420, dmg: 20, cd: 1.3, uses: 6, speed: 820, g: .2 },
    pistol: { name: 'Súng laser', kind: 'shot', proj: 'laser', range: 440, dmg: 7, cd: .5, uses: 16, speed: 950 },
    minigun: { name: 'Súng máy', kind: 'shot', proj: 'laser', range: 400, dmg: 3, cd: .08, uses: 60, speed: 1000, spread: .12 },
    shotgun: { name: 'Shotgun', kind: 'shot', proj: 'pellet', range: 210, dmg: 5, cd: 1, uses: 7, speed: 700, pellets: 6, spread: .3 },
    sniper: { name: 'Súng bắn tỉa', kind: 'ray', range: 900, dmg: 30, cd: 2.2, uses: 4 },
    zapper: { name: 'Gậy sét', kind: 'ray', range: 260, dmg: 12, cd: 1, uses: 8, chain: true },
    rocket: { name: 'Bazooka', kind: 'shot', proj: 'rocket', range: 520, dmg: 34, cd: 1.8, uses: 3, speed: 380, boom: 55 },
    plasma: { name: 'Pháo plasma', kind: 'shot', proj: 'plasma', range: 420, dmg: 26, cd: 1.5, uses: 4, speed: 300, boom: 42 },
    staff: { name: 'Gậy phép', kind: 'shot', proj: 'fireball', range: 380, dmg: 12, cd: .9, uses: 8, speed: 420, burn: 2.2 },
    freeze: { name: 'Súng băng', kind: 'shot', proj: 'ice', range: 360, dmg: 6, cd: 1.1, uses: 7, speed: 520, freeze: 1.6 },
    flamer: { name: 'Súng phun lửa', kind: 'flame', range: 95, dmg: 1.6, cd: .05, uses: 120, burn: 1.2 },
    shuriken: { name: 'Phi tiêu', kind: 'throw', proj: 'shuriken', range: 340, dmg: 10, cd: .45, uses: 10, speed: 620, g: .15 },
    boomerang: { name: 'Boomerang', kind: 'throw', proj: 'boomerang', range: 300, dmg: 12, cd: 1.6, uses: 6, speed: 480 },
    bomb: { name: 'Lựu đạn', kind: 'throw', proj: 'bomb', range: 300, dmg: 34, cd: 1.3, uses: 3, boom: 50, lob: true },
    mine: { name: 'Mìn', kind: 'trap', range: 230, dmg: 36, cd: 1.6, uses: 3, boom: 48 },
  };
  const WEAPON_IDS = Object.keys(WEAPONS);
  const isMelee = w => w.kind === 'melee';
  const isGun = id => ['bow', 'crossbow', 'pistol', 'minigun', 'shotgun', 'sniper', 'rocket', 'plasma', 'freeze', 'flamer'].includes(id);

  // ---------- chỗ đứng: mép trên các nút, ô, thẻ đang hiện ----------
  const PLAT_SEL = 'button, input, select, textarea, table, article, h1, h2, .card, .quick-card, .task-run-card, .log-block, .result-card, .attention-item, .gtx-stat, .admin-stat, .metric-link, .status-badge, .sch-pill, .run-progress-card, [data-log-viewport], .nav-item';
  const FLOOR = { el: null, floor: true };
  let plats = [], platAt = 0;
  const topEdge = () => { const t = document.querySelector('.topbar'); return t ? Math.max(0, t.getBoundingClientRect().bottom) : 0; };
  function rectOf(pl) {
    if (!pl) return null;
    if (pl.floor) return { l: -1e4, r: 1e4, y: H - 2 };
    if (!pl.el.isConnected) return null;
    const r = pl.el.getBoundingClientRect();
    if (!r.width || r.top < topEdge() + 20 || r.top > H - 4) return null;
    return { l: r.left, r: r.right, y: r.top };
  }
  const platCache = new WeakMap();
  const platOf = el => { if (!el) return null; let p = platCache.get(el); if (!p) { p = { el }; platCache.set(el, p); } return p; };
  function refreshPlats() {
    const top = topEdge(), out = [];
    for (const el of document.querySelectorAll(PLAT_SEL)) {
      if (el.closest('.topbar, .profile-dropdown')) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 28 || r.height < 12 || r.top < top + 34 || r.top > H - 16 || r.right < 0 || r.left > W) continue;
      // bị hộp thoại / phần khác che thì không đứng được
      const hit = document.elementFromPoint(clamp(r.left + r.width / 2, 1, W - 1), r.top + 2);
      if (!hit || !(hit === el || el.contains(hit) || hit.contains(el))) continue;
      out.push(platOf(el));
      if (out.length >= 160) break;
    }
    plats = out;
  }
  addEventListener('scroll', () => { platAt = 0; }, { passive: true, capture: true });

  // ---------- trạng thái ----------
  let men = [], projs = [], parts = [], rays = [], jobs = [], crateT = 15, area = null, running = false, peaceUntil = 0;
  let time = 0, DT = 0, looping = false, last = performance.now();
  const grabbed = new Set();
  // cửa ra vào: người que = ngôi nhà, anh hùng = tháp
  const doorPoint = () => { const r = towerBtn.getBoundingClientRect(); return v(r.left + r.width / 2, r.bottom - 3); };
  const homeGoal = m => ({ house: true, who: m });

  function makeMan(i, def = null) {
    const maxHp = def ? def.hp || 100 : 100;
    return { i, def, id: def ? def.id : 'stick' + i, st: def ? { col: def.col, acc: null } : STYLES[i], size: def ? (def.size || 1) * 1.12 : 1, maxHp,
      sk: {}, flying: false, p: doorPoint(def ? { def } : null), vel: v(0, 0), face: 1, ground: null, hp: maxHp, alive: true, respawnAt: 0,
      weapon: null, uses: 0, cd: 0, atk: 0, state: 'home', goal: null, mission: null, job: null, carry: null, rope: null,
      anim: rnd(0, TAU), hurt: 0, think: 0, wait: 0, deadT: 0, tomb: null, emote: null, emoteT: 0, pose: null, poseT: 0,
      scale: 1, t: 0, ignore: null, ignoreT: 0, kills: 0 };
  }
  const outMen = () => men.filter(m => m.state === 'out' && m.alive);
  const say = (m, text, t = 1.4) => { m.emote = text; m.emoteT = t; };
  // Tự động: rảnh thì đánh từng đợt (45–90 giây) xen nghỉ (25–50 giây); đang chạy task thì hòa bình
  let cycleWar = false, cycleT = 8;
  const warNow = () => (on || heroOn) && (mode === 'war' || (mode === 'auto' && cycleWar && !running && !jobs.length && time > peaceUntil)) && outMen().length >= 2;
  let wasWar = false;

  // ---------- di chuyển ----------
  function goalPoint(g) {
    if (!g) return null;
    if (g.air) return g.air;
    if (g.house) return doorPoint(g.who);
    const r = rectOf(g.plat);
    if (!r) return null;
    return v(clamp(r.l + g.fx * (r.r - r.l), Math.max(r.l + 4, 10), Math.min(r.r - 4, W - 10)), r.y);
  }
  function goalAt(pl, x) {
    const r = rectOf(pl);
    if (!r) return null;
    return { plat: pl, fx: r.floor ? 0 : clamp((x - r.l) / Math.max(1, r.r - r.l), 0, 1), x };
  }
  // chỗ đứng ngay dưới / gần điểm (x, y)
  function platNear(x, y) {
    let best = null, bd = 1e9;
    for (const pl of plats) {
      const r = rectOf(pl);
      if (!r || r.r - r.l < 30) continue;
      const dx = x < r.l ? r.l - x : x > r.r ? x - r.r : 0, dy = Math.abs(r.y - y);
      const d = dx * 1.5 + dy;
      if (d < bd) { bd = d; best = pl; }
    }
    return best && bd < 260 ? best : FLOOR;
  }
  const floorGoal = x => ({ plat: FLOOR, fx: 0, x });
  function goalPointOrFloor(g) { if (g && g.plat === FLOOR) return v(clamp(g.x, 12, W - 12), H - 2); return goalPoint(g); }

  function jumpTo(m, tp) {
    const dx = tp.x - m.p.x, dy = tp.y - m.p.y;
    const T = Math.max(clamp(Math.abs(dx) / 260, .3, .8), dy < 0 ? Math.sqrt(-2 * dy / G) * 1.25 : .3);
    const vy = (dy - .5 * G * T * T) / T;
    if (vy < -760) return false;
    m.ground = null; m.ignore = null; m.vel = v(dx / T, vy); m.face = Math.sign(dx) || m.face;
    return true;
  }
  function grapple(m, a, kind = 'pull') { m.ground = null; m.rope = { kind, a, t: 0, L: dist(hand(m), a) }; }
  const K = m => m.scale * (m.size || 1);
  const hand = m => v(m.p.x + m.face * 4 * K(m), m.p.y - 26 * K(m));
  const center = m => v(m.p.x, m.p.y - 17 * K(m));
  // anh hùng biết bay (def.fly): bay thẳng tới đích; đích 'air' = lơ lửng tại chỗ, đích ô = đáp xuống
  function fly(m, tp, g, speed) {
    m.flying = true; m.ground = null; m.rope = null;
    const d = sub(g.air ? tp : v(tp.x, tp.y - 2), m.p), dd = len(d), sp = Math.max(speed, 170) * 1.6;
    m.vel = lerp(m.vel, dd > 1 ? mul(d, Math.min(sp, dd * 4) / dd) : v(0, 0), Math.min(1, DT * 5));
    if (Math.abs(d.x) > 4) m.face = Math.sign(d.x);
    if (dd < 8) { if (!g.air && !g.house) { m.flying = false; m.vel = v(0, 0); } return true; }
    return false;
  }

  // đi tới goal; trả về true khi tới nơi
  function navigate(m, speed = 150) {
    const g = m.goal, tp = goalPointOrFloor(g);
    if (!tp) { m.goal = null; return true; }
    const canFly = m.def && m.def.fly && !(m.frozen > 0);
    if (g.air && !canFly) { m.goal = null; return true; }
    if (canFly && (m.flying || g.air || g.house || Math.abs(tp.y - m.p.y) > 30 || Math.abs(tp.x - m.p.x) > 220)) return fly(m, tp, g, speed);
    if (m.rope) return false;
    if (!m.ground) { m.vel.x += clamp(tp.x - m.p.x, -1, 1) * 300 * DT; m.vel.x = clamp(m.vel.x, -320, 320); return false; }
    const dx = tp.x - m.p.x, dy = tp.y - m.p.y;
    if (g.house) {
      grapple(m, tp); return false;
    }
    if (Math.abs(dy) < 4) {
      // cùng độ cao: đi thẳng (rơi khỏi mép thì tự tính lại)
      if (Math.abs(dx) < 6) { m.vel.x = 0; return true; }
      m.vel.x = Math.sign(dx) * speed; m.face = Math.sign(dx);
      return false;
    }
    if (dy > 0) {
      // thấp hơn: nhảy xuống xuyên qua chỗ đang đứng, lướt về phía đích
      m.ignore = m.ground; m.ignoreT = .3; m.ground = null;
      m.vel = v(clamp(dx * 2.5, -speed * 1.6, speed * 1.6), -140); m.face = Math.sign(dx) || m.face;
      return false;
    }
    if (Math.abs(dx) > 300) { m.vel.x = Math.sign(dx) * speed; m.face = Math.sign(dx); return false; }
    if (!jumpTo(m, tp)) grapple(m, tp);
    return false;
  }

  function physics(m) {
    m.ignoreT = Math.max(0, m.ignoreT - DT);
    if (m.flying) {
      m.p = add(m.p, mul(m.vel, DT));
      m.p.x = clamp(m.p.x, 8, W - 8); m.p.y = clamp(m.p.y, m.goal && m.goal.house ? 0 : topEdge() + 40, H - 2);
      return;
    }
    if (m.rope) {
      const rp = m.rope; rp.t += DT;
      if (rp.kind === 'pull') {
        const a = rp.a, d = sub(a, m.p), dd = len(d);
        m.vel = lerp(m.vel, mul(d, 720 / Math.max(dd, 1)), Math.min(1, DT * 10));
        m.p = add(m.p, mul(m.vel, DT)); m.face = Math.sign(d.x) || m.face;
        if (dd < 18 || rp.t > 2.5) { m.rope = null; m.vel = v(d.x * 2, -340); }
        return;
      }
      if (rp.kind === 'swing') {
        m.vel.y += G * DT; m.p = add(m.p, mul(m.vel, DT));
        const hp = sub(m.p, v(0, 26)), d = sub(hp, rp.a), dd = len(d);
        if (dd > rp.L) {
          const n = mul(d, 1 / dd);
          m.p = add(add(rp.a, mul(n, rp.L)), v(0, 26));
          const rad = m.vel.x * n.x + m.vel.y * n.y;
          if (rad > 0) m.vel = sub(m.vel, mul(n, rad));
        }
        if (Math.abs(m.vel.x) > 20) m.face = Math.sign(m.vel.x);
        if (rp.t > rp.dur) { m.rope = null; m.vel.y -= 120; }
        return;
      }
    }
    if (m.ground) {
      const r = rectOf(m.ground);
      if (!r) { m.ground = null; }
      else {
        m.p.y = r.y; m.p.x += m.vel.x * DT; m.vel.y = 0;
        if (m.p.x < r.l - 2 || m.p.x > r.r + 2) { m.ground = null; m.vel.y = -40; }
      }
    }
    if (!m.ground) {
      const prevY = m.p.y;
      m.vel.y = Math.min(m.vel.y + G * DT, 1100);
      m.p = add(m.p, mul(m.vel, DT));
      if (m.vel.y > 0) {
        let land = null, ly = 1e9;
        const extra = m.goal && m.goal.plat && !m.goal.plat.floor ? [m.goal.plat] : [];   // đích luôn đáp được (ô đếm nhỏ...)
        for (const pl of [...plats, ...extra, FLOOR]) {
          if (pl === m.ignore && m.ignoreT > 0) continue;
          const r = rectOf(pl);
          if (!r || m.p.x < r.l || m.p.x > r.r) continue;
          if (prevY <= r.y + 1 && m.p.y >= r.y && r.y < ly) { land = pl; ly = r.y; }
        }
        if (land) {
          m.p.y = ly; m.ground = land; m.vel.y = 0; m.vel.x *= .4; if (m.alive) dust(m.p, 3);
          if (m.def) m.squash = .16;   // nhún khi tiếp đất (anh hùng)
          if (m.onLand) { const f = m.onLand; m.onLand = null; if (m.alive) f(m); }   // chiêu nhảy đập (Hulk, Panther...)
        }
      }
    }
    if (m.p.x < 8) { m.p.x = 8; m.vel.x = Math.abs(m.vel.x) * .3; }
    if (m.p.x > W - 8) { m.p.x = W - 8; m.vel.x = -Math.abs(m.vel.x) * .3; }
    const ceil = topEdge() + 40;
    if (m.p.y < ceil && !(m.goal && m.goal.house)) { m.p.y = ceil; m.vel.y = Math.max(0, m.vel.y); }
    if (m.p.y > H - 2) { m.p.y = H - 2; m.ground = FLOOR; m.vel.y = 0; }
  }

  // ---------- hiệu ứng ----------
  function dust(p, n, col = null) {
    for (let k = 0; k < n && parts.length < 180; k++)
      parts.push({ p: v(p.x, p.y), v: v(rnd(-60, 60), rnd(-60, -10)), t0: time, life: .4, col: col || [148, 163, 184], r: 1.4 });
  }
  function burst(p, col, n = 14, sp = 120) {
    for (let k = 0; k < n && parts.length < 180; k++) {
      const a = rnd(0, TAU), s = rnd(.3, 1) * sp;
      parts.push({ p: v(p.x, p.y), v: v(Math.cos(a) * s, Math.sin(a) * s), t0: time, life: rnd(.35, .7), col, r: rnd(1, 2.2), g: true });
    }
  }
  const bump = (el, cls = 'stick-bump') => { if (!el) return; el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); setTimeout(() => el.classList.remove(cls), 700); };

  // ---------- chiến đấu ----------
  function hurt(m, dmg, from, knock = 220, fx = {}) {
    if (!m.alive || m.state !== 'out') return;
    if (m.def && m.def.block) dmg *= m.def.block(m, from, E);   // khiên Cap, khiên phép Strange...
    m.hp -= dmg * DMG; m.hurt = .3;
    if (m.def && m.def.onHurt) m.def.onHurt(m, dmg, E);
    if (fx.freeze || fx.web || fx.stun) m.flying = false;
    if (fx.freeze) { m.frozen = fx.freeze; m.frozenKind = 'ice'; say(m, '🥶', 1); }
    else if (fx.web) { m.frozen = Math.max(m.frozen || 0, fx.web); m.frozenKind = 'web'; say(m, 'Dính tơ!', 1); }
    else if (fx.stun) { m.frozen = Math.max(m.frozen || 0, fx.stun); m.frozenKind = 'stun'; }
    if (fx.burn) m.burn = Math.max(m.burn || 0, fx.burn);
    const dir = Math.sign(m.p.x - from.x) || 1;
    if (knock > 40) { m.ground = null; m.rope = null; m.vel = v(dir * knock, -knock * .75); }
    burst(center(m), m.st.col, 6, 90);
    if (m.hp <= 0) die(m);
    else if (Math.random() < .3 && !fx.freeze) say(m, pick(['Ui!', 'Á!', '💢', 'Hự!', 'Đau!']), .8);
  }
  function die(m) {
    if (m.weapon) dropItem(center(m), m.weapon, m.uses);   // rơi vũ khí cho người khác nhặt
    m.alive = false; m.hp = 0; m.deadT = 0; m.respawnAt = Date.now() + RESPAWN;
    m.weapon = null; m.uses = 0; m.job = null; m.goal = null; m.mission = null; m.rope = null; m.emote = null; m.frozen = 0; m.burn = 0;
    m.flying = false; m.onLand = null; m.itemOut = false;
    dropCarry(m);
    burst(center(m), m.st.col, 22, 160);
  }
  function dropCarry(m) {
    if (m.carry && m.carry.ui) returnUi(m.carry.ui, hand(m));
    m.carry = null;
  }
  function enemies(m) { return outMen().filter(o => o !== m); }
  function nearest(m, list) { let b = null, bd = 1e9; for (const o of list) { const d = dist(o.p, m.p); if (d < bd) { bd = d; b = o; } } return b; }
  function giveWeapon(m, id, uses) {
    m.weapon = id; m.uses = uses || WEAPONS[id].uses;
    say(m, WEAPONS[id].name + '!', 1.3);
  }

  function attack(m, target) {
    const w = WEAPONS[m.weapon] || FIST;
    if (m.cd > 0) return;
    m.cd = w.cd * rnd(.9, 1.25);
    m.face = Math.sign(target.p.x - m.p.x) || m.face;
    const from = hand(m), to = center(target), d = sub(to, from), dd = len(d) || 1;
    if (isMelee(w)) {
      m.atk = .25;
      const hit = () => {
        if (!m.alive || !warNow()) return;
        for (const o of enemies(m)) {
          const dx = (o.p.x - m.p.x) * m.face;
          if (dx > -6 && dx < w.range + 6 && Math.abs(o.p.y - m.p.y) < 26) {
            hurt(o, w.dmg, m.p, w.knock);
            if (w.bonk) parts.push({ text: 'BONK!', p: add(center(o), v(0, -14)), t0: time, life: .7, col: [250, 204, 21] });
            if (m.weapon === 'chainsaw') burst(center(o), [239, 68, 68], 3, 70);
          }
        }
      };
      if (w.cd < .2) hit(); else setTimeout(hit, 110);
    } else if (w.kind === 'shot' || w.kind === 'throw') {
      m.atk = .2;
      for (let k = 0; k < (w.pellets || 1); k++) {
        if (w.lob) {
          const T = clamp(dd / 380, .45, 1);
          projs.push({ kind: w.proj, w, p: from, v: v(d.x / T, (d.y - .5 * G * T * T) / T), owner: m, dmg: w.dmg, t: 0, g: 1 });
          continue;
        }
        const a = Math.atan2(d.y, d.x) + (w.spread ? rnd(-w.spread, w.spread) : 0), g = w.g || 0;
        projs.push({ kind: w.proj, w, p: from, v: v(Math.cos(a) * w.speed, Math.sin(a) * w.speed - .5 * g * G * (dd / w.speed)), owner: m, dmg: w.dmg, t: 0, g, rot: 0 });
      }
      if (w.kind === 'shot') parts.push({ flashP: from, t0: time, life: .08, col: [253, 224, 71] });
    } else if (w.kind === 'ray') {
      m.atk = .25;
      if (w.chain) {
        // sét đánh trúng rồi lan sang tối đa 2 người gần đó
        const hitList = [target];
        let cur = target;
        for (let k = 0; k < 2; k++) {
          const nx = nearest(cur, enemies(m).filter(o => !hitList.includes(o) && dist(o.p, cur.p) < 140));
          if (!nx) break;
          hitList.push(nx); cur = nx;
        }
        let prev = from;
        hitList.forEach((o, i) => { const c = center(o); rays.push({ a: prev, b: c, t0: time, life: .28, zap: true }); hurt(o, w.dmg * (i ? .6 : 1), prev, 120); prev = c; });
      } else {
        const miss = Math.random() < .25;
        const end = miss ? add(to, v(rnd(-30, 30), rnd(-40, -15))) : to;
        rays.push({ a: from, b: add(from, mul(sub(end, from), 900 / (dist(end, from) || 1))), t0: time, life: .35, col: m.st.col });
        if (!miss) { hurt(target, w.dmg, from, 320); say(m, 'Headshot!', 1); }
      }
    } else if (w.kind === 'flame') {
      m.atk = .1;
      for (let k = 0; k < 2; k++) {
        const a = Math.atan2(d.y, d.x) + rnd(-.22, .22), sp = rnd(230, 310);
        projs.push({ kind: 'flame', w, p: from, v: v(Math.cos(a) * sp, Math.sin(a) * sp), owner: m, dmg: w.dmg, t: 0, g: -.06 });
      }
    } else if (w.kind === 'trap') {
      if (!m.ground) return;
      m.atk = .2;
      projs.push({ kind: 'mine', w, p: v(m.p.x, m.p.y), at: goalAt(m.ground, m.p.x) || floorGoal(m.p.x), owner: m, dmg: w.dmg, t: 0 });
      m.goal = m.ground === FLOOR ? floorGoal(m.p.x + rnd(-200, 200)) : null; m.wait = 0;
    }
    if (m.weapon && --m.uses <= 0) { say(m, 'Hết đồ!', 1); m.weapon = null; }
  }

  // nhặt nút nhỏ trên giao diện làm "đạn" (chỉ là hình vẽ; nút thật mờ đi rồi hiện lại, KHÔNG bị bấm)
  function uiCandidates(m) {
    return plats.filter(pl => {
      const el = pl.el;
      if (!el || grabbed.has(el) || !el.matches('button, .status-badge, .sch-pill')) return false;
      const r = el.getBoundingClientRect();
      return r.width < 170 && r.height < 52 && dist(v(r.left + r.width / 2, r.top), m.p) < 280;
    });
  }
  function grabUi(m, el) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    let bg = cs.backgroundColor;
    if (!bg || bg === 'transparent' || bg === 'rgba(0, 0, 0, 0)') bg = isDark() ? '#1f2937' : '#f1f5f9';
    const k = Math.min(1, 84 / r.width, 28 / r.height);
    m.carry = { ui: { el, w: r.width * k, h: r.height * k, text: (el.innerText || el.value || '').trim().slice(0, 14), bg, fg: cs.color, rad: 5 } };
    grabbed.add(el); el.classList.add('stick-grabbed');
  }
  function returnUi(ui, from) { projs.push({ kind: 'return', p: from, ui, t: 0 }); }

  // thùng vũ khí thả dù / vũ khí rơi khi chết
  function dropItem(p, weapon, uses) { projs.push({ kind: 'crate', p: v(p.x, p.y), v: v(rnd(-60, 60), -160), g: 1, t: 0, weapon, uses, small: true }); }
  function spawnCrate() {
    projs.push({ kind: 'crate', p: v(rnd(40, W - 40), topEdge() + 6), v: v(0, 40), g: 0, chute: true, t: 0, weapon: pick(WEAPON_IDS) });
  }
  const crates = () => projs.filter(q => q.kind === 'crate' && q.at);

  function landOn(q, prev) {
    for (const pl of [...plats, FLOOR]) {
      const r = rectOf(pl);
      if (r && q.p.x >= r.l && q.p.x <= r.r && prev.y <= r.y && q.p.y >= r.y) return [pl, r];
    }
    return null;
  }

  function stepCustom(q) {
    const c = q.custom, prev = q.p;
    if (c.step && c.step(q, E) === false) q.dead = true;
    if (!q.dead) {
      q.v.y += G * (q.g || 0) * DT;
      q.p = add(q.p, mul(q.v, DT));
      q.rot = (q.rot || 0) + DT * (c.spin || 0);
      if (warNow() && q.owner) {
        for (const m of outMen()) {
          if (m === q.owner || (q.hitSet && q.hitSet.has(m)) || dist(q.p, center(m)) > (c.rad || 11) * (m.size || 1)) continue;
          (q.hitSet = q.hitSet || new Set()).add(m);
          if (c.hit) c.hit(q, m, E); else { hurt(m, q.dmg, prev, c.knock ?? 150, q.fx || {}); q.dead = true; }
          if (q.dead) break;
        }
      }
      if (!q.dead && c.land !== false && q.v.y > 0) {
        const hitP = landOn(q, prev);
        if (hitP) { if (c.land) c.land(q, hitP[0], hitP[1], E); else { q.dead = true; burst(q.p, c.col || [253, 224, 71], 5, 60); } }
      }
      if (q.t > (c.life || 4) || q.p.x < -60 || q.p.x > W + 60 || q.p.y > H + 60 || q.p.y < -80) q.dead = true;
    }
    if (q.dead && c.end) c.end(q, E);
  }
  function updateProjs() {
    for (const q of projs) {
      q.t += DT;
      if (q.custom) { stepCustom(q); continue; }
      if (q.kind === 'return') {
        const r = q.ui.el.isConnected ? q.ui.el.getBoundingClientRect() : null;
        const to = r ? v(r.left + r.width / 2, r.top + r.height / 2) : q.p;
        q.p = lerp(q.p, to, Math.min(1, DT * 7));
        if (dist(q.p, to) < 4 || q.t > 1.2) { q.dead = true; grabbed.delete(q.ui.el); q.ui.el.classList.remove('stick-grabbed'); bump(q.ui.el); }
        continue;
      }
      if (q.at) {   // đã nằm trên một ô: thùng đồ, mìn, tên cắm
        const p = goalPointOrFloor(q.at);
        if (!p) { q.dead = true; continue; }
        q.p = p;
        if (q.kind === 'mine') {
          if (q.t > 25) { q.dead = true; continue; }
          if (q.t > .8 && warNow() && outMen().some(m => (m !== q.owner || q.t > 4) && dist(m.p, q.p) < 15)) explode(q);
        }
        if (q.kind === 'crate' && q.t > 40) q.dead = true;
        if (q.stuck && q.t > q.stuck) q.dead = true;
        continue;
      }
      const prev = q.p;
      if (q.kind === 'crate' && q.chute) q.v.y = Math.min(q.v.y + 40 * DT, 70);
      q.v.y += G * (q.g || 0) * DT;
      if (q.kind === 'boomerang' && q.t > .55) {
        const back = sub(hand(q.owner), q.p), bl = len(back);
        q.v = lerp(q.v, mul(back, 560 / (bl || 1)), Math.min(1, DT * 4));
        if (bl < 14 || q.t > 3 || !q.owner.alive) { q.dead = true; continue; }
      }
      if (q.kind === 'rocket') {
        // tên lửa hơi bám mục tiêu, nhả khói
        const tg = nearest({ p: q.p }, enemies(q.owner));
        if (tg && warNow()) {
          const want = Math.atan2(center(tg).y - q.p.y, center(tg).x - q.p.x), cur = Math.atan2(q.v.y, q.v.x);
          let dA = want - cur; while (dA > Math.PI) dA -= TAU; while (dA < -Math.PI) dA += TAU;
          const na = cur + clamp(dA, -1.6 * DT, 1.6 * DT), sp = len(q.v) + 260 * DT;
          q.v = v(Math.cos(na) * sp, Math.sin(na) * sp);
        }
        if (parts.length < 180) parts.push({ p: v(q.p.x, q.p.y), v: v(rnd(-15, 15), rnd(-15, 5)), t0: time, life: .5, col: [148, 163, 184], r: 2.6 });
      }
      if ((q.kind === 'fireball' || q.kind === 'plasma') && parts.length < 180 && Math.random() < .6)
        parts.push({ p: v(q.p.x, q.p.y), v: v(rnd(-20, 20), rnd(-20, 20)), t0: time, life: .3, col: q.kind === 'plasma' ? [192, 132, 252] : [251, 146, 60], r: 2 });
      q.p = add(q.p, mul(q.v, DT));
      q.rot = (q.rot || 0) + DT * ({ ui: 9, shuriken: 25, boomerang: 18 }[q.kind] || 0);
      if (q.kind === 'pass') {
        const mate = q.to;
        if (!mate.alive || mate.state !== 'out') { q.dead = true; continue; }
        if (dist(q.p, hand(mate)) < 14 || q.t > q.T + .25) { q.dead = true; mate.carry = { col: q.col }; mate.job && (mate.job.phase = 2); }
        continue;
      }
      if (q.kind === 'flame' && q.t > .38) { q.dead = true; continue; }
      if (q.kind === 'crate') {
        if (q.v.y > 0) { const hitP = landOn(q, prev); if (hitP) { q.at = goalAt(hitP[0], q.p.x) || floorGoal(q.p.x); q.t = 0; dust(q.p, 4); } }
        if (q.p.y > H) { q.p.y = H - 2; q.at = floorGoal(q.p.x); }
        continue;
      }
      // trúng người
      if (warNow() && q.owner) {
        const rad = { flame: 12, plasma: 15, rocket: 13 }[q.kind] || 11;
        for (const m of outMen()) {
          if (m === q.owner || (q.hitSet && q.hitSet.has(m))) continue;
          if (dist(q.p, center(m)) < rad) {
            const w = q.w || {};
            if (w.boom) explode(q);
            else if (q.kind === 'boomerang') { (q.hitSet = q.hitSet || new Set()).add(m); hurt(m, q.dmg, prev, 200); }
            else if (q.kind === 'flame') { hurt(m, q.dmg, prev, 0, { burn: w.burn }); q.dead = true; }
            else {
              hurt(m, q.dmg, prev, q.kind === 'ui' ? 260 : q.kind === 'pellet' ? 90 : 150, { freeze: w.freeze, burn: w.burn });
              q.dead = true;
              if (q.kind === 'ui') returnUi(q.ui, q.p);
              if (q.kind === 'ice') burst(q.p, [165, 243, 252], 10, 80);
              if (q.kind === 'fireball') burst(q.p, [251, 146, 60], 10, 90);
            }
            break;
          }
        }
      }
      if (q.dead) continue;
      // chạm mép ô / sàn
      if (q.v.y > 0 && q.kind !== 'flame' && q.kind !== 'boomerang') {
        const hitP = landOn(q, prev);
        if (hitP) {
          const [pl, r] = hitP;
          if (q.w && q.w.boom && q.kind !== 'mine') { q.p.y = r.y; explode(q, pl); }
          else if (q.kind === 'mine') { q.at = goalAt(pl, q.p.x) || floorGoal(q.p.x); q.t = 0; }
          else if (['arrow', 'bolt', 'shuriken'].includes(q.kind)) { q.ang = Math.atan2(q.v.y, q.v.x); q.at = goalAt(pl, q.p.x) || floorGoal(q.p.x); q.stuck = 2.5; q.t = 0; }
          else if (q.kind === 'ui') { q.dead = true; returnUi(q.ui, q.p); bump(pl.el); }
          else { q.dead = true; burst(q.p, q.kind === 'ice' ? [165, 243, 252] : q.kind === 'fireball' ? [251, 146, 60] : [253, 224, 71], 5, 60); }
        }
      }
      if (q.kind === 'bomb' && q.t > 2.2) explode(q);
      if (q.p.x < -40 || q.p.x > W + 40 || q.p.y > H + 40 || q.p.y < -60) {
        q.dead = true; if (q.kind === 'ui') returnUi(q.ui, v(clamp(q.p.x, 0, W), clamp(q.p.y, 0, H)));
      }
    }
    projs = projs.filter(q => !q.dead);
    rays = rays.filter(r => time - r.t0 < r.life);
  }
  function explode(q, pl = null) {
    if (q.dead) return;
    q.dead = true;
    const R = (q.w && q.w.boom) || 50, plasma = q.kind === 'plasma';
    burst(q.p, plasma ? [192, 132, 252] : [251, 146, 60], 26, 200); burst(q.p, plasma ? [244, 114, 182] : [250, 204, 21], 14, 120);
    parts.push({ ring: true, p: q.p, t0: time, life: .4, R, col: plasma ? [192, 132, 252] : [251, 146, 60] });
    if (pl && pl.el) bump(pl.el);
    if (!warNow()) return;
    for (const m of outMen()) {
      const d = dist(center(m), q.p);
      if (d < R) hurt(m, q.dmg * (1 - d / (R * 1.4)), q.p, 380);
    }
  }

  // ---------- trí khôn ----------
  function wanderGoal(m) {
    const cand = plats.filter(pl => { const r = rectOf(pl); return r && r.r - r.l > 40; });
    if (!cand.length || Math.random() < .15) return floorGoal(rnd(30, W - 30));
    const pl = pick(cand), r = rectOf(pl);
    return goalAt(pl, rnd(r.l + 10, r.r - 10));
  }
  // đu dây: neo vào mép dưới một ô phía trên rồi văng sang
  function trySwing(m) {
    if (!m.ground) return false;
    const opts = [];
    for (const pl of plats) {
      const el = pl.el; if (!el) continue;
      const r = el.getBoundingClientRect(), ay = r.bottom, dy = m.p.y - 26 - ay;
      if (dy < 40 || dy > 190) continue;
      const ax = clamp(m.p.x + m.face * rnd(40, 120), r.left + 4, r.right - 4);
      if (Math.abs(ax - m.p.x) > 20) opts.push(v(ax, ay));
    }
    if (!opts.length) return false;
    const a = pick(opts);
    grapple(m, a, 'swing');
    m.rope.dur = rnd(1, 1.6);
    m.vel = v(Math.sign(a.x - m.p.x) * 260, -80);
    say(m, pick(['Yaaa!', 'Wheee!', '🎵']), 1);
    return true;
  }

  function peaceThink(m) {
    if (m.wait > 0) return;
    if (m.def && m.def.idle && Math.random() < .3 && m.def.idle(m, E)) { m.wait = rnd(2, 4); return; }
    const r = Math.random();
    if (r < .2 && trySwing(m)) { m.wait = rnd(1.5, 3); return; }
    if (r < .3) {
      const mate = nearest(m, enemies(m));
      if (mate && dist(mate.p, m.p) < 60 && mate.ground === m.ground) { say(m, '✋', 1.2); say(mate, '✋', 1.2); m.pose = mate.pose = 'wave'; m.poseT = mate.poseT = 1; m.wait = 1.5; return; }
    }
    m.goal = wanderGoal(m); m.wait = rnd(2, 5);
  }

  // anh hùng: giữ khoảng cách theo tầm đánh (def.range), người bay thì lơ lửng chéo phía trên mục tiêu
  function heroThink(m) {
    const target = nearest(m, enemies(m)), df = m.def;
    if (!target) { peaceThink(m); return; }
    if (m.hp < m.maxHp * .25 && Math.random() < .35) { m.mission = 'heal'; m.goal = homeGoal(m); dropCarry(m); say(m, 'Rút lui!', 1.2); return; }
    if (df.think && df.think(m, target, E)) return;
    if (df.grab && !m.carry && Math.random() < .1) {
      const c = uiCandidates(m);
      if (c.length) { const pl = pick(c); m.mission = 'grab'; m.grabEl = pl.el; m.goal = goalAt(pl, m.p.x); return; }
    }
    if (df.swingy && Math.random() < df.swingy && trySwing(m)) return;
    const keep = df.range || 40, side = Math.sign(m.p.x - target.p.x) || 1, d = dist(m.p, target.p);
    if (df.fly && keep > 80) {
      m.goal = { air: v(clamp(target.p.x + side * keep * rnd(.45, .8), 20, W - 20), clamp(target.p.y - rnd(50, 120), topEdge() + 50, H - 30)) };
      return;
    }
    if (keep > 80 && d < keep && d > 60 && Math.abs(m.p.y - target.p.y) < 180) { m.goal = null; m.vel.x = 0; return; }
    const tpl = target.ground || platNear(target.p.x, target.p.y);
    const x = target.p.x + side * (keep > 80 ? Math.min(180, keep * .6) : keep * .6);
    m.goal = tpl === FLOOR ? floorGoal(x) : goalAt(tpl, x);
  }
  function heroAttack(m, target, d, dy) {
    if (m.cd > 0) return;
    const ready = m.def.skills.filter(s => (m.sk[s.id] || 0) <= time && d <= s.range && d >= (s.min || 0) && dy <= (s.dy ?? 40) * (m.size || 1)
      && (!s.when || s.when(m, target, E)));
    if (!ready.length) return;
    let s = ready[0], best = -1;
    for (const k of ready) { const sc = (k.prio || 1) * Math.random(); if (sc > best) { best = sc; s = k; } }
    m.sk[s.id] = time + s.cd * rnd(.9, 1.2); m.cd = s.gcd ?? .3; m.atk = .25; m.swing = s.swing || 'stab'; m.lastSkill = s.id;
    m.face = Math.sign(target.p.x - m.p.x) || m.face;
    if (s.shout && Math.random() < .55) say(m, s.shout, 1.1);
    s.use(m, target, E);
  }

  function warThink(m) {
    if (m.mission === 'arm' || m.mission === 'grab' || m.mission === 'heal') return;
    if (m.def) { heroThink(m); return; }
    const foes = enemies(m);
    const target = nearest(m, foes);
    if (!target) { peaceThink(m); return; }
    if (m.hp < 30 && Math.random() < .5) { m.mission = 'heal'; m.goal = homeGoal(m); dropCarry(m); say(m, 'Rút! Về hồi máu', 1.2); return; }
    // thùng đồ gần thì chạy tới nhặt
    const box = nearest(m, crates().filter(q => q.kind === 'crate'));
    if (box && (!m.weapon || Math.random() < .3) && dist(box.p, m.p) < 420) {
      if (!m.goal || m.goal.plat !== box.at.plat) say(m, 'Hòm đồ!', .9);
      m.goal = box.at; return;
    }
    if (!m.weapon && !m.carry && Math.random() < .35) { m.mission = 'arm'; m.goal = homeGoal(m); say(m, 'Đi lấy đồ!', 1); return; }
    if (!m.carry && Math.random() < .12) {
      const c = uiCandidates(m);
      if (c.length) { const pl = pick(c); m.mission = 'grab'; m.grabEl = pl.el; m.goal = goalAt(pl, m.p.x); return; }
    }
    if (Math.random() < .06 && trySwing(m)) return;
    const w = WEAPONS[m.weapon] || FIST;
    const tpl = target.ground || platNear(target.p.x, target.p.y);
    const side = Math.sign(m.p.x - target.p.x) || 1;
    if (!isMelee(w) && w.kind !== 'flame' || m.carry) {
      const d = dist(m.p, target.p), keep = m.carry ? 300 : w.range;
      if (d < keep && Math.abs(m.p.y - target.p.y) < 180 && d > 70) { m.goal = null; m.vel.x = 0; return; }
      const off = Math.min(180, keep * .6);
      m.goal = tpl === FLOOR ? floorGoal(target.p.x + side * off) : goalAt(tpl, target.p.x + side * off);
    } else {
      const x = target.p.x + side * w.range * .6;
      m.goal = tpl === FLOOR ? floorGoal(x) : goalAt(tpl, x);
    }
  }

  function combat(m) {
    if (!warNow() || !(m.ground || m.flying)) return;
    const target = nearest(m, enemies(m));
    if (!target) return;
    const d = dist(m.p, target.p), dy = Math.abs(m.p.y - target.p.y);
    if (m.carry && m.carry.ui) {
      if (d < 320 && d > 40 && m.cd <= 0) {
        const from = hand(m), to = center(target), T = clamp(d / 420, .3, .8), dd = sub(to, from);
        projs.push({ kind: 'ui', ui: m.carry.ui, p: from, v: v(dd.x / T, (dd.y - .5 * G * T * T) / T), owner: m, dmg: 14, t: 0, g: 1 });
        m.carry = null; m.cd = .8; m.atk = .2; m.face = Math.sign(dd.x) || m.face;
        say(m, pick(['Ăn này!', 'Hây!']), .8);
      }
      return;
    }
    if (m.def) { heroAttack(m, target, d, dy); return; }
    const w = WEAPONS[m.weapon] || FIST;
    if (isMelee(w)) { if (d < w.range + 4 && dy < 22) attack(m, target); }
    else if (w.kind === 'flame') { if (d < w.range && dy < 40) attack(m, target); }
    else if (w.kind === 'trap') { if (d < w.range && d > 50) attack(m, target); }
    else if (d < w.range && dy < 200) attack(m, target);
  }

  // ---------- việc hòa bình: thu gom kết quả ----------
  function freeMen() { return outMen().filter(m => !m.job && m.mission !== 'home'); }
  function assignJobs() {
    while (jobs.length) {
      const j = jobs[0], ar = area && area.isConnected ? area.getBoundingClientRect() : null;
      const free = freeMen();
      if (!free.length) return;
      const ref = ar ? v(ar.right, ar.top) : v(W / 2, H / 2);
      const m = nearest({ p: ref }, free);
      jobs.shift();
      m.job = { ...j, phase: 0, t: 0, age: 0 }; m.goal = null; m.mission = null; m.wait = 0;
    }
  }
  function runJob(m) {
    const j = m.job; j.t += DT; j.age += DT;
    if (j.age > 14) { m.job = null; m.carry = null; return; }
    if (j.type === 'tap') {
      // quăng dây vào nút -> giật nút một cái
      const r = j.el.isConnected ? j.el.getBoundingClientRect() : null;
      if (!r) { j.done && j.done(); m.job = null; return; }
      m.vel.x = 0; m.face = Math.sign(r.left + r.width / 2 - m.p.x) || m.face; m.pose = 'aimup'; m.poseT = .1;
      m.lasso = { a: v(r.left + r.width / 2, r.top + r.height / 2), k: Math.min(1, j.t / .3) };
      if (j.t > .3 && !j.pressed) { j.pressed = true; j.press && j.press(); j.done && j.done(); }
      if (j.t > .55) { m.lasso = null; m.job = null; }
      return;
    }
    if (j.type === 'deliver') {
      if (!area || !area.isConnected || !j.tile.isConnected) { m.job = null; m.carry = null; return; }
      if (j.phase === 0) {
        if (!m.goal) m.goal = goalAt(platOf(area), area.getBoundingClientRect().right - 40) || floorGoal(m.p.x);
        if (navigate(m, 230) && m.ground) { j.phase = 1; j.t = 0; m.goal = null; }
        return;
      }
      if (j.phase === 1) {
        // thả dây câu kết quả từ dòng log lên
        m.vel.x = 0; m.pose = 'fish'; m.poseT = .1;
        const ar = area.getBoundingClientRect(), lr = j.line.isConnected ? j.line.getBoundingClientRect() : null;
        const y = clamp(lr ? lr.top + lr.height / 2 : ar.bottom - 20, ar.top + 10, ar.bottom - 8);
        const k = j.t < .35 ? j.t / .35 : 1 - (j.t - .35) / .35;
        m.lasso = { a: v(m.p.x + m.face * 8, m.p.y + (y - m.p.y) * clamp(k, 0, 1)), k: 1, col: j.col, hook: j.t > .35 };
        if (j.t > .7) {
          m.lasso = null; m.carry = { col: j.col };
          // đồng đội đứng gần ô đếm hơn thì chuyền cho họ
          const tr = j.tile.getBoundingClientRect(), tc = v(tr.left + tr.width / 2, tr.top);
          const mates = freeMen().filter(o => o !== m && o.ground && dist(o.p, tc) < dist(m.p, tc) - 140);
          const mate = nearest({ p: tc }, mates);
          if (mate) {
            const from = hand(m), to = hand(mate), T = clamp(dist(from, to) / 420, .35, .8), d = sub(to, from);
            projs.push({ kind: 'pass', p: from, v: v(d.x / T, (d.y - .5 * G * T * T) / T), to: mate, col: j.col, t: 0, T, g: 1 });
            mate.job = { type: 'deliver', line: j.line, tile: j.tile, col: j.col, phase: 9, t: 0, age: 0 }; mate.goal = null; mate.wait = 0;
            say(m, 'Bắt lấy!', .9); m.carry = null; m.atk = .2; m.job = null;
            return;
          }
          j.phase = 2; j.t = 0;
        }
        return;
      }
      if (j.phase === 9) { m.vel.x = 0; m.pose = 'catch'; m.poseT = .1; return; }   // chờ bắt
      if (j.phase === 2) {
        const tp = platOf(j.tile);
        if (!m.goal) m.goal = goalAt(tp, j.tile.getBoundingClientRect().left + j.tile.getBoundingClientRect().width / 2) || floorGoal(m.p.x);
        if (navigate(m, 230) && m.ground) {
          j.phase = 3; j.t = 0; m.goal = null; m.vel = v(0, -260); m.ground = null;
        }
        if (j.t > 7) { m.goal = null; j.phase = 3; j.t = 0; }
        return;
      }
      if (j.phase === 3 && j.t > .3) {
        bump(j.tile, 'spider-pulse'); burst(m.p, j.col, 12, 110);
        m.carry = null; m.job = null; say(m, j.col === COL.err ? '❗' : j.col === COL.chk ? '⚠' : '✔', .9);
      }
    }
  }

  // ---------- vòng đời người que ----------
  function stepMan(m) {
    m.t += DT; m.squash = Math.max(0, (m.squash || 0) - DT); m.cd = Math.max(0, m.cd - DT); m.atk = Math.max(0, m.atk - DT); m.hurt = Math.max(0, m.hurt - DT);
    m.wait = Math.max(0, m.wait - DT); m.poseT = Math.max(0, m.poseT - DT); if (m.poseT <= 0) m.pose = null;
    if (m.emoteT > 0) { m.emoteT -= DT; if (m.emoteT <= 0) m.emote = null; }
    if (m.state === 'home') {
      if (!m.alive && Date.now() >= m.respawnAt) { m.alive = true; m.hp = m.maxHp; m.tomb = null; }
      return;
    }
    if (m.state === 'exit') {
      m.t2 = (m.t2 || 0) + DT; m.scale = Math.min(1, .3 + m.t2 / .35); m.p = doorPoint(m);
      if (m.t2 > .35) {
        m.state = 'out'; m.scale = 1; m.vel = v(rnd(-170, 170), 40); m.ground = null; m.t2 = 0;
        if (m.def && m.def.quotes && Math.random() < .6) say(m, pick(m.def.quotes), 1.8);
      }
      return;
    }
    if (m.state === 'enter') {
      m.t2 = (m.t2 || 0) + DT; m.scale = Math.max(.1, 1 - m.t2 / .3); m.p = lerp(m.p, doorPoint(m), Math.min(1, DT * 12));
      if (m.t2 > .3) {
        m.t2 = 0; m.scale = 1;
        if (m.mission === 'heal' && on) {
          m.state = 'home'; m.mission = null; m.goal = null; m.hp = m.maxHp; m.nextOut = time + 4;   // nghỉ trong nhà 4 giây
        } else if (m.mission === 'arm' && on) {
          const id = pick(WEAPON_IDS); m.mission = null; m.goal = null;
          m.state = 'exit'; setTimeout(() => giveWeapon(m, id), 380);
        } else { m.state = 'home'; m.mission = null; m.goal = null; m.job = null; }
      }
      return;
    }
    if (m.state === 'dead') {
      m.deadT += DT; physics(m);
      if (!m.tomb && m.deadT > 1 && m.ground) m.tomb = goalAt(m.ground, m.p.x) || floorGoal(m.p.x);
      if (m.deadT > 2) { m.state = 'home'; }
      return;
    }
    if (!m.alive) { m.state = 'dead'; m.deadT = 0; return; }
    if (m.burn > 0) {
      m.burn -= DT; m.hp -= DT * 2.5;
      if (parts.length < 180 && Math.random() < .5) parts.push({ p: add(center(m), v(rnd(-4, 4), rnd(-8, 6))), v: v(rnd(-10, 10), -40), t0: time, life: .35, col: pick([[251, 146, 60], [250, 204, 21], [239, 68, 68]]), r: 2 });
      if (m.hp <= 0) { die(m); return; }
    }
    if (m.frozen > 0) { m.frozen -= DT; m.vel.x = 0; m.lasso = null; physics(m); return; }   // đóng băng / dính tơ / choáng: đứng im
    if (m.def && m.def.tick) m.def.tick(m, E);
    for (const q of crates()) {
      if (q.kind === 'crate' && !m.def && dist(q.p, m.p) < 16 && m.mission !== 'home') {
        q.dead = true; burst(q.p, [250, 204, 21], 10, 80); giveWeapon(m, q.weapon, q.uses);
        if (m.mission === 'arm') { m.mission = null; m.goal = null; }
        break;
      }
    }

    // về nhà (tắt / thừa người / đi lấy vũ khí)
    if (m.mission === 'home' || m.mission === 'arm' || m.mission === 'heal') {
      if (m.mission === 'home') { m.job = null; dropCarry(m); }
      m.goal = homeGoal(m);
      navigate(m, 220);
      physics(m);
      if (dist(m.p, doorPoint(m)) < 22) { m.state = 'enter'; m.t2 = 0; m.rope = null; m.vel = v(0, 0); }
      return;
    }
    if (m.job) { runJob(m); physics(m); return; }
    m.lasso = null;
    if (m.mission === 'grab') {
      const done = navigate(m, 200);
      physics(m);
      if (!m.grabEl || !m.grabEl.isConnected || grabbed.has(m.grabEl) || !warNow()) { m.mission = null; return; }
      if (done && m.ground && m.ground.el === m.grabEl) { grabUi(m, m.grabEl); m.mission = null; m.goal = null; m.wait = .3; say(m, 'Hehe', .8); }
      return;
    }
    m.think -= DT;
    if (m.think <= 0 && (m.ground || m.flying) && !m.rope) {
      m.think = rnd(.25, .45);
      if (warNow()) warThink(m); else peaceThink(m);
    }
    if (m.goal) { if (navigate(m, (warNow() ? 190 : 120) * ((m.def && m.def.speed) || 1)) && m.goal && !m.goal.air) m.goal = null; }
    else if (m.flying) m.flying = false;   // hết việc thì đáp xuống
    else if (m.ground) m.vel.x *= Math.max(0, 1 - DT * 12);
    physics(m);
    combat(m);
  }

  function updateAll() {
    if (time > platAt) { refreshPlats(); platAt = time + .5; }
    cycleT -= DT;
    if (warNow()) { crateT -= DT; if (crateT <= 0) { crateT = rnd(18, 32); spawnCrate(); } }
    if (cycleT <= 0) { cycleWar = !cycleWar; cycleT = cycleWar ? rnd(45, 90) : rnd(25, 50); }
    const war = warNow();
    if (!war) for (const m of outMen()) m.hp = Math.min(m.maxHp, m.hp + DT * 3);   // nghỉ thì hồi máu dần
    if (war !== wasWar) {
      wasWar = war;
      for (const m of outMen()) {
        say(m, war ? pick(['Chiến!', '⚔', 'Lên!']) : pick(['🤝', 'Đình chiến!', 'Làm việc thôi']), 1.5);
        if (!war && ['grab', 'arm', 'heal'].includes(m.mission)) { m.mission = null; m.goal = null; }
        if (!war && m.goal && m.goal.air) m.goal = null;
        if (!war) dropCarry(m);
      }
    }
    // người que theo số đã chọn, anh hùng theo danh sách chọn: thiếu thì ra thêm (lần lượt), thừa / tắt thì về nhà
    let delay = 0;
    for (const m of men) {
      if (wanted(m)) {
        if (m.mission === 'home') m.mission = null;
        if (m.state === 'home' && m.alive) {
          if (!m.nextOut) m.nextOut = time + (delay += .45);
          else if (time >= m.nextOut) { m.state = 'exit'; m.t2 = 0; m.nextOut = 0; }
        }
      } else if (m.state === 'out') m.mission = 'home';
    }
    assignJobs();
    for (const m of men) stepMan(m);
    updateProjs();
    for (const q of parts) if (q.v) { q.v.y += (q.g ? 300 : 120) * DT; q.p = add(q.p, mul(q.v, DT)); }
    parts = parts.filter(q => time - q.t0 < q.life);
    towerBtn.classList.toggle('is-open', heroOn || men.some(m => m.state !== 'home' && m.state !== 'dead'));
  }

  // ---------- vẽ ----------
  function ik2(s, target, L1, L2, bend) {
    const d0 = sub(target, s), d = clamp(len(d0), Math.abs(L1 - L2) + .1, L1 + L2 - .05), base = Math.atan2(d0.y, d0.x);
    const b = Math.acos(clamp((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1));
    const elbow = add(s, polar(base + bend * b, L1));
    return [elbow, add(s, polar(base, d))];
  }
  function stroke(...pts) { ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y); for (const p of pts.slice(1)) ctx.lineTo(p.x, p.y); ctx.stroke(); }
  function dot(p, r) { ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, TAU); ctx.fill(); }

  function drawMan(m) {
    const f = m.face, c = m.st.col, dark = isDark(), df = m.def;
    const sc = m.scale * (m.size || 1);
    ctx.save();
    ctx.translate(m.p.x, m.p.y); ctx.scale(sc, sc);
    if (m.state === 'dead') {
      const k = Math.min(1, m.deadT / .35);
      ctx.rotate(-f * k * Math.PI / 2);
      ctx.globalAlpha = clamp(1 - (m.deadT - 1.2) / .8, 0, 1);
    }
    const run = m.ground && Math.abs(m.vel.x) > 12, air = !m.ground && !m.rope;
    if (run) m.anim += Math.abs(m.vel.x) * DT * .075;
    // chân
    const legs = [];
    for (const s of [0, 1]) {
      const q = m.anim + s * Math.PI;
      let th, sh;
      if (air) { th = Math.PI / 2 - f * (s ? -.45 : .75); sh = th + f * 1.2; }
      else if (m.rope) { th = Math.PI / 2 - f * (s ? .2 : -.3); sh = th + f * .5; }
      else if (run) { const sw = Math.sin(q) * .8; th = Math.PI / 2 - f * sw; sh = th + f * (.15 + .95 * Math.max(0, Math.cos(q))); }
      else { th = Math.PI / 2 + (s ? .2 : -.2); sh = th + (s ? -.05 : .05); }
      legs.push([th, sh]);
    }
    const drop = Math.max(...legs.map(([a, b]) => 7.5 * (Math.sin(a) + Math.sin(b))));
    const lean = clamp(m.vel.x / 1000, -.25, .25) + (m.hurt > 0 ? -f * .4 : 0) + (m.pose === 'facepalm' ? f * .2 : 0);
    const hip = v(0, -drop - (m.state === 'out' && m.ground && !run ? Math.sin(time * 2.5 + m.i) * .4 : 0));
    const neck = add(hip, polar(-Math.PI / 2 + lean, 12.5));
    const head = add(neck, polar(-Math.PI / 2 + lean, 5.6));
    const sh = lerp(hip, neck, .88);
    // tay: [khuỷu, bàn tay]
    const armL = 6.4, arms = [];
    const toward = p => sub(p, m.p);
    for (const s of [0, 1]) {   // s=0 tay trước (cầm vũ khí)
      const q = m.anim + s * Math.PI + Math.PI;
      let tgt = null, up = null;
      if (m.state === 'dead') up = Math.PI / 2 + (s ? .5 : -.5) * f;
      else if (m.lasso && s === 0) tgt = toward(m.lasso.a);
      else if (m.rope) tgt = toward(m.rope.a);
      else if (m.carry || m.pose === 'catch') tgt = add(head, v(f * (s ? -3 : 3), -9));
      else if (m.pose === 'cheer') { up = -Math.PI / 2 + (s ? 1 : -1) * (.45 + .25 * Math.sin(time * 14)); }
      else if (m.pose === 'wave' && s === 0) up = -Math.PI / 2 + f * (.4 + .35 * Math.sin(time * 16));
      else if (m.pose === 'facepalm' && s === 0) tgt = add(head, v(f * 3, 1));
      else if (m.pose === 'scratch' && s === 0) tgt = add(head, v(-f * 2, -4 + Math.sin(time * 20)));
      else if (m.atk > 0 && s === 0) {
        const w = df ? { swing: m.swing } : WEAPONS[m.weapon] || FIST, k = 1 - m.atk / .25;
        up = w.swing === 'arc' ? (f > 0 ? -1.9 + 2.8 * k : Math.PI + 1.9 - 2.8 * k)
          : w.swing === 'spin' ? time * 30
          : (f > 0 ? -.15 : Math.PI + .15);
      } else if (s === 0 && df && df.aim && wasWar) up = f > 0 ? -.08 : Math.PI + .08;   // anh hùng cầm cung / súng
      else if (s === 0 && m.weapon && isGun(m.weapon) && wasWar) up = f > 0 ? -.08 : Math.PI + .08;   // cầm súng chĩa về trước
      else if (air) up = -Math.PI / 2 + (s ? .7 : -.7) * f;
      else if (run) up = Math.PI / 2 - f * Math.sin(q) * .9;
      else up = Math.PI / 2 + f * (s ? .3 : -.2) + Math.sin(time * 2 + s) * .04;
      if (tgt) arms.push(ik2(sh, tgt, armL, armL, -f * (s ? 1 : -1)));
      else {
        const e = add(sh, polar(up, armL));
        const lo = up - f * (run ? .7 : .25);
        arms.push([e, add(e, polar(lo, armL))]);
      }
    }
    const bodyCol = rgba(c, 1);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    if (df && df.render) {   // anh hùng: vẽ thân hình đầy đủ (heroes.js), dùng chung khung xương / dáng đi
      const legJ = legs.map(([a, b]) => { const k = add(hip, polar(a, 7.5)); return [k, add(k, polar(b, 7.5))]; });
      ctx.save(); df.render(m, { head, neck, hip, sh, arms, legs: legJ, feet: legJ.map(l => l[1]), f, c, dark, run, air, lean, dead: m.state === 'dead' }, E); ctx.restore();
    } else {
      // áo choàng (người que kiểu 'cape' / anh hùng có def.cape)
      const capeCol = df ? df.cape : m.st.acc === 'cape' ? rgba(c, .45) : null;
      if (capeCol) {
        const flow = clamp(-m.vel.x / 300, -1, 1), wav = Math.sin(time * 10) * 1.5;
        ctx.fillStyle = capeCol;
        ctx.beginPath(); ctx.moveTo(neck.x, neck.y + 1);
        ctx.quadraticCurveTo(neck.x + flow * 10 - f * 4, hip.y - 2, hip.x + flow * 16 - f * 7 + wav, hip.y + 5);
        ctx.lineTo(hip.x - f * 1, hip.y + 2); ctx.closePath(); ctx.fill();
      }
      const legCol = df && df.legCol ? rgba(df.legCol, 1) : bodyCol, armCol = df && df.armCol ? rgba(df.armCol, 1) : bodyCol;
      ctx.strokeStyle = bodyCol; ctx.lineWidth = (df && df.line) || 2.3;
      ctx.shadowColor = rgba(c, dark ? .8 : .35); ctx.shadowBlur = dark ? 6 : 3;
      // chân sau, tay sau mờ hơn chút
      ctx.globalAlpha *= .75;
      const legPts = ([a, b]) => { const k = add(hip, polar(a, 7.5)); return [hip, k, add(k, polar(b, 7.5))]; };
      const feet = legs.map(l => legPts(l)[2]);
      ctx.strokeStyle = legCol; stroke(...legPts(legs[1])); ctx.strokeStyle = armCol; stroke(sh, ...arms[1]);
      ctx.globalAlpha /= .75;
      ctx.strokeStyle = legCol; stroke(...legPts(legs[0])); ctx.strokeStyle = bodyCol; stroke(hip, neck); ctx.strokeStyle = armCol; stroke(sh, ...arms[0]);
      ctx.strokeStyle = bodyCol;
      // đầu
      ctx.fillStyle = df && df.headCol ? df.headCol : dark ? '#0f172a' : '#ffffff';
      ctx.beginPath(); ctx.arc(head.x, head.y, 5, 0, TAU); ctx.fill(); ctx.stroke();
      ctx.shadowBlur = 0;
      // mắt
      ctx.fillStyle = df && df.eyeCol ? df.eyeCol : bodyCol;
      if (df && df.eyes && m.state !== 'dead') df.eyes(m, head, f, E);
      else if (m.state === 'dead') { ctx.lineWidth = .9; for (const ox of [1, 3]) { const e = add(head, v(f * ox - f * 1, -1)); stroke(add(e, v(-1, -1)), add(e, v(1, 1))); stroke(add(e, v(-1, 1)), add(e, v(1, -1))); } }
      else { const blink = Math.sin(time * 1.3 + m.i * 2) > .985; ctx.fillRect(head.x + f * 2 - .6, head.y - 1.6, 1.2, blink ? .3 : 1.6); }
      if (df) { if (df.draw) { ctx.save(); df.draw(m, { head, neck, hip, sh, arms, feet, f, c, dark }, E); ctx.restore(); } }
      else accessory(m, head, neck, f, c);
    }
    if (m.frozen > 0 && m.frozenKind === 'web') {
      ctx.strokeStyle = 'rgba(241,245,249,.9)'; ctx.lineWidth = .6;
      for (let k = 0; k < 5; k++) { const y = head.y - 4 + k * (-head.y + 2) / 4; stroke(v(-7, y - 2), v(7, y + 2)); stroke(v(-7, y + 2), v(7, y - 2)); }
    } else if (m.frozen > 0 && m.frozenKind === 'stun') {
      ctx.fillStyle = '#facc15';
      for (let k = 0; k < 3; k++) { const a = time * 6 + k * TAU / 3; ctx.font = '700 6px system-ui'; ctx.fillText('★', head.x + Math.cos(a) * 7 - 2, head.y - 7 + Math.sin(a) * 2); }
    } else if (m.frozen > 0) {
      ctx.fillStyle = 'rgba(165,243,252,.35)'; ctx.strokeStyle = 'rgba(186,230,253,.9)'; ctx.lineWidth = .8;
      ctx.beginPath(); ctx.roundRect ? ctx.roundRect(-9, head.y - 7, 18, -head.y + 9, 3) : ctx.rect(-9, head.y - 7, 18, -head.y + 9); ctx.fill(); ctx.stroke();
    }
    if (df) { if (df.item && m.state !== 'dead') { ctx.save(); df.item(m, arms[0], f, E); ctx.restore(); } }
    else weapon(m, arms[0], f);
    if (m.carry && m.carry.col) {
      const b = add(head, v(0, -10)); ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(time * 3);
      ctx.shadowColor = rgba(m.carry.col, 1); ctx.shadowBlur = 10; ctx.fillStyle = rgba(m.carry.col, .95); ctx.fillRect(-3, -3, 6, 6);
      ctx.shadowBlur = 0; ctx.strokeStyle = '#fff'; ctx.lineWidth = .6; ctx.strokeRect(-3, -3, 6, 6); ctx.restore();
    }
    if (m.carry && m.carry.ui) drawUi(m.carry.ui, add(head, v(0, -8 - m.carry.ui.h / 2)), 0);
    ctx.restore();
    if (m.state === 'dead') return;
    // dây
    const hd = add(m.p, mul(arms[0][1], sc));
    const ropeCol = df && df.rope ? df.rope : rgba(c, .85);   // Người Nhện: tơ trắng
    if (m.rope) { ctx.strokeStyle = ropeCol; ctx.lineWidth = 1; stroke(hd, m.rope.a); ctx.fillStyle = ropeCol; dot(m.rope.a, 1.6); }
    if (m.lasso) {
      const end = lerp(hd, m.lasso.a, m.lasso.k);
      ctx.strokeStyle = ropeCol; ctx.lineWidth = 1; stroke(hd, end);
      if (m.lasso.hook) { ctx.fillStyle = rgba(m.lasso.col || c, 1); ctx.shadowColor = rgba(m.lasso.col || c, 1); ctx.shadowBlur = 8; ctx.fillRect(end.x - 2.5, end.y - 2.5, 5, 5); ctx.shadowBlur = 0; }
    }
    const top = add(m.p, mul(head, sc));
    // thanh máu khi đánh nhau
    const hpk = m.hp / m.maxHp;
    if (wasWar && hpk < 1) {
      ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.fillRect(top.x - 9, top.y - 12, 18, 2.6);
      ctx.fillStyle = hpk > .5 ? '#22c55e' : hpk > .25 ? '#f59e0b' : '#ef4444'; ctx.fillRect(top.x - 9, top.y - 12, 18 * hpk, 2.6);
    }
    if (m.emote) {
      ctx.font = '600 10px system-ui, sans-serif'; ctx.textAlign = 'center';
      const y = top.y - (wasWar && hpk < 1 ? 16 : 11) - (1 - Math.min(1, m.emoteT * 3)) * 4;
      const tw = ctx.measureText(m.emote).width + 8;
      ctx.fillStyle = dark ? 'rgba(15,23,42,.85)' : 'rgba(255,255,255,.92)'; ctx.strokeStyle = rgba(c, .7); ctx.lineWidth = .8;
      ctx.beginPath(); ctx.roundRect ? ctx.roundRect(top.x - tw / 2, y - 10, tw, 13, 4) : ctx.rect(top.x - tw / 2, y - 10, tw, 13); ctx.fill(); ctx.stroke();
      ctx.fillStyle = dark ? '#e2e8f0' : '#0f172a'; ctx.fillText(m.emote, top.x, y);
      ctx.textAlign = 'start';
    }
  }

  function accessory(m, head, neck, f, c) {
    const a = m.st.acc;
    ctx.lineWidth = 1.6;
    if (a === 'band') {
      ctx.strokeStyle = '#111827'; stroke(add(head, v(-5, -1.5)), add(head, v(5, -1.5)));
      const k = add(head, v(-f * 5, -1.5)), wv = Math.sin(time * 12) * 1.5, fl = clamp(Math.abs(m.vel.x) / 200, .3, 1);
      ctx.strokeStyle = rgba(c, 1); ctx.lineWidth = 1.2;
      stroke(k, add(k, v(-f * 7 * fl, 1 + wv)), add(k, v(-f * 11 * fl, 3 - wv)));
      stroke(k, add(k, v(-f * 6 * fl, 4 + wv * .5)));
    } else if (a === 'cap') {
      ctx.fillStyle = rgba(c, 1);
      ctx.beginPath(); ctx.arc(head.x, head.y - 1, 5.3, Math.PI, TAU); ctx.fill();
      ctx.fillRect(f > 0 ? head.x : head.x - 8, head.y - 2.2, 8, 1.6);
    } else if (a === 'spiky') {
      ctx.fillStyle = rgba(c, 1); ctx.beginPath();
      for (let k = -2; k <= 2; k++) { const b = add(head, polar(-Math.PI / 2 + k * .45 - f * .2, 4.5)), t = add(head, polar(-Math.PI / 2 + k * .45 - f * .35, 9)); ctx.moveTo(b.x - 1.6, b.y); ctx.lineTo(t.x, t.y); ctx.lineTo(b.x + 1.6, b.y); }
      ctx.fill();
    } else if (a === 'crown') {
      ctx.fillStyle = '#facc15'; ctx.strokeStyle = '#a16207'; ctx.lineWidth = .6;
      const y = head.y - 4.5;
      ctx.beginPath(); ctx.moveTo(head.x - 4, y); ctx.lineTo(head.x - 4, y - 4); ctx.lineTo(head.x - 2, y - 2); ctx.lineTo(head.x, y - 5);
      ctx.lineTo(head.x + 2, y - 2); ctx.lineTo(head.x + 4, y - 4); ctx.lineTo(head.x + 4, y); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
  }

  function weapon(m, arm, f) {
    if (!m.weapon || m.state === 'dead') return;
    const [el, h] = arm, ang = Math.atan2(h.y - el.y, h.x - el.x), id = m.weapon;
    ctx.save(); ctx.translate(h.x, h.y);
    if (!warNow()) { ctx.rotate(f > 0 ? -2.4 : -.7); ctx.globalAlpha *= .55; }   // hòa bình: cất sau lưng
    else if (isGun(id)) ctx.scale(f, 1);
    else ctx.rotate(ang - (f > 0 ? .9 : -.9));
    ctx.lineCap = 'round';
    drawWeapon(id, m.st.col);
    ctx.restore();
  }
  // vẽ vũ khí trong hệ toạ độ cục bộ: gốc = bàn tay, trục x = hướng vũ khí
  function drawWeapon(id, col) {
    const L = (w, c, ...pts) => { ctx.lineWidth = w; ctx.strokeStyle = c; stroke(...pts); };
    const glowOn = (c, b) => { ctx.shadowColor = c; ctx.shadowBlur = b; };
    switch (id) {
      case 'sword': L(1.6, '#475569', v(0, -2.5), v(0, 2.5)); glowOn('#7dd3fc', 5); L(1.8, '#e2e8f0', v(0, 0), v(16, 0)); break;
      case 'saber': L(2, '#64748b', v(-2, 0), v(3, 0)); glowOn(rgba(col, 1), 10); L(2.6, rgba(col, 1), v(3, 0), v(21, 0)); L(1, '#fff', v(3, 0), v(21, 0)); break;
      case 'katana':
        L(2, '#7f1d1d', v(-2, 0), v(4, 0)); ctx.strokeStyle = '#f1f5f9'; ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(4, 0); ctx.quadraticCurveTo(12, -2.5, 20, -1); ctx.stroke(); break;
      case 'axe':
        L(1.6, '#92400e', v(-2, 0), v(14, 0)); ctx.fillStyle = '#94a3b8';
        ctx.beginPath(); ctx.moveTo(10, 0); ctx.lineTo(14, -6); ctx.quadraticCurveTo(17, 0, 14, 6); ctx.closePath(); ctx.fill(); break;
      case 'hammer': L(1.6, '#92400e', v(-2, 0), v(13, 0)); ctx.fillStyle = '#64748b'; ctx.fillRect(11, -4.5, 5, 9); break;
      case 'bat':
        ctx.fillStyle = '#d6a76c'; ctx.beginPath(); ctx.moveTo(-2, -.8); ctx.lineTo(16, -2.2); ctx.lineTo(16, 2.2); ctx.lineTo(-2, .8); ctx.closePath(); ctx.fill(); break;
      case 'pan': L(1.6, '#1f2937', v(0, 0), v(7, 0)); ctx.fillStyle = '#334155'; dot(v(11.5, 0), 4.6); ctx.fillStyle = '#475569'; dot(v(11.5, 0), 3.2); break;
      case 'spear': L(1.3, '#a16207', v(-10, 0), v(20, 0)); ctx.fillStyle = '#cbd5e1'; ctx.beginPath(); ctx.moveTo(20, -2.2); ctx.lineTo(26, 0); ctx.lineTo(20, 2.2); ctx.fill(); break;
      case 'scythe':
        L(1.3, '#57534e', v(-8, 0), v(18, 0)); ctx.strokeStyle = '#e5e7eb'; ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(18, 0); ctx.quadraticCurveTo(14, -12, 3, -10); ctx.stroke(); break;
      case 'nunchaku': {
        L(1.8, '#78350f', v(0, 0), v(6, 0));
        const e = add(v(8, 0), polar(time * 25, 6));
        L(.5, '#cbd5e1', v(6, 0), v(8, 0), e); L(1.8, '#78350f', e, add(e, polar(time * 25, 6))); break;
      }
      case 'chainsaw':
        ctx.fillStyle = '#f97316'; ctx.fillRect(-2, -3, 8, 6); ctx.fillStyle = '#94a3b8'; ctx.fillRect(6, -1.8, 13, 3.6);
        ctx.fillStyle = '#1f2937'; for (let k = 0; k < 5; k++) ctx.fillRect(6 + ((k * 3 + time * 60) % 13), -2.4, 1, .8); break;
      case 'gloves': ctx.fillStyle = '#dc2626'; dot(v(1, 0), 3.4); ctx.fillStyle = '#fff'; ctx.fillRect(-2.5, -1, 1.2, 2); break;
      case 'bow':
        ctx.strokeStyle = '#92400e'; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(-2, 0, 8, -1.2, 1.2); ctx.stroke();
        L(.5, 'rgba(226,232,240,.8)', add(v(-2, 0), polar(-1.2, 8)), add(v(-2, 0), polar(1.2, 8))); break;
      case 'crossbow':
        ctx.fillStyle = '#78350f'; ctx.fillRect(-3, -1.2, 13, 2.4); ctx.strokeStyle = '#a8a29e'; ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.arc(14, 0, 7, 2.2, 4.08); ctx.stroke(); break;
      case 'pistol':
        ctx.fillStyle = '#334155'; ctx.fillRect(-1, -2, 10, 3.6); ctx.fillRect(-1, 0, 3, 4);
        glowOn('#22d3ee', 6); ctx.fillStyle = '#22d3ee'; ctx.fillRect(8, -1.4, 2, 2); break;
      case 'minigun':
        ctx.fillStyle = '#1f2937'; ctx.fillRect(-3, -3, 7, 6); ctx.strokeStyle = '#64748b'; ctx.lineWidth = .9;
        for (let k = 0; k < 3; k++) { const o = Math.sin(time * 40 + k * 2.1) * 1.8; stroke(v(4, o), v(17, o)); } break;
      case 'shotgun':
        ctx.fillStyle = '#78350f'; ctx.fillRect(-4, -1.5, 6, 3.4); ctx.fillStyle = '#334155'; ctx.fillRect(2, -1.8, 14, 1.5); ctx.fillRect(2, 0, 14, 1.4); break;
      case 'sniper':
        ctx.fillStyle = '#1e293b'; ctx.fillRect(-4, -1.4, 26, 2.4); ctx.fillRect(-4, 0, 4, 3.5);
        ctx.fillStyle = '#475569'; ctx.fillRect(4, -4.4, 8, 2.4); glowOn('#ef4444', 4); ctx.fillStyle = '#ef4444'; ctx.fillRect(11.6, -4, 1, 1.6); break;
      case 'zapper':
        L(1.4, '#475569', v(-3, 0), v(12, 0)); glowOn('#7dd3fc', 10); ctx.fillStyle = '#e0f2fe'; dot(v(13.5, 0), 2.4);
        if (Math.random() < .5) L(.6, '#7dd3fc', v(13.5, 0), v(13.5 + rnd(-5, 5), rnd(-5, 5))); break;
      case 'rocket':
        ctx.fillStyle = '#4d7c0f'; ctx.fillRect(-7, -2.6, 22, 5.2); ctx.fillStyle = '#1a2e05'; ctx.fillRect(-8, -3.2, 2, 6.4); ctx.fillRect(14, -3.2, 2, 6.4);
        ctx.fillStyle = '#365314'; ctx.fillRect(0, 2.6, 2.4, 3); break;
      case 'plasma':
        ctx.fillStyle = '#4c1d95'; ctx.fillRect(-3, -3, 14, 6); glowOn('#c084fc', 10); ctx.fillStyle = '#e9d5ff';
        dot(v(13, 0), 2.6 + Math.sin(time * 12) * .6); break;
      case 'staff':
        L(1.4, '#78350f', v(-6, 0), v(14, 0)); glowOn('#fb923c', 10); ctx.fillStyle = '#fdba74'; dot(v(15, 0), 2.6); break;
      case 'freeze':
        ctx.fillStyle = '#e2e8f0'; ctx.fillRect(-2, -2.2, 12, 4.4); ctx.fillStyle = '#0891b2'; ctx.fillRect(0, 2.2, 5, 3);
        glowOn('#67e8f9', 8); ctx.fillStyle = '#a5f3fc'; dot(v(11, 0), 1.6); break;
      case 'flamer':
        ctx.fillStyle = '#b91c1c'; ctx.fillRect(-4, -3, 5, 6); ctx.fillStyle = '#374151'; ctx.fillRect(1, -1.2, 12, 2.4);
        glowOn('#fb923c', 6); ctx.fillStyle = Math.sin(time * 30) > 0 ? '#fde047' : '#fb923c'; dot(v(14, 0), 1.3); break;
      case 'shuriken': star(v(2, 0), 3.4, time * 6); break;
      case 'boomerang': boomer(v(2, 0), 0); break;
      case 'bomb': ctx.fillStyle = '#111827'; dot(v(3, 0), 3.6); ctx.fillStyle = Math.sin(time * 30) > 0 ? '#fde047' : '#fb923c'; dot(v(5.5, -3.5), 1.1); break;
      case 'mine': ctx.fillStyle = '#3f3f46'; ctx.fillRect(-1, -1.6, 8, 3.2); ctx.fillStyle = '#ef4444'; dot(v(3, -1.6), .9); break;
    }
    ctx.shadowBlur = 0;
  }
  function star(c, r, rot) {
    ctx.fillStyle = '#cbd5e1'; ctx.beginPath();
    for (let k = 0; k < 8; k++) { const p = add(c, polar(rot + k * Math.PI / 4, k % 2 ? r * .35 : r)); k ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); }
    ctx.closePath(); ctx.fill();
  }
  function boomer(c, rot) {
    ctx.strokeStyle = '#b45309'; ctx.lineWidth = 2;
    stroke(add(c, polar(rot - 1.1, 5)), c, add(c, polar(rot + 1.1, 5)));
  }

  function drawUi(ui, c, rot) {
    ctx.save(); ctx.translate(c.x, c.y); ctx.rotate(rot);
    ctx.fillStyle = ui.bg; ctx.strokeStyle = 'rgba(100,116,139,.6)'; ctx.lineWidth = .8;
    ctx.beginPath(); ctx.roundRect ? ctx.roundRect(-ui.w / 2, -ui.h / 2, ui.w, ui.h, ui.rad) : ctx.rect(-ui.w / 2, -ui.h / 2, ui.w, ui.h); ctx.fill(); ctx.stroke();
    if (ui.text) { ctx.fillStyle = ui.fg; ctx.font = `600 ${Math.max(7, Math.min(11, ui.h * .45))}px system-ui, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(ui.text, 0, .5, ui.w - 4); }
    ctx.restore();
  }

  function drawTomb(m) {
    const p = goalPointOrFloor(m.tomb);
    if (!p) return;
    const left = Math.max(0, m.respawnAt - Date.now()), dark = isDark();
    ctx.fillStyle = dark ? '#475569' : '#94a3b8'; ctx.strokeStyle = rgba(m.st.col, .9); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(p.x - 5, p.y); ctx.lineTo(p.x - 5, p.y - 9); ctx.arc(p.x, p.y - 9, 5, Math.PI, TAU); ctx.lineTo(p.x + 5, p.y); ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.fillStyle = dark ? '#e2e8f0' : '#1e293b'; ctx.font = '700 4px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.fillText('RIP', p.x, p.y - 7);
    const s = Math.ceil(left / 1000);
    ctx.font = '600 9px system-ui, sans-serif'; ctx.fillStyle = rgba(m.st.col, 1);
    ctx.fillText(`${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`, p.x, p.y - 17);
    ctx.textAlign = 'start';
    // hồn bay lơ lửng
    const gy = p.y - 26 - Math.sin(time * 2 + m.i) * 3;
    ctx.globalAlpha = .35; ctx.fillStyle = rgba(m.st.col, 1);
    ctx.beginPath(); ctx.arc(p.x + Math.sin(time + m.i) * 4, gy, 3.5, Math.PI, TAU); ctx.lineTo(p.x + 3.5, gy + 5); ctx.lineTo(p.x - 3.5, gy + 5); ctx.fill();
    ctx.globalAlpha = 1;
  }

  function drawProj(q) {
    const k = q.kind;
    ctx.save(); ctx.translate(q.p.x, q.p.y);
    if (q.custom) { if (q.custom.draw) q.custom.draw(q, E); ctx.restore(); return; }
    const a = q.ang ?? Math.atan2(q.v ? q.v.y : 0, q.v ? q.v.x : 1);
    if (k === 'arrow' || k === 'bolt') {
      ctx.rotate(a); ctx.strokeStyle = k === 'bolt' ? '#57534e' : '#a16207'; ctx.lineWidth = k === 'bolt' ? 1.6 : 1.1;
      stroke(v(k === 'bolt' ? -7 : -10, 0), v(0, 0)); ctx.fillStyle = '#cbd5e1'; ctx.beginPath(); ctx.moveTo(0, -1.8); ctx.lineTo(3, 0); ctx.lineTo(0, 1.8); ctx.fill();
    } else if (k === 'laser') {
      ctx.rotate(a); const c = rgba(q.owner.st.col, 1);
      ctx.strokeStyle = c; ctx.shadowColor = c; ctx.shadowBlur = 8; ctx.lineWidth = 2; stroke(v(-14, 0), v(0, 0));
    } else if (k === 'pellet') { ctx.fillStyle = '#fde047'; dot(v(0, 0), 1.3); }
    else if (k === 'rocket') {
      ctx.rotate(a); ctx.fillStyle = '#65a30d'; ctx.fillRect(-7, -2, 9, 4); ctx.fillStyle = '#dc2626'; ctx.beginPath(); ctx.moveTo(2, -2); ctx.lineTo(5, 0); ctx.lineTo(2, 2); ctx.fill();
      ctx.fillStyle = Math.sin(time * 50) > 0 ? '#fde047' : '#fb923c'; ctx.beginPath(); ctx.moveTo(-7, -1.6); ctx.lineTo(-12 - Math.random() * 3, 0); ctx.lineTo(-7, 1.6); ctx.fill();
    } else if (k === 'plasma') { ctx.shadowColor = '#c084fc'; ctx.shadowBlur = 14; ctx.fillStyle = '#e9d5ff'; dot(v(0, 0), 4 + Math.sin(time * 20)); }
    else if (k === 'fireball') { ctx.shadowColor = '#fb923c'; ctx.shadowBlur = 12; ctx.fillStyle = '#fed7aa'; dot(v(0, 0), 3); }
    else if (k === 'ice') {
      ctx.rotate(a); ctx.shadowColor = '#67e8f9'; ctx.shadowBlur = 10; ctx.fillStyle = '#cffafe';
      ctx.beginPath(); ctx.moveTo(4, 0); ctx.lineTo(0, -2.2); ctx.lineTo(-5, 0); ctx.lineTo(0, 2.2); ctx.fill();
    } else if (k === 'flame') {
      const t = q.t / .38; ctx.fillStyle = t < .3 ? 'rgba(253,224,71,.9)' : `rgba(${239 + 12 * (1 - t)},${90 * (1 - t) + 60},40,${.85 * (1 - t)})`; dot(v(0, 0), 2 + 6 * t);
    } else if (k === 'shuriken') star(v(0, 0), 3.4, q.rot || 0);
    else if (k === 'boomerang') boomer(v(0, 0), q.rot || 0);
    else if (k === 'bomb') { ctx.fillStyle = '#111827'; dot(v(0, 0), 3.4); ctx.fillStyle = Math.sin(time * 40) > 0 ? '#fde047' : '#fb923c'; dot(v(2, -3), 1.1); }
    else if (k === 'mine') {
      ctx.fillStyle = '#3f3f46'; ctx.beginPath(); ctx.ellipse(0, -1.5, 5, 2, 0, 0, TAU); ctx.fill();
      if (Math.sin(time * 8) > 0) { ctx.fillStyle = '#ef4444'; ctx.shadowColor = '#ef4444'; ctx.shadowBlur = 6; dot(v(0, -3), 1); }
    } else if (k === 'crate') {
      if (!q.at && q.chute) {
        ctx.strokeStyle = 'rgba(148,163,184,.8)'; ctx.lineWidth = .5; stroke(v(-5, -5), v(-10, -16)); stroke(v(5, -5), v(10, -16));
        ctx.fillStyle = isDark() ? '#e2e8f0' : '#f8fafc'; ctx.strokeStyle = '#ef4444'; ctx.lineWidth = .8;
        ctx.beginPath(); ctx.arc(0, -16, 11, Math.PI, TAU); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
      const s = q.small ? .7 : 1, wob = q.at ? 0 : Math.sin(time * 3) * .15;
      ctx.rotate(wob); ctx.scale(s, s);
      ctx.fillStyle = '#b45309'; ctx.fillRect(-6, -10, 12, 10); ctx.strokeStyle = '#78350f'; ctx.lineWidth = 1; ctx.strokeRect(-6, -10, 12, 10);
      stroke(v(-6, -10), v(6, 0)); stroke(v(6, -10), v(-6, 0));
      if (q.at && Math.sin(time * 5) > 0) { ctx.fillStyle = '#fde047'; ctx.font = '700 8px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.fillText('!', 0, -13); }
    } else if (k === 'ui' || k === 'return') { ctx.restore(); drawUi(q.ui, q.p, k === 'ui' ? q.rot : 0); return; }
    else if (k === 'pass') { ctx.rotate(time * 8); ctx.fillStyle = rgba(q.col, .95); ctx.shadowColor = rgba(q.col, 1); ctx.shadowBlur = 10; ctx.fillRect(-3, -3, 6, 6); }
    ctx.restore();
  }

  function draw() {
    ctx.clearRect(0, 0, W, H);
    for (const m of men) if (m.tomb && !m.alive) drawTomb(m);
    for (const q of projs) drawProj(q);
    for (const r of rays) {
      const k = (time - r.t0) / r.life;
      ctx.save();
      if (r.zap) {
        // tia sét gấp khúc
        ctx.strokeStyle = `rgba(224,242,254,${1 - k})`; ctx.shadowColor = '#38bdf8'; ctx.shadowBlur = 10; ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(r.a.x, r.a.y);
        const n = 7, d = sub(r.b, r.a), nn = v(-d.y / (len(d) || 1), d.x / (len(d) || 1));
        for (let i = 1; i < n; i++) { const p = add(add(r.a, mul(d, i / n)), mul(nn, rnd(-7, 7))); ctx.lineTo(p.x, p.y); }
        ctx.lineTo(r.b.x, r.b.y); ctx.stroke();
      } else {
        ctx.strokeStyle = rgba(r.col, 1 - k); ctx.shadowColor = rgba(r.col, 1); ctx.shadowBlur = 8; ctx.lineWidth = (r.w || 2) * (1 - k) + .5;
        stroke(r.a, r.b);
      }
      ctx.restore();
    }
    for (const m of men) if (m.state !== 'home') drawMan(m);
    for (const q of parts) {
      const k = (time - q.t0) / q.life;
      if (q.ring) { ctx.strokeStyle = rgba(q.col || [251, 146, 60], 1 - k); ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(q.p.x, q.p.y, 8 + (q.R || 48) * .8 * k, 0, TAU); ctx.stroke(); continue; }
      if (q.text) { ctx.font = '800 10px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.fillStyle = rgba(q.col, 1 - k); ctx.fillText(q.text, q.p.x, q.p.y - 10 * k); ctx.textAlign = 'start'; continue; }
      if (q.flashP) { ctx.fillStyle = rgba(q.col, 1 - k); ctx.beginPath(); ctx.arc(q.flashP.x, q.flashP.y, 4, 0, TAU); ctx.fill(); continue; }
      ctx.fillStyle = rgba(q.col, 1 - k); ctx.fillRect(q.p.x - q.r / 2, q.p.y - q.r / 2, q.r, q.r);
    }
  }

  function frame(now) {
    let acc = clamp((now - last) / 1000, 0, .25); last = now;
    while (acc > 0) { DT = Math.min(acc, 1 / 60); acc -= DT; time += DT; updateAll(); }
    draw();
    const idle = !on && !heroOn && men.every(m => m.state === 'home') && !projs.length && !parts.length;
    if (idle) { looping = false; ctx.clearRect(0, 0, W, H); return; }
    requestAnimationFrame(frame);
  }
  function wakeLoop() { if (!looping) { looping = true; last = performance.now(); requestAnimationFrame(frame); } }
  document.addEventListener('visibilitychange', () => { last = performance.now(); });

  // ---------- công cụ cho chiêu của anh hùng (heroes.js nhận qua tham số E) ----------
  const E = {
    v, add, sub, mul, len, dist, lerp, polar, clamp, rnd, pick, rgba, TAU, G, ctx, stroke, dot, star, isDark,
    get time() { return time; }, get DT() { return DT; }, get W() { return W; }, get H() { return H; },
    proj: q => { projs.push({ t: 0, g: 0, ...q }); }, ray: r => { rays.push({ t0: time, life: .25, ...r }); },
    part: p => { if (parts.length < 220) parts.push({ t0: time, life: .5, ...p }); },
    text: (p, text, col = [250, 204, 21]) => { parts.push({ text, p, t0: time, life: .7, col }); },
    hurt, burst, dust, say, nearest, enemies, center, hand, explode, jumpTo, grapple, trySwing, bump, outMen,
    war: () => warNow(), platNear, goalAt, floorGoal, topEdge, landOn,
    // đánh cận chiến phía trước mặt (trễ 0,1 giây cho khớp động tác vung)
    melee(m, range, dmg, knock, fx = {}, delay = 110) {
      const hit = () => {
        if (!m.alive || !warNow()) return;
        for (const o of enemies(m)) {
          const dx = (o.p.x - m.p.x) * m.face;
          if (dx > -6 && dx < range + 6 && Math.abs(o.p.y - m.p.y) < 26 * (m.size || 1)) hurt(o, dmg, m.p, knock, fx);
        }
      };
      if (delay) setTimeout(hit, delay); else hit();
    },
    // bắn đạn có sẵn (arrow, laser, pellet, rocket...) bù trọng lực để trúng mục tiêu
    shoot(m, target, kind, { speed = 600, g = 0, dmg = 10, spread = 0, w = {} } = {}) {
      const from = hand(m), to = center(target), d = sub(to, from), dd = len(d) || 1;
      const a = Math.atan2(d.y, d.x) + (spread ? rnd(-spread, spread) : 0);
      projs.push({ kind, w: { g, ...w }, p: from, v: v(Math.cos(a) * speed, Math.sin(a) * speed - .5 * g * G * (dd / speed)), owner: m, dmg, t: 0, g, rot: 0 });
    },
    // dịch chuyển tức thời (Doctor Strange): vòng cổng ở chỗ đi và chỗ đến
    teleport(m, to, col = [251, 146, 60]) {
      const ring = p => { parts.push({ ring: true, p, t0: time, life: .45, R: 30, col }); burst(p, col, 14, 110); };
      ring(center(m));
      m.p = v(clamp(to.x, 10, W - 10), clamp(to.y, topEdge() + 40, H - 2)); m.vel = v(0, 0); m.ground = null; m.rope = null;
      ring(center(m));
    },
  };

  // ---------- lưu trạng thái giữa các trang ----------
  const SKEY = 'ppc-stick-state';
  addEventListener('pagehide', () => {
    for (const el of grabbed) el.classList.remove('stick-grabbed');
    try {
      sessionStorage.setItem(SKEY, JSON.stringify({ at: Date.now(), men: men.map(m => ({ id: m.id, x: m.p.x, y: m.p.y, out: m.state === 'out', alive: m.alive, hp: m.hp, respawnAt: m.respawnAt, weapon: m.weapon, uses: m.uses })) }));
    } catch (e) { /* bỏ qua */ }
  });
  men = HEROES.map((d, k) => makeMan(STYLES.length + k, d));
  try {
    const st = JSON.parse(sessionStorage.getItem(SKEY) || 'null');
    if (st && Array.isArray(st.men)) st.men.forEach((s, i) => {
      const m = s && s.id ? men.find(x => x.id === s.id) : men[i]; if (!m || !s) return;
      m.alive = s.alive !== false && !(s.respawnAt > Date.now()); m.respawnAt = s.respawnAt || 0;
      m.hp = m.alive ? clamp(Number(s.hp) || m.maxHp, 1, m.maxHp) : 0;
      const wid = s.weapon === 'gun' ? 'pistol' : s.weapon;
      if (WEAPONS[wid] && !m.def) { m.weapon = wid; m.uses = s.uses || 1; }
      if (!m.alive) m.tomb = floorGoal(clamp(Number(s.x) || W / 2, 20, W - 20));
      if (m.alive && s.out && Date.now() - st.at < 15000 && wanted(m) && Number.isFinite(s.x + s.y)) {
        m.state = 'out'; m.p = v(clamp(s.x, 10, W - 10), clamp(s.y, topEdge() + 40, H - 2)); m.vel = v(0, 0);
      }
    });
  } catch (e) { /* bỏ qua */ }

  // ---------- bật / tắt, chọn số người + chế độ ----------
  function wanted(m) { return heroOn && picks.includes(m.def.id); }
  function render() {
    towerBtn.classList.toggle('is-on', heroOn);
    towerBtn.setAttribute('aria-pressed', heroOn ? 'true' : 'false');
    towerBtn.title = heroOn ? 'Tắt nhóm anh hùng: cả nhóm bay / chạy về tháp.' : 'Bật nhóm anh hùng (chọn ai ra trong menu tài khoản; không ảnh hưởng task).';
    document.querySelectorAll('[data-hero-pick]').forEach(b => b.setAttribute('aria-pressed', picks.includes(b.dataset.heroPick) ? 'true' : 'false'));
    document.querySelectorAll('[data-stick-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.stickMode === mode ? 'true' : 'false'));
  }
  // tắt 1 nhóm: bỏ việc / đồ đang cầm; tắt hết thì dọn đạn
  function calmDown(which) {
    if (!on && !heroOn) { jobs.length = 0; projs = projs.filter(q => q.kind === 'return'); }
    for (const m of men) if (which(m)) { m.job = null; m.lasso = null; m.frozen = 0; m.burn = 0; dropCarry(m); }
  }
  function setHeroOn(val) {
    heroOn = val;
    if (heroOn) { refreshPlats(); men.forEach(m => { m.nextOut = 0; }); cycleWar = false; cycleT = 10; }
    else calmDown(() => true);
    saveHero(); render(); wakeLoop();
  }
  towerBtn.addEventListener('click', () => setHeroOn(!heroOn));
  document.addEventListener('click', e => {
    const md = e.target.closest('[data-stick-mode]'), hp = e.target.closest('[data-hero-pick]');
    if (hp) {
      const id = hp.dataset.heroPick;
      picks = picks.includes(id) ? picks.filter(x => x !== id) : [...picks, id];
      saveHero(); render(); wakeLoop();
      return;
    }
    if (md && MODES.includes(md.dataset.stickMode)) { mode = md.dataset.stickMode; peaceUntil = 0; }
    else return;
    save(); render(); wakeLoop();
  });
  // bấm trúng người que -> bị hất văng (không cản cú bấm thật)
  addEventListener('pointerdown', e => {
    const at = v(e.clientX, e.clientY);
    for (const m of outMen()) {
      if (dist(at, center(m)) < 16) {
        m.ground = null; m.rope = null; m.job = null; dropCarry(m);
        m.vel = v((Math.sign(m.p.x - at.x) || 1) * 260, -480); m.hurt = .3;
        say(m, pick(['Ối!', 'Á á!', 'Sao đánh em 😭', '😵']), 1.2);
        break;
      }
    }
  }, { passive: true, capture: true });
  render();
  if (on || heroOn || men.some(m => m.state !== 'home')) wakeLoop();

  const active = () => (on || heroOn) && outMen().length > 0;
  const KIND = { ok: COL.ok, err: COL.err, chk: COL.chk };
  window.ppcStick = {
    // trả Promise xong khi người que giật trúng nút (tối đa 1,2 giây)
    tap(el) {
      if (!active() || !el) return Promise.resolve();
      return new Promise(resolve => {
        setTimeout(resolve, 1200);
        const r = el.getBoundingClientRect(), m = nearest({ p: v(r.left, r.top) }, outMen());
        dropCarry(m);
        m.job = { type: 'tap', el, t: 0, age: 0, done: resolve, press: () => { el.classList.add('spider-press'); setTimeout(() => el.classList.remove('spider-press'), 220); } };
      });
    },
    watch(el) { area = el || null; platAt = 0; },
    // gỡ lỗi trên console: ppcStick.state() · ppcStick.arm(số người 0-4, mã vũ khí) · ppcStick.weapons
    weapons: WEAPON_IDS,
    arm(i, id) { const m = men[i]; if (m && m.alive && WEAPONS[id]) giveWeapon(m, id); },
    crate() { spawnCrate(); wakeLoop(); },
    // xem trước hình nhân vật: xếp mọi người đang ở ngoài thành hàng ở đáy màn hình, đứng yên 30 giây
    lineup() {
      let x = 30;
      outMen().forEach(m => {
        x += 18 * (m.size || 1); m.p = v(x, H - 2); x += 18 * (m.size || 1); m.ground = FLOOR; m.goal = null; m.flying = false; m.rope = null; m.job = null;
        m.vel = v(0, 0); m.wait = 30; m.think = 30; m.face = 1;
      });
      wakeLoop();
    },
    heroes: HEROES.map(d => d.id),
    state: () => ({ heroOn, picks, mode, time: +time.toFixed(2), looping, war: warNow(), jobs: jobs.length, men: men.map(m => ({ id: m.id, i: m.i, state: m.state, hp: Math.round(m.hp), weapon: m.weapon, flying: m.flying, mission: m.mission, job: m.job && `${m.job.type}:${m.job.phase}`, ground: m.ground ? (m.ground.floor ? 'floor' : m.ground.el.className || m.ground.el.tagName) : null, x: Math.round(m.p.x), y: Math.round(m.p.y) })) }),
    running(val) { running = Boolean(val); if (running) peaceUntil = time + 1e9; else peaceUntil = time + 10; wakeLoop(); },
    result(line, tile, kind) {
      if (!active() || !line || !tile || !KIND[kind]) return;
      if (jobs.length >= 4) jobs.shift();
      jobs.push({ type: 'deliver', line, tile, col: KIND[kind] });
      peaceUntil = Math.max(peaceUntil, time + 10);
    },
    finish(kind) {
      running = false; peaceUntil = time + 10;
      if (!active()) return;
      const pose = { ok: 'cheer', chk: 'scratch', err: 'facepalm' }[kind] || 'cheer';
      const text = { ok: ['🎉', 'Xong!', 'Yeah!'], chk: ['🤔', 'Hửm?'], err: ['😱', 'Toang!', 'Ôi không'] }[kind] || ['🎉'];
      for (const m of outMen()) {
        m.pose = pose; m.poseT = 2.2; say(m, pick(text), 2);
        if (pose === 'cheer' && m.ground) { m.ground = null; m.vel = v(0, -360); }
      }
    },
    bell() {
      const bell = document.querySelector('[data-prompt-open]');
      if (!active() || !bell) return;
      const m = nearest({ p: v(W, 0) }, outMen());
      m.job = { type: 'tap', el: bell, t: 0, age: 0, press: () => { bell.classList.remove('spider-shake'); void bell.offsetWidth; bell.classList.add('spider-shake'); } };
      say(m, 'Có tin!', 1);
    },
  };
})();
