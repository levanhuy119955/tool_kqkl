/* Tab "Số liệu trực Lễ" (/lich-truc/<nhóm>/so-lieu-truc-le) – anh HuyLV 26/11. Chỉ XEM: lọc năm / loại lễ / tên NV,
   tổng quan + so với đợt khác (mặc định cùng loại lễ năm trước), theo ngày, theo giờ, theo người, lịch sử 1 NV. */
(() => {
  "use strict";
  const D = JSON.parse(document.getElementById("hl-data").textContent);
  const root = document.getElementById("hl-root");
  const P = D.periods || [];
  const NAMES = D.names || {};
  const ME = (D.me || "").toLowerCase();
  const TH = Number(D.threshold) || 95;
  const WD = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  const nf = new Intl.NumberFormat("vi-VN");

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  };
  const num = (v) => (v === null || v === undefined || v === "" ? "–" : nf.format(Math.round(v)));
  const dmy = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
  const dm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  const wd = (iso) => WD[new Date(`${iso}T00:00:00`).getDay()];
  const pct = (r) => (r === null ? "–" : `${(r * 100).toFixed(2)}%`);
  const rateOf = (t) => (t.du + t.cdu ? t.du / (t.du + t.cdu) : null);
  const nameOf = (acc) => NAMES[String(acc).toLowerCase()] || "";
  const ratePill = (r) => {
    const s = el("span", "hl-rate " + (r === null ? "" : r * 100 >= TH ? "hl-good" : "hl-bad"), pct(r));
    s.title = `Ngưỡng đạt ${TH}%`;
    return s;
  };

  // ---------- gộp số liệu ----------
  const dayTot = (r) => {
    const t = {total: 0, cdu: 0, nhay: 0, du: 0};
    Object.values(r.br || {}).forEach((b) => { for (const k in t) t[k] += b[k] || 0; });
    t.rate = rateOf(t);
    t.nghe = (r.nghe || []).length + (r.p2 || []).length;
    t.goi = (r.goi || []).length;
    t.xl = r.xl;
    return t;
  };
  const perTot = (p) => {
    const t = {total: 0, cdu: 0, nhay: 0, du: 0, nghe: 0, goi: 0, xl: 0, xlMissing: 0, days: p.days.length};
    p.days.forEach((r) => {
      const d = dayTot(r);
      ["total", "cdu", "nhay", "du", "nghe", "goi"].forEach((k) => { t[k] += d[k]; });
      if (typeof d.xl === "number") t.xl += d.xl; else t.xlMissing++;
    });
    t.rate = rateOf(t);
    t.perNghe = t.nghe ? t.du / t.nghe : null;      // ĐƯ trung bình / 1 lượt NV Nghe (1 người 1 ngày)
    t.callPerNghe = t.nghe ? t.total / t.nghe : null;
    t.perGoi = t.goi && !t.xlMissing ? t.xl / t.goi : null;
    return t;
  };
  const hasPeople = (p) => p.days.some((r) => r.du_by || r.xl_by);
  // theo người: {key: {acc, nghe, goi, du, xl, dates}}
  const people = (p) => {
    const m = {};
    const get = (acc) => {
      const k = String(acc).toLowerCase();
      return m[k] || (m[k] = {acc, key: k, nghe: 0, goi: 0, du: 0, xl: 0, dates: []});
    };
    let unknownDu = 0;
    p.days.forEach((r) => {
      (r.nghe || []).concat(r.p2 || []).forEach((a) => { const x = get(a); x.nghe++; x.dates.push(r.date); });
      (r.goi || []).forEach((a) => { const x = get(a); x.goi++; x.dates.push(r.date); });
      Object.entries(r.du_by || {}).forEach(([a, n]) => { if (a.startsWith("SML ")) unknownDu += n; else get(a).du += n; });
      Object.entries(r.xl_by || {}).forEach(([a, n]) => { get(a).xl += n || 0; });
    });
    return {list: Object.values(m), unknownDu};
  };

  // ---------- trạng thái + lọc ----------
  const years = [...new Set(P.map((p) => p.year))].sort((a, b) => b - a);
  const kinds = [...new Set(P.map((p) => p.kind))].sort();
  const S = {year: "", kind: "", q: "", pid: P[0] ? P[0].id : "", cmp: "auto", day: "all", rank: "nghe"};
  try {
    const saved = JSON.parse(localStorage.getItem("hl-filter") || "{}");
    if (saved.year && years.includes(Number(saved.year))) S.year = String(saved.year);
    if (saved.kind && kinds.includes(saved.kind)) S.kind = saved.kind;
  } catch (e) { /* trình duyệt chặn lưu – bỏ qua */ }
  const save = () => { try { localStorage.setItem("hl-filter", JSON.stringify({year: S.year, kind: S.kind})); } catch (e) { /* */ } };
  const matchQ = (p) => {
    if (!S.q) return true;
    const q = S.q.toLowerCase();
    return p.days.some((r) => [].concat(r.nghe || [], r.goi || [], r.p2 || [], Object.keys(r.du_by || {}), Object.keys(r.xl_by || {}))
      .some((a) => a.toLowerCase().includes(q) || nameOf(a).toLowerCase().includes(q)));
  };
  const filtered = () => P.filter((p) => (!S.year || String(p.year) === S.year) && (!S.kind || p.kind === S.kind) && matchQ(p));
  const byId = (id) => P.find((p) => p.id === id);
  const autoCmp = (p) => P.find((x) => x.kind === p.kind && x.year === p.year - 1 && x.kind !== "Lễ khác")
    || P.filter((x) => x.kind === p.kind && x.id !== p.id && x.days[0].date < p.days[0].date)[0] || null;
  const cmpOf = (p) => (S.cmp === "none" ? null : S.cmp === "auto" ? autoCmp(p) : byId(S.cmp) || null);

  // ---------- thanh lọc ----------
  const renderBar = () => {
    const bar = el("div", "hl-bar");
    const yearSel = el("select"); yearSel.title = "Năm";
    yearSel.add(new Option("Mọi năm", ""));
    years.forEach((y) => yearSel.add(new Option(`Năm ${y}`, String(y), false, String(y) === S.year)));
    yearSel.addEventListener("change", () => { S.year = yearSel.value; save(); pickFirst(); render(); });
    const kindSel = el("select"); kindSel.title = "Loại lễ";
    kindSel.add(new Option("Mọi loại lễ", ""));
    kinds.forEach((k) => kindSel.add(new Option(k, k, false, k === S.kind)));
    kindSel.addEventListener("change", () => { S.kind = kindSel.value; save(); pickFirst(); render(); });
    const box = el("label", "search");
    const q = el("input"); q.placeholder = "Tìm tên / acc NV – xem số của mình qua các năm"; q.value = S.q;
    q.setAttribute("list", "hl-accs");
    const dl = el("datalist"); dl.id = "hl-accs";
    const accs = new Set();
    P.forEach((p) => p.days.forEach((r) => [].concat(r.nghe || [], r.goi || []).forEach((a) => accs.add(a))));
    [...accs].sort().forEach((a) => dl.append(new Option(nameOf(a) ? `${a} – ${nameOf(a)}` : a, a)));
    let timer;
    q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { S.q = q.value.trim().split(" – ")[0]; pickFirst(); render(true); }, 250); });
    const clr = el("button", "", "×"); clr.type = "button"; clr.title = "Xóa tìm";
    clr.addEventListener("click", () => { S.q = ""; pickFirst(); render(); });
    box.append(el("span", "", "🔎"), q, clr, dl);
    if (ME) {
      const mine = el("button", "chip", "👤 Số của tôi"); mine.type = "button"; mine.setAttribute("aria-pressed", String(S.q.toLowerCase() === ME));
      mine.addEventListener("click", () => { S.q = S.q.toLowerCase() === ME ? "" : D.me; pickFirst(); render(); });
      bar.append(yearSel, kindSel, box, mine);
    } else bar.append(yearSel, kindSel, box);
    return bar;
  };
  const pickFirst = () => {
    const list = filtered();
    if (!list.some((p) => p.id === S.pid)) S.pid = list[0] ? list[0].id : "";
    S.day = "all";
  };

  // ---------- danh sách đợt ----------
  const renderPeriods = (list) => {
    const box = el("div", "hl-periods");
    list.forEach((p) => {
      const t = perTot(p);
      const b = el("button", "hl-pc"); b.type = "button"; b.setAttribute("aria-pressed", String(p.id === S.pid));
      const d0 = p.days[0].date, d1 = p.days[p.days.length - 1].date;
      b.append(el("b", "", p.title), el("small", "", `${p.kind} · ${d0 === d1 ? dmy(d0) : `${dm(d0)} – ${dmy(d1)}`} · ${p.days.length} ngày`));
      const r1 = el("div", "row"); r1.append(el("span", "", `📞 ${num(t.total)} cuộc`), ratePill(t.rate));
      const r2 = el("div", "row"); r2.append(el("span", "", `👥 ${t.nghe} Nghe · ${t.goi} Gọi`), el("span", "", `XL ${num(t.xl)}`));
      b.append(r1, r2);
      b.addEventListener("click", () => { S.pid = p.id; S.day = "all"; render(); });
      box.append(b);
    });
    return box;
  };

  // ---------- tổng quan + so sánh ----------
  const delta = (a, b, isRate) => {
    if (a === null || b === null || b === undefined || (!isRate && !b)) return null;
    return isRate ? (a - b) * 100 : (a - b) / b * 100;
  };
  const deltaEl = (a, b, isRate, label) => {
    const d = delta(a, b, isRate);
    if (d === null) return el("div", "s", label ? `${label}: –` : "");
    const s = el("div", "s");
    const v = el("b", d >= 0 ? "up" : "down", `${d >= 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(isRate ? 2 : 0)}${isRate ? " điểm" : "%"}`);
    s.append(v, document.createTextNode(` so với ${label}`));
    return s;
  };
  const renderOverview = (p, c) => {
    const t = perTot(p), ct = c ? perTot(c) : null;
    const sec = el("section", "hl-sec");
    const head = el("div", "hl-head");
    const d0 = p.days[0].date, d1 = p.days[p.days.length - 1].date;
    head.append(el("h2", "", p.title), el("span", "tag t-type", p.kind));
    const xls = el("a", "hl-btn", "📄 Tải Excel"); xls.href = `${D.base}/${encodeURIComponent(p.id)}.xlsx`;
    head.append(xls);
    sec.append(head, el("p", "hint", `${dmy(d0)}${d0 === d1 ? "" : ` – ${dmy(d1)}`} · ${p.days.length} ngày · cuộc gọi 08:00–21:00 cả 2 đầu số · `
      + `nhân sự theo ${p.staff_source || "?"} · lấy số liệu lúc ${p.run_at || "?"}`));
    const cmpLabel = c ? `${c.title}` : "";
    const kp = el("div", "hl-kpis");
    const tile = (k, v, sub, a, b, isRate) => {
      const x = el("div", "hl-kpi");
      x.append(el("div", "k", k));
      const vv = el("div", "v"); if (v instanceof Node) vv.append(v); else vv.textContent = v;
      x.append(vv);
      if (sub) x.append(el("div", "s", sub));
      if (c) x.append(deltaEl(a, b, isRate, "đợt so sánh"));
      return x;
    };
    kp.append(
      tile("Cuộc gọi", num(t.total), `TB ${num(t.total / t.days)} cuộc / ngày`, t.total / t.days, ct && ct.total / ct.days),
      tile("Đã đáp ứng (ĐƯ)", num(t.du), `CĐƯ ${num(t.cdu)} · Nháy ${num(t.nhay)}`, t.du / t.days, ct && ct.du / ct.days),
      tile("Tỷ lệ đáp ứng", ratePill(t.rate), `Ngưỡng đạt ${TH}%`, t.rate, ct && ct.rate, true),
      tile("Tổng xử lý (Work 59)", num(t.xl), t.xlMissing ? `${t.xlMissing} ngày chưa có số` : `TB ${num(t.xl / t.days)} / ngày`,
        t.xlMissing ? null : t.xl / t.days, ct && !ct.xlMissing ? ct.xl / ct.days : null),
      tile("Cuộc gọi / 1 NV Nghe", num(t.callPerNghe), `${t.nghe} lượt Nghe · ĐƯ ${num(t.perNghe)} / lượt`, t.callPerNghe, ct && ct.callPerNghe),
      tile("Xử lý / 1 NV Gọi", num(t.perGoi), `${t.goi} lượt Gọi`, t.perGoi, ct && ct.perGoi),
    );
    sec.append(kp);
    if (c) sec.append(el("p", "hl-note", `▲▼ so theo trung bình mỗi ngày với "${cmpLabel}" (tỷ lệ: chênh điểm %).`));
    return sec;
  };

  const renderCompare = (p, c) => {
    const sec = el("section", "hl-sec");
    const h = el("h2", "", "⚖ So sánh để xếp lịch");
    const sel = el("select");
    sel.add(new Option(`Tự chọn: cùng loại lễ năm trước${autoCmp(p) ? ` (${autoCmp(p).title})` : " – chưa có"}`, "auto", false, S.cmp === "auto"));
    sel.add(new Option("Không so sánh", "none", false, S.cmp === "none"));
    P.filter((x) => x.id !== p.id).forEach((x) => sel.add(new Option(`${x.title} (${x.kind})`, x.id, false, S.cmp === x.id)));
    sel.addEventListener("change", () => { S.cmp = sel.value; render(); });
    h.append(sel);
    sec.append(h, el("p", "hint", "Đặt từng ngày của 2 đợt cạnh nhau (Ngày 1, Ngày 2…). Cột \"Cuộc gọi / NV Nghe\" và \"XL / NV Gọi\" "
      + "cho biết mỗi người phải gánh bao nhiêu – dùng để quyết định số người trực năm nay."));
    if (!c) { sec.append(el("p", "hl-note", "Chưa có đợt để so sánh – chọn 1 đợt ở ô trên.")); return sec; }
    const n = Math.max(p.days.length, c.days.length);
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["Ngày", p.title, c.title, "Cuộc gọi", "Tỷ lệ", "NV Nghe", "Cuộc gọi / NV Nghe", "NV Gọi", "XL / NV Gọi"].forEach((x, i) =>
      tr0.append(el("th", i < 3 ? "l" : "", x)));
    t.append(tr0);
    const cell = (a, b, f) => {
      const td = el("td");
      td.append(el("span", "", f(a)));
      const s = el("span", "vs", b === undefined ? "" : `so sánh: ${f(b)}`);
      td.append(s);
      return td;
    };
    for (let i = 0; i < n; i++) {
      const ra = p.days[i], rb = c.days[i];
      const a = ra ? dayTot(ra) : null, b = rb ? dayTot(rb) : null;
      const tr = el("tr");
      tr.append(el("td", "l", `Ngày ${i + 1}`),
        el("td", "l", ra ? `${wd(ra.date)} ${dmy(ra.date)}${ra.lunar ? ` (ÂL ${ra.lunar})` : ""}` : "–"),
        el("td", "l", rb ? `${wd(rb.date)} ${dmy(rb.date)}${rb.lunar ? ` (ÂL ${rb.lunar})` : ""}` : "–"));
      const g = (o, k) => (o ? o[k] : null);
      tr.append(cell(g(a, "total"), b ? b.total : null, num), cell(g(a, "rate"), b ? b.rate : null, pct),
        cell(g(a, "nghe"), b ? b.nghe : null, num),
        cell(a && a.nghe ? a.total / a.nghe : null, b && b.nghe ? b.total / b.nghe : null, num),
        cell(g(a, "goi"), b ? b.goi : null, num),
        cell(a && a.goi && typeof a.xl === "number" ? a.xl / a.goi : null, b && b.goi && typeof b.xl === "number" ? b.xl / b.goi : null, num));
      t.append(tr);
    }
    const ta = perTot(p), tb = perTot(c);
    const tr = el("tr", "tot");
    tr.append(el("td", "l", "Cả đợt"), el("td", "l", `${p.days.length} ngày`), el("td", "l", `${c.days.length} ngày`),
      cell(ta.total, tb.total, num), cell(ta.rate, tb.rate, pct), cell(ta.nghe, tb.nghe, num),
      cell(ta.callPerNghe, tb.callPerNghe, num), cell(ta.goi, tb.goi, num), cell(ta.perGoi, tb.perGoi, num));
    t.append(tr);
    const w = el("div", "hl-tw"); w.append(t);
    sec.append(w);
    return sec;
  };

  // ---------- theo ngày ----------
  const renderDays = (p) => {
    const sec = el("section", "hl-sec");
    sec.append(el("h2", "", "📅 Theo ngày"), el("p", "hint", "Bấm ▸ để xem riêng từng đầu số. Tỷ lệ = ĐƯ / (ĐƯ + CĐƯ), không tính cuộc Nháy."));
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["", "Ngày", "ÂL", "Gọi", "CĐƯ", "Nháy", "ĐƯ", "Tỷ lệ", "NV Nghe", "ĐƯ / NV", "NV Gọi", "Tổng XL", "XL / NV", "Người trực (Nghe / Gọi)"]
      .forEach((x, i) => tr0.append(el("th", i === 1 || i === 13 ? "l" : "", x)));
    t.append(tr0);
    p.days.forEach((r) => {
      const d = dayTot(r);
      const tr = el("tr");
      const ex = el("td", "ex", "▸");
      const who = el("td", "wrap", `${[].concat(r.nghe || [], r.p2 || []).join(", ") || "–"} / ${(r.goi || []).join(", ") || "–"}`);
      tr.append(ex, el("td", "l", `${wd(r.date)} ${dmy(r.date)}`), el("td", "", r.lunar || ""), el("td", "", num(d.total)),
        el("td", "", num(d.cdu)), el("td", "", num(d.nhay)), el("td", "", num(d.du)));
      const rt = el("td"); rt.append(ratePill(d.rate)); tr.append(rt);
      tr.append(el("td", "", d.nghe), el("td", "", d.nghe ? num(d.du / d.nghe) : "–"), el("td", "", d.goi),
        el("td", "", num(d.xl)), el("td", "", d.goi && typeof d.xl === "number" ? num(d.xl / d.goi) : "–"), who);
      t.append(tr);
      const subs = Object.entries(r.br || {}).map(([name, b]) => {
        const s = el("tr", "sub"); s.hidden = true;
        s.append(el("td"), el("td", "l", `↳ ${name}`), el("td"), el("td", "", num(b.total)), el("td", "", num(b.cdu)),
          el("td", "", num(b.nhay)), el("td", "", num(b.du)), el("td", "", pct(rateOf(b))), el("td"), el("td"), el("td"), el("td"), el("td"),
          el("td", "wrap", r.queues ? `hàng đợi ${r.queues}` : ""));
        t.append(s);
        return s;
      });
      ex.addEventListener("click", () => { const open = ex.textContent === "▸"; ex.textContent = open ? "▾" : "▸"; subs.forEach((s) => { s.hidden = !open; }); });
    });
    const tt = perTot(p);
    const tr = el("tr", "tot");
    tr.append(el("td"), el("td", "l", "Cả đợt"), el("td"), el("td", "", num(tt.total)), el("td", "", num(tt.cdu)), el("td", "", num(tt.nhay)),
      el("td", "", num(tt.du)));
    const rt = el("td"); rt.append(ratePill(tt.rate)); tr.append(rt);
    tr.append(el("td", "", tt.nghe), el("td", "", num(tt.perNghe)), el("td", "", tt.goi), el("td", "", num(tt.xl)), el("td", "", num(tt.perGoi)), el("td"));
    t.append(tr);
    const w = el("div", "hl-tw"); w.append(t); sec.append(w);
    return sec;
  };

  // ---------- theo giờ (SVG) ----------
  const SVG = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs, text) => {
    const n = document.createElementNS(SVG, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const hourly = (p, day) => {
    const out = {};
    p.days.filter((r) => day === "all" || r.date === day).forEach((r) => {
      Object.entries(r.hourly || {}).forEach(([h, v]) => {
        const o = out[h] || (out[h] = {total: 0, cdu: 0, nhay: 0, du: 0});
        for (const k in o) o[k] += v[k] || 0;
      });
    });
    return out;
  };
  const renderHours = (p, c) => {
    const sec = el("section", "hl-sec");
    sec.append(el("h2", "", "⏰ Theo giờ"), el("p", "hint", "Mỗi cột là 1 khung giờ (8 = 8:00–8:59). Xem giờ nào đông để dồn người vào. "
      + (c ? `Chấm tròn = số cuộc cùng khung giờ của "${c.title}" (trung bình mỗi ngày nếu chọn Cả đợt).` : "")));
    const chips = el("div", "hl-chips");
    [["all", "Cả đợt (cộng các ngày)"]].concat(p.days.map((r) => [r.date, `${wd(r.date)} ${dm(r.date)}`])).forEach(([v, label]) => {
      const b = el("button", "chip", label); b.type = "button"; b.setAttribute("aria-pressed", String(S.day === v));
      b.addEventListener("click", () => { S.day = v; render(); });
      chips.append(b);
    });
    sec.append(chips);
    const H = hourly(p, S.day);
    const hours = [];
    for (let h = 8; h <= 20; h++) hours.push(String(h));
    let ref = null;
    if (c) {
      const idx = S.day === "all" ? -1 : p.days.findIndex((r) => r.date === S.day);
      const cd = idx >= 0 ? (c.days[idx] ? c.days[idx].date : null) : "all";
      if (cd) {
        ref = hourly(c, cd);
        if (cd === "all") {           // so theo trung bình / ngày cho công bằng khi 2 đợt khác số ngày
          const k = p.days.length / c.days.length;
          Object.values(ref).forEach((o) => { for (const x in o) o[x] *= k; });
        }
      }
    }
    const maxV = Math.max(1, ...hours.map((h) => (H[h] ? H[h].total : 0)), ...hours.map((h) => (ref && ref[h] ? ref[h].total : 0)));
    const W = 760, HT = 260, L = 40, B = 26, T = 10, bw = (W - L - 10) / hours.length;
    const svg = sv("svg", {viewBox: `0 0 ${W} ${HT}`, class: "hl-chart", role: "img", "aria-label": "Số cuộc gọi theo giờ"});
    const y = (v) => HT - B - (v / maxV) * (HT - B - T);
    for (let i = 0; i <= 4; i++) {
      const v = maxV * i / 4;
      svg.append(sv("line", {x1: L, x2: W - 6, y1: y(v), y2: y(v), class: "grid"}), sv("text", {x: L - 6, y: y(v) + 4, "text-anchor": "end"}, num(v)));
    }
    hours.forEach((h, i) => {
      const o = H[h] || {total: 0, cdu: 0, nhay: 0, du: 0};
      const x = L + i * bw + bw * 0.15, w = bw * 0.7;
      let base = 0;
      [["du", "var(--du)"], ["cdu", "var(--cdu)"], ["nhay", "var(--nhay)"]].forEach(([k, col]) => {
        const v = o[k] || 0;
        if (!v) return;
        const r = sv("rect", {x, width: w, y: y(base + v), height: Math.max(0, y(base) - y(base + v)), fill: col, rx: 2});
        r.append(sv("title", {}, `${h}h: ${k === "du" ? "ĐƯ" : k === "cdu" ? "CĐƯ" : "Nháy"} ${v}`));
        svg.append(r);
        base += v;
      });
      const rate = rateOf(o);
      const tip = sv("rect", {x: L + i * bw, width: bw, y: T, height: HT - B - T, fill: "transparent"});
      tip.append(sv("title", {}, `${h}:00–${h}:59 · ${o.total} cuộc · ĐƯ ${o.du} · CĐƯ ${o.cdu} · Nháy ${o.nhay} · tỷ lệ ${pct(rate)}`
        + (ref && ref[h] ? ` · đợt so sánh ~${Math.round(ref[h].total)} cuộc` : "")));
      svg.append(tip);
      if (o.total) svg.append(sv("text", {x: x + w / 2, y: y(base) - 4, "text-anchor": "middle"}, num(o.total)));
      if (ref && ref[h]) svg.append(sv("circle", {cx: x + w / 2, cy: y(ref[h].total), r: 4.5, fill: "var(--bar2)", stroke: "var(--card)", "stroke-width": 1.5}));
      svg.append(sv("text", {x: x + w / 2, y: HT - 8, "text-anchor": "middle"}, `${h}h`));
    });
    sec.append(svg);
    const lg = el("div", "hl-legend");
    [["var(--du)", "Đã đáp ứng"], ["var(--cdu)", "Chưa đáp ứng"], ["var(--nhay)", "Nháy máy"]].concat(ref ? [["var(--bar2)", "Đợt so sánh (tổng)"]] : [])
      .forEach(([c2, t2]) => { const s = el("span"); const i = el("i"); i.style.background = c2; s.append(i, document.createTextNode(t2)); lg.append(s); });
    sec.append(lg);
    // giờ có tỷ lệ thấp nhất
    const worst = hours.map((h) => [h, H[h]]).filter(([, o]) => o && o.du + o.cdu >= 5).sort((a, b) => rateOf(a[1]) - rateOf(b[1]))[0];
    if (worst && rateOf(worst[1]) * 100 < TH)
      sec.append(el("p", "hl-note", `⚠ Khung ${worst[0]}h có tỷ lệ thấp nhất: ${pct(rateOf(worst[1]))} (${worst[1].cdu} cuộc chưa đáp ứng) – nên tăng người Nghe giờ này.`));
    return sec;
  };

  // ---------- theo người ----------
  const renderPeople = (p) => {
    const sec = el("section", "hl-sec");
    sec.append(el("h2", "", "🏅 Theo người"));
    if (!hasPeople(p)) {
      sec.append(el("p", "hint", "Đợt này được lấy số liệu trước khi có số theo từng người. Người quản lý vào Xếp lịch trực → Lịch trực Lễ → "
        + "mục 5 bấm Lấy lại số liệu của đợt để có bảng này."));
      return sec;
    }
    sec.append(el("p", "hint", "Nghe: số cuộc mỗi người đã đáp ứng (theo máy lẻ, tổng đài). Gọi đi / xử lý: số hồ sơ Work 59 đã xử lý (CCS, mốc 21h30). "
      + "Vạch đứng = mức trung bình của nhóm. Chỉ để tham khảo – ngày lễ mỗi người có ca, giờ trực khác nhau."));
    const tabs = el("div", "hl-tabs");
    [["nghe", "📞 Nghe – cuộc gọi đã đáp ứng"], ["xl", "📂 Xử lý hồ sơ (Work 59)"]].forEach(([v, label]) => {
      const b = el("button", "chip", label); b.type = "button"; b.setAttribute("aria-pressed", String(S.rank === v));
      b.addEventListener("click", () => { S.rank = v; render(); });
      tabs.append(b);
    });
    sec.append(tabs);
    const {list, unknownDu} = people(p);
    const key = S.rank === "nghe" ? "du" : "xl";
    const rows = list.filter((x) => x[key] > 0).sort((a, b) => b[key] - a[key]);
    if (!rows.length) { sec.append(el("p", "hl-note", "Chưa có số liệu.")); return sec; }
    const max = rows[0][key];
    const avg = rows.reduce((s, x) => s + x[key], 0) / rows.length;
    const q = S.q.toLowerCase();
    const rank = el("div", "hl-rank");
    rows.forEach((x, i) => {
      const hit = x.key === ME || (q && (x.key.includes(q) || nameOf(x.acc).toLowerCase().includes(q)));
      const row = el("div", `hl-person${i < 3 ? ` medal-${i + 1}` : ""}${hit ? " me" : ""}`);
      const no = el("div", "no"); no.append(el("span", "", i + 1));
      const nm = el("div", "nm");
      nm.append(el("b", "", nameOf(x.acc) || x.acc),
        el("small", "", `${nameOf(x.acc) ? `${x.acc} · ` : ""}${x.nghe ? `${x.nghe} ngày Nghe` : ""}${x.nghe && x.goi ? " · " : ""}${x.goi ? `${x.goi} ngày Gọi` : ""}`
          + (!x.nghe && !x.goi ? "không có trong lịch lễ" : "")));
      const tr = el("div", "track");
      const f = el("div", "fill"); f.style.width = `${(x[key] / max) * 100}%`;
      if (S.rank === "xl") f.style.background = "var(--bar2)";
      const a = el("div", "avg"); a.style.left = `${(avg / max) * 100}%`; a.title = `Trung bình ${num(avg)}`;
      tr.append(f, a);
      const days = S.rank === "nghe" ? x.nghe : x.goi;
      const val = el("div", "val", num(x[key]));
      val.append(el("small", "", days ? `${num(x[key] / days)} / ngày` : ""));
      row.append(no, nm, tr, val);
      if (x.key === ME) row.title = "Đây là bạn";
      rank.append(row);
    });
    sec.append(rank);
    sec.append(el("p", "hl-note", `Trung bình ${num(avg)} ${S.rank === "nghe" ? "cuộc" : "hồ sơ"} / người · ${rows.length} người`
      + (S.rank === "nghe" && unknownDu ? ` · ${num(unknownDu)} cuộc ở máy lẻ chưa có trong danh bạ (không xếp hạng)` : "")));
    return sec;
  };

  // ---------- lịch sử 1 NV qua các đợt ----------
  const renderHistory = () => {
    const q = S.q.toLowerCase();
    if (!q) return null;
    const rows = [];
    filtered().forEach((p) => {
      const {list} = people(p);
      const me = list.find((x) => x.key === q) || list.find((x) => x.key.includes(q) || nameOf(x.acc).toLowerCase().includes(q));
      if (!me) return;
      const rk = (k) => {
        const s = list.filter((x) => x[k] > 0).sort((a, b) => b[k] - a[k]);
        const i = s.findIndex((x) => x.key === me.key);
        return i < 0 ? "–" : `${i + 1}/${s.length}`;
      };
      rows.push({p, me, rkDu: rk("du"), rkXl: rk("xl"), has: hasPeople(p)});
    });
    const sec = el("section", "hl-sec");
    const who = rows[0] ? rows[0].me.acc : S.q;
    sec.append(el("h2", "", `👤 ${nameOf(who) || who} qua các đợt lễ`), el("p", "hint", "Theo bộ lọc năm / loại lễ đang chọn. Hạng = vị trí trong đợt đó."));
    if (!rows.length) { sec.append(el("p", "hl-note", "Không thấy người này trong các đợt đang lọc.")); return sec; }
    const t = el("table", "hl-t");
    const tr0 = el("tr");
    ["Đợt lễ", "Ngày trực", "Ngày Nghe", "Cuộc ĐƯ", "Hạng Nghe", "Ngày Gọi", "Hồ sơ XL", "Hạng XL"].forEach((x, i) => tr0.append(el("th", i < 2 ? "l" : "", x)));
    t.append(tr0);
    rows.forEach(({p, me, rkDu, rkXl, has}) => {
      const tr = el("tr");
      const a = el("td", "l"); const link = el("a", "", p.title); link.href = "#"; a.append(link);
      link.addEventListener("click", (e) => { e.preventDefault(); S.pid = p.id; S.day = "all"; render(); window.scrollTo({top: 0, behavior: "smooth"}); });
      tr.append(a, el("td", "l", [...new Set(me.dates)].map(dm).join(", ") || "–"), el("td", "", me.nghe),
        el("td", "", has ? num(me.du) : "?"), el("td", "", has ? rkDu : "?"), el("td", "", me.goi),
        el("td", "", has ? num(me.xl) : "?"), el("td", "", has ? rkXl : "?"));
      t.append(tr);
    });
    const w = el("div", "hl-tw"); w.append(t); sec.append(w);
    if (rows.some((r) => !r.has)) sec.append(el("p", "hl-note", "? = đợt lấy số liệu trước khi có số theo người."));
    return sec;
  };

  // ---------- vẽ ----------
  const render = (keepFocus) => {
    const active = keepFocus ? document.activeElement : null;
    const caret = active && active.selectionStart;
    root.replaceChildren(renderBar());
    if (!P.length) {
      root.append(el("div", "hl-empty", "Chưa có số liệu đợt lễ nào. Người quản lý lấy số liệu ở Xếp lịch trực → Lịch trực Lễ → mục 5."));
      return;
    }
    const list = filtered();
    root.append(el("p", "count", `${list.length} / ${P.length} đợt lễ${S.q ? ` có "${S.q}"` : ""}`));
    if (!list.length) { root.append(el("div", "hl-empty", "Không có đợt lễ nào khớp bộ lọc.")); return; }
    root.append(renderPeriods(list));
    const hist = renderHistory();
    if (hist) root.append(hist);
    const p = byId(S.pid) || list[0];
    const c = cmpOf(p);
    root.append(renderOverview(p, c), renderCompare(p, c), renderHours(p, c), renderPeople(p), renderDays(p));
    if (keepFocus) {
      const q = root.querySelector(".search input");
      if (q) { q.focus(); try { q.setSelectionRange(caret, caret); } catch (e) { /* */ } }
    }
  };
  pickFirst();
  render();
})();
