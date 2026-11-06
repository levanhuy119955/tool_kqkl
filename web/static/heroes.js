/* Nhóm anh hùng (tỉ lệ người thật kiểu truyện tranh siêu anh hùng) – static/stickmen.js đọc window.ppcHeroDefs; chỉ làm màu, không ảnh hưởng task.
   Mỗi nhân vật = 1 mục: id, name, col (màu chính: tia, máu bắn, viền phát sáng), size, hp, speed, range (tầm giữ khoảng cách khi
   đánh), fly (biết bay), swingy (hay đu dây), grab (nhặt nút ném), aim (cầm cung chĩa trước), rope (màu dây/tơ), quotes (câu nói),
   look (bộ đồ: màu da / thân / tay / chân / găng / giày / mặt / tóc + hàm vẽ thêm) -> render = chibi(look),
   skills [{ id, range, min, dy, cd, gcd, prio, swing, shout, when(m,t,E), use(m,t,E) }],
   block(m, from, E) -> hệ số sát thương nhận, onHurt, tick, think (trả true = đã tự quyết), idle (hòa bình).
   E = bộ công cụ của stickmen.js (ctx, hurt, melee, shoot, proj, ray, part, teleport...).
   Thêm nhân vật mới: thêm 1 mục vào mảng cuối file + 1 nút data-hero-pick trong base.html. */
