/* Tab "Số liệu trực Lễ" (/lich-truc/<nhóm>/so-lieu-truc-le) – anh HuyLV 26/11, v2 (dễ hiểu + hiệu ứng). Chỉ XEM.
   Lọc năm / loại lễ / tên NV · phần đầu kể bằng lời + đồng hồ tỷ lệ · so với đợt khác + gợi ý xếp lịch · theo giờ · theo người
   · theo ngày · lịch sử 1 NV · giải thích từ ngữ. */
(() => {
  "use strict";
  const D = JSON.parse(document.getElementById("hl-data").textContent);
  const root = document.getElementById("hl-root");
  const P = D.periods || [];
  const NAMES = D.names || {};
  const ME = (D.me || "").toLowerCase();
  const TH = Number(D.threshold) || 95;
  const WD = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  const WDL = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const KIND = {
    "Tết Nguyên đán": ["🧧", "#c81e1e"], "Tết Dương lịch": ["🎆", "#6d28d9"], "Quốc khánh 2/9": ["⭐", "#b91c1c"],
    "30/4 - 1/5": ["🕊️", "#0f766e"], "Giỗ Tổ Hùng Vương": ["🏯", "#b45309"], "Lễ khác": ["🎉", "#1d4ed8"],
  };
  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nf = new Intl.NumberFormat("vi-VN");
  const nf1 = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 1});

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  };
  const html = (tag, cls, parts) => {         // parts: chuỗi thường + [chữ đậm] -> không dùng innerHTML
    const n = el(tag, cls);
    parts.forEach((p) => n.append(Array.isArray(p) ? el("b", "", p[0]) : document.createTextNode(p)));
    return n;
  };
  const num = (v) => (v === null || v === undefined || v === "" || Number.isNaN(v) ? "–" : nf.format(Math.round(v)));
  const dmy = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
  const dm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  const dow = (iso) => new Date(`${iso}T00:00:00`).getDay();
  const pct = (r) => (r === null || r === undefined ? "–" : `${nf.format(Math.round(r * 10000) / 100)}%`);
  const rateOf = (t) => (t.du + t.cdu ? t.du / (t.du + t.cdu) : null);
  const nameOf = (acc) => NAMES[String(acc).toLowerCase()] || "";
  const kindOf = (p) => KIND[p.kind] || KIND["Lễ khác"];
  const ratePill = (r) => {
    const s = el("span", "hl-rate " + (r === null ? "" : r * 100 >= TH ? "hl-good" : "hl-bad"), pct(r));
    s.title = `Mục tiêu ≥ ${TH}%`;
    return s;
  };
  const range = (p) => {
    const d0 = p.days[0].date, d1 = p.days[p.days.length - 1].date;
    return d0 === d1 ? `${WDL[dow(d0)]} ${dmy(d0)}` : `${dm(d0)} – ${dmy(d1)}`;
  };

  // ---------- hiệu ứng ----------
  const countUp = (node, value, fmt = num) => {
    if (value === null || value === undefined || Number.isNaN(value)) { node.textContent = "–"; return node; }
    if (REDUCED) { node.textContent = fmt(value); return node; }
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      node.textContent = fmt(value * e);
      if (k < 1) requestAnimationFrame(step);
    };
    node.textContent = fmt(0);
    requestAnimationFrame(step);
    return node;
  };
  let io = null;
  const reveal = () => {
    const items = root.querySelectorAll(".hl-rev");
    if (REDUCED || !("IntersectionObserver" in window)) { items.forEach((x) => x.classList.add("in")); return; }
    if (io) io.disconnect();
    io = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), {rootMargin: "0px 0px -40px 0px"});
    items.forEach((x) => io.observe(x));
  };
  const sec = (title, sub) => {
    const s = el("section", "hl-sec hl-rev");
    const h = el("h2", "", title);
    s.append(h);
    if (sub) s.append(el("p", "hl-sub", sub));
    return [s, h];
  };

  // ---------- gộp số liệu ----------
  const dayTot = (r) => {
    const t = {total: 0, cdu: 0, nhay: 0, du: 0};
    Object.values(r.br || {}).forEach((b) => { for (const k in t) t[k] += b[k] || 0; });
    t.rate = rateOf(t);
    t.nghe = (r.nghe || []).length + (r.p2 || []).length;
    t.goi = (r.goi || []).length;
    t.xl = typeof r.xl === "number" ? r.xl : null;
    return t;
  };
  const perTot = (p) => {
    const t = {total: 0, cdu: 0, nhay: 0, du: 0, nghe: 0, goi: 0, xl: 0, xlMissing: 0, days: p.days.length};
    p.days.forEach((r) => {
      const d = dayTot(r);
      ["total", "cdu", "nhay", "du", "nghe", "goi"].forEach((k) => { t[k] += d[k]; });
      if (d.xl !== null) t.xl += d.xl; else t.xlMissing++;
    });
    t.rate = rateOf(t);
    t.perDay = t.total / t.days;
    t.ngheDay = t.nghe / t.days;               // số người Nghe trung bình mỗi ngày
    t.load = t.nghe ? t.total / t.nghe : null;  // cuộc gọi 1 người Nghe phải nhận / ngày
    t.xlPer = t.goi && !t.xlMissing ? t.xl / t.goi : null;
    if (t.xlMissing === t.days) t.xl = null;
    return t;
  };
  const hasPeople = (p) => p.days.some((r) => r.du_by || r.xl_by);
  const people = (p) => {
    const m = {};
    const get = (acc) => {
      const k = String(acc).toLowerCase();
      return m[k] || (m[k] = {acc, key: k, nghe: 0, goi: 0, du: 0, xl: 0, dates: [], duDays: new Set(), xlDays: new Set()});
    };
    let unknownDu = 0;
    p.days.forEach((r) => {
      (r.nghe || []).concat(r.p2 || []).forEach((a) => { const x = get(a); x.nghe++; x.dates.push(r.date); x.duDays.add(r.date); });
      (r.goi || []).forEach((a) => { const x = get(a); x.goi++; x.dates.push(r.date); x.xlDays.add(r.date); });
      Object.entries(r.du_by || {}).forEach(([a, n]) => {
        if (a.startsWith("SML ")) { unknownDu += n; return; }
        const x = get(a); x.du += n; if (n > 0) x.duDays.add(r.date);
      });
      Object.entries(r.xl_by || {}).forEach(([a, n]) => { const x = get(a); x.xl += n || 0; if (n > 0) x.xlDays.add(r.date); });
    });
    // số ngày tính trung bình: ngày được xếp việc đó HOẶC ngày thực tế có làm (vd người Gọi vẫn nghe vài cuộc)
    Object.values(m).forEach((x) => { x.duN = x.duDays.size; x.xlN = x.xlDays.size; });
    return {list: Object.values(m), unknownDu};
  };

  // ---------- trạng thái + lọc ----------
  const years = [...new Set(P.map((p) => p.year))].sort((a, b) => b - a);
  const kinds = [...new Set(P.map((p) => p.kind))].sort();
  const S = {year: "", kind: "", q: "", pid: P[0] ? P[0].id : "", cmp: "auto", day: "all"};
  try {
    const saved = JSON.parse(localStorage.getItem("hl-filter") || "{}");
    if (saved.year && years.includes(Number(saved.year))) S.year = String(saved.year);
    if (saved.kind && kinds.includes(saved.kind)) S.kind = saved.kind;
  } catch (e) { /* trình duyệt chặn lưu – bỏ qua */ }
  const save = () => { try { localStorage.setItem("hl-filter", JSON.stringify({year: S.year, kind: S.kind})); } catch (e) { /* */ } };
  const accsOf = (r) => [].concat(r.nghe || [], r.goi || [], r.p2 || [], Object.keys(r.du_by || {}), Object.keys(r.xl_by || {}));
  const hitQ = (a) => { const q = S.q.toLowerCase(); return a.toLowerCase().includes(q) || nameOf(a).toLowerCase().includes(q); };
  const filtered = () => P.filter((p) => (!S.year || String(p.year) === S.year) && (!S.kind || p.kind === S.kind)
    && (!S.q || p.days.some((r) => accsOf(r).some(hitQ))));
  const byId = (id) => P.find((p) => p.id === id);
  const autoCmp = (p) => (p.kind !== "Lễ khác" && P.find((x) => x.kind === p.kind && x.year === p.year - 1))
    || P.filter((x) => x.kind === p.kind && x.id !== p.id && x.days[0].date < p.days[0].date)[0] || null;
  const cmpOf = (p) => (S.cmp === "none" ? null : S.cmp === "auto" ? autoCmp(p) : byId(S.cmp) || null);
  const pickFirst = () => {
    const list = filtered();
    if (!list.some((p) => p.id === S.pid)) S.pid = list[0] ? list[0].id : "";
    S.day = "all";
  };

  // ---------- thanh lọc ----------
  const renderBar = () => {
    const bar = el("div", "hl-bar");
    const yearSel = el("select"); yearSel.title = "Lọc theo năm";
    yearSel.add(new Option("📅 Mọi năm", ""));
    years.forEach((y) => yearSel.add(new Option(`Năm ${y}`, String(y), false, String(y) === S.year)));
    yearSel.addEventListener("change", () => { S.year = yearSel.value; save(); pickFirst(); render(); });
    const kindSel = el("select"); kindSel.title = "Lọc theo loại lễ";
    kindSel.add(new Option("🎌 Mọi loại lễ", ""));
    kinds.forEach((k) => kindSel.add(new Option(`${(KIND[k] || KIND["Lễ khác"])[0]} ${k}`, k, false, k === S.kind)));
    kindSel.addEventListener("change", () => { S.kind = kindSel.value; save(); pickFirst(); render(); });
    const box = el("label", "search");
    const q = el("input"); q.placeholder = "Tìm tên hoặc acc nhân viên…"; q.value = S.q; q.setAttribute("list", "hl-accs");
    const dl = el("datalist"); dl.id = "hl-accs";
    const accs = new Set();
    P.forEach((p) => p.days.forEach((r) => [].concat(r.nghe || [], r.goi || []).forEach((a) => accs.add(a))));
    [...accs].sort().forEach((a) => dl.append(new Option(nameOf(a) ? `${a} – ${nameOf(a)}` : a, a)));
    let timer;
    q.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { S.q = q.value.trim().split(" – ")[0]; pickFirst(); render(true); }, 300);
    });
    const clr = el("button", "", "×"); clr.type = "button"; clr.title = "Xóa tìm";
    clr.addEventListener("click", () => { S.q = ""; pickFirst(); render(); });
    box.append(el("span", "", "🔎"), q, clr, dl);
    bar.append(yearSel, kindSel, box);
    if (ME) {
      const mine = el("button", "chip", "👤 Số của tôi"); mine.type = "button";
      mine.setAttribute("aria-pressed", String(S.q.toLowerCase() === ME));
      mine.addEventListener("click", () => { S.q = S.q.toLowerCase() === ME ? "" : D.me; pickFirst(); render(); });
      bar.append(mine);
    }
    return bar;
  };

  // ---------- dãy đợt lễ ----------
  const renderPeriods = (list) => {
    const box = el("div", "hl-periods");
    list.forEach((p) => {
      const t = perTot(p);
      const [emo, col] = kindOf(p);
      const b = el("button", "hl-pc"); b.type = "button"; b.setAttribute("aria-pressed", String(p.id === S.pid));
      b.style.setProperty("--k", col);
      b.append(el("span", "em", emo), el("b", "", p.title), el("small", "", `${range(p)} · ${p.days.length} ngày`));
      const r1 = el("div", "row"); r1.append(el("span", "", `📞 ${num(t.total)} cuộc gọi`), ratePill(t.rate));
      const r2 = el("div", "row"); r2.append(el("span", "", `👥 ${num(t.ngheDay)} người Nghe / ngày`), el("span", "", `📂 ${num(t.xl)}`));
      b.append(r1, r2);
      b.addEventListener("click", () => { S.pid = p.id; S.day = "all"; render(); });
      box.append(b);
    });
    return box;
  };

  // ---------- phần đầu: kể bằng lời + đồng hồ tỷ lệ ----------
  const ring = (rate) => {
    const box = el("div", "hl-ring");
    const C = 2 * Math.PI * 64;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 150 150");
    const mk = (cls, color) => {
      const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      c.setAttribute("cx", "75"); c.setAttribute("cy", "75"); c.setAttribute("r", "64"); c.setAttribute("fill", "none");
      c.setAttribute("stroke-width", "13"); c.setAttribute("stroke-linecap", "round"); c.setAttribute("class", cls);
      if (color) c.setAttribute("stroke", color);
      return c;
    };
    const ok = rate !== null && rate * 100 >= TH;
    const fg = mk("fg", ok ? "#4ade80" : "#fdba74");
    fg.setAttribute("stroke-dasharray", String(C)); fg.setAttribute("stroke-dashoffset", String(C));
    svg.append(mk("bg"), fg);
    const mid = el("div", "mid");
    const v = el("b"); countUp(v, rate === null ? null : rate * 100, (x) => `${nf1.format(x)}%`);
    mid.append(v, el("small", "", "tỷ lệ đáp ứng"),
      el("span", `badge ${ok ? "ok" : "no"}`, rate === null ? "chưa có số" : ok ? `✔ Đạt (≥ ${TH}%)` : `✘ Chưa đạt ${TH}%`));
    box.append(svg, mid);
    requestAnimationFrame(() => requestAnimationFrame(() => { fg.setAttribute("stroke-dashoffset", String(C * (1 - (rate || 0)))); }));
    return box;
  };
  const renderHero = (p) => {
    const t = perTot(p);
    const [emo, col] = kindOf(p);
    const hero = el("section", "hl-hero hl-rev");
    hero.style.setProperty("--k", col);
    const left = el("div");
    left.append(el("span", "kind", `${emo} ${p.kind}`), el("h2", "", p.title),
      el("div", "when", `${range(p)} · ${p.days.length} ngày trực · số cuộc gọi 8:00 – 21:00, cả 2 đầu số 19001854 và 1900545414`));
    left.append(html("p", "story", [
      `Trong ${p.days.length} ngày, khách gọi đến `, [`${num(t.total)} cuộc`], ` (trung bình ${num(t.perDay)} cuộc/ngày). Phòng đã nghe máy `,
      [`${num(t.du)} cuộc`], `, để nhỡ ${num(t.cdu)} cuộc`, t.nhay ? `, ${num(t.nhay)} cuộc khách cúp máy ngay khi chưa kịp đổ chuông` : "", ". ",
      `Mỗi ngày có khoảng `, [`${num(t.ngheDay)} người Nghe`], `, mỗi người nhận khoảng `, [`${num(t.load)} cuộc`], ".",
      t.xl !== null ? ` Nhóm Gọi / xử lý đã giải quyết ` : "", t.xl !== null ? [`${num(t.xl)} hồ sơ`] : "", t.xl !== null ? "." : "",
    ]));
    const acts = el("div", "acts");
    const xls = el("a", "hl-btn", "📄 Tải Excel"); xls.href = `${D.base}/${encodeURIComponent(p.id)}.xlsx`;
    acts.append(xls);
    left.append(acts);
    hero.append(left, ring(t.rate));
    return hero;
  };

  // ---------- thẻ số ----------
  // badWhenUp: tăng là xấu (vd cuộc nhỡ, mỗi người phải nhận nhiều hơn) -> tô đỏ khi tăng
  const deltaEl = (a, b, isRate, badWhenUp) => {
    if (a === null || b === null || b === undefined || (!isRate && !b)) return el("div", "d flat", "");
    const d = isRate ? (a - b) * 100 : (a - b) / b * 100;
    const flat = Math.abs(d) < (isRate ? 0.05 : 0.5);
    const good = (d > 0) !== !!badWhenUp;
    const s = el("div", `d ${flat ? "flat" : good ? "up" : "down"}`);
    s.textContent = flat ? "＝ như đợt so sánh" : `${d > 0 ? "▲" : "▼"} ${nf1.format(Math.abs(d))}${isRate ? " điểm %" : "%"} so với đợt so sánh`;
    return s;
  };
  const renderKpis = (p, c) => {
    const t = perTot(p), ct = c ? perTot(c) : null;
    const [s] = sec("📊 Tổng quan", c ? `Mũi tên ▲▼ so sánh trung bình mỗi ngày với "${c.title}".` : "");
    const kp = el("div", "hl-kpis");
    const tile = (ic, k, v, sub, color, a, b, badWhenUp) => {
      const x = el("div", "hl-kpi"); x.style.setProperty("--c", color);
      const vv = el("div", "v"); countUp(vv, v);
      x.append(el("div", "ic", ic), el("div", "k", k), vv, el("div", "s", sub));
      if (c) x.append(deltaEl(a, b, false, badWhenUp));
      return x;
    };
    kp.append(
      tile("📞", "Khách gọi đến", t.total, `≈ ${num(t.perDay)} cuộc / ngày`, "var(--bar)", t.perDay, ct && ct.perDay, true),
      tile("✅", "Đã nghe máy", t.du, `≈ ${num(t.du / t.days)} cuộc / ngày`, "var(--du)", t.du / t.days, ct && ct.du / ct.days),
      tile("⏳", "Nhỡ – chưa nghe", t.cdu, `≈ ${num(t.cdu / t.days)} cuộc / ngày`, "var(--cdu)", t.cdu / t.days, ct && ct.cdu / ct.days, true),
      tile("👂", "Mỗi người Nghe nhận", t.load, `cuộc / ngày · ${num(t.ngheDay)} người / ngày`, "var(--accent)", t.load, ct && ct.load, true),
      tile("📂", "Hồ sơ đã xử lý", t.xl, t.xlMissing && t.xl !== null ? `${t.xlMissing} ngày chưa có số` : "Work 59, mốc 21h30", "var(--bar2)",
        t.xlMissing ? null : t.xl / t.days, ct && !ct.xlMissing ? ct.xl / ct.days : null),
      tile("🧑‍💻", "Mỗi người Gọi xử lý", t.xlPer, `hồ sơ / ngày · ${num(t.goi / t.days)} người / ngày`, "var(--bar2)", t.xlPer, ct && ct.xlPer),
    );
    s.append(kp);
    // thanh chia cuộc gọi: nghe / nhỡ / nháy
    const split = el("div", "hl-split");
    [["du", "var(--du)"], ["cdu", "var(--cdu)"], ["nhay", "var(--nhay)"]].forEach(([k, col], i) => {
      const seg = el("i"); seg.style.width = `${t.total ? t[k] / t.total * 100 : 0}%`; seg.style.background = col;
      seg.style.animationDelay = `${i * 0.15}s`; split.append(seg);
    });
    const lg = el("div", "hl-legend");
    [["var(--du)", `Đã nghe ${pct(t.total ? t.du / t.total : null)}`], ["var(--cdu)", `Nhỡ ${pct(t.total ? t.cdu / t.total : null)}`],
      ["var(--nhay)", `Khách cúp sớm (nháy) ${pct(t.total ? t.nhay / t.total : null)}`]].forEach(([c2, t2]) => {
      const x = el("span"); const i = el("i"); i.style.background = c2; x.append(i, document.createTextNode(t2)); lg.append(x);
    });
    const cap = el("div", "hl-sub", "Chia cuộc khách gọi đến:"); cap.style.margin = "14px 0 0";
    s.append(cap, split, lg);
    return s;
  };

  // ---------- so sánh + gợi ý ----------
  const renderCompare = (p, c) => {
    const [s, h] = sec("⚖ So sánh để xếp lịch", "Chọn một đợt lễ khác để đặt cạnh. Mặc định là cùng loại lễ năm trước.");
    const sel = el("select");
    const ac = autoCmp(p);
    sel.add(new Option(`Tự chọn: ${ac ? ac.title : "chưa có đợt cùng loại năm trước"}`, "auto", false, S.cmp === "auto"));
    sel.add(new Option("Không so sánh", "none", false, S.cmp === "none"));
    P.filter((x) => x.id !== p.id).forEach((x) => sel.add(new Option(`${kindOf(x)[0]} ${x.title}`, x.id, false, S.cmp === x.id)));
    sel.addEventListener("change", () => { S.cmp = sel.value; render(); });
    h.append(sel);
    if (!c) { s.append(el("p", "hl-note", "Chưa có đợt nào để so sánh – chọn ở ô bên trên.")); return s; }
    const a = perTot(p), b = perTot(c);
    const box = el("div", "hl-cmp");
    const metric = (label, va, vb, fmt, note) => {
      const r = el("div", "hl-cmp-row");
      const lbl = el("div", "lbl"); lbl.append(el("b", "", label), el("span", "hl-sub", note || ""));
      lbl.lastChild.style.margin = "0";
      const max = Math.max(va || 0, vb || 0) || 1;
      const twin = el("div", "hl-twin");
      [[p, va], [c, vb]].forEach(([x, v], i) => {
        const tr = el("div", "tr"); const fill = el("i");
        fill.style.width = `${(v || 0) / max * 100}%`; fill.style.background = i ? "var(--nhay)" : kindOf(p)[1];
        fill.style.animationDelay = `${i * 0.12}s`; tr.append(fill);
        twin.append(el("span", "", `${kindOf(x)[0]} ${x.year}${x.kind === "Lễ khác" ? ` · ${dm(x.days[0].date)}` : ""}`), tr, el("span", "n", fmt(v)));
      });
      r.append(lbl, twin);
      return r;
    };
    box.append(
      metric("📞 Cuộc gọi mỗi ngày", a.perDay, b.perDay, num),
      metric("✅ Tỷ lệ đáp ứng", a.rate, b.rate, pct, `mục tiêu ≥ ${TH}%`),
      metric("👥 Người Nghe mỗi ngày", a.ngheDay, b.ngheDay, (v) => nf1.format(v || 0)),
      metric("👂 Cuộc gọi mỗi người Nghe nhận / ngày", a.load, b.load, num, "càng cao càng vất vả"),
      metric("📂 Hồ sơ mỗi người Gọi xử lý / ngày", a.xlPer, b.xlPer, num),
    );
    s.append(box);
    // gợi ý bằng lời
    const tip = el("div", "hl-tip");
    const lines = [];
    const chg = b.perDay ? (a.perDay - b.perDay) / b.perDay * 100 : null;
    if (chg !== null) lines.push(["Lượng cuộc gọi ", [`${chg >= 0 ? "tăng" : "giảm"} ${nf1.format(Math.abs(chg))}%`], ` so với ${c.title}.`]);
    if (a.rate !== null && b.rate !== null) {
      const best = a.rate >= b.rate ? p : c, bt = best === p ? a : b;
      lines.push(["Đợt có tỷ lệ đáp ứng tốt hơn: ", [best.title], ` (${pct(bt.rate)}) – mỗi người Nghe nhận khoảng ${num(bt.load)} cuộc/ngày.`]);
      if (bt.rate * 100 >= TH && bt.load) {
        // giữ mức tải như đợt tốt hơn -> số người Nghe cần cho lượng gọi của đợt đang xem
        const need = Math.ceil(a.perDay / bt.load);
        lines.push(["💡 Với khoảng ", [`${num(a.perDay)} cuộc/ngày`], ", nếu muốn mỗi người chỉ nhận như đợt tốt hơn thì cần khoảng ",
          [`${need} người Nghe / ngày`], ` (đợt đang xem có ${nf1.format(a.ngheDay)}).`]);
      }
    }
    lines.forEach((parts) => tip.append(html("div", "", parts)));
    if (lines.length) s.append(tip);
    // bảng từng ngày (thu gọn)
    const more = el("details", "hl-more");
    more.append(el("summary", "", "Xem bảng đặt từng ngày cạnh nhau"));
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["", p.title, c.title, "Cuộc gọi", "Tỷ lệ", "Người Nghe", "Cuộc / người Nghe", "Người Gọi", "Hồ sơ / người Gọi"].forEach((x, i) =>
      tr0.append(el("th", i < 3 ? "l" : "", x)));
    t.append(tr0);
    const cell = (va, vb, f) => { const td = el("td"); td.append(el("span", "", f(va)), el("span", "vs", `so sánh: ${f(vb)}`)); return td; };
    for (let i = 0; i < Math.max(p.days.length, c.days.length); i++) {
      const ra = p.days[i], rb = c.days[i];
      const x = ra ? dayTot(ra) : {}, y = rb ? dayTot(rb) : {};
      const tr = el("tr");
      tr.append(el("td", "l", `Ngày ${i + 1}`), el("td", "l", ra ? `${WD[dow(ra.date)]} ${dmy(ra.date)}` : "–"),
        el("td", "l", rb ? `${WD[dow(rb.date)]} ${dmy(rb.date)}` : "–"),
        cell(x.total, y.total, num), cell(x.rate ?? null, y.rate ?? null, pct), cell(x.nghe, y.nghe, num),
        cell(x.nghe ? x.total / x.nghe : null, y.nghe ? y.total / y.nghe : null, num), cell(x.goi, y.goi, num),
        cell(x.goi && x.xl !== null ? x.xl / x.goi : null, y.goi && y.xl !== null ? y.xl / y.goi : null, num));
      t.append(tr);
    }
    const w = el("div", "hl-tw"); w.append(t); more.append(w);
    s.append(more);
    return s;
  };

  // ---------- theo giờ ----------
  const SVGNS = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs, text) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const hourly = (p, day) => {
    const out = {};
    p.days.filter((r) => day === "all" || r.date === day).forEach((r) => Object.entries(r.hourly || {}).forEach(([h, v]) => {
      const o = out[h] || (out[h] = {total: 0, cdu: 0, nhay: 0, du: 0});
      for (const k in o) o[k] += v[k] || 0;
    }));
    return out;
  };
  const renderHours = (p, c) => {
    const [s] = sec("⏰ Khách gọi nhiều vào giờ nào?", "Mỗi cột là 1 khung giờ (vd 9h = 9:00–9:59). Rê chuột / chạm vào cột để xem chi tiết."
      + (c ? ` Chấm vàng = cùng khung giờ của "${c.title}".` : ""));
    const chips = el("div", "hl-chips");
    [["all", p.days.length > 1 ? "Cả đợt (trung bình 1 ngày)" : "Cả ngày"]].concat(p.days.length > 1
      ? p.days.map((r) => [r.date, `${WD[dow(r.date)]} ${dm(r.date)}`]) : []).forEach(([v, label]) => {
      const b = el("button", "chip", label); b.type = "button"; b.setAttribute("aria-pressed", String(S.day === v));
      b.addEventListener("click", () => { S.day = v; render(); });
      chips.append(b);
    });
    s.append(chips);
    const H = hourly(p, S.day);
    if (S.day === "all") Object.values(H).forEach((o) => { for (const k in o) o[k] /= p.days.length; });   // trung bình 1 ngày
    let ref = null;
    if (c) {
      const idx = S.day === "all" ? -1 : p.days.findIndex((r) => r.date === S.day);
      const cd = idx >= 0 ? (c.days[idx] ? c.days[idx].date : null) : "all";
      if (cd) {
        ref = hourly(c, cd);
        if (cd === "all") Object.values(ref).forEach((o) => { for (const k in o) o[k] /= c.days.length; });
      }
    }
    const hours = [];
    for (let h = 8; h <= 20; h++) hours.push(String(h));
    const maxV = Math.max(1, ...hours.map((h) => (H[h] ? H[h].total : 0)), ...hours.map((h) => (ref && ref[h] ? ref[h].total : 0)));
    const W = 780, HT = 280, L = 42, B = 28, T = 16, bw = (W - L - 10) / hours.length;
    const svg = sv("svg", {viewBox: `0 0 ${W} ${HT}`, class: "hl-chart", role: "img", "aria-label": "Số cuộc gọi theo giờ"});
    const y = (v) => HT - B - (v / maxV) * (HT - B - T);
    for (let i = 0; i <= 4; i++) {
      const v = maxV * i / 4;
      svg.append(sv("line", {x1: L, x2: W - 6, y1: y(v), y2: y(v), class: "grid"}), sv("text", {x: L - 6, y: y(v) + 4, "text-anchor": "end"}, num(v)));
    }
    hours.forEach((h, i) => {
      const o = H[h] || {total: 0, cdu: 0, nhay: 0, du: 0};
      const g = sv("g", {class: "col"});
      const x = L + i * bw + bw * 0.16, w = bw * 0.68;
      let base = 0;
      [["du", "var(--du)", "Đã nghe"], ["cdu", "var(--cdu)", "Nhỡ"], ["nhay", "var(--nhay)", "Nháy"]].forEach(([k, col]) => {
        const v = o[k] || 0;
        if (v <= 0) return;
        const r = sv("rect", {x, width: w, y: y(base + v), height: Math.max(0, y(base) - y(base + v)), fill: col, rx: 3, class: "bar"});
        r.style.animationDelay = `${i * 0.04}s`;
        g.append(r);
        base += v;
      });
      const tip = sv("rect", {x: L + i * bw, width: bw, y: T, height: HT - B - T, fill: "transparent"});
      tip.append(sv("title", {}, `${h}:00 – ${h}:59\n${num(o.total)} cuộc gọi\nĐã nghe ${num(o.du)} · Nhỡ ${num(o.cdu)} · Nháy ${num(o.nhay)}\n`
        + `Tỷ lệ đáp ứng ${pct(rateOf(o))}` + (ref && ref[h] ? `\nĐợt so sánh: ${num(ref[h].total)} cuộc` : "")));
      g.append(tip);
      if (o.total) g.append(sv("text", {x: x + w / 2, y: y(base) - 5, "text-anchor": "middle"}, num(o.total)));
      if (ref && ref[h]) {
        const d = sv("circle", {cx: x + w / 2, cy: y(ref[h].total), r: 5, fill: "var(--bar2)", stroke: "var(--card)", "stroke-width": 2, class: "dot"});
        d.style.animationDelay = `${0.6 + i * 0.04}s`;
        g.append(d);
      }
      g.append(sv("text", {x: x + w / 2, y: HT - 9, "text-anchor": "middle"}, `${h}h`));
      svg.append(g);
    });
    s.append(svg);
    const lg = el("div", "hl-legend");
    [["var(--du)", "Đã nghe"], ["var(--cdu)", "Nhỡ – chưa nghe"], ["var(--nhay)", "Khách cúp sớm"]].concat(ref ? [["var(--bar2)", "Đợt so sánh"]] : [])
      .forEach(([c2, t2]) => { const x = el("span"); const i = el("i"); i.style.background = c2; x.append(i, document.createTextNode(t2)); lg.append(x); });
    s.append(lg);
    // điều cần biết
    const facts = el("div", "hl-facts");
    const rows = hours.map((h) => [h, H[h]]).filter(([, o]) => o && o.total);
    const peak = rows.slice().sort((a, b) => b[1].total - a[1].total)[0];
    const worst = rows.filter(([, o]) => o.du + o.cdu >= 3).sort((a, b) => rateOf(a[1]) - rateOf(b[1]))[0];
    const quiet = rows.slice().sort((a, b) => a[1].total - b[1].total)[0];
    if (peak) facts.append(html("div", "hl-fact", ["🔥 Đông nhất: ", [`${peak[0]}h`], ` – ${num(peak[1].total)} cuộc. Nên có đủ người Nghe giờ này.`]));
    if (worst) facts.append(html("div", "hl-fact", [rateOf(worst[1]) * 100 < TH ? "⚠ Nhỡ nhiều nhất: " : "👍 Giờ thấp nhất vẫn đạt: ",
      [`${worst[0]}h`], ` – tỷ lệ ${pct(rateOf(worst[1]))} (${num(worst[1].cdu)} cuộc nhỡ).`]));
    if (quiet && quiet !== peak) facts.append(html("div", "hl-fact", ["🌙 Vắng nhất: ", [`${quiet[0]}h`], ` – ${num(quiet[1].total)} cuộc.`]));
    s.append(facts);
    return s;
  };

  // ---------- theo người ----------
  // 1 bảng xếp hạng: Nghe (cuộc đã nghe) hoặc Gọi (hồ sơ đã xử lý); xếp theo TRUNG BÌNH / NGÀY TRỰC cho công bằng
  const rankBoard = (list, key, cfg) => {
    const nKey = key === "du" ? "duN" : "xlN";
    const rows = list.filter((x) => x[key] > 0 && x[nKey] > 0).map((x) => ({...x, per: x[key] / x[nKey]}))
      .sort((a, b) => b.per - a.per || b[key] - a[key]);
    const box = el("div", "hl-board");
    const head = el("div", "hl-board-h");
    head.append(el("b", "", cfg.title), el("small", "", cfg.sub));
    box.append(head);
    if (!rows.length) { box.append(el("p", "hl-note", "Chưa có số liệu.")); return {box, rows}; }
    const avg = rows.reduce((t, x) => t + x.per, 0) / rows.length;
    const max = Math.max(rows[0].per, avg) || 1;
    const q = S.q.toLowerCase();
    const medal = ["🥇", "🥈", "🥉"];
    const listEl = el("div", "hl-rank");
    rows.forEach((x, i) => {
      const hit = x.key === ME || (q && hitQ(x.acc));
      const above = x.per >= avg;
      const row = el("div", `hl-person${hit ? " me" : ""}`);
      const nm = el("div", "nm");
      const role = key === "du" ? x.nghe : x.goi;
      const extra = !role ? (key === "du" ? " · trực Gọi, nghe thêm" : " · trực Nghe, xử lý thêm") : "";
      nm.append(el("b", "", nameOf(x.acc) || x.acc),
        el("small", "", `${nameOf(x.acc) ? `${x.acc} · ` : ""}trực ${x[nKey]} ngày · tổng ${num(x[key])} ${cfg.unit}${extra}`));
      const tr = el("div", "track");
      const f = el("div", `fill ${above ? "hi" : "lo"}`); f.style.width = `${x.per / max * 100}%`;
      f.style.animationDelay = `${Math.min(i, 15) * 0.05}s`;
      const a = el("div", "avg"); a.style.left = `${avg / max * 100}%`;
      tr.append(f, a);
      const val = el("div", "val");
      const big = el("span"); countUp(big, x.per);
      const diff = avg ? (x.per - avg) / avg * 100 : 0;
      const chip = el("small", `cmp ${Math.abs(diff) < 1 ? "" : above ? "up" : "down"}`,
        Math.abs(diff) < 1 ? "= trung bình" : `${above ? "▲ trên" : "▼ dưới"} TB ${nf1.format(Math.abs(diff))}%`);
      val.append(big, el("small", "", ` ${cfg.unit}/ngày`), chip);
      row.append(el("div", "no", i < 3 ? medal[i] : String(i + 1)), nm, tr, val);
      listEl.append(row);
    });
    box.append(listEl, el("p", "hl-note", `┃ vạch đứng = trung bình nhóm: ${num(avg)} ${cfg.unit} / người / ngày · ${rows.length} người`));
    return {box, rows, avg};
  };
  const renderPeople = (p) => {
    const [s] = sec("🏅 Mỗi người làm được bao nhiêu?");
    if (!hasPeople(p)) {
      s.append(el("p", "hl-sub", "Đợt này được lấy số liệu trước khi có số của từng người. Người quản lý vào Xếp lịch trực → Lịch trực Lễ → "
        + "mục 5 bấm lấy lại số liệu để có phần này."));
      return s;
    }
    const how = el("ul", "hl-how");
    [["Số to", " = trung bình mỗi ngày trực của người đó (để người trực 1 ngày và người trực 3 ngày so được với nhau)."],
      ["Thanh xanh", " = cao hơn trung bình nhóm, thanh cam = thấp hơn. Vạch đứng trên thanh là mức trung bình."],
      ["Chỉ để tham khảo", " – mỗi người có ca, giờ trực, việc kiêm khác nhau."]].forEach(([b, t]) => how.append(html("li", "", [[b], t])));
    s.append(how);
    const {list, unknownDu} = people(p);
    const nghe = rankBoard(list, "du", {title: "👂 Nghe máy", sub: "Ai nghe được nhiều cuộc gọi nhất (theo máy lẻ trên tổng đài)", unit: "cuộc"});
    const goi = rankBoard(list, "xl", {title: "📂 Gọi đi / xử lý hồ sơ", sub: "Ai xử lý được nhiều hồ sơ Work 59 nhất (theo CCS)", unit: "hồ sơ"});
    // thẻ "của tôi" / người đang tìm
    const q = S.q.toLowerCase();
    const who = q || ME;
    const find = (b) => b.rows.find((x) => x.key === who) || (q ? b.rows.find((x) => hitQ(x.acc)) : null);
    const mine = [[nghe, "nghe máy", "cuộc"], [goi, "xử lý hồ sơ", "hồ sơ"]].map(([b, what, unit]) => {
      const x = find(b);
      return x ? {x, i: b.rows.indexOf(x), n: b.rows.length, avg: b.avg, what, unit} : null;
    }).filter(Boolean);
    if (mine.length) {
      const card = el("div", "hl-mecard");
      const nm = mine[0].x.key === ME ? "Bạn" : (nameOf(mine[0].x.acc) || mine[0].x.acc);
      const body = el("div");
      body.append(el("div", "who", `👤 ${nm}`));
      mine.forEach((m) => {
        const diff = m.avg ? (m.x.per - m.avg) / m.avg * 100 : 0;
        body.append(html("div", "", [`Về ${m.what}: đứng `, [`thứ ${m.i + 1} / ${m.n}`], ` với `, [`${num(m.x.per)} ${m.unit}/ngày`],
          ` – ${Math.abs(diff) < 1 ? "bằng" : diff > 0 ? `cao hơn ${nf1.format(diff)}% so với` : `thấp hơn ${nf1.format(-diff)}% so với`} trung bình nhóm (${num(m.avg)}).`]));
      });
      card.append(body);
      s.append(card);
    }
    const two = el("div", "hl-boards");
    two.append(nghe.box, goi.box);
    s.append(two);
    if (unknownDu) s.append(el("p", "hl-note", `Còn ${num(unknownDu)} cuộc nghe ở máy lẻ chưa có trong danh bạ nên chưa tính cho ai.`));
    return s;
  };

  // ---------- theo ngày ----------
  const renderDays = (p) => {
    const [s] = sec("📅 Từng ngày");
    const grid = el("div", "hl-days");
    const col = kindOf(p)[1];
    p.days.forEach((r) => {
      const d = dayTot(r);
      const card = el("div", "hl-day");
      const top = el("div", "top");
      const tile = el("div", "tile"); tile.style.setProperty("--k", col);
      tile.append(el("b", "", r.date.slice(8, 10)), el("small", "", `${WD[dow(r.date)]} · th${r.date.slice(5, 7)}`));
      const info = el("div");
      const calls = el("div", "calls"); calls.append(document.createTextNode(`${num(d.total)} `), el("small", "", "cuộc gọi"));
      info.append(calls, ratePill(d.rate));
      top.append(tile, info);
      const split = el("div", "hl-split");
      [["du", "var(--du)"], ["cdu", "var(--cdu)"], ["nhay", "var(--nhay)"]].forEach(([k, c2]) => {
        const seg = el("i"); seg.style.width = `${d.total ? d[k] / d.total * 100 : 0}%`; seg.style.background = c2; split.append(seg);
      });
      const who = el("div", "who");
      who.append(html("div", "", ["👂 ", [`${d.nghe} người Nghe`], ` (≈ ${num(d.nghe ? d.total / d.nghe : null)} cuộc/người): `,
        [].concat(r.nghe || [], r.p2 || []).join(", ") || "–"]));
      who.append(html("div", "", ["📂 ", [`${d.goi} người Gọi`], d.xl !== null ? ` · ${num(d.xl)} hồ sơ: ` : ": ", (r.goi || []).join(", ") || "–"]));
      if (r.lunar) who.append(el("div", "", `🌙 Âm lịch ${r.lunar}`));
      card.append(top, split, who);
      grid.append(card);
    });
    s.append(grid);
    // bảng đầy đủ theo đầu số (thu gọn)
    const more = el("details", "hl-more");
    more.append(el("summary", "", "Xem bảng đầy đủ (tách theo đầu số)"));
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["Ngày", "Đầu số", "Gọi đến", "Đã nghe", "Nhỡ", "Nháy", "Tỷ lệ"].forEach((x, i) => tr0.append(el("th", i < 2 ? "l" : "", x)));
    t.append(tr0);
    p.days.forEach((r) => {
      Object.entries(r.br || {}).forEach(([name, b], i) => {
        const tr = el("tr");
        tr.append(el("td", "l", i ? "" : `${WD[dow(r.date)]} ${dmy(r.date)}`), el("td", "l", name), el("td", "", num(b.total)),
          el("td", "", num(b.du)), el("td", "", num(b.cdu)), el("td", "", num(b.nhay)));
        const rt = el("td"); rt.append(ratePill(rateOf(b))); tr.append(rt);
        t.append(tr);
      });
    });
    const w = el("div", "hl-tw"); w.append(t); more.append(w);
    s.append(more);
    return s;
  };

  // ---------- lịch sử 1 NV ----------
  const renderHistory = () => {
    if (!S.q) return null;
    const q = S.q.toLowerCase();
    const rows = [];
    filtered().forEach((p) => {
      const {list} = people(p);
      const me = list.find((x) => x.key === q) || list.find((x) => hitQ(x.acc));
      if (!me) return;
      const rk = (k) => {
        const srt = list.filter((x) => x[k] > 0).sort((a, b) => b[k] - a[k]);
        const i = srt.findIndex((x) => x.key === me.key);
        return i < 0 ? "–" : `${i + 1} / ${srt.length}`;
      };
      rows.push({p, me, rkDu: rk("du"), rkXl: rk("xl"), has: hasPeople(p)});
    });
    const who = rows[0] ? rows[0].me.acc : S.q;
    const [s] = sec(`👤 ${nameOf(who) || who} qua các đợt lễ`, "Theo bộ lọc năm / loại lễ đang chọn. Hạng = vị trí trong đợt đó. Bấm tên đợt để xem chi tiết.");
    if (!rows.length) { s.append(el("p", "hl-note", "Không thấy người này trong các đợt đang lọc.")); return s; }
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["Đợt lễ", "Ngày trực", "Nghe", "Cuộc đã nghe", "Hạng", "Gọi", "Hồ sơ xử lý", "Hạng"].forEach((x, i) => tr0.append(el("th", i < 2 ? "l" : "", x)));
    t.append(tr0);
    rows.forEach(({p, me, rkDu, rkXl, has}) => {
      const tr = el("tr");
      const a = el("td", "l"); const link = el("a", "", `${kindOf(p)[0]} ${p.title}`); link.href = "#"; a.append(link);
      link.addEventListener("click", (e) => { e.preventDefault(); S.pid = p.id; S.day = "all"; render(); });
      tr.append(a, el("td", "l", [...new Set(me.dates)].sort().map(dm).join(", ") || "–"), el("td", "", me.nghe ? `${me.nghe} ngày` : "–"),
        el("td", "", has ? num(me.du) : "?"), el("td", "", has ? rkDu : "?"), el("td", "", me.goi ? `${me.goi} ngày` : "–"),
        el("td", "", has ? num(me.xl) : "?"), el("td", "", has ? rkXl : "?"));
      t.append(tr);
    });
    const w = el("div", "hl-tw"); w.append(t); s.append(w);
    if (rows.some((r) => !r.has)) s.append(el("p", "hl-note", "? = đợt lấy số liệu trước khi có số của từng người."));
    return s;
  };

  // ---------- giải thích ----------
  const renderGloss = () => {
    const d = el("details", "hl-sec hl-rev");
    d.append(el("summary", "", "ℹ Giải thích các con số"));
    const g = el("div", "hl-gloss");
    [["Khách gọi đến", "Tổng cuộc gọi vào 2 đầu số 19001854 và 1900545414 từ 8:00 đến 21:00."],
      ["Đã nghe máy", "Cuộc có nhân viên nhấc máy."],
      ["Nhỡ – chưa nghe", "Khách đã vào hàng chờ nhưng không ai nghe (hết giờ chờ / để lại lời nhắn)."],
      ["Khách cúp sớm (nháy)", "Khách cúp máy ngay ở lời chào, chưa vào hàng chờ – không tính vào tỷ lệ."],
      ["Tỷ lệ đáp ứng", `Đã nghe ÷ (Đã nghe + Nhỡ). Mục tiêu ≥ ${TH}%.`],
      ["Mỗi người Nghe nhận", "Số cuộc gọi ÷ số người trực Nghe, tính cho 1 ngày – càng cao càng vất vả."],
      ["Hồ sơ đã xử lý", "Hồ sơ Work 59 đã xử lý trong ngày (CCS, mốc 21h30) – thường là nhóm Gọi đi."],
      ["Số của từng người", "Cuộc đã nghe tính theo máy lẻ trên tổng đài; hồ sơ tính theo tài khoản CCS."]].forEach(([k, v]) => {
      const x = el("div"); x.append(el("b", "", k), el("span", "", v)); g.append(x);
    });
    d.append(g);
    return d;
  };

  // ---------- vẽ ----------
  const render = (keepFocus) => {
    const caret = keepFocus && document.activeElement ? document.activeElement.selectionStart : null;
    root.replaceChildren(renderBar());
    if (!P.length) {
      root.append(el("div", "hl-empty", "Chưa có số liệu đợt lễ nào. Người quản lý lấy số liệu ở Xếp lịch trực → Lịch trực Lễ → mục 5."));
      return;
    }
    const list = filtered();
    root.append(el("p", "hl-count", `${list.length} / ${P.length} đợt lễ${S.q ? ` có "${S.q}"` : ""} – bấm vào thẻ để xem`));
    if (!list.length) { root.append(el("div", "hl-empty", "Không có đợt lễ nào khớp bộ lọc.")); return; }
    root.append(renderPeriods(list));
    const hist = renderHistory();
    if (hist) root.append(hist);
    const p = byId(S.pid) || list[0];
    const c = cmpOf(p);
    root.append(renderHero(p), renderKpis(p, c), renderCompare(p, c), renderHours(p, c), renderPeople(p), renderDays(p), renderGloss());
    reveal();
    if (keepFocus) {
      const q = root.querySelector(".search input");
      if (q) { q.focus(); try { q.setSelectionRange(caret, caret); } catch (e) { /* */ } }
    }
  };
  pickFirst();
  render();
})();