(() => {
  const PI = Math.PI, TAU = PI * 2;
  const OUT = 'rgba(15,23,42,.6)';
  let OL = OUT;   // viền đang dùng (look.outline đổi được, vd Panther viền bạc)
  const dirTo = (E, a, b) => { const d = E.sub(b, a), l = E.len(d) || 1; return E.mul(d, 1 / l); };
  // làm tối / sáng màu hex (#rrggbb)
  function shade(hex, k) {
    const n = parseInt(hex.slice(1), 16), f = c => Math.round(k < 0 ? c * (1 + k) : c + (255 - c) * k);
    return `rgb(${f(n >> 16)},${f((n >> 8) & 255)},${f(n & 255)})`;
  }

  // ================= HỌA SĨ: tỉ lệ người thật kiểu truyện tranh siêu anh hùng =================
  // (đầu nhỏ, vai rộng, eo thon, tay chân thon dần có đổ bóng, viền mảnh sắc nét; mặt nghiêng 3/4).
  // Đồ trang trí trên đầu (mặt nạ, tóc, mũ) vẽ trong "khung đầu" bán kính 7.2 rồi thu nhỏ đúng tỉ lệ.
  const HR = 7.2;
  // đoạn tay / chân thon: đầu a rộng wa, đầu b rộng wb, bo tròn 2 đầu, đổ bóng theo chiều ngang khối
  function taper(E, a, b, wa, wb, col, k = .2) {
    const { ctx } = E, d = E.sub(b, a), l = E.len(d) || 1, n = E.v(-d.y / l, d.x / l), ang = Math.atan2(d.y, d.x);
    const A1 = E.add(a, E.mul(n, wa / 2)), A2 = E.add(a, E.mul(n, -wa / 2)), B1 = E.add(b, E.mul(n, wb / 2));
    const lit = n.y < 0;   // phía trên sáng hơn
    const g = ctx.createLinearGradient(A1.x, A1.y, A2.x, A2.y);
    g.addColorStop(0, shade(col, lit ? k : -k)); g.addColorStop(.5, col); g.addColorStop(1, shade(col, lit ? -k * 1.4 : k));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .45;
    ctx.beginPath(); ctx.moveTo(A1.x, A1.y); ctx.lineTo(B1.x, B1.y);
    ctx.arc(b.x, b.y, wb / 2, ang + PI / 2, ang - PI / 2, true);
    ctx.arc(a.x, a.y, wa / 2, ang - PI / 2, ang + PI / 2, true);
    ctx.closePath(); ctx.fill(); ctx.stroke();
  }
  function seg(E, a, b, w, col) { taper(E, a, b, w, w * .82, col); }
  // tay / chân liền 1 khối (gốc a -> khớp k -> mút b), phồng cơ ở giữa 2 đoạn, không lộ mối nối
  function limb(E, a, k, b, wa, wk, wb, col, bulge = 1.14) {
    const { ctx } = E;
    const unit = (p, q) => { const d = E.sub(q, p), l = E.len(d) || 1; return E.v(d.x / l, d.y / l); };
    const d1 = unit(a, k), d2 = unit(k, b), n1 = E.v(-d1.y, d1.x), n2 = E.v(-d2.y, d2.x);
    let nk = E.add(n1, n2); const nl = E.len(nk) || 1; nk = E.mul(nk, 1 / nl);
    const m1 = E.lerp(a, k, .45), m2 = E.lerp(k, b, .4), w1 = (wa + wk) / 2 * bulge, w2 = (wk + wb) / 2 * bulge;
    const P = (p, n, w) => E.add(p, E.mul(n, w / 2));
    const lit = nk.y < 0;
    const g = ctx.createLinearGradient(P(k, nk, wk * 1.3).x, P(k, nk, wk * 1.3).y, P(k, nk, -wk * 1.3).x, P(k, nk, -wk * 1.3).y);
    g.addColorStop(0, shade(col, lit ? .22 : -.25)); g.addColorStop(.45, col); g.addColorStop(1, shade(col, lit ? -.3 : .18));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .4;
    const qc = (c, e) => ctx.quadraticCurveTo(c.x, c.y, e.x, e.y);
    const a1 = P(a, n1, wa); ctx.beginPath(); ctx.moveTo(a1.x, a1.y);
    qc(P(m1, n1, w1 * 1.06), P(k, nk, wk)); qc(P(m2, n2, w2 * 1.04), P(b, n2, wb));
    const ab = Math.atan2(d2.y, d2.x); ctx.arc(b.x, b.y, wb / 2, ab + Math.PI / 2, ab - Math.PI / 2, true);
    qc(P(m2, n2, -w2 * 1.04), P(k, nk, -wk)); qc(P(m1, n1, -w1 * 1.06), P(a, n1, -wa));
    const aa = Math.atan2(d1.y, d1.x); ctx.arc(a.x, a.y, wa / 2, aa - Math.PI / 2, aa + Math.PI / 2, true);
    ctx.closePath(); ctx.fill(); ctx.stroke();
  }
  function blob(E, p, r, col, out = true) {
    const { ctx } = E;
    const g = ctx.createRadialGradient(p.x - r * .3, p.y - r * .4, r * .1, p.x, p.y, r);
    g.addColorStop(0, shade(col, .2)); g.addColorStop(1, shade(col, -.2));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, TAU); ctx.fill();
    if (out) { ctx.strokeStyle = OL; ctx.lineWidth = .45; ctx.stroke(); }
  }
  function frame(J, R = 3.3) {
    const ud = { x: J.neck.x - J.hip.x, y: J.neck.y - J.hip.y }, ul = Math.hypot(ud.x, ud.y) || 1, up = { x: ud.x / ul, y: ud.y / ul };
    const head = { x: J.neck.x + up.x * (R + 1.1), y: J.neck.y + up.y * (R + 1.1) };
    return { hip: J.hip, neck: J.neck, sh: J.sh, head, R, up, n: { x: -up.y, y: up.x }, arms: J.arms, legs: J.legs, f: J.f, dark: J.dark, dead: J.dead };
  }
  // thân chữ V: vai rộng -> eo thon -> hông; ngực + bụng đổ bóng nhẹ
  function torso(E, B, L, wSh = 5.2, wW = 2.9) {
    const { ctx } = E, { hip, sh, n, up, f } = B, wH = wW * 1.18;
    const P = (t, w) => ({ x: hip.x + (sh.x - hip.x) * t + n.x * w + up.x * 0, y: hip.y + (sh.y - hip.y) * t + n.y * w });
    const g = ctx.createLinearGradient(hip.x - f * wSh, hip.y, hip.x + f * wSh, hip.y);
    g.addColorStop(0, shade(L.body, -.32)); g.addColorStop(.6, L.body); g.addColorStop(1, shade(L.body, .16));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .5;
    const q = (c, e) => ctx.quadraticCurveTo(c.x, c.y, e.x, e.y);
    const s0 = P(1, wSh);
    ctx.beginPath(); ctx.moveTo(s0.x, s0.y);
    q(P(1.12, 0), P(1, -wSh));
    q(P(.68, -wSh * .98), P(.3, -wW)); q(P(.12, -wW * 1.02), P(0, -wH));
    q(P(-.07, 0), P(0, wH));
    q(P(.12, wW * 1.02), P(.3, wW)); q(P(.68, wSh * .98), s0);
    ctx.closePath(); ctx.fill(); ctx.stroke();
    if (L.muscle !== false) {   // nét cơ ngực + bụng
      ctx.strokeStyle = 'rgba(0,0,0,.2)'; ctx.lineWidth = .32;
      ctx.beginPath(); ctx.moveTo(P(.66, -wSh * .62).x, P(.66, -wSh * .62).y); q(P(.56, 0), P(.66, wSh * .62)); ctx.stroke();
      ctx.strokeStyle = 'rgba(0,0,0,.12)'; ctx.beginPath(); ctx.moveTo(P(.6, 0).x, P(.6, 0).y); ctx.lineTo(P(.16, 0).x, P(.16, 0).y); ctx.stroke();
      ctx.strokeStyle = 'rgba(255,255,255,.14)'; ctx.lineWidth = .5;
      ctx.beginPath(); ctx.moveTo(P(.92, f * wSh * .7).x, P(.92, f * wSh * .7).y); q(P(.8, f * wSh * .95), P(.5, f * wW * 1.2)); ctx.stroke();
    }
  }
  function boot(E, knee, foot, f, col) {
    const { ctx } = E;
    taper(E, E.lerp(knee, foot, .5), foot, 2.3, 2, col);
    ctx.fillStyle = shade(col, -.08); ctx.strokeStyle = OL; ctx.lineWidth = .45;
    ctx.beginPath(); ctx.moveTo(foot.x - f * 1.2, foot.y - 2.2); ctx.lineTo(foot.x + f * .9, foot.y - 1.7);
    ctx.quadraticCurveTo(foot.x + f * 3.3, foot.y - 1.1, foot.x + f * 3.2, foot.y); ctx.lineTo(foot.x - f * 1.3, foot.y); ctx.closePath(); ctx.fill(); ctx.stroke();
  }
  // mắt người thật (khung đầu): 1 mắt hạnh nhân nhìn 3/4 + lông mày + đuôi mắt xa
  function bigEyes(E, m, B, iris = '#1e293b') {
    const { ctx } = E, { head: h, R, f } = B, c = { x: h.x + f * R * .42, y: h.y - R * .02 };
    const blink = Math.sin(E.time * 1.3 + m.i * 2) > .985;
    ctx.strokeStyle = 'rgba(15,23,42,.85)'; ctx.lineWidth = .75;
    E.stroke(E.v(c.x - f * 1.7, c.y - 1.8), E.v(c.x + f * 1.6, c.y - 2.1));   // lông mày
    if (B.dead) { ctx.lineWidth = .6; E.stroke(E.v(c.x - 1, c.y - 1), E.v(c.x + 1, c.y + 1)); E.stroke(E.v(c.x - 1, c.y + 1), E.v(c.x + 1, c.y - 1)); return; }
    if (blink) { ctx.lineWidth = .55; E.stroke(E.v(c.x - f * 1.5, c.y), E.v(c.x + f * 1.4, c.y)); return; }
    ctx.fillStyle = '#f8fafc'; ctx.beginPath(); ctx.moveTo(c.x - f * 1.6, c.y + .1);
    ctx.quadraticCurveTo(c.x - f * .1, c.y - 1.25, c.x + f * 1.45, c.y - .1); ctx.quadraticCurveTo(c.x, c.y + .9, c.x - f * 1.6, c.y + .1); ctx.fill();
    ctx.save(); ctx.clip();
    ctx.fillStyle = iris; ctx.beginPath(); ctx.arc(c.x + f * .3, c.y - .1, .78, 0, TAU); ctx.fill();
    ctx.fillStyle = '#020617'; ctx.beginPath(); ctx.arc(c.x + f * .35, c.y - .1, .38, 0, TAU); ctx.fill();
    ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(c.x + f * .55, c.y - .4, .18, 0, TAU); ctx.fill();
    ctx.restore();
    ctx.strokeStyle = 'rgba(15,23,42,.9)'; ctx.lineWidth = .45;   // mí trên
    ctx.beginPath(); ctx.moveTo(c.x - f * 1.6, c.y + .1); ctx.quadraticCurveTo(c.x - f * .1, c.y - 1.25, c.x + f * 1.45, c.y - .1); ctx.stroke();
    ctx.lineWidth = .4; E.stroke(E.v(h.x + f * R * .8, h.y - R * .05), E.v(h.x + f * R * .86, h.y + R * .02));   // đuôi mắt xa
  }
  function mouth(E, B, kind = 'smile') {
    const { ctx } = E, { head: h, R, f } = B, c = { x: h.x + f * R * .62, y: h.y + R * .6 };
    ctx.strokeStyle = 'rgba(127,29,29,.75)'; ctx.lineWidth = .5; ctx.beginPath();
    if (kind === 'angry') { ctx.moveTo(c.x - f * 1, c.y + .2); ctx.lineTo(c.x + f * .9, c.y - .1); }
    else if (kind === 'roar') { ctx.fillStyle = '#450a0a'; ctx.ellipse(c.x, c.y + .2, .9, .8, 0, 0, TAU); ctx.fill(); }
    else { ctx.moveTo(c.x - f * 1, c.y - .1); ctx.quadraticCurveTo(c.x, c.y + .5, c.x + f * .9, c.y - .2); }
    ctx.stroke();
  }
  function blush(E, B) {
    const { ctx } = E, { head: h, R, f } = B;
    ctx.fillStyle = 'rgba(244,114,182,.14)'; ctx.beginPath(); ctx.ellipse(h.x + f * R * .5, h.y + R * .36, 1.2, .6, 0, 0, TAU); ctx.fill();
  }
  // đầu nghiêng 3/4: hộp sọ + trán + sống mũi + môi + cằm + quai hàm; tai nếu không đội mặt nạ
  function headBall(E, B, col, out = true, ear = true) {
    const { ctx } = E, { head: h, R, f } = B, X = x => h.x + f * x * R, Y = y => h.y + y * R;
    const g = ctx.createLinearGradient(X(-1), Y(0), X(1), Y(0));
    g.addColorStop(0, shade(col, -.25)); g.addColorStop(.55, col); g.addColorStop(1, shade(col, .12));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .9;
    ctx.beginPath(); ctx.moveTo(X(-.72), Y(.5));
    ctx.quadraticCurveTo(X(-.98), Y(.05), X(-.9), Y(-.45));
    ctx.quadraticCurveTo(X(-.62), Y(-1.12), X(.02), Y(-1.06));
    ctx.quadraticCurveTo(X(.76), Y(-1.02), X(.88), Y(-.36));
    ctx.lineTo(X(.92), Y(-.04)); ctx.lineTo(X(1.03), Y(.27)); ctx.lineTo(X(.88), Y(.38));
    ctx.quadraticCurveTo(X(.9), Y(.52), X(.84), Y(.64));
    ctx.quadraticCurveTo(X(.78), Y(.92), X(.58), Y(.96));
    ctx.quadraticCurveTo(X(.22), Y(1.02), X(-.12), Y(.78));
    ctx.quadraticCurveTo(X(-.42), Y(.68), X(-.72), Y(.5));
    ctx.closePath(); ctx.fill(); if (out) ctx.stroke();
    if (ear) {
      ctx.fillStyle = shade(col, -.08); ctx.lineWidth = .55;
      ctx.beginPath(); ctx.ellipse(X(-.14), Y(.12), R * .14, R * .22, 0, 0, TAU); ctx.fill(); ctx.stroke();
    }
    ctx.fillStyle = 'rgba(255,255,255,.14)'; ctx.beginPath(); ctx.ellipse(X(.3), Y(-.68), R * .32, R * .14, -f * .3, 0, TAU); ctx.fill();
  }
  // tóc: phủ sọ + mái; long = dài sau lưng
  function hairCap(E, B, col, { long = 0, spikes = 4, low = .1 } = {}) {
    const { ctx } = E, { head: h, R, f } = B;
    const g = ctx.createLinearGradient(h.x, h.y - R, h.x, h.y + R * .3); g.addColorStop(0, shade(col, .22)); g.addColorStop(1, shade(col, -.18));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .7;
    ctx.beginPath(); ctx.arc(h.x - f * R * .05, h.y - R * .08, R * 1.02, f > 0 ? PI * (1 - low * .5) : PI * (low * .2), f > 0 ? PI * (2 - low * .2) : PI * (1 + low * .5), f < 0);
    for (let k = 0; k <= spikes; k++) {
      const t = k / spikes, a = f > 0 ? PI * (2 - low * .2) - t * PI * (1 - low * .7) : PI * (1 + low * .5) + t * PI * (1 - low * .7);
      const r = k % 2 ? R * .62 : R * .9; ctx.lineTo(h.x + Math.cos(a) * r, h.y + Math.sin(a) * r * .55 - R * .3);
    }
    ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = 'rgba(255,255,255,.18)'; ctx.lineWidth = .45;
    for (const o of [-.3, .1, .45]) { ctx.beginPath(); ctx.moveTo(h.x + f * R * o, h.y - R * .95); ctx.quadraticCurveTo(h.x + f * R * (o + .25), h.y - R * .75, h.x + f * R * (o + .3), h.y - R * .45); ctx.stroke(); }
    if (long) {
      const sw = Math.sin(E.time * 6) * .8;
      ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .7;
      ctx.beginPath(); ctx.moveTo(h.x - f * R * .1, h.y - R * .7);
      ctx.quadraticCurveTo(h.x - f * (R * 1.3), h.y + long * .4, h.x - f * (R * .5) + sw, h.y + long);
      ctx.lineTo(h.x - f * R * .05, h.y + R * .55); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
  }
  function cape(E, m, B, col, len = 15) {
    const { ctx } = E, { sh, hip, f } = B;
    const flow = E.clamp(-m.vel.x / 280, -1, 1) - (m.flying ? f * .8 : 0), wav = Math.sin(E.time * 9 + m.i) * 1.4;
    const tip = { x: hip.x - f * 5 + flow * 12 + wav, y: hip.y + len * .62 + (m.flying ? -4 : 0) };
    const g = ctx.createLinearGradient(sh.x, sh.y, tip.x, tip.y); g.addColorStop(0, shade(col, -.05)); g.addColorStop(1, shade(col, -.5));
    ctx.fillStyle = g; ctx.strokeStyle = OL; ctx.lineWidth = .5;
    ctx.beginPath(); ctx.moveTo(sh.x + f * 3, sh.y - .6);
    ctx.quadraticCurveTo(sh.x - f * 7 + flow * 6, sh.y + 7, tip.x - f * 3.5, tip.y);
    ctx.quadraticCurveTo(tip.x, tip.y + 1.5 + wav * .4, tip.x + f * 4, tip.y + .5);
    ctx.quadraticCurveTo(hip.x + f * 1 + flow * 3, hip.y, sh.x + f * 1.5, sh.y + 1);
    ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = 'rgba(0,0,0,.18)'; ctx.lineWidth = .4;   // nếp vải
    for (const k of [.35, .65]) { const a = E.lerp(sh, tip, .2), b = E.lerp(E.v(sh.x - f * 3, sh.y + 3), tip, 1); ctx.beginPath(); ctx.moveTo(E.lerp(a, b, k * .3).x, a.y); ctx.lineTo(E.lerp(a, b, k).x, E.lerp(a, b, k).y); ctx.stroke(); }
  }
  // vẽ cả người theo bộ đồ L; L.back / L.chest / L.face / L.top / L.front: hàm vẽ thêm (face/top ở khung đầu HR)
  function chibi(L) {
    return (m, J, E) => {
      const B = frame(J, L.headR), { ctx } = E, f = B.f, bulk = L.bulk || 1, t = E.time;
      OL = L.outline || OUT;
      // sống động: đứng thì thở, chạy thì đầu + vai nhún theo bước, tiếp đất thì nhún, bật nhảy thì duỗi
      if (!J.dead) {
        const lift = J.run ? Math.abs(Math.sin(m.anim || 0)) * .7 : Math.sin(t * 2.4 + m.i) * .28;
        for (const p of [B.sh, B.neck, B.head]) p.y -= lift;
        if (J.run) B.head.x += f * .35;
        const sq = (m.squash || 0) / .16;
        if (sq > 0) ctx.scale(1 + sq * .1, 1 - sq * .12);
        else if (J.air && m.vel.y < -150) ctx.scale(.95, 1.06);
      }
      if (L.alpha) ctx.globalAlpha *= L.alpha(m, E);   // Translucent: gần như tàng hình
      ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      if (J.dead) ctx.globalAlpha *= .9;
      if (L.cape) cape(E, m, B, L.cape, L.capeLen);
      if (L.back) { ctx.save(); L.back(E, m, B); ctx.restore(); }
      const arm = (a, back) => {
        const dk = c => back ? shade(c, -.3) : c, up = L.arm || L.body, fo = L.fore || up;
        limb(E, B.sh, a[0], a[1], 2.6 * bulk, 1.75 * bulk, 1.35 * bulk, dk(up));
        if (fo !== up) taper(E, E.lerp(a[0], a[1], .08), a[1], 1.75 * bulk, 1.4 * bulk, dk(fo));   // găng tay / ống tay khác màu
        blob(E, E.lerp(a[0], a[1], 1.05), 1.15 * bulk, dk(L.glove || L.skin));
      };
      const leg = (l, back) => {
        const dk = c => back ? shade(c, -.3) : c, th = L.leg || L.body, sh = L.shin || th;
        limb(E, B.hip, l[0], l[1], 3.6 * bulk, 2.3 * bulk, 1.75 * bulk, dk(th), 1.1);
        if (sh !== th) taper(E, E.lerp(l[0], l[1], .05), l[1], 2.3 * bulk, 1.75 * bulk, dk(sh));
        boot(E, l[0], l[1], f, dk(L.boot || sh));
      };
      arm(B.arms[1], true); leg(B.legs[1], true);
      torso(E, B, L, 5.2 * bulk, 2.9 * bulk);
      leg(B.legs[0], false);
      if (L.chest) { ctx.save(); L.chest(E, m, B); ctx.restore(); }
      // cổ + đầu (khung đầu HR thu nhỏ về bán kính thật)
      taper(E, B.neck, E.add(B.neck, E.mul(B.up, 2.2)), 2.3 * bulk, 2.1 * bulk, L.skin);
      ctx.save();
      const s = B.R / HR, H = { ...B, R: HR };
      ctx.translate(B.head.x, B.head.y); ctx.scale(s, s); ctx.translate(-B.head.x, -B.head.y);
      headBall(E, H, L.mask || L.skin, true, !L.mask || L.mask === L.skin);
      if (L.face) { ctx.save(); L.face(E, m, H); ctx.restore(); }
      else { bigEyes(E, m, H, L.iris); if (!B.dead) { mouth(E, H, L.mouth); blush(E, H); } }
      if (L.top) { ctx.save(); L.top(E, m, H); ctx.restore(); }
      ctx.restore();
      arm(B.arms[0], false);
      if (L.front && !B.dead) { ctx.save(); L.front(E, m, B); ctx.restore(); }
      OL = OUT;
    };
  }
  const handAt = (E, B, rot = 0) => { const h = B.arms[0][1]; E.ctx.translate(h.x, h.y); if (rot) E.ctx.rotate(rot); };
  function star5(ctx, x, y, r, col) {
    ctx.fillStyle = col; ctx.beginPath();
    for (let k = 0; k < 10; k++) { const a = -PI / 2 + k * PI / 5, rr = k % 2 ? r * .45 : r; ctx.lineTo(x + Math.cos(a) * rr, y + Math.sin(a) * rr); }
    ctx.closePath(); ctx.fill();
  }
  function shieldDisc(E, r) {
    const { ctx } = E;
    [['#b91c1c', r], ['#f1f5f9', r * .78], ['#b91c1c', r * .56], ['#1d4ed8', r * .36]].forEach(([c, rr]) => {
      ctx.fillStyle = c; ctx.beginPath(); ctx.arc(0, 0, rr, 0, TAU); ctx.fill();
    });
    ctx.strokeStyle = OUT; ctx.lineWidth = .6; ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU); ctx.stroke();
    star5(ctx, 0, 0, r * .32, '#f8fafc');
    ctx.fillStyle = 'rgba(255,255,255,.25)'; ctx.beginPath(); ctx.ellipse(-r * .3, -r * .35, r * .35, r * .18, -.6, 0, TAU); ctx.fill();
  }
  function hammerShape(E, s = 1) {
    const { ctx } = E;
    ctx.fillStyle = '#7c2d12'; ctx.strokeStyle = OUT; ctx.lineWidth = .5;
    ctx.fillRect(-1 * s, -1 * s, 9 * s, 2 * s); ctx.strokeRect(-1 * s, -1 * s, 9 * s, 2 * s);
    ctx.fillStyle = '#d6d3d1'; ctx.fillRect(-2.6 * s, -1.4 * s, 1.8 * s, 2.8 * s);
    const g = ctx.createLinearGradient(7 * s, -5 * s, 13 * s, 5 * s); g.addColorStop(0, '#e2e8f0'); g.addColorStop(1, '#64748b');
    ctx.fillStyle = g; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(7 * s, -5 * s, 6 * s, 10 * s, 1.2 * s) : ctx.rect(7 * s, -5 * s, 6 * s, 10 * s); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = 'rgba(15,23,42,.35)'; ctx.beginPath(); ctx.arc(10 * s, 0, 1.6 * s, 0, TAU); ctx.stroke();
  }
  const glow = (ctx, col, b) => { ctx.shadowColor = col; ctx.shadowBlur = b; };

  // ================= ĐẠN RIÊNG =================
  const SHIELD = {   // khiên Captain America: nảy qua tối đa 2 người rồi bay về tay
    rad: 13, spin: 18, life: 4,
    step(q, E) {
      const o = q.owner;
      if (!o.alive || o.state !== 'out') return false;
      if (q.t > 1.3) q.back = true;
      if (q.back) {
        const d = E.sub(E.hand(o), q.p), l = E.len(d);
        if (l < 16) return false;
        q.v = E.lerp(q.v, E.mul(d, 640 / (l || 1)), Math.min(1, E.DT * 6));
      }
      return true;
    },
    hit(q, m, E) {
      E.hurt(m, q.dmg, q.p, 260); E.text(E.center(m), 'CLANG!', [148, 163, 184]); q.dmg *= .8;
      const next = !q.back && q.bounces-- > 0 && E.nearest({ p: q.p }, E.enemies(q.owner).filter(o => !q.hitSet.has(o) && E.dist(o.p, q.p) < 260));
      if (next) q.v = E.mul(dirTo(E, q.p, E.center(next)), 640); else q.back = true;
    },
    land(q, pl, r, E) { q.v.y = -Math.abs(q.v.y) * .8; if (pl.el) E.bump(pl.el); },
    end(q) { q.owner.itemOut = false; },
    draw(q, E) { E.ctx.rotate(q.rot || 0); E.ctx.scale(1, .6); shieldDisc(E, 7.5); },
  };
  const WEB = {   // tơ nhện: dính người trúng 1,8 giây
    rad: 12, life: 1.4,
    hit(q, m, E) { E.hurt(m, 4, q.p, 60, { web: 1.8 }); q.dead = true; E.burst(q.p, [241, 245, 249], 8, 60); },
    land(q, pl, r, E) { q.dead = true; E.burst(q.p, [241, 245, 249], 5, 40); },
    draw(q, E) {
      const { ctx, stroke, v } = E;
      ctx.strokeStyle = 'rgba(241,245,249,.95)'; ctx.lineWidth = .7;
      for (let k = 0; k < 4; k++) { const a = k * PI / 4; stroke(v(Math.cos(a) * -5, Math.sin(a) * -5), v(Math.cos(a) * 5, Math.sin(a) * 5)); }
      for (const r of [2, 3.8]) { ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU); ctx.stroke(); }
    },
  };

  // ================= NHÂN VẬT =================
  const SKIN = '#f6cfb0';
  window.ppcHeroDefs = [
    // ---------------- IRON MAN ----------------
    {
      id: 'ironman', name: 'Iron Man', pick: true, col: [220, 38, 38], size: 1.5, hp: 110, fly: true, range: 250,
      quotes: ['Ta là Iron Man.', 'J.A.R.V.I.S, khởi động!'],
      render: chibi({
        skin: '#b91c1c', mask: '#c81e1e', body: '#c81e1e', arm: '#c81e1e', fore: '#eab308', leg: '#c81e1e', shin: '#eab308', boot: '#b91c1c', glove: '#eab308',
        chest(E, m, B) {
          const { ctx } = E, c = E.lerp(B.sh, B.hip, .3);
          ctx.fillStyle = '#eab308'; ctx.strokeStyle = OUT; ctx.lineWidth = .5;
          ctx.beginPath(); ctx.moveTo(c.x - 2.4, c.y + 2); ctx.lineTo(c.x + 2.4, c.y + 2); ctx.lineTo(c.x + 1.6, c.y + 6.5); ctx.lineTo(c.x - 1.6, c.y + 6.5); ctx.closePath(); ctx.fill(); ctx.stroke();
          glow(ctx, '#38bdf8', 10); ctx.fillStyle = '#e0f2fe'; ctx.beginPath(); ctx.arc(c.x, c.y, 1.7, 0, TAU); ctx.fill();
          ctx.shadowBlur = 0; ctx.strokeStyle = '#7dd3fc'; ctx.lineWidth = .4; ctx.beginPath(); ctx.arc(c.x, c.y, 1.7, 0, TAU); ctx.stroke();
        },
        face(E, m, B) {   // mặt nạ vàng + mắt phát sáng
          const { ctx } = E, { head: h, R, f } = B;
          ctx.fillStyle = '#facc15'; ctx.strokeStyle = OUT; ctx.lineWidth = .6;
          ctx.beginPath(); ctx.moveTo(h.x - f * R * .15, h.y - R * .45); ctx.lineTo(h.x + f * R * .92, h.y - R * .4);
          ctx.quadraticCurveTo(h.x + f * R * 1.02, h.y + R * .5, h.x + f * R * .55, h.y + R * .92);
          ctx.lineTo(h.x - f * R * .05, h.y + R * .85); ctx.closePath(); ctx.fill(); ctx.stroke();
          if (!B.dead) {
            glow(ctx, '#38bdf8', 6); ctx.fillStyle = '#e0f2fe';
            for (const ox of [.12, .6]) ctx.fillRect(h.x + f * R * ox - 1.1, h.y - .2, 2.2, .8);
            ctx.shadowBlur = 0;
          }
          ctx.strokeStyle = 'rgba(120,53,15,.6)'; ctx.lineWidth = .4; E.stroke(E.v(h.x + f * R * .2, h.y + R * .6), E.v(h.x + f * R * .65, h.y + R * .6));
        },
        front(E, m, B) {   // lửa phản lực khi bay, tay sáng khi bắn
          const { ctx } = E;
          if (m.flying) for (const p of [B.legs[0][1], B.legs[1][1], B.arms[1][1]]) {
            const L = 5 + Math.random() * 5;
            const g = ctx.createLinearGradient(p.x, p.y, p.x, p.y + L); g.addColorStop(0, 'rgba(224,242,254,.95)'); g.addColorStop(.4, 'rgba(56,189,248,.8)'); g.addColorStop(1, 'rgba(251,146,60,0)');
            ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(p.x - 1.6, p.y); ctx.lineTo(p.x, p.y + L); ctx.lineTo(p.x + 1.6, p.y); ctx.fill();
          }
          if (m.atk > 0) { const h = B.arms[0][1]; glow(ctx, '#38bdf8', 12); ctx.fillStyle = '#e0f2fe'; ctx.beginPath(); ctx.arc(h.x, h.y, 1.6, 0, TAU); ctx.fill(); }
        },
      }),
      skills: [
        { id: 'repulsor', range: 320, dy: 320, cd: .8, use(m, t, E) {
          const a = E.hand(m), miss = Math.random() < .2, b = miss ? E.add(E.center(t), E.v(E.rnd(-25, 25), -20)) : E.center(t);
          E.ray({ a, b, col: [125, 211, 252], life: .18, w: 2.6 });
          if (!miss) E.hurt(t, 9, a, 220);
        } },
        { id: 'missiles', range: 460, min: 110, dy: 400, cd: 6, shout: 'Tên lửa mini!', use(m, t, E) {
          for (let k = 0; k < 3; k++) setTimeout(() => {
            if (!m.alive) return;
            E.proj({ kind: 'rocket', w: { boom: 34 }, p: E.hand(m), v: E.polar(-PI / 2 + E.rnd(-.7, .7), 260), owner: m, dmg: 11, g: 0 });
          }, k * 140);
        } },
        { id: 'unibeam', range: 380, dy: 90, cd: 9, prio: 2, shout: 'Unibeam!', use(m, t, E) {
          const a = E.add(m.p, E.v(0, -19 * (m.size || 1))), b = E.add(a, E.mul(dirTo(E, a, E.center(t)), 600));
          E.ray({ a, b, col: [224, 242, 254], life: .45, w: 7 });
          for (const o of E.enemies(m)) {   // trúng mọi người nằm trên đường tia
            const c = E.center(o), ab = E.sub(b, a), k = E.clamp(((c.x - a.x) * ab.x + (c.y - a.y) * ab.y) / (ab.x * ab.x + ab.y * ab.y), 0, 1);
            if (E.dist(c, E.add(a, E.mul(ab, k))) < 16) E.hurt(o, 24, a, 380);
          }
        } },
        { id: 'punch', range: 26, dy: 28, cd: .6, use(m, t, E) { E.melee(m, 26, 8, 240); } },
      ],
    },
    // ---------------- CAPTAIN AMERICA ----------------
    {
      id: 'cap', name: 'Captain', pick: true, col: [37, 99, 235], size: 1.5, hp: 120, range: 34,
      quotes: ['Avengers, tập hợp!', 'Tôi có thể làm việc này cả ngày.'],
      block(m, from) { return m.itemOut || Math.sign(from.x - m.p.x) !== m.face ? 1 : .35; },   // khiên chặn đòn phía trước
      render: chibi({
        skin: SKIN, mask: SKIN, body: '#1d4ed8', arm: '#1d4ed8', leg: '#1e3a8a', boot: '#b91c1c', glove: '#b91c1c', iris: '#2563eb',
        chest(E, m, B) {
          const { ctx } = E, c = E.lerp(B.sh, B.hip, .3), w = E.lerp(B.sh, B.hip, .78);
          star5(ctx, c.x + B.f * .5, c.y + .6, 2.4, '#f8fafc');
          for (let k = 0; k < 3; k++) { ctx.fillStyle = k % 2 ? '#f8fafc' : '#dc2626'; ctx.fillRect(w.x - 3.4, w.y - 2 + k * 1.1, 6.8, 1.1); }
          ctx.fillStyle = '#92400e'; ctx.fillRect(B.hip.x - 3.8, B.hip.y - 1.2, 7.6, 1.3);
        },
        top(E, m, B) {   // mũ trùm xanh: chữ A trắng + cánh nhỏ
          const { ctx } = E, { head: h, R, f } = B;
          ctx.fillStyle = '#1d4ed8'; ctx.strokeStyle = OUT; ctx.lineWidth = .7;
          ctx.beginPath(); ctx.arc(h.x, h.y, R + .3, PI * .98, PI * 2.02); ctx.lineTo(h.x + f * R * .95, h.y - R * .05);
          ctx.quadraticCurveTo(h.x + f * R * .3, h.y - R * .2, h.x - f * R * .2, h.y + R * .1); ctx.lineTo(h.x - f * R, h.y + R * .25); ctx.closePath(); ctx.fill(); ctx.stroke();
          ctx.fillStyle = '#f8fafc'; ctx.font = `800 ${R * .75}px system-ui`; ctx.textAlign = 'center'; ctx.fillText('A', h.x + f * R * .3, h.y - R * .32);
          ctx.fillStyle = '#f8fafc'; ctx.beginPath(); ctx.moveTo(h.x - f * R * .35, h.y - R * .45); ctx.lineTo(h.x - f * R * .95, h.y - R * .75); ctx.lineTo(h.x - f * R * .6, h.y - R * .25); ctx.fill();
        },
        front(E, m, B) {   // khiên tròn trên tay
          if (m.itemOut) return;
          handAt(E, B); E.ctx.translate(B.f * 2.2, -.5); E.ctx.scale(.6, 1); shieldDisc(E, 6.2);
        },
      }),
      skills: [
        { id: 'throw', range: 340, min: 60, dy: 220, cd: 3.5, shout: 'Bắt lấy khiên!', when: m => !m.itemOut, use(m, t, E) {
          m.itemOut = true;
          E.proj({ custom: SHIELD, p: E.hand(m), v: E.mul(dirTo(E, E.hand(m), E.center(t)), 640), owner: m, dmg: 14, bounces: 2 });
        } },
        { id: 'bash', range: 28, dy: 28, cd: .7, use(m, t, E) { E.melee(m, 28, m.itemOut ? 7 : 11, m.itemOut ? 200 : 320); } },
        { id: 'leap', range: 170, min: 60, dy: 120, cd: 5, when: m => Boolean(m.ground), use(m, t, E) {
          if (!E.jumpTo(m, t.p)) return;
          m.onLand = mm => { E.dust(mm.p, 8); E.melee(mm, 32, 12, 320, {}, 0); };
        } },
      ],
    },
    // ---------------- HULK ----------------
    {
      id: 'hulk', name: 'Hulk', pick: true, col: [34, 197, 94], size: 1.9, hp: 170, speed: .95, range: 36, grab: true,
      quotes: ['HULK ĐẬP!', 'Grrrr…'],
      render: chibi({
        skin: '#22c55e', body: '#16a34a', arm: '#22c55e', leg: '#6b21a8', shin: '#22c55e', boot: '#16a34a', glove: '#16a34a', bulk: 1.35, iris: '#14532d',
        chest(E, m, B) {   // cơ ngực + bụng
          const { ctx } = E, c = E.lerp(B.sh, B.hip, .32);
          ctx.strokeStyle = 'rgba(20,83,45,.6)'; ctx.lineWidth = .5;
          ctx.beginPath(); ctx.arc(c.x - 1.6, c.y, 1.8, .1 * PI, .9 * PI); ctx.stroke(); ctx.beginPath(); ctx.arc(c.x + 1.6, c.y, 1.8, .1 * PI, .9 * PI); ctx.stroke();
          const a = E.lerp(B.sh, B.hip, .62); for (const dy of [0, 1.6]) E.stroke(E.v(a.x - 1.4, a.y + dy), E.v(a.x + 1.4, a.y + dy));
          ctx.fillStyle = '#6b21a8'; ctx.fillRect(B.hip.x - 4.8, B.hip.y - 1.4, 9.6, 2.6);   // quần tím rách
          ctx.fillStyle = '#16a34a'; for (const x of [-3, 0, 3]) { ctx.beginPath(); ctx.moveTo(B.hip.x + x - 1, B.hip.y + 1.2); ctx.lineTo(B.hip.x + x, B.hip.y - .2); ctx.lineTo(B.hip.x + x + 1, B.hip.y + 1.2); ctx.fill(); }
        },
        face(E, m, B) {
          bigEyes(E, m, B, '#14532d', .85);
          const { ctx } = E, { head: h, R, f } = B;   // mày nhíu + miệng gầm
          ctx.strokeStyle = '#052e16'; ctx.lineWidth = .9;
          E.stroke(E.v(h.x - f * R * .2, h.y - R * .32), E.v(h.x + f * R * .35, h.y - R * .1)); E.stroke(E.v(h.x + f * R * .4, h.y - R * .12), E.v(h.x + f * R * .85, h.y - R * .32));
          if (!B.dead) mouth(E, B, m.atk > 0 || wasAngry(m) ? 'roar' : 'angry');
        },
        top(E, m, B) { hairCap(E, B, '#111827', { spikes: 6, low: .15 }); },
      }),
      skills: [
        { id: 'punch', range: 38, dy: 40, cd: .9, swing: 'arc', use(m, t, E) { E.melee(m, 38, 18, 480); } },
        { id: 'smash', range: 280, min: 70, dy: 160, cd: 5, prio: 1.5, shout: 'HULK ĐẬP!', when: m => Boolean(m.ground), use(m, t, E) {
          if (!E.jumpTo(m, t.p)) return;
          m.onLand = mm => {   // đập đất: sóng xung kích
            E.part({ ring: true, p: mm.p, life: .45, R: 90, col: [34, 197, 94] }); E.dust(mm.p, 16);
            if (mm.ground && mm.ground.el) E.bump(mm.ground.el);
            for (const o of E.enemies(mm)) {
              const d = E.dist(o.p, mm.p);
              if (d < 95 && Math.abs(o.p.y - mm.p.y) < 45) E.hurt(o, 20 * (1 - d / 140), mm.p, 430);
            }
          };
        } },
        { id: 'clap', range: 120, dy: 40, cd: 7, shout: 'BỐP!', use(m, t, E) {
          E.part({ ring: true, p: E.hand(m), life: .35, R: 110, col: [226, 232, 240] });
          for (const o of E.enemies(m)) if (E.dist(o.p, m.p) < 115 && Math.abs(o.p.y - m.p.y) < 35) E.hurt(o, 9, m.p, 540);
        } },
      ],
    },
    // ---------------- SPIDER-MAN ----------------
    {
      id: 'spidey', name: 'Spider-Man', pick: true, col: [220, 38, 38], size: 1.4, hp: 100, speed: 1.2,
      range: 150, swingy: .3, rope: 'rgba(241,245,249,.95)',
      quotes: ['Người Nhện thân thiện đây!', 'Thwip!'],
      render: chibi({
        skin: '#dc2626', mask: '#dc2626', body: '#dc2626', arm: '#dc2626', fore: '#1d4ed8', leg: '#1d4ed8', boot: '#dc2626', glove: '#dc2626',
        chest(E, m, B) {
          const { ctx } = E, c = E.lerp(B.sh, B.hip, .35);
          ctx.fillStyle = '#111827'; ctx.beginPath(); ctx.ellipse(c.x, c.y, .9, 1.4, 0, 0, TAU); ctx.fill();
          ctx.strokeStyle = '#111827'; ctx.lineWidth = .35;
          for (const s of [-1, 1]) for (const a of [-.6, 0, .6]) E.stroke(c, E.v(c.x + s * 2.6, c.y + a * 2));
          ctx.strokeStyle = 'rgba(17,24,39,.45)'; E.stroke(B.sh, B.hip);
          ctx.fillStyle = '#1d4ed8'; ctx.fillRect(B.hip.x - 3.6, B.hip.y - 1.6, 7.2, 2.2);
        },
        face(E, m, B) {   // tơ trên mặt nạ + 2 mắt kính trắng to
          const { ctx } = E, { head: h, R, f } = B, c = { x: h.x + f * R * .3, y: h.y };
          ctx.save(); ctx.beginPath(); ctx.arc(h.x, h.y, R - .3, 0, TAU); ctx.clip();   // lưới tơ chỉ trong mặt nạ
          ctx.strokeStyle = 'rgba(17,24,39,.5)'; ctx.lineWidth = .35;
          for (let k = 0; k < 8; k++) { const a = k * PI / 4; E.stroke(c, E.v(c.x + Math.cos(a) * R * 1.6, c.y + Math.sin(a) * R * 1.6)); }
          for (const r of [R * .45, R * .85, R * 1.25]) { ctx.beginPath(); ctx.arc(c.x, c.y, r, 0, TAU); ctx.stroke(); }
          ctx.restore();
          ctx.fillStyle = '#f8fafc'; ctx.strokeStyle = OUT; ctx.lineWidth = .8;
          for (const [ox, s] of [[-.05, .85], [.58, 1]]) {
            const e = { x: h.x + f * R * ox, y: h.y - R * .05 };
            ctx.beginPath(); ctx.ellipse(e.x, e.y, 1.7 * s, 2.5 * s, f * (ox < .2 ? .5 : -.5), 0, TAU); ctx.fill(); ctx.stroke();
          }
        },
      }),
      think(m, t, E) {   // bắn tơ kéo mình tới gần mục tiêu
        if (Math.random() < .15 && E.dist(m.p, t.p) > 220 && m.ground) {
          E.grapple(m, E.v(t.p.x, Math.max(E.topEdge() + 50, t.p.y - 70))); E.say(m, 'Thwip!', .8); return true;
        }
        return false;
      },
      idle(m, E) { return E.trySwing(m); },
      skills: [
        { id: 'web', range: 300, dy: 260, cd: 3, prio: 1.4, use(m, t, E) {
          E.proj({ custom: WEB, p: E.hand(m), v: E.mul(dirTo(E, E.hand(m), E.center(t)), 560), owner: m, dmg: 4 });
        } },
        { id: 'yank', range: 240, min: 60, dy: 200, cd: 5, shout: 'Lại đây nào!', use(m, t, E) {
          E.ray({ a: E.hand(m), b: E.center(t), col: [241, 245, 249], life: .25, w: 1.2 });
          t.ground = null; t.rope = null; t.flying = false;
          t.vel = E.add(E.mul(dirTo(E, t.p, m.p), 420), E.v(0, -220)); E.hurt(t, 3, m.p, 0);
        } },
        { id: 'punch', range: 26, dy: 28, cd: .4, use(m, t, E) { E.melee(m, 26, 7, 210); } },
      ],
    },
    // ---------------- SUPERMAN ----------------
    {
      id: 'superman', name: 'Superman', col: [59, 130, 246], size: 1.55, hp: 150, fly: true, range: 200,
      quotes: ['Đây là việc của Superman!', 'Lên nào!'],
      render: chibi({
        skin: SKIN, body: '#1d4ed8', arm: '#1d4ed8', leg: '#1d4ed8', boot: '#b91c1c', glove: '#1d4ed8', iris: '#2563eb',
        cape: '#dc2626', capeLen: 20,
        chest(E, m, B) {
          const { ctx } = E, c = E.lerp(B.sh, B.hip, .33);
          ctx.fillStyle = '#facc15'; ctx.strokeStyle = '#b91c1c'; ctx.lineWidth = .7;   // huy hiệu chữ S
          ctx.beginPath(); ctx.moveTo(c.x - 3, c.y - 1.8); ctx.lineTo(c.x + 3, c.y - 1.8); ctx.lineTo(c.x + 3.6, c.y - .6); ctx.lineTo(c.x, c.y + 3.2); ctx.lineTo(c.x - 3.6, c.y - .6); ctx.closePath(); ctx.fill(); ctx.stroke();
          ctx.fillStyle = '#b91c1c'; ctx.font = '900 4px system-ui'; ctx.textAlign = 'center'; ctx.fillText('S', c.x, c.y + 1.2);
          ctx.fillStyle = '#facc15'; ctx.fillRect(B.hip.x - 3.8, B.hip.y - 1.4, 7.6, 1.3);
          ctx.fillStyle = '#b91c1c'; ctx.fillRect(B.hip.x - 3.8, B.hip.y - .1, 7.6, 1.8);
        },
        top(E, m, B) {
          hairCap(E, B, '#0f172a', { spikes: 4, low: .2 });
          const { ctx } = E, { head: h, R, f } = B;   // lọn tóc chữ S trước trán
          ctx.strokeStyle = '#0f172a'; ctx.lineWidth = .8; ctx.beginPath(); ctx.arc(h.x + f * R * .35, h.y - R * .45, 1.1, -PI * .2, PI * 1.1); ctx.stroke();
          if (m.lastHeat > E.time) { glow(ctx, '#ef4444', 8); ctx.fillStyle = '#fecaca'; for (const ox of [.05, .52]) { ctx.beginPath(); ctx.arc(h.x + f * R * ox, h.y + R * .14, 1.2, 0, TAU); ctx.fill(); } }
        },
      }),
      skills: [
        { id: 'heat', range: 360, dy: 300, cd: 2.2, shout: 'Mắt nhiệt!', use(m, t, E) { heatBeam(E, m, t, 3, 7, [239, 68, 68]); } },
        { id: 'breath', range: 140, dy: 60, cd: 6, shout: 'Hơi thở băng!', use(m, t, E) {
          for (let k = 0; k < 6; k++) setTimeout(() => { if (m.alive && t.alive) E.shoot(m, t, 'ice', { speed: 380, dmg: 2.5, spread: .25, w: { freeze: 1.3 } }); }, k * 60);
        } },
        { id: 'punch', range: 30, dy: 32, cd: .8, swing: 'stab', use(m, t, E) { E.melee(m, 30, 16, 560); } },
        { id: 'dash', range: 320, min: 120, dy: 200, cd: 5, shout: 'Lao tới!', use(m, t, E) {   // lao thẳng như tên bắn, húc văng
          const d = dirTo(E, m.p, t.p); m.flying = true; m.ground = null; m.vel = E.mul(d, 900);
          setTimeout(() => { if (m.alive) E.melee(m, 36, 18, 600, {}, 0); }, 260);
        } },
      ],
    },
  ];
  // tia từ mắt (Superman / Homelander): bắn n đợt liên tiếp, quét nhẹ quanh mục tiêu
  function heatBeam(E, m, t, n, dmg, col, fx = {}) {
    m.lastHeat = E.time + n * .08 + .25;
    for (let k = 0; k < n; k++) setTimeout(() => {
      if (!m.alive || !t.alive || !E.war()) return;
      const s = m.size || 1, eye = E.v(m.p.x + m.face * 3 * s, m.p.y - 24 * s);
      const b = E.add(E.center(t), E.v(E.rnd(-6, 6), E.rnd(-6, 6)));
      for (const dy of [-.8, .8]) E.ray({ a: E.v(eye.x, eye.y + dy), b, col, life: .12, w: 2.2 });
      E.hurt(t, dmg, eye, 120, fx); E.burst(b, [254, 202, 202], 3, 60);
    }, k * 80);
  }
  function wasAngry(m) { return m.hp < m.maxHp * .5; }

  // ================= ẢNH NHÂN VẬT (static/heroes_img/<id>.png, <id>_L.png = ảnh quay trái) =================
  // Có ảnh thì vẽ bằng ảnh (nhún, nghiêng, lật, lao tới khi đánh, giật lùi khi trúng đòn); chưa có / lỗi tải thì giữ hình vẽ.
  const IMG_H = 36;   // chiều cao ảnh = chiều cao người (đơn vị khung xương, chân ở y=0)
  // thu nhỏ dần từng nửa (ảnh gốc to vẽ thẳng xuống ~50px sẽ bị lấm tấm răng cưa)
  function shrink(img, maxH = 200) {
    let src = img, w = img.naturalWidth, h = img.naturalHeight;
    while (h > maxH * 1.5) {
      w = Math.round(w / 2); h = Math.round(h / 2);
      const c = document.createElement('canvas'); c.width = w; c.height = h;
      const x = c.getContext('2d'); x.imageSmoothingQuality = 'high'; x.drawImage(src, 0, 0, w, h); src = c;
    }
    return src;
  }
  // Cắt ảnh thành rối giấy: thân + 2 tay + 2 chân (mỗi tay/chân 2 đoạn), tay chân xoay theo đúng bộ xương của bản vẽ
  // (stickmen.js tính J.arms / J.legs) nên động tác giống hệt: chạy, nhảy, đấm, cầm súng, đu dây...
  // Mỗi ảnh cần khai mốc (tỉ lệ 0..1 theo khung ảnh đã cắt sát viền): root = vai/hông, mid = khuỷu/gối, end = bàn tay/bàn chân,
  // up / lo = đa giác bao đoạn trên / đoạn dưới, side = -1 bên trái ảnh / 1 bên phải ảnh, cut = dòng thân che đùi (dưới dòng này chân tách khỏi thân).
  // Ảnh không khai mốc thì chỉ nhún / nghiêng / lật cả tấm.
  const RIG = {
    ironman: { cut: .52, limbs: [
      { kind: 'arm', side: -1, root: [.22, .19], mid: [.12, .31], end: [.07, .40],
        up: [[.10, .17], [.29, .18], [.27, .28], [.19, .33], [.06, .31], [.07, .22]], lo: [[.05, .29], [.19, .31], [.21, .38], [.19, .44], [0, .44], [0, .33]] },
      { kind: 'arm', side: 1, root: [.78, .19], mid: [.86, .30], end: [.92, .44],
        up: [[.70, .17], [.88, .16], [.93, .27], [.89, .32], [.76, .31], [.72, .22]], lo: [[.80, .29], [.93, .26], [1, .38], [1, .49], [.86, .49], [.82, .38]] },
      { kind: 'leg', side: -1, root: [.37, .50], mid: [.35, .67], end: [.36, .97],
        up: [[.20, .47], [.495, .47], [.49, .66], [.46, .70], [.23, .70], [.21, .60]], lo: [[.23, .67], [.48, .67], [.47, 1], [.25, 1]] },
      { kind: 'leg', side: 1, root: [.62, .50], mid: [.62, .66], end: [.62, .97],
        up: [[.495, .47], [.77, .47], [.75, .66], [.71, .69], [.53, .69], [.50, .60]], lo: [[.51, .65], [.73, .65], [.74, 1], [.50, 1]] },
    ] },
  };
  function rig(pic, R) {
    const w = pic.width, h = pic.height;
    const canvas = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
    const path = (g, poly) => { g.beginPath(); poly.forEach(([x, y], i) => i ? g.lineTo(x * w, y * h) : g.moveTo(x * w, y * h)); g.closePath(); };
    const cutOut = poly => { const c = canvas(), g = c.getContext('2d'); path(g, poly); g.clip(); g.drawImage(pic, 0, 0); return c; };
    // thân = ảnh bỏ 2 tay; chân chỉ bỏ phần dưới dòng cut (mờ dần) để thân che kín gốc đùi
    const body = canvas(), g = body.getContext('2d'); g.drawImage(pic, 0, 0);
    g.globalCompositeOperation = 'destination-out';
    for (const L of R.limbs) if (L.kind === 'arm') { path(g, L.up); g.fill(); path(g, L.lo); g.fill(); }
    const mask = canvas(), mg = mask.getContext('2d');
    for (const L of R.limbs) if (L.kind === 'leg') { path(mg, L.up); mg.fill(); path(mg, L.lo); mg.fill(); }
    mg.globalCompositeOperation = 'destination-in';
    const gr = mg.createLinearGradient(0, (R.cut - .03) * h, 0, R.cut * h); gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(1, '#000');
    mg.fillStyle = gr; mg.fillRect(0, 0, w, h);
    g.drawImage(mask, 0, 0);
    return { body, limbs: R.limbs.map(L => ({ ...L, upC: cutOut(L.up), loC: cutOut(L.lo) })) };
  }
  const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
  function spriteRender(img, left, fallback, R) {
    let pic = null, parts = null;
    const ready = () => { pic = shrink(img); if (R) try { parts = rig(pic, R); } catch (e) { parts = null; } };
    img.onload = ready;
    if (img.complete && img.naturalWidth) ready();
    return (m, J, E) => {
      if (!pic) return fallback && fallback(m, J, E);
      const { ctx } = E, t = E.time, f = J.f, H = IMG_H, W = H * pic.width / pic.height;
      let y = 0, x = 0, rot = J.lean * .6, sx = 1, sy = 1;
      if (!J.dead) {
        if (J.run) { y -= Math.abs(Math.sin(m.anim || 0)) * 1.6; rot += Math.sin((m.anim || 0) * 2) * .05; }
        else if (!J.air) sy += Math.sin(t * 2.4 + m.i) * .012;   // thở
        if (J.air) rot += E.clamp((m.vel.x || 0) / 900, -.3, .3) + (m.flying ? f * .12 : 0);
        const sq = (m.squash || 0) / .16;
        if (sq > 0) { sx += sq * .1; sy -= sq * .12; }
        else if (J.air && m.vel.y < -150) { sx -= .05; sy += .06; }
        if (!parts && m.atk > 0) { const k = Math.sin((1 - m.atk / .25) * PI); x += f * k * 3; rot += f * k * .18; }   // ảnh liền: lao người tới thay cho vung tay
        if (m.hurt > 0) { x -= f * 1.5; rot -= f * .15; }
      }
      const mir = (left ? -f : f) < 0;   // khung ảnh đang bị lật -> đổi góc của bộ xương sang hệ tọa độ ảnh
      ctx.save();
      ctx.translate(x, y); ctx.rotate(rot); ctx.scale(sx * (mir ? -1 : 1), sy);
      if (m.hurt > 0 && !J.dead) ctx.filter = 'brightness(1.6) saturate(.6)';   // nháy sáng khi trúng đòn
      ctx.imageSmoothingQuality = 'high';
      if (!parts) ctx.drawImage(pic, -W / 2, -H, W, H);
      else {
        const P = p => ({ x: -W / 2 + p[0] * W, y: -H + p[1] * H });
        const dirOf = (a, b) => Math.atan2(b[1] - a[1], (b[0] - a[0]) * W / H);
        const toImg = (a, b) => { const g = Math.atan2(b.y - a.y, b.x - a.x); return mir ? PI - g : g; };
        const front = left ? -1 : 1;   // bên tay/chân hướng về phía trước trong ảnh = tay/chân trước (s=0) của bộ xương
        const segOf = L => { const s = L.side === front ? 0 : 1; return L.kind === 'arm' ? [J.sh, ...J.arms[s]] : [J.hip, ...J.legs[s]]; };
        // tay giơ lên vắt chéo về phía đầu (bay, ôm, đu dây) thì vẽ sau lưng, khỏi che mặt
        const behind = L => { const [b, e] = segOf(L), a = toImg(b, e); return Math.sin(a) < -.3 && Math.cos(a) * L.side < 0; };
        const draw = L => {
          const [base, ...seg] = segOf(L);
          const dU = wrap(toImg(base, seg[0]) - dirOf(L.root, L.mid)), dL = wrap(toImg(seg[0], seg[1]) - dirOf(L.mid, L.end));
          const r = P(L.root), k = P(L.mid);
          ctx.save();
          ctx.translate(r.x, r.y); ctx.rotate(dU); ctx.translate(-r.x, -r.y);
          ctx.save(); ctx.translate(k.x, k.y); ctx.rotate(wrap(dL - dU)); ctx.translate(-k.x, -k.y);
          ctx.drawImage(L.loC, -W / 2, -H, W, H); ctx.restore();
          ctx.drawImage(L.upC, -W / 2, -H, W, H);
          ctx.restore();
        };
        const order = kind => parts.limbs.filter(L => L.kind === kind).sort((a, b) => (a.side === front) - (b.side === front));   // sau trước, trước sau
        const arms = order('arm');
        arms.filter(behind).forEach(draw);
        order('leg').forEach(draw);
        ctx.drawImage(parts.body, -W / 2, -H, W, H);
        arms.filter(L => !behind(L)).forEach(draw);
      }
      ctx.restore();
    };
  }
  // ================= SPRITE GAME (static/heroes_img/sprites/<id>.png: các khung xếp ngang 1 hàng, quay phải) =================
  // Khung: [x, rộng, cao, ax, ay] – (ax, ay) = điểm giữa 2 bàn chân trong khung, đặt đúng vào chân nhân vật (y = 0).
  // flip: động tác có khung gốc quay trái (vd 'dash' của MvC2 là lùi) -> lật lại cho cùng hướng.
  // Chọn khung theo trạng thái: đứng, đi, bay ngang, bay lên, nhảy, đấm, bắn, trúng đòn, ngã. Chưa tải xong ảnh -> giữ hình vẽ.
  const SPRITES = {
    ironman: { v: 2, bodyH: 102, shoot: ['repulsor', 'missiles', 'unibeam'], flip: ['dash'], anims: { idle: [[0,102,103,50.5,102], [104,102,103,50.5,102], [208,102,101,50.5,100], [312,102,100,50.5,99], [416,103,98,51,97], [521,104,98,51.5,97]], walk: [[627,96,116,47.5,115], [725,93,114,46,113], [820,76,113,37.5,112], [898,53,113,26,112], [953,64,113,31.5,112], [1019,76,112,37.5,111], [1097,88,115,43.5,114], [1187,78,116,38.5,115], [1267,75,117,37,116], [1344,54,118,26.5,117], [1400,53,118,26,117], [1455,84,117,41.5,116]], dash: [[1541,149,84,91.5,83], [1692,217,84,94.5,83], [1911,154,84,91.5,83], [2067,223,86,131.5,83], [2292,140,84,90.5,83], [2434,218,88,112,83], [2654,174,84,118.5,83]], up: [[3063,62,174,33.5,160], [3289,63,151,29.5,139], [3354,63,162,29.5,137], [3419,63,138,29.5,137]], jump: [[3484,200,205,64.5,119], [3686,200,215,65.5,119], [4141,127,135,36.5,122], [4270,122,121,32,120]], punch: [[4612,127,89,39,88], [4741,192,88,64.5,87], [4935,187,90,63,89]], shoot: [[5124,88,109,32,108], [5214,123,105,60.5,104], [5339,122,106,60.5,105], [5463,112,100,55.5,99], [5577,88,107,32,106], [5667,123,106,60.5,105], [5792,122,107,60.5,106], [5916,112,105,55.5,104]], hurt: [[6030,101,102,50,101], [6133,129,105,64,104], [6264,100,102,50.5,101], [6366,101,101,50.5,100], [6469,101,106,50,105]], down: [[6572,155,59,52.5,58], [6729,162,57,53.5,56]] } },
  };
  function sheetRender(id, S, fallback) {
    const img = new Image();
    let ok = false;
    img.onload = () => { ok = true; };
    img.src = `/static/heroes_img/sprites/${id}.png?v=${S.v}`;
    const k = IMG_H / S.bodyH;
    const get = name => S.anims[name] || S.anims.idle;   // thiếu động tác -> dùng khung đứng
    const at = (name, u) => { const a = get(name); return a[Math.max(0, Math.min(a.length - 1, Math.floor(u * a.length)))]; };
    const loop = (name, u) => { const a = get(name); return a[Math.floor(Math.abs(u)) % a.length]; };
    return (m, J, E) => {
      if (!ok) return fallback && fallback(m, J, E);
      const { ctx } = E, t = E.time;
      let fr, rot = 0, anim = '';
      const pick = (name, f) => { anim = name; return f(name); };
      if (J.dead) {   // engine xoay người ngã 90°; khung 'down' đã nằm sẵn -> xoay ngược lại
        fr = get('down')[0];
        if (S.anims.down) rot = J.f * Math.min(1, (m.deadT || 0) / .35) * PI / 2;   // không có khung ngã -> để engine xoay khung đứng
      } else if (m.hurt > 0) fr = at('hurt', 1 - m.hurt / .3);
      else if (m.atk > 0) fr = pick(S.shoot.includes(m.lastSkill) ? 'shoot' : 'punch', n => at(n, 1 - m.atk / .25));
      else if (J.air) {
        const vx = Math.abs(m.vel.x || 0), vy = m.vel.y || 0;
        fr = m.flying && vx > 120 && vx > Math.abs(vy) ? pick('dash', n => loop(n, t * 12)) : vy < -60 ? loop('up', t * 10) : loop('jump', t * 8);
      } else if (J.run) fr = loop('walk', (m.anim || 0) / TAU * get('walk').length);
      else fr = loop('idle', t * 6);
      const [x, w, h, ax, ay] = fr;
      ctx.save();
      ctx.rotate(rot);
      ctx.scale(J.f * k * ((S.flip || []).includes(anim) ? -1 : 1), k);   // ảnh gốc quay phải
      if (m.hurt > 0 && !J.dead) ctx.filter = 'brightness(1.6)';   // nháy sáng khi trúng đòn
      ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, x, 0, w, h, -ax, -ay, w, h);
      ctx.restore();
    };
  }
  for (const d of window.ppcHeroDefs) if (SPRITES[d.id]) d.render = sheetRender(d.id, SPRITES[d.id], d.render);

  const IMGS = window.ppcHeroImgs || {};
  for (const d of window.ppcHeroDefs) {
    if (SPRITES[d.id]) continue;   // đã có sprite game
    const key = d.id in IMGS ? d.id : (d.id + '_L') in IMGS ? d.id + '_L' : null;
    if (!key) continue;
    const img = new Image();
    img.src = '/static/heroes_img/' + key + '.png?v=' + IMGS[key];
    d.render = spriteRender(img, key.endsWith('_L'), d.render, RIG[d.id]);
  }
})();
