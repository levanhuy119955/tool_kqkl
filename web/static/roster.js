/* Xếp lịch trực Phòng 1 – giao diện web của cửa sổ xếp lịch desktop (main_roster_demo.py).
   data-mode="plan"   : tab "Lập lịch tuần"  (chuẩn bị -> xếp tự động -> sửa bản nháp -> phân việc T7/CN -> chốt / xuất / nhập CCS)
   data-mode="config" : tab "Cấu hình NV & ca trực" (NV Phòng 1, phụ trách + mốc tuần, ca trực)
   Máy chủ: /api/roster/groups/{gid}/... (web/server.py + web/roster.py). */
(() => {
  const root = document.querySelector("[data-roster-app]");
  if (!root) return;
  const MODE = root.dataset.mode;
  const csrf = document.body.dataset.csrf || "";
  const toast = (msg, isError = false) => (window.ppcToast ? window.ppcToast(msg, isError) : alert(msg));
  let groups = [];
  try { groups = JSON.parse(root.dataset.groups || "[]"); } catch { groups = []; }

  // ---------- tiện ích ----------
  const el = (tag, cls = "", text = "") => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== "") node.textContent = text;
    return node;
  };
  const button = (text, cls, title, onClick) => {
    const b = el("button", cls || "button-secondary", text);
    b.type = "button";
    if (title) b.title = title;
    if (onClick) b.addEventListener("click", onClick);
    return b;
  };
  const help = (text) => el("p", "rs-help", text);
  const helpButton = () => {
    const b = el("button", "help-button", "?");
    b.type = "button";
    b.dataset.helpTopic = "task.xep_lich";
    b.title = "Hướng dẫn xếp lịch: các bước, ví dụ, chế độ nhập CCS";
    return b;
  };
  const errorText = (data, fallback) => {
    const detail = data && data.detail;
    if (detail && typeof detail === "object") {
      return [detail.message, ...(detail.errors || [])].filter(Boolean).join("\n");
    }
    return detail || fallback;
  };
  const api = async (path, {method = "GET", body = null, raw = false} = {}) => {
    const response = await fetch(path, {
      method,
      headers: body ? {"Content-Type": "application/json", "X-CSRF-Token": csrf} : {"X-CSRF-Token": csrf},
      body: body ? JSON.stringify(body) : null,
    });
    if (raw) {
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(errorText(data, "Không thực hiện được."));
      }
      return response;
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorText(data, "Không thực hiện được."));
    return data;
  };
  const groupPath = (suffix) => `/api/roster/groups/${encodeURIComponent(state.groupId)}${suffix}`;
  const lower = (s) => String(s || "").toLowerCase();
  const fmtDate = (iso) => { const [y, m, d] = iso.split("-"); return `${d}/${m}/${y}`; };
  const dayKind = (iso) => { const wd = new Date(`${iso}T00:00:00`).getDay(); return wd === 6 ? "sat" : wd === 0 ? "sun" : "wd"; };

  const state = {
    groupId: groups[0]?.id ?? null,
    base: "",
    data: null,            // /state
    draft: null,           // {cells:{"iso|sid":[acc]}, group, swap_notes, lead, lead_note, parity, boost}
    work: {},              // {"acc|iso|sid": {primary, extras}}
    checks: null,          // {conflicts, unknown, offlist, sessions}
    warnings: [],
    viewing: "",           // "finalized" | "new" | ""
    dirty: false,
    cfg: null,             // chế độ cấu hình: bản đang sửa
  };

  // ---------- khung chung: chọn nhóm ----------
  const groupPicker = () => {
    if (groups.length <= 1) return null;
    const label = el("label", "rs-inline", "Nhóm ");
    const select = el("select");
    select.title = "Nhóm có dữ liệu lịch trực riêng (NV, ca, lịch đã chốt).";
    groups.forEach((g) => select.add(new Option(g.name, g.id, false, String(g.id) === String(state.groupId))));
    select.addEventListener("change", () => {
      if (state.dirty && !window.confirm("Đổi nhóm sẽ bỏ thay đổi chưa lưu. Tiếp tục?")) { select.value = state.groupId; return; }
      state.groupId = select.value;
      load();
    });
    label.append(select);
    return label;
  };

  const loadState = async () => {
    state.data = await api(groupPath(`/state?base=${encodeURIComponent(state.base || "")}`));
    state.base = state.data.base;
    if (state.data.fetched_options) toast("Đã cập nhật danh sách dòng ca / ca bộ chia việc lấy từ CCS.");
  };

  const load = async () => {
    if (state.groupId === null) {
      root.replaceChildren(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền dùng task này."));
      return;
    }
    root.replaceChildren(el("div", "empty-state", "Đang tải…"));
    try {
      if (typeof hol !== "undefined") Object.assign(hol, {data: null, cells: null, work: {}, warnings: [], dirty: false, viewing: "", dup: []});
      await loadState();
      if (MODE === "config") {
        state.cfg = JSON.parse(JSON.stringify(state.data.cfg));
        state.dirty = false;
        renderConfig();
      } else {
        startDraft();
        renderPlan();
      }
    } catch (error) {
      root.replaceChildren(el("div", "empty-state", error.message));
    }
  };

  // ---------- lượt chạy CCS (đọc lịch / lấy ca / nhập CCS): theo dõi tại chỗ ----------
  const watchRun = (run, statusBox, onDone) => {
    if (window.ppcRunProgress) { window.ppcRunProgress(run, statusBox, {onDone}); return; }    // khung tiến độ chung (app.js)
    const show = (text, cls = "") => { statusBox.className = `rs-run-status ${cls}`; statusBox.textContent = text; };
    show(`Lượt #${run.id} đang xếp hàng… (xem log đầy đủ ở tab Lịch sử)`);
    const tick = async () => {
      try {
        const data = await api(`/api/runs/${run.id}`);
        const log = await api(`/api/runs/${run.id}/log?tail=1`).catch(() => ({lines: []}));
        const last = (log.lines || []).slice(-1)[0];
        const status = data.run.status;
        if (["completed", "failed", "stopped"].includes(status)) {
          const ok = status === "completed";
          show(`Lượt #${run.id} ${ok ? "xong" : status === "failed" ? "LỖI" : "đã dừng"}: ${data.run.summary || data.run.error || ""}`,
               ok ? "is-ok" : "is-error");
          if (onDone) onDone(ok);
          return;
        }
        const label = status === "waiting_input" ? "chờ bạn trả lời ở 🔔" : status === "queued" ? "đang xếp hàng" : "đang chạy";
        show(`Lượt #${run.id} ${label}${last ? ` – ${last.text || last}` : ""}`);
      } catch { /* mạng chập chờn: thử lại */ }
      window.setTimeout(tick, 2500);
    };
    window.setTimeout(tick, 1500);
  };

  // =====================================================================================
  //                                   LẬP LỊCH TUẦN
  // =====================================================================================
  const shiftsOf = () => state.data.cfg.shifts.filter((s) => s.days !== "hol");
  const shiftById = (sid) => state.data.cfg.shifts.find((s) => s.id === sid);
  const staffByAcc = () => Object.fromEntries(state.data.cfg.staff.map((s) => [lower(s.acc), s]));
  const groupLabel = (g) => Object.fromEntries(state.data.labels.groups)[g] || g;
  const configPrimary = (acc) => {
    const s = staffByAcc()[lower(acc)];
    const gs = s ? s.groups : [];
    return ["nghe", "goi", "mail", "chat"].find((g) => gs.includes(g)) || "nghe";
  };
  const allowedGroups = (acc) => {
    const s = staffByAcc()[lower(acc)];
    const all = state.data.labels.groups.map(([g]) => g);
    if (!s) return all;
    const got = all.filter((g) => s.groups.includes(g));
    return got.length ? got : ["nghe"];
  };
  const cellApplies = (iso, shift) => dayKind(iso) === shift.days && !state.data.holiday_dates.includes(iso);

  const startDraft = () => {
    const info = state.data.info;
    const fin = state.data.finalized;
    if (fin) {
      state.draft = fin.draft;
      state.work = fin.work || {};
      state.viewing = "finalized";
    } else {
      state.draft = {cells: {}, group: info.group, swap_notes: info.swap_notes, lead: info.lead,
                     lead_note: info.lead_note, parity: info.parity, boost: false};
      state.work = {};
      state.viewing = "";
    }
    state.checks = null;
    state.warnings = fin ? [...(fin.draft.warnings || [])] : [];     // gồm ghi chú 'đồng bộ từ CCS' của lịch đã chốt
    state.dirty = false;
  };

  const draftPayload = () => ({base: state.base, draft: state.draft, work: state.work});

  let checkTimer = null;
  const scheduleCheck = () => {
    window.clearTimeout(checkTimer);
    checkTimer = window.setTimeout(async () => {
      try {
        state.checks = await api(groupPath("/check"), {method: "POST", body: draftPayload()});
        paintChecks();
        renderSessions();
      } catch (error) { toast(error.message, true); }
    }, 400);
  };

  const markDraftChanged = () => {
    state.dirty = true;
    syncWork();
    renderDraftTable();
    renderWork();
    scheduleCheck();
  };

  // Phân việc: mỗi (acc, ngày, ca) T7 / CN 1 dòng; dòng mới lấy việc chính theo cấu hình NV
  const syncWork = () => {
    const days = [state.data.dates.sat, state.data.dates.sun];
    const next = {};
    Object.entries(state.draft.cells).forEach(([key, accs]) => {
      const [iso, sid] = key.split("|");
      if (!days.includes(iso)) return;
      accs.forEach((acc) => {
        const wk = `${lower(acc)}|${iso}|${sid}`;
        next[wk] = state.work[wk] || {primary: configPrimary(acc), extras: []};
      });
    });
    state.work = next;
  };

  // Mục con của tab Lập lịch: Lịch tuần / Lịch trực Lễ / Thống kê (nhớ mục đang mở)
  let view = "week";
  try { view = window.localStorage.getItem("ppc-roster-view") || "week"; } catch { view = "week"; }
  const viewTabs = () => {
    const bar = el("div", "rs-tabs");
    [["week", "📅 Lịch tuần (T7, CN + T2-T6)"], ["holiday", "🎆 Lịch trực Lễ"], ["stats", "📊 Thống kê lượt trực"]].forEach(([id, label]) => {
      bar.append(button(label, `rs-tab${view === id ? " is-active" : ""}`, "", () => {
        if (view === id) return;
        if (view === "week" && state.dirty && !window.confirm("Rời Lịch tuần? Bản nháp chưa chốt vẫn giữ trong trang này.")) return;
        view = id;
        try { window.localStorage.setItem("ppc-roster-view", id); } catch { /* bỏ qua */ }
        renderPlan();
      }));
    });
    bar.append(helpButton());
    return bar;
  };
  const renderPlan = () => {
    if (view === "holiday") return renderHoliday();
    if (view === "stats") return renderStats();
    return renderWeek();
  };

  const renderWeek = () => {
    const d = state.data;
    const info = d.info;
    root.replaceChildren(viewTabs());

    // ---- Thanh trên: nhóm, tuần, thông tin Thứ 7 ----
    const top = el("div", "rs-top");
    const gp = groupPicker();
    if (gp) top.append(gp);
    const weekLabel = el("label", "rs-inline", "Tuần xếp ");
    const weekSelect = el("select");
    weekSelect.title = "Tuần đang xếp: Thứ 7 + Chủ nhật của tuần này và ca trực Thứ 2-6 của tuần sau. ✔ = tuần đã chốt lịch.";
    d.weeks.forEach((w) => weekSelect.add(new Option(`${w.finalized ? "✔ " : ""}${w.label}${w.current ? " (tuần này)" : ""}`,
      w.base, false, w.base === state.base)));
    weekSelect.addEventListener("change", () => {
      if (state.dirty && !window.confirm("Đổi tuần sẽ bỏ bản nháp chưa chốt. Tiếp tục?")) { weekSelect.value = state.base; return; }
      state.base = weekSelect.value;
      load();
    });
    weekLabel.append(weekSelect);
    top.append(weekLabel);
    const last = d.latest_finalized;
    if (!d.finalized && last && last.base !== state.base) {
      top.append(button(`📂 Xem lịch đã chốt gần nhất (T7 ${fmtDate(last.sat)})`, "button-secondary small-button",
        `Tuần đang chọn chưa chốt lịch. Mở tuần có Thứ 7 ${fmtDate(last.sat)} – chốt lúc ${last.at}.`, () => {
          if (state.dirty && !window.confirm("Đổi tuần sẽ bỏ bản nháp chưa chốt. Tiếp tục?")) return;
          state.base = last.base;
          load();
        }));
    }
    const parityName = d.labels.parity[info.parity] || "–";
    const chip = el("span", "rs-chip", `Thứ 7 ${fmtDate(d.dates.sat)}: nhóm ${parityName} · phụ trách ${info.lead || "?"}${info.lead_note ? ` (${info.lead_note})` : ""}`);
    chip.title = `Nhóm đi làm Thứ 7 (${info.group.length} người, đã tính đổi lịch): ${info.group.join(", ")}`;
    top.append(chip);
    root.append(top);
    if (d.hours_mismatch.length) {
      const warn = el("div", "rs-warn");
      d.hours_mismatch.forEach((m) => warn.append(el("div", "", `⚠ ${m}`)));
      root.append(warn);
    }

    // ---- 1. Chuẩn bị ----
    const prep = el("section", "task-panel rs-section");
    prep.append(el("h2", "", "1. Chuẩn bị"));
    prep.append(help("Khai báo nghỉ phép, đổi lịch Thứ 7, số người từng ca rồi bấm 🎲 Xếp tự động. Nghỉ phép / đổi lịch lưu ngay cho cả nhóm."));
    const grid = el("div", "rs-prep-grid");
    grid.append(renderLeaveBox(), renderSwapBox(), renderCountsBox());
    prep.append(grid);
    root.append(prep);

    // ---- 2. Bản nháp ----
    const draftSec = el("section", "task-panel rs-section");
    const head = el("div", "rs-head");
    head.append(el("h2", "", "2. Bản nháp"));
    const status = el("span", "rs-chip", state.viewing === "finalized"
      ? `Đang xem lịch ĐÃ CHỐT lúc ${d.finalized.at || "?"}` : state.viewing === "new" ? "Bản nháp mới – chưa chốt" : "Chưa có bản nháp");
    status.dataset.rsViewing = "";
    head.append(status);
    if (d.finalized && state.viewing !== "finalized") {
      head.append(button("📂 Mở lịch đã chốt", "button-secondary small-button",
        `Thay bản nháp đang xem bằng lịch đã chốt lúc ${d.finalized.at}.`, () => {
          if (state.dirty && !window.confirm("Bỏ bản nháp đang sửa để mở lịch đã chốt?")) return;
          startDraft(); renderPlan(); scheduleCheck();
        }));
    }
    draftSec.append(head);
    draftSec.append(help("Mỗi ô là 1 ca trong 1 ngày. Bấm ＋ để chọn người, ✖ để bỏ. Đỏ = trùng ca không được phép trong cùng ngày "
      + "hoặc acc lạ; vàng = người không có trong danh sách của ca (vẫn được, chỉ để lưu ý). Ô xám = ca không áp dụng ngày đó / ngày lễ."));
    const tableWrap = el("div", "rs-table-wrap");
    tableWrap.dataset.rsDraft = "";
    draftSec.append(tableWrap);
    const warnBox = el("div", "rs-warn");
    warnBox.dataset.rsWarnings = "";
    draftSec.append(warnBox);
    root.append(draftSec);

    // ---- 3. Phân việc T7 / CN ----
    const workSec = el("section", "task-panel rs-section");
    const wh = el("div", "rs-head");
    wh.append(el("h2", "", "3. Kéo thả & phân việc Thứ 7 – Chủ nhật"));
    wh.append(button("🎲 Chọn lại người kiêm", "button-secondary small-button",
      "Giữ việc chính đã chọn, chọn ngẫu nhiên lại người kiêm Chat / Mail theo số người kiêm của từng ca (tab Cấu hình NV & ca trực).",
      () => reassignWork(true)));
    wh.append(button("↺ Lấy lại theo cấu hình", "button-secondary small-button",
      "Bỏ mọi sửa tay: việc chính theo cấu hình NV, chọn lại người kiêm.", () => reassignWork(false)));
    workSec.append(wh);
    workSec.append(help("Kéo thẻ tên sang cột ca khác để chuyển người (giữ Ctrl khi thả = sao chép, vd làm cả ngày). Kéo từ cột "
      + "'Nhóm đi làm chưa có ca' / 'Ngoài nhóm' vào ca để thêm; kéo ra các cột đó hoặc '🗑 Bỏ khỏi ca' để bỏ. Trên mỗi thẻ: ô việc chính "
      + "(chỉ việc NV được tick ở tab Cấu hình → Nhân sự), +Chat / +Mail = kiêm thêm (bấm để bật / tắt). Ảnh gửi NV và Số liệu Thứ 7 dùng đúng phân việc này."));
    const workBox = el("div", "rs-table-wrap");
    workBox.dataset.rsWork = "";
    workSec.append(workBox);
    const sessions = el("div", "rs-sessions");
    sessions.dataset.rsSessions = "";
    workSec.append(sessions);
    root.append(workSec);

    // ---- 4. Hoàn tất ----
    const doneSec = el("section", "task-panel rs-section");
    doneSec.append(el("h2", "", "4. Chốt, xuất, nhập CCS"));
    doneSec.append(help("Thứ tự thường dùng: kiểm tra bản nháp → 🖼 Tải ảnh gửi NV (Thứ 7 – CN và ca Thứ 2 – 6 là 2 ảnh riêng) → ✔ Chốt lịch (lưu để cân đối các lần sau) → ⬆ Nhập lên CCS."));
    const pubLink = el("a", "", `${location.origin}/lich-truc/${state.groupId}`);
    pubLink.href = `/lich-truc/${encodeURIComponent(state.groupId)}`;
    pubLink.target = "_blank";
    const pubNote = help("🔗 Trang xem lịch cho NV (không cần đăng nhập, tự cập nhật ảnh mỗi lần ✔ Chốt): ");
    pubNote.append(pubLink);
    doneSec.append(pubNote);
    const actions = el("div", "rs-actions");
    const runStatus = el("div", "rs-run-status");
    actions.append(
      button("🖼 Tải ảnh Thứ 7 – CN", "button-secondary", "Ảnh lịch Thứ 7 + Chủ nhật để gửi NV qua Vala / Zalo.", (e) => exportFile("image", e.currentTarget)),
      button("🖼 Tải ảnh ca Thứ 2 – 6", "button-secondary", "Ảnh RIÊNG các ca ngày thường tuần sau (trực sớm, Ca 3, Ca 4, Ca 5, Ca 6...) – mỗi dòng 1 ca, mỗi cột 1 ngày; ca không có ai thì bỏ.", (e) => exportFile("image_wd", e.currentTarget)),
      button("📄 Tải Excel", "button-secondary", "Bảng nháp cả tuần ra Excel (ca × ngày).", (e) => exportFile("excel", e.currentTarget)),
      button("✔ Chốt lịch", "button-primary", "Lưu bản nháp + phân việc làm lịch chính thức của tuần (ghi đè lần chốt trước của các ngày này).", (e) => finalize(e.currentTarget)),
      button("⬆ Nhập lên CCS", "button-secondary", "Thêm người vào các ô ca trực trên CCS 'Tạo lịch làm việc' (chỉ thêm, không xóa người đã có). Chạy bằng tài khoản của bạn.", (e) => pushCcs(e.currentTarget, runStatus)),
    );
    doneSec.append(actions, runStatus);
    root.append(doneSec);

    renderDraftTable();
    renderWarnings();
    renderWork();
    renderSessions();
    if (Object.keys(state.draft.cells).length) scheduleCheck();
  };

  // ---- Nghỉ phép ----
  const renderLeaveBox = () => {
    const d = state.data;
    const box = el("div", "rs-box");
    box.append(el("h3", "", "Nghỉ phép"));
    const list = el("div", "rs-chips");
    const planDays = d.dates.all;
    planDays.forEach((iso) => {
      (d.leave[iso] || []).forEach((acc) => {
        const c = el("span", "rs-pill", `${d.day_labels[iso]}: ${acc}`);
        const x = button("✖", "rs-x", `Bỏ nghỉ phép của ${acc} ngày ${fmtDate(iso)}`, () => saveLeave(iso, acc, false));
        c.append(x);
        list.append(c);
      });
    });
    if (!list.children.length) list.append(el("span", "rs-muted", "Chưa có ai nghỉ trong các ngày đang xếp."));
    const row = el("div", "rs-row");
    const daySel = el("select");
    daySel.title = "Ngày nghỉ";
    planDays.forEach((iso) => daySel.add(new Option(d.day_labels[iso], iso)));
    const accIn = el("input");
    accIn.setAttribute("list", "rs-staff-list");
    accIn.placeholder = "acc, vd TaoDV";
    accIn.title = "Acc NV nghỉ (gõ vài chữ để chọn)";
    row.append(daySel, accIn, button("＋ Thêm", "button-secondary small-button", "Thêm nghỉ phép (lưu ngay)", () => {
      if (accIn.value.trim()) saveLeave(daySel.value, accIn.value.trim(), true);
    }));
    box.append(list, row, staffDatalist());
    return box;
  };
  const staffDatalist = () => {
    let dl = document.getElementById("rs-staff-list");
    if (!dl) {
      dl = el("datalist");
      dl.id = "rs-staff-list";
    }
    dl.replaceChildren();
    [...state.data.cfg.staff, ...state.data.cfg.leads].forEach((s) => dl.append(new Option(s.name ? `${s.acc} – ${s.name}` : s.acc, s.acc)));
    return dl;
  };
  const saveLeave = async (iso, acc, add) => {
    const leave = JSON.parse(JSON.stringify(state.data.leave || {}));
    const lst = (leave[iso] || []).filter((a) => lower(a) !== lower(acc));
    if (add) lst.push(acc);
    leave[iso] = lst;
    try {
      const res = await api(groupPath("/leave"), {method: "PUT", body: {leave}});
      state.data.leave = res.leave;
      toast(add ? `Đã thêm nghỉ phép ${acc} ${fmtDate(iso)}. Bấm 🎲 Xếp tự động để xếp lại.` : `Đã bỏ nghỉ phép ${acc}.`);
      renderPlan();
    } catch (error) { toast(error.message, true); }
  };

  // ---- Đổi lịch Thứ 7 ----
  const renderSwapBox = () => {
    const d = state.data;
    const info = d.info;
    const box = el("div", "rs-box rs-box-swap");
    box.append(el("h3", "", "Đổi lịch Thứ 7 tuần này"));
    const week = info.week_key;
    const mine = (d.swaps || []).filter((s) => s.week === week);
    const list = el("div", "rs-chips");
    mine.forEach((s, i) => {
      const c = el("span", "rs-pill", `${s.kind === "lead" ? "PT: " : ""}${s.off} nghỉ → ${s.on} làm thay`);
      c.append(button("✖", "rs-x", "Bỏ đổi lịch này (lưu ngay)", () => saveSwaps(mine.filter((_, k) => k !== i))));
      list.append(c);
    });
    if (!mine.length) list.append(el("span", "rs-muted", "Không đổi lịch. Tuần sau tool tự trả lượt các đổi lịch của tuần trước."));
    const row = el("div", "rs-row");
    const kind = el("select");
    kind.add(new Option("NV", "staff"));
    kind.add(new Option("Phụ trách", "lead"));
    kind.title = "Đổi lịch NV hay người phụ trách";
    const off = el("select");
    const on = el("select");
    off.title = `Người ĐẾN LƯỢT tuần này (${d.labels.parity[info.parity]}) xin nghỉ`;
    on.title = "Người tuần kia làm thay (tuần sau tự trả lượt)";
    const fill = () => {
      const pool = kind.value === "lead" ? d.cfg.leads : d.cfg.staff;
      off.replaceChildren(); on.replaceChildren();
      pool.filter((s) => s.parity === info.parity).forEach((s) => off.add(new Option(`${s.acc} (nghỉ)`, s.acc)));
      pool.filter((s) => s.parity && s.parity !== info.parity).forEach((s) => on.add(new Option(`${s.acc} (làm thay)`, s.acc)));
    };
    kind.addEventListener("change", fill);
    fill();
    row.append(kind, off, on, button("＋ Thêm", "button-secondary small-button", "Thêm đổi lịch (lưu ngay)", () => {
      if (!off.value || !on.value) return;
      saveSwaps([...mine, {kind: kind.value, off: off.value, on: on.value}]);
    }));
    box.append(list, row);
    return box;
  };
  const saveSwaps = async (list) => {
    try {
      const res = await api(groupPath("/swaps"), {method: "PUT", body: {week: state.data.info.week_key, swaps: list}});
      state.data.swaps = res.swaps;
      toast("Đã lưu đổi lịch. Bấm 🎲 Xếp tự động để xếp lại theo nhóm mới.");
      await loadState();
      state.draft.group = state.data.info.group;
      state.draft.swap_notes = state.data.info.swap_notes;
      state.draft.lead = state.data.info.lead;
      state.draft.lead_note = state.data.info.lead_note;
      renderPlan();
    } catch (error) { toast(error.message, true); }
  };

  // ---- Số người + xếp tự động ----
  const counts = {};
  let mainPlan = null;          // {sat, shifts: {sid: {chat, mail}}} – từ đề xuất đã áp dụng (chỉ cho đúng Thứ 7 đó)

  // Áp dụng đề xuất (giống _apply_suggestion desktop): hành chính sáng = Nghe + Gọi sáng + làm chính Chat/Mail;
  // ca Chiều = Nghe + Gọi chiều + làm chính Chat/Mail - số người Ca 4
  const applySuggestion = (res) => {
    const d = state.data;
    const satShifts = d.cfg.shifts.filter((s) => s.days === "sat");
    const cnt = (sid) => Number(counts[sid] ?? satShifts.find((s) => s.id === sid)?.count ?? 0) || 0;
    const done = [];
    const plan = {};
    const s = res["Sáng"];
    if (s && s.nghe !== null && s.goi !== null) {
      const m = Object.values(s.main || {}).reduce((a, b) => a + Number(b || 0), 0);
      counts[d.sat_am_id] = s.nghe + s.goi + m;
      done.push(`hành chính sáng = ${s.nghe} Nghe + ${s.goi} Gọi${m ? ` + ${m} làm chính Chat / Mail` : ""} = ${counts[d.sat_am_id]}`);
      if (m) plan[d.sat_am_id] = {...s.main};
    }
    const c = res["Chiều"];
    const pm = satShifts.find((x) => x.kind === "pm");
    if (c && c.nghe !== null && c.goi !== null && pm) {
      const m = Object.values(c.main || {}).reduce((a, b) => a + Number(b || 0), 0);
      const ca4 = satShifts.filter((x) => x.kind === "ca4").reduce((a, x) => a + cnt(x.id), 0);
      counts[pm.id] = Math.max(0, c.nghe + c.goi + m - ca4);
      done.push(`${pm.name} = ${c.nghe} Nghe + ${c.goi} Gọi${m ? ` + ${m} làm chính Chat / Mail` : ""} - ${ca4} người Ca 4 = ${counts[pm.id]}`);
      if (m) plan[pm.id] = {...c.main};
    }
    mainPlan = {sat: d.dates.sat, shifts: plan};
    toast(done.length ? `Đã áp dụng: ${done.join("; ")}. Bấm 🎲 Xếp tự động.` : "Không có buổi nào xác định được.", !done.length);
    renderPlan();
  };
  const renderSuggestion = (box) => {
    const res = state.data.suggest;
    if (!res) return;
    const panel = el("details", "rs-suggest");
    panel.open = true;
    panel.append(el("summary", "", `📊 Đề xuất số người Thứ 7 ${fmtDate(res.sat)}`));
    const pre = el("pre", "rs-pre", (res.lines || []).join("\n"));
    panel.append(pre);
    const can = ["Sáng", "Chiều"].some((k) => res[k] && res[k].nghe !== null && res[k].goi !== null);
    const acts = el("div", "rs-actions");
    const apply = button("✔ Áp dụng vào 'Số người lần này'", "button-primary small-button",
      "Hành chính sáng = NV Nghe + NV Gọi buổi sáng (người trực sớm tính trong số này) + người làm CHÍNH Chat / Mail; "
      + "ca Chiều = NV Nghe + NV Gọi buổi chiều + làm chính Chat / Mail, trừ số người Ca 4. Áp dụng xong bấm 🎲 Xếp tự động.",
      () => applySuggestion(res));
    apply.disabled = !can;
    acts.append(apply);
    if (res.boost_hint) acts.append(el("span", "rs-warn-inline", `⚠ ${res.boost_hint}`));
    panel.append(acts);
    box.append(panel);
  };
  const renderCountsBox = () => {
    const d = state.data;
    const box = el("div", "rs-box rs-box-wide");
    box.append(el("h3", "", "Số người lần này"));
    // Bảng kẻ ô: nhóm theo ngày (Thứ 7 / Chủ nhật / Thứ 2-6), mỗi ca 1 dòng – cột Mặc định (tab Cấu hình) + Lần này
    const daysLabel = Object.fromEntries(d.labels.days);
    const table = el("table", "rs-table rs-counts-table");
    const head = el("tr");
    ["Ngày", "Ca trực", "Mặc định", "Lần này"].forEach((t) => head.append(el("th", "", t)));
    const thead = el("thead"); thead.append(head); table.append(thead);
    const tbody = el("tbody");
    ["sat", "sun", "wd"].forEach((dk) => {
      const list = shiftsOf().filter((s) => s.days === dk);
      list.forEach((s, i) => {
        const tr = el("tr");
        if (i === 0) {
          const th = el("th", "rs-count-day", daysLabel[dk]);
          th.rowSpan = list.length;
          tr.append(th);
        }
        const name = el("td", "", s.name);
        if (!s.push) name.append(el("small", "rs-muted", " (không nhập CCS)"));
        tr.append(name);
        tr.append(el("td", "rs-center rs-muted", s.id === d.sat_am_id && !s.count ? "cả nhóm" : String(s.count)));
        const td = el("td", "rs-center");
        const inp = el("input");
        inp.type = "number"; inp.min = "0"; inp.max = "50"; inp.className = "rs-num";
        inp.value = counts[s.id] ?? s.count;
        inp.title = s.id === d.sat_am_id
          ? "Hành chính sáng Thứ 7: 0 = cả nhóm đi làm (không giới hạn). Thiếu người thì lấy thêm người ca Chiều."
          : `Số người ca này lần này (mặc định ${s.count} ở tab Cấu hình). Chỉ áp dụng cho lần xếp này.`;
        inp.addEventListener("change", () => {
          counts[s.id] = Math.max(0, Number(inp.value) || 0);
          tr.classList.toggle("is-changed", counts[s.id] !== s.count);
        });
        if ((counts[s.id] ?? s.count) !== s.count) tr.classList.add("is-changed");
        td.append(inp); tr.append(td);
        tbody.append(tr);
      });
    });
    table.append(tbody);
    const tableWrap = el("div", "rs-table-wrap"); tableWrap.append(table);
    box.append(tableWrap, el("div", "rs-muted", "Dòng tô vàng = số người lần này khác mặc định."));
    const opts = el("div", "rs-row");
    const boost = el("label", "rs-check");
    const boostBox = el("input"); boostBox.type = "checkbox"; boostBox.checked = Boolean(state.draft.boost);
    boost.append(boostBox, document.createTextNode(" Tăng cường cả bộ phận Thứ 7"));
    boost.title = "Nhóm tuần này: trực như thường, còn lại tất cả vào ca Chiều (cả ngày); nhóm nghỉ đi buổi sáng (không nhập CCS).";
    const hist = el("label", "rs-check");
    const histBox = el("input"); histBox.type = "checkbox"; histBox.checked = true;
    hist.append(histBox, document.createTextNode(" Cân đối theo lịch CCS đã đọc"));
    const h = d.history;
    hist.title = h ? `Lịch CCS ${h.weeks} tuần trước tuần ${fmtDate(h.base)}, đọc lúc ${h.at} bởi ${h.by}.` : "Chưa đọc lịch CCS – bấm 📥 Đọc lịch CCS.";
    opts.append(boost, hist);
    box.append(opts);
    const hrow = el("div", "rs-row");
    hrow.append(el("span", "rs-muted", h ? `Lịch CCS: ${h.weeks} tuần trước tuần ${fmtDate(h.base)} (đọc lúc ${h.at})` : "Lịch CCS: chưa đọc"));
    const weeksIn = el("input"); weeksIn.type = "number"; weeksIn.min = "1"; weeksIn.max = "26"; weeksIn.value = h?.weeks || 4;
    weeksIn.className = "rs-num"; weeksIn.title = "Số tuần đọc lịch CCS trước tuần đang xếp (mặc định 4)";
    const histStatus = el("div", "rs-run-status");
    hrow.append(weeksIn, button("📥 Đọc lịch CCS", "button-secondary small-button",
      "Đọc lịch làm việc CCS các tuần trước (tài khoản của bạn, Chrome ẩn): Chủ nhật xoay vòng đúng người kế tiếp, Thứ 7 cân đối ai làm ít hơn.",
      async (e) => {
        e.currentTarget.disabled = true;
        try {
          const res = await api(groupPath("/ccs/read_history"), {method: "POST", body: {base: state.base, weeks: Number(weeksIn.value) || 4}});
          watchRun(res.run, histStatus, async (ok) => { if (ok) { await loadState(); renderPlan(); } });
        } catch (error) { toast(error.message, true); e.currentTarget.disabled = false; }
      }));
    box.append(hrow, histStatus);
    const go = button("🎲 Xếp tự động", "button-primary", "Xếp Thứ 7, Chủ nhật tuần này + ca Thứ 2-6 tuần sau theo cấu hình; bản nháp hiện tại bị thay.", async (e) => {
      if ((state.dirty || state.viewing === "finalized") && !window.confirm("Xếp lại sẽ thay bản nháp đang xem. Tiếp tục?")) return;
      e.currentTarget.disabled = true;
      try {
        const res = await api(groupPath("/schedule"), {method: "POST", body: {
          base: state.base, counts, boost: boostBox.checked, use_history: histBox.checked,
          main: mainPlan && mainPlan.sat === d.dates.sat ? mainPlan.shifts : null}});
        state.draft = res.draft;
        state.work = res.work;
        state.warnings = res.warnings;
        state.checks = res.checks;
        state.viewing = "new";
        state.dirty = true;
        renderPlan();
        toast("Đã xếp bản nháp – kiểm tra, sửa tay nếu cần rồi chốt.");
      } catch (error) { toast(error.message, true); }
      e.currentTarget.disabled = false;
    });
    const sugStatus = el("div", "rs-run-status");
    const sug = button("📊 Đề xuất số người", "button-secondary",
      "Tính số NV Nghe / Gọi cần cho Thứ 7 này để đạt tỷ lệ đáp ứng (số cuộc các Thứ 7 trước – MySQL, số NV Nghe – sheet Số liệu Thứ 7). "
      + "Chạy nền vài chục giây, xong hiện bảng đề xuất để áp dụng.", async (e) => {
        e.currentTarget.disabled = true;
        const btn = e.currentTarget;
        try {
          const res = await api(groupPath("/ccs/suggest"), {method: "POST", body: {base: state.base, extra: {counts, boost: boostBox.checked}}});
          watchRun(res.run, sugStatus, async (ok) => { btn.disabled = false; if (ok) { await loadState(); renderPlan(); } });
        } catch (error) { toast(error.message, true); btn.disabled = false; }
      });
    const acts = el("div", "rs-actions");
    acts.append(go, sug);
    box.append(acts, sugStatus);
    renderSuggestion(box);
    if (mainPlan && mainPlan.sat === d.dates.sat && Object.keys(mainPlan.shifts).length) {
      box.append(el("div", "rs-muted", "Đã áp dụng đề xuất: lần 🎲 Xếp tự động tới sẽ chọn người làm CHÍNH Chat / Mail ở ca Thứ 7 đủ người."));
    }
    return box;
  };

  // ---- Bảng nháp ----
  const renderDraftTable = () => {
    const wrap = root.querySelector("[data-rs-draft]");
    if (!wrap) return;
    const d = state.data;
    const table = el("table", "rs-table");
    const thead = el("thead");
    const hr = el("tr");
    hr.append(el("th", "", "Ca"));
    d.dates.all.forEach((iso) => {
      const th = el("th", d.holiday_dates.includes(iso) ? "is-holiday" : "", d.day_labels[iso]);
      if (d.holiday_dates.includes(iso)) th.title = "Ngày lễ (theo tab Cấu hình → Ngày lễ & mục tiêu) – xếp ở Lịch trực Lễ";
      hr.append(th);
    });
    thead.append(hr);
    table.append(thead);
    const tbody = el("tbody");
    shiftsOf().forEach((shift) => {
      const tr = el("tr");
      const name = el("th", "rs-shift", shift.name);
      if (!shift.push) name.append(el("small", "", " (không nhập CCS)"));
      name.title = `${shift.ccs_row || "chưa chọn dòng ca CCS"} · mặc định ${shift.count} người`;
      tr.append(name);
      d.dates.all.forEach((iso) => {
        const td = el("td");
        if (!cellApplies(iso, shift)) { td.className = "is-off"; tr.append(td); return; }
        const key = `${iso}|${shift.id}`;
        td.dataset.cell = key;
        const accs = state.draft.cells[key] || [];
        const box = el("div", "rs-cell");
        accs.forEach((acc) => {
          const chip = el("span", "rs-acc", acc);
          chip.dataset.acc = lower(acc);
          const note = state.draft.swap_notes?.[lower(acc)];
          if (note && iso === d.dates.sat) chip.title = note;
          chip.append(button("✖", "rs-x", `Bỏ ${acc} khỏi ca`, () => {
            state.draft.cells[key] = (state.draft.cells[key] || []).filter((a) => lower(a) !== lower(acc));
            markDraftChanged();
          }));
          box.append(chip);
        });
        const add = button("＋", "rs-add", "Chọn người cho ô này", () => openPicker(key, shift, iso));
        box.append(add);
        const need = counts[shift.id] ?? shift.count;
        if (need && shift.id !== d.sat_am_id) {
          const badge = el("span", accs.length < need ? "rs-badge is-short" : "rs-badge", `${accs.length}/${need}`);
          badge.title = `Có ${accs.length} / cần ${need} người`;
          box.append(badge);
        }
        td.append(box);
        tr.append(td);
      });
      tbody.append(tr);
    });
    table.append(tbody);
    wrap.replaceChildren(table);
    paintChecks();
  };

  const paintChecks = () => {
    const c = state.checks;
    root.querySelectorAll(".rs-acc").forEach((chip) => chip.classList.remove("is-conflict", "is-offlist"));
    if (!c) return;
    const mark = (cellKey, acc, cls, title) => {
      const td = root.querySelector(`td[data-cell="${CSS.escape(cellKey)}"]`);
      td?.querySelectorAll(`.rs-acc[data-acc="${CSS.escape(lower(acc))}"]`).forEach((chip) => {
        chip.classList.add(cls);
        chip.title = title;
      });
    };
    (c.offlist || []).forEach((x) => mark(x.cell, x.acc, "is-offlist", "Không có trong danh sách NV của ca (vẫn xếp được)"));
    (c.unknown || []).forEach((x) => mark(x.cell, x.acc, "is-conflict", "Acc không có trong danh sách NV / phụ trách"));
    (c.conflicts || []).forEach((x) => {
      Object.keys(state.draft.cells).filter((k) => k.startsWith(`${x.date}|`)).forEach((k) =>
        mark(k, x.acc, "is-conflict", `Trùng ca ngày ${fmtDate(x.date)}: ${x.a} + ${x.b}`));
    });
    renderWarnings();
  };

  const renderWarnings = () => {
    const box = root.querySelector("[data-rs-warnings]");
    if (!box) return;
    box.replaceChildren();
    const c = state.checks;
    const lines = [...state.warnings];
    (c?.conflicts || []).forEach((x) => lines.push(`Trùng ca: ${x.acc} ngày ${fmtDate(x.date)} – ${x.a} + ${x.b}`));
    (c?.unknown || []).forEach((x) => lines.push(`Acc lạ: ${x.acc} (không có trong danh sách NV / phụ trách)`));
    lines.forEach((t) => box.append(el("div", "", `⚠ ${t}`)));
    box.hidden = !lines.length;
  };

  // ---- Chọn người cho 1 ô ----
  const openPicker = (key, shift, iso) => pickPeople({
    title: `${shift.name} · ${state.data.day_labels[iso]}`, current: state.draft.cells[key] || [],
    listed: shift.staff, iso, onApply: (accs) => { state.draft.cells[key] = accs; markDraftChanged(); },
  });
  const pickPeople = ({title, current: currentList, listed: listedRaw, iso, onApply}) => {
    const d = state.data;
    const dlg = el("dialog", "rs-dialog");
    const cellAccs = [...currentList];
    const current = new Set(cellAccs.map(lower));
    dlg.append(el("h3", "", title));
    const filter = el("input");
    filter.type = "search"; filter.placeholder = "Lọc theo acc / tên…"; filter.title = "Gõ vài chữ để lọc danh sách";
    dlg.append(filter);
    const list = el("div", "rs-pick-list");
    const listed = (listedRaw || []).map(lower);
    const leaveToday = new Set((d.leave[iso] || []).map(lower));
    const section = (title, accs) => {
      if (!accs.length) return;
      list.append(el("div", "rs-pick-title", title));
      accs.forEach((acc) => {
        const lab = el("label", "rs-pick");
        const cb = el("input"); cb.type = "checkbox"; cb.value = acc; cb.checked = current.has(lower(acc));
        const s = staffByAcc()[lower(acc)];
        lab.append(cb, document.createTextNode(` ${acc}${s?.name ? ` – ${s.name}` : ""}${leaveToday.has(lower(acc)) ? " (nghỉ phép)" : ""}`));
        lab.dataset.search = lower(`${acc} ${s?.name || ""}`);
        list.append(lab);
      });
    };
    const inCell = cellAccs.filter((a) => !listed.includes(lower(a)) && !staffByAcc()[lower(a)]);
    section("Đang trong ô (ngoài danh sách)", inCell);
    section("Danh sách NV của ca", listedRaw || []);
    section("NV khác / phụ trách", [...d.cfg.staff.map((s) => s.acc), ...d.cfg.leads.map((x) => x.acc)]
      .filter((a, i, arr) => !listed.includes(lower(a)) && arr.findIndex((b) => lower(b) === lower(a)) === i));
    filter.addEventListener("input", () => {
      const q = lower(filter.value.trim());
      list.querySelectorAll(".rs-pick").forEach((lab) => { lab.hidden = q && !lab.dataset.search.includes(q); });
      // Ẩn tiêu đề nhóm không còn ai khớp
      list.querySelectorAll(".rs-pick-title").forEach((t) => {
        let n = t.nextElementSibling, any = false;
        while (n && !n.classList.contains("rs-pick-title")) { any = any || !n.hidden; n = n.nextElementSibling; }
        t.hidden = !any;
      });
    });
    dlg.append(list);
    const acts = el("div", "rs-actions");
    acts.append(button("Áp dụng", "button-primary", "Ghi người đã tick vào ô", () => {
      // Giữ thứ tự người đang có trong ô (bỏ người vừa bỏ tick), người mới tick nối vào cuối
      const keep = cellAccs.filter((a) => list.querySelector(`input[value="${CSS.escape(a)}"]`)?.checked ?? true);
      const added = [...list.querySelectorAll("input:checked")].map((cb) => cb.value)
        .filter((a, i, arr) => !keep.some((k) => lower(k) === lower(a)) && arr.findIndex((b) => lower(b) === lower(a)) === i);
      dlg.close(); dlg.remove();
      onApply([...keep, ...added]);
    }), button("Hủy", "button-secondary", "", () => { dlg.close(); dlg.remove(); }));
    dlg.append(acts);
    document.body.append(dlg);
    dlg.showModal();
    filter.focus();
  };

  // ---- Kéo thả Thứ 7 / CN (giống tab 'Kéo thả T7-CN' desktop) ----
  // 2 ca cùng ngày được phép cho 1 người: trực sớm + sáng, sáng + chiều, trực sớm + chiều (giống kinds_conflict desktop)
  const COMPATIBLE = [["early", "am"], ["am", "pm"], ["early", "pm"]];
  const kindsConflict = (a, b) => !COMPATIBLE.some(([x, y]) => (a === x && b === y) || (a === y && b === x));
  const conflictsFor = (acc, iso, sid, ignoreKey = "") => {
    const kind = shiftById(sid)?.kind;
    return Object.entries(state.draft.cells)
      .filter(([k, accs]) => k.startsWith(`${iso}|`) && k !== `${iso}|${sid}` && k !== ignoreKey && accs.some((a) => lower(a) === lower(acc)))
      .map(([k]) => shiftById(k.split("|")[1]))
      .filter((s) => s && kindsConflict(kind, s.kind));
  };
  let dragInfo = null;          // {acc, from: "iso|sid" | "pool"}
  const addToCell = (acc, key, fromKey, copy) => {
    const [iso, sid] = key.split("|");
    if ((state.draft.cells[key] || []).some((a) => lower(a) === lower(acc))) return;
    const clash = conflictsFor(acc, iso, sid, copy ? "" : fromKey);
    if (clash.length && !window.confirm(`${acc} đã có ca '${clash.map((s) => s.name).join(", ")}' cùng ngày – trùng giờ với '${shiftById(sid)?.name}'. Vẫn xếp?`)) return;
    state.draft.cells[key] = [...(state.draft.cells[key] || []), acc];
    if (fromKey && fromKey !== "pool" && !copy) {
      state.draft.cells[fromKey] = (state.draft.cells[fromKey] || []).filter((a) => lower(a) !== lower(acc));
      const [fIso, fSid] = fromKey.split("|");
      const old = state.work[`${lower(acc)}|${fIso}|${fSid}`];
      if (old && fIso === iso) state.work[`${lower(acc)}|${iso}|${sid}`] = {...old};     // chuyển ca trong ngày: giữ phân việc
    }
    markDraftChanged();
  };
  const removeFromCell = (acc, key) => {
    state.draft.cells[key] = (state.draft.cells[key] || []).filter((a) => lower(a) !== lower(acc));
    markDraftChanged();
  };
  const dropZone = (node, onDrop) => {
    node.addEventListener("dragover", (e) => { if (dragInfo) { e.preventDefault(); e.dataTransfer.dropEffect = e.ctrlKey ? "copy" : "move"; node.classList.add("is-over"); } });
    node.addEventListener("dragleave", () => node.classList.remove("is-over"));
    node.addEventListener("drop", (e) => {
      e.preventDefault(); node.classList.remove("is-over");
      if (dragInfo) { const info = dragInfo; dragInfo = null; onDrop(info, e.ctrlKey); }
    });
  };
  const chipFor = (acc, key, iso, sid) => {
    const wk = `${lower(acc)}|${iso}|${sid}`;
    const w = state.work[wk] || (state.work[wk] = {primary: configPrimary(acc), extras: []});
    const chip = el("div", `rs-drag${w.auto ? " is-auto" : ""}`);
    chip.draggable = true;
    chip.title = w.auto ? "Tool tự thêm khi đồng bộ từ lịch CCS – đang phân Nghe mặc định, xem lại việc rồi ✔ Chốt lại"
      : "Kéo sang ca khác để chuyển (giữ Ctrl khi thả = sao chép)";
    chip.addEventListener("dragstart", (e) => { dragInfo = {acc, from: key}; e.dataTransfer.effectAllowed = "copyMove"; e.dataTransfer.setData("text/plain", acc); chip.classList.add("is-dragging"); });
    chip.addEventListener("dragend", () => { chip.classList.remove("is-dragging"); dragInfo = null; });
    const name = el("strong", "", acc);
    const note = state.draft.swap_notes?.[lower(acc)];
    if (note && iso === state.data.dates.sat) name.title = note;
    const sel = el("select");
    sel.title = "Việc chính (chỉ việc NV được tick ở tab Cấu hình → Nhân sự)";
    allowedGroups(acc).forEach((g) => sel.add(new Option(groupLabel(g), g, false, g === w.primary)));
    if (!allowedGroups(acc).includes(w.primary)) sel.add(new Option(groupLabel(w.primary), w.primary, true, true));
    sel.addEventListener("change", () => { w.primary = sel.value; delete w.auto; w.extras = w.extras.filter((g) => g !== sel.value); state.dirty = true; renderWork(); scheduleCheck(); });
    const tog = (g, label) => {
      const can = allowedGroups(acc).includes(g) || w.extras.includes(g);
      const b = button(label, `rs-tog${w.extras.includes(g) ? " is-on" : ""}`, can ? `Bật / tắt kiêm ${groupLabel(g)}` : `${acc} chưa được tick ${groupLabel(g)} ở tab Cấu hình → Nhân sự`, () => {
        w.extras = w.extras.includes(g) ? w.extras.filter((x) => x !== g) : [...w.extras, g];
        state.dirty = true; renderWork();
      });
      b.disabled = !can || w.primary === g;
      return b;
    };
    chip.append(name, sel, tog("chat", "+Chat"), tog("mail", "+Mail"), button("✖", "rs-x", `Bỏ ${acc} khỏi ca`, () => removeFromCell(acc, key)));
    return chip;
  };
  const renderWork = () => {
    const box = root.querySelector("[data-rs-work]");
    if (!box) return;
    const d = state.data;
    box.replaceChildren();
    if (!Object.keys(state.draft.cells).length) { box.append(el("p", "rs-muted", "Chưa có bản nháp – bấm 🎲 Xếp tự động hoặc 📂 Mở lịch đã chốt.")); return; }
    const leads = new Set(d.cfg.leads.map((x) => lower(x.acc)));
    [[d.dates.sat, "sat"], [d.dates.sun, "sun"]].forEach(([iso, dk]) => {
      if (d.holiday_dates.includes(iso)) return;
      const shifts = shiftsOf().filter((s) => s.days === dk);
      if (!shifts.length) return;
      const sec = el("div", "rs-board-day");
      sec.append(el("h3", "", d.day_labels[iso]));
      const board = el("div", "rs-board");
      shifts.forEach((s) => {
        const key = `${iso}|${s.id}`;
        const accs = state.draft.cells[key] || [];
        const need = counts[s.id] ?? s.count;
        const col = el("div", "rs-col");
        const head = el("div", "rs-col-head", `${s.name}`);
        head.append(el("span", accs.length < need && s.id !== d.sat_am_id ? "rs-badge is-short" : "rs-badge",
          s.id === d.sat_am_id && !need ? `${accs.length}` : `${accs.length}/${need}`));
        col.append(head);
        const list = el("div", "rs-col-list");
        accs.forEach((acc) => list.append(chipFor(acc, key, iso, s.id)));
        col.append(list);
        dropZone(col, (info, copy) => addToCell(info.acc, key, info.from, copy));
        // Thêm bằng ô chọn (người chưa có trong ca)
        const add = el("div", "rs-col-add");
        const pick = el("select");
        pick.add(new Option("＋ thêm người…", ""));
        const inCell = new Set(accs.map(lower));
        const ordered = [...s.staff, ...d.cfg.staff.map((x) => x.acc)].filter((a, i, arr) => arr.findIndex((b) => lower(b) === lower(a)) === i && !inCell.has(lower(a)));
        ordered.forEach((a) => pick.add(new Option(a, a)));
        pick.title = "Chọn người để thêm vào ca này (người trong danh sách ca đứng trước)";
        pick.addEventListener("change", () => { if (pick.value) addToCell(pick.value, key, "pool", true); });
        add.append(pick);
        col.append(add);
        board.append(col);
      });
      const busy = new Set(Object.entries(state.draft.cells).filter(([k]) => k.startsWith(`${iso}|`)).flatMap(([, a]) => a.map(lower)));
      const poolCol = (title, accs, tip) => {
        const col = el("div", "rs-col rs-col-pool");
        const head = el("div", "rs-col-head", title);
        head.title = tip;
        head.append(el("span", "rs-badge", String(accs.length)));
        col.append(head);
        const list = el("div", "rs-col-list");
        accs.forEach((acc) => {
          const chip = el("div", "rs-drag rs-drag-pool", acc);
          chip.draggable = true;
          chip.title = "Kéo vào cột ca để thêm";
          chip.addEventListener("dragstart", (e) => { dragInfo = {acc, from: "pool"}; e.dataTransfer.effectAllowed = "copyMove"; e.dataTransfer.setData("text/plain", acc); });
          chip.addEventListener("dragend", () => { dragInfo = null; });
          list.append(chip);
        });
        col.append(list);
        // Kéo thẻ từ ca vào đây = bỏ khỏi ca đó
        dropZone(col, (info) => { if (info.from !== "pool") removeFromCell(info.acc, info.from); });
        return col;
      };
      if (dk === "sat") {
        const group = (state.draft.group || []).filter((a) => !busy.has(lower(a)));
        const groupLow = new Set((state.draft.group || []).map(lower));
        const outside = d.cfg.staff.map((x) => x.acc).filter((a) => !groupLow.has(lower(a)) && !leads.has(lower(a)) && !busy.has(lower(a)));
        board.append(poolCol("Nhóm đi làm chưa có ca", group, "Người thuộc nhóm đi làm Thứ 7 này nhưng chưa có ca nào. Kéo thẻ từ ca vào đây để bỏ khỏi ca."),
          poolCol("Ngoài nhóm", outside, "NV không thuộc nhóm tuần này (vd tăng cường / làm thay). Kéo thẻ từ ca vào đây để bỏ khỏi ca."));
      } else {
        const trash = el("div", "rs-col rs-col-pool rs-col-trash");
        trash.append(el("div", "rs-col-head", "🗑 Bỏ khỏi ca"), el("div", "rs-col-list rs-muted", "Kéo thẻ vào đây để bỏ người khỏi ca."));
        dropZone(trash, (info) => { if (info.from !== "pool") removeFromCell(info.acc, info.from); });
        board.append(trash);
      }
      sec.append(board);
      box.append(sec);
    });
  };
  const renderSessions = () => {
    const box = root.querySelector("[data-rs-sessions]");
    if (!box) return;
    const s = state.checks?.sessions;
    box.replaceChildren();
    if (!s) return;
    Object.entries(s).forEach(([name, v]) => {
      box.append(el("div", "", `Thứ 7 buổi ${name}: ${v.nghe.length} NV Nghe (${v.nghe.join(", ") || "–"}) · ${v.goi.length} NV Gọi (${v.goi.join(", ") || "–"})`));
    });
    // Nghỉ phép Thứ 7 / CN (mục Nghỉ phép) – người thuộc nhóm đi làm tuần này ghi rõ để biết vì sao thiếu người
    const d = state.data;
    const group = new Set((state.draft.group || []).map(lower));
    [d.dates.sat, d.dates.sun].forEach((iso) => {
      const off = d.leave?.[iso] || [];
      if (!off.length || d.holiday_dates.includes(iso)) return;
      const line = el("div", "rs-leave-note",
        `Nghỉ phép ${d.day_labels[iso]}: ${off.length} NV (${off.map((a) => (iso === d.dates.sat && group.has(lower(a)) ? `${a} – nhóm đi làm tuần này` : a)).join(", ")})`);
      line.title = "Theo mục Nghỉ phép ở trên – người nghỉ không được xếp vào ca ngày đó. Bỏ nghỉ phép ở mục Nghỉ phép rồi 🎲 Xếp tự động nếu cần xếp lại.";
      box.append(line);
    });
  };

  const reassignWork = async (keep) => {
    try {
      const res = await api(groupPath("/work"), {method: "POST", body: {...draftPayload(), keep}});
      state.work = res.work;
      state.warnings = res.warnings;
      state.dirty = true;
      renderWork(); renderWarnings(); scheduleCheck();
      toast(keep ? "Đã chọn lại người kiêm Chat / Mail." : "Đã lấy lại phân việc theo cấu hình.");
    } catch (error) { toast(error.message, true); }
  };

  // ---- Hỏi chế độ nhập CCS: Chỉ thêm / Ghi đè / Hủy ----
  const choosePushMode = (lines, notes) => new Promise((resolve) => {
    const dlg = el("dialog", "rs-dialog rs-dialog-wide");
    dlg.append(el("h3", "", `Nhập ${lines.length} ô lên CCS`));
    dlg.append(el("pre", "rs-pre", [...lines, ...notes.map((n) => `ℹ ${n}`)].join("\n")));
    const help1 = el("ul", "rs-help");
    help1.append(
      el("li", "", "Chỉ thêm người: thêm người còn thiếu vào từng ô, KHÔNG xóa ai đang có trên CCS (an toàn, như trước)."),
      el("li", "", "Ghi đè: xóa những người đang có trong ô mà không có trong lịch mới, rồi thêm người mới → ô trên CCS giống hệt lịch này. "
        + "Trước khi xóa, tool đọc bảng CCS và hỏi xác nhận danh sách người sẽ bị xóa ở 🔔."));
    dlg.append(help1);
    const acts = el("div", "rs-actions");
    const done = (v) => { dlg.close(); dlg.remove(); resolve(v); };
    acts.append(button("➕ Chỉ thêm người", "button-primary", "", () => done("add")),
      button("♻ Ghi đè", "button-secondary danger-text", "", () => done("replace")),
      button("Hủy", "button-secondary", "", () => done(null)));
    dlg.append(acts);
    dlg.addEventListener("cancel", () => done(null));
    document.body.append(dlg);
    dlg.showModal();
  });

  // ---- Chốt / xuất / nhập CCS ----
  const hasPeople = () => Object.values(state.draft.cells).some((a) => a.length);
  const exportFile = async (kind, btn) => {
    if (!hasPeople()) { toast("Bản nháp trống.", true); return; }
    btn.disabled = true;
    try {
      const response = await api(groupPath(`/export/${kind}`), {method: "POST", body: draftPayload(), raw: true});
      const blob = await response.blob();
      const name = (response.headers.get("content-disposition") || "").match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1]
        || (kind === "excel" ? "Lich_truc.xlsx" : "Lich_truc.png");
      const a = el("a");
      a.href = URL.createObjectURL(blob);
      a.download = decodeURIComponent(name);
      document.body.append(a); a.click(); a.remove();
      window.setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (error) { toast(error.message, true); }
    btn.disabled = false;
  };
  const finalize = async (btn) => {
    if (!hasPeople()) { toast("Bản nháp trống.", true); return; }
    if (!window.confirm(`Chốt lịch tuần ${state.data.weeks.find((w) => w.base === state.base)?.label || state.base}?\nLần chốt trước của các ngày này (nếu có) sẽ bị thay.`)) return;
    btn.disabled = true;
    try {
      let res;
      try {
        res = await api(groupPath("/finalize"), {method: "POST", body: draftPayload()});
      } catch (error) {
        if (!/trùng ca|ngày lễ/.test(String(error.message)) || !window.confirm(`${error.message}\n\nVẫn chốt?`)) throw error;
        res = await api(groupPath("/finalize"), {method: "POST", body: {...draftPayload(), force: true}});
      }
      toast(res.notice);
      state.dirty = false;
      await loadState();
      startDraft();
      renderPlan();
    } catch (error) { toast(error.message, true); }
    btn.disabled = false;
  };
  const pushCcs = async (btn, statusBox) => {
    if (!hasPeople()) { toast("Bản nháp trống.", true); return; }
    btn.disabled = true;
    try {
      const pre = await api(groupPath("/push-preview"), {method: "POST", body: draftPayload()});
      if (!pre.items.length) { toast(["Không có ô nào cần nhập.", ...pre.notes].join("\n"), true); btn.disabled = false; return; }
      const lines = pre.items.map((it) => `• ${it.day} | ${it.row} | ${it.accs.join(", ")}`);
      const mode = await choosePushMode(lines, [...pre.notes, ...pre.conflicts.map((c) => `⚠ Trùng ca: ${c}`)]);
      if (!mode) { btn.disabled = false; return; }
      const res = await api(groupPath("/push"), {method: "POST", body: {...draftPayload(), replace: mode === "replace"}});
      watchRun(res.run, statusBox, () => { btn.disabled = false; });
    } catch (error) { toast(error.message, true); btn.disabled = false; }
  };

  // ---- tải file (ảnh / Excel) từ API POST hoặc GET ----
  const downloadFrom = async (path, body, fallbackName) => {
    const response = await api(path, body ? {method: "POST", body, raw: true} : {raw: true});
    const blob = await response.blob();
    const name = (response.headers.get("content-disposition") || "").match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1] || fallbackName;
    const a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = decodeURIComponent(name);
    document.body.append(a); a.click(); a.remove();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };

  // =====================================================================================
  //                                   LỊCH TRỰC LỄ
  // =====================================================================================
  const hol = {data: null, cells: null, work: {}, warnings: [], dirty: false, viewing: "", dup: [], suggest: null};
  const holPayload = () => ({cells: hol.cells || {}, work: hol.work});
  const holSyncWork = () => {
    const next = {};
    Object.entries(hol.cells || {}).forEach(([key, accs]) => {
      const [iso, sid] = key.split("|");
      if (sid === "le_reserve") return;
      accs.forEach((acc) => {
        const wk = `${lower(acc)}|${iso}|${sid}`;
        next[wk] = hol.work[wk] || {primary: configPrimary(acc), extras: []};
      });
    });
    hol.work = next;
  };
  // ---- Kéo thả phân việc ngày lễ (giống Kéo thả Thứ 7 – CN) ----
  const holChanged = () => { hol.dirty = true; holSyncWork(); renderPlan(); holCheck(); };
  const holAdd = (acc, key, fromKey, copy) => {
    const [iso, sid] = key.split("|");
    if ((hol.cells[key] || []).some((a) => lower(a) === lower(acc))) return;
    const other = Object.entries(hol.cells).find(([k, accs]) => k.startsWith(`${iso}|`) && k !== key && (copy || k !== fromKey)
      && !k.endsWith("|le_reserve") && sid !== "le_reserve" && accs.some((a) => lower(a) === lower(acc)));
    const otherName = other && hol.data.rows.find((r) => r.id === other[0].split("|")[1])?.name;
    if (other && !window.confirm(`${acc} đã có '${otherName}' cùng ngày (2 ca lễ trùng giờ 12h-17h). Vẫn xếp?`)) return;
    hol.cells[key] = [...(hol.cells[key] || []), acc];
    if (fromKey && fromKey !== "pool" && !copy) {
      hol.cells[fromKey] = (hol.cells[fromKey] || []).filter((a) => lower(a) !== lower(acc));
      const [fIso, fSid] = fromKey.split("|");
      const old = hol.work[`${lower(acc)}|${fIso}|${fSid}`];
      if (old && fIso === iso && sid !== "le_reserve") hol.work[`${lower(acc)}|${iso}|${sid}`] = {...old};   // chuyển ca trong ngày: giữ phân việc
    }
    holChanged();
  };
  const holRemove = (acc, key) => {
    hol.cells[key] = (hol.cells[key] || []).filter((a) => lower(a) !== lower(acc));
    holChanged();
  };
  const holChip = (acc, key, iso, sid) => {
    const chip = el("div", "rs-drag");
    chip.draggable = true;
    chip.title = "Kéo sang ca khác để chuyển (giữ Ctrl khi thả = sao chép)";
    chip.addEventListener("dragstart", (e) => { dragInfo = {acc, from: key}; e.dataTransfer.effectAllowed = "copyMove"; e.dataTransfer.setData("text/plain", acc); chip.classList.add("is-dragging"); });
    chip.addEventListener("dragend", () => { chip.classList.remove("is-dragging"); dragInfo = null; });
    const name = el("strong", "", acc);
    if (sid !== "le_reserve" && hol.dup.some((dd) => dd === `${iso}: ${lower(acc)}`)) chip.classList.add("is-conflict");
    chip.append(name);
    if (sid !== "le_reserve") {
      const wk = `${lower(acc)}|${iso}|${sid}`;
      const w = hol.work[wk] || (hol.work[wk] = {primary: configPrimary(acc), extras: []});
      const sel = el("select");
      sel.title = "Việc chính (chỉ việc NV được tick ở tab Cấu hình → Nhân sự)";
      allowedGroups(acc).forEach((g) => sel.add(new Option(groupLabel(g), g, false, g === w.primary)));
      if (!allowedGroups(acc).includes(w.primary)) sel.add(new Option(groupLabel(w.primary), w.primary, true, true));
      sel.addEventListener("change", () => { w.primary = sel.value; w.extras = w.extras.filter((g) => g !== sel.value); hol.dirty = true; renderPlan(); });
      const tog = (g, label) => {
        const can = allowedGroups(acc).includes(g) || w.extras.includes(g);
        const b = button(label, `rs-tog${w.extras.includes(g) ? " is-on" : ""}`, can ? `Bật / tắt kiêm ${groupLabel(g)}` : `${acc} chưa được tick ${groupLabel(g)} ở tab Cấu hình → Nhân sự`, () => {
          w.extras = w.extras.includes(g) ? w.extras.filter((x) => x !== g) : [...w.extras, g];
          hol.dirty = true; renderPlan();
        });
        b.disabled = !can || w.primary === g;
        return b;
      };
      chip.append(sel, tog("chat", "+Chat"), tog("mail", "+Mail"));
    }
    chip.append(button("✖", "rs-x", `Bỏ ${acc} khỏi ca`, () => holRemove(acc, key)));
    return chip;
  };
  const holBoard = (iso, h) => {
    const d = state.data;
    const sec = el("div", "rs-board-day");
    sec.append(el("h3", "", h.day_labels[iso] || iso));
    const board = el("div", "rs-board");
    const shiftCfg = (sid) => d.cfg.shifts.find((s) => s.id === sid);
    h.rows.forEach((row) => {
      const key = `${iso}|${row.id}`;
      const accs = hol.cells[key] || [];
      const col = el("div", "rs-col");
      const head = el("div", "rs-col-head", row.name);
      head.append(el("span", "rs-badge", String(accs.length)));
      col.append(head);
      const list = el("div", "rs-col-list");
      accs.forEach((acc) => list.append(holChip(acc, key, iso, row.id)));
      col.append(list);
      dropZone(col, (info, copy) => holAdd(info.acc, key, info.from, copy));
      const add = el("div", "rs-col-add");
      const pick = el("select");
      pick.add(new Option("＋ thêm người…", ""));
      const inCell = new Set(accs.map(lower));
      [...(shiftCfg(row.id)?.staff || []), ...d.cfg.staff.map((x) => x.acc)]
        .filter((a, i, arr) => arr.findIndex((b) => lower(b) === lower(a)) === i && !inCell.has(lower(a)))
        .forEach((a) => pick.add(new Option(a, a)));
      pick.title = "Chọn người để thêm vào ca này (người được tick trực lễ đứng trước)";
      pick.addEventListener("change", () => { if (pick.value) holAdd(pick.value, key, "pool", true); });
      add.append(pick);
      col.append(add);
      board.append(col);
    });
    // Người được tick trực lễ (tab Ca trực) chưa có ca ngày này
    const busy = new Set(Object.entries(hol.cells).filter(([k]) => k.startsWith(`${iso}|`)).flatMap(([, a]) => a.map(lower)));
    const ticked = h.rows.flatMap((r) => shiftCfg(r.id)?.staff || [])
      .filter((a, i, arr) => arr.findIndex((b) => lower(b) === lower(a)) === i && !busy.has(lower(a)));
    const pool = el("div", "rs-col rs-col-pool");
    const ph = el("div", "rs-col-head", "Chưa có ca");
    ph.title = "Người được tick trực lễ ở tab Ca trực nhưng chưa có ca ngày này. Kéo thẻ từ ca vào đây để bỏ khỏi ca.";
    ph.append(el("span", "rs-badge", String(ticked.length)));
    pool.append(ph);
    const plist = el("div", "rs-col-list");
    ticked.forEach((acc) => {
      const chip = el("div", "rs-drag rs-drag-pool", acc);
      chip.draggable = true;
      chip.title = "Kéo vào cột ca để thêm";
      chip.addEventListener("dragstart", (e) => { dragInfo = {acc, from: "pool"}; e.dataTransfer.effectAllowed = "copyMove"; e.dataTransfer.setData("text/plain", acc); });
      chip.addEventListener("dragend", () => { dragInfo = null; });
      plist.append(chip);
    });
    if (!ticked.length) plist.append(el("span", "rs-muted", "Không còn ai."));
    pool.append(plist);
    dropZone(pool, (info) => { if (info.from !== "pool") holRemove(info.acc, info.from); });
    const trash = el("div", "rs-col rs-col-pool rs-col-trash");
    trash.append(el("div", "rs-col-head", "🗑 Bỏ khỏi ca"), el("div", "rs-col-list rs-muted", "Kéo thẻ vào đây để bỏ người khỏi ca."));
    dropZone(trash, (info) => { if (info.from !== "pool") holRemove(info.acc, info.from); });
    board.append(pool, trash);
    sec.append(board);
    return sec;
  };
  const loadHoliday = async () => {
    hol.data = await api(groupPath("/holiday"));
    const fin = hol.data.finalized;
    if (!hol.cells && fin) {
      hol.cells = fin.cells; hol.work = fin.work || {}; hol.viewing = "finalized";
    }
  };
  let holCheckTimer = null;
  const holCheck = () => {
    window.clearTimeout(holCheckTimer);
    holCheckTimer = window.setTimeout(async () => {
      try {
        const res = await api(groupPath("/holiday/check"), {method: "POST", body: holPayload()});
        hol.dup = res.duplicates || [];
        const box = root.querySelector("[data-hol-warn]");
        if (box) paintHolWarnings(box);
      } catch { /* bỏ qua */ }
    }, 400);
  };
  const paintHolWarnings = (box) => {
    box.replaceChildren();
    const lines = [...hol.warnings, ...hol.dup.map((x) => `Làm cả 2 ca lễ cùng ngày (trùng giờ 12h-17h): ${x}`)];
    lines.forEach((t) => box.append(el("div", "", `⚠ ${t}`)));
    box.hidden = !lines.length;
  };

  const renderHoliday = async () => {
    root.replaceChildren(viewTabs(), el("div", "empty-state", "Đang tải lịch trực lễ…"));
    try {
      if (!hol.data) await loadHoliday();
    } catch (error) {
      root.replaceChildren(viewTabs(), el("div", "empty-state", error.message));
      return;
    }
    const d = state.data;
    const h = hol.data;
    const plan = h.plan;
    root.replaceChildren(viewTabs());
    const top = el("div", "rs-top");
    const gp = groupPicker();
    if (gp) top.append(gp);
    root.append(top);

    // ---- 1. Kế hoạch đợt lễ ----
    const s1 = el("section", "task-panel rs-section");
    s1.append(el("h2", "", "1. Kế hoạch đợt lễ"));
    s1.append(help("Import file kế hoạch trực lễ của trung tâm (.xlsx): tool đọc số người Ca 1 / Ca 2 của Phòng 1 từng ngày "
      + "(hoặc tên đã xếp sẵn nếu file đã xếp tên) và tự thêm các ngày vào danh sách ngày lễ dùng chung."));
    const imp = el("div", "rs-row");
    const file = el("input"); file.type = "file"; file.accept = ".xlsx,.xlsm"; file.title = "File kế hoạch trực lễ (.xlsx)";
    const impStatus = el("span", "rs-muted");
    imp.append(file, button("📥 Import file trực lễ", "button-secondary small-button", "Đọc file đã chọn", async (e) => {
      if (!file.files?.[0]) { toast("Chọn file .xlsx trước.", true); return; }
      if (hol.cells && !window.confirm("Import đợt mới sẽ thay bảng nháp lịch lễ đang mở. Tiếp tục?")) return;
      const btn = e.currentTarget; btn.disabled = true; impStatus.textContent = "Đang đọc file…";
      try {
        const fd = new FormData(); fd.append("file", file.files[0]);
        const response = await fetch(groupPath("/holiday/import"), {method: "POST", headers: {"X-CSRF-Token": csrf}, body: fd});
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(errorText(data, "Không đọc được file."));
        const use = async (block) => {
          // đợt đang mở đã chốt + file mới khác ngày -> hỏi: thay đợt cũ (chốt nhầm) hay là đợt lễ khác
          const old = hol.data?.finalized && hol.data?.plan;
          const newDays = new Set(block.days.map((x) => x.date));
          const oldOnly = old ? old.days.filter((x) => !newDays.has(x.date)).map((x) => hol.data.day_labels[x.date] || x.date) : [];
          const replaceOld = oldOnly.length > 0 && window.confirm(
            `Đợt lễ đang mở (${old.title}) ĐÃ CHỐT, có ngày không nằm trong file mới: ${oldOnly.join(", ")}.\n\n`
            + "OK = file mới THAY đợt cũ (chốt nhầm, vd sai ngày) → bỏ chốt các ngày cũ chưa qua: xóa khỏi Lịch đã chốt, "
            + "gỡ ảnh /lich-truc, bỏ khỏi danh sách ngày lễ, xóa mốc tổng đài.\n"
            + "Cancel = đây là đợt lễ KHÁC → giữ nguyên đợt cũ.");
          const res = await api(groupPath("/holiday/use"), {method: "POST", body: {block, source: data.source, replace_old: replaceOld}});
          if (res.dropped) toast(res.dropped);
          hol.data = {...hol.data, ...res};
          hol.cells = null; hol.work = {}; hol.warnings = (res.notes || []).map((n) => `Import: ${n} – kiểm tra lại.`);
          hol.viewing = "";
          // file mới -> không mở lịch đã chốt cũ (vẫn có nút 📂); file đã xếp tên -> lấy luôn tên trong file vào bản nháp
          if (res.plan?.mode === "assigned") {
            const s = await api(groupPath("/holiday/schedule"), {method: "POST", body: {counts: {}}});
            hol.cells = s.cells; hol.work = s.work; hol.warnings = [...hol.warnings, ...(s.warnings || [])];
            hol.dirty = true; hol.viewing = "new"; hol.data.plan = s.plan;
            holCheck();
          }
          toast(`Đã import ${block.title}.${res.added_holidays?.length ? ` Thêm ngày lễ: ${res.added_holidays.join(", ")}.` : ""}`);
          await loadState();
          renderPlan();
        };
        if (data.blocks.length === 1) await use(data.blocks[0]);
        else {
          impStatus.replaceChildren(el("span", "", "File có nhiều đợt – chọn đợt cần xếp: "));
          data.blocks.forEach((b) => {
            const t1 = b.days.reduce((a, x) => a + Number(x.ca1 || 0), 0);
            const t2 = b.days.reduce((a, x) => a + Number(x.ca2 || 0), 0);
            impStatus.append(button(`${b.title} · sheet '${b.sheet}' · ${t1} lượt Ca 1, ${t2} lượt Ca 2`, "button-secondary small-button", "", () => use(b)));
          });
        }
      } catch (error) { toast(error.message, true); impStatus.textContent = ""; }
      btn.disabled = false;
    }), impStatus);
    s1.append(imp);
    if (!plan) {
      s1.append(el("p", "rs-muted", "Chưa có kế hoạch trực lễ – import file ở trên."));
      root.append(s1);
      renderHolStatsSection();
      return;
    }
    const assigned = plan.mode === "assigned";
    if (h.stale?.length) {
      const w = el("div", "rs-warn");
      w.append(el("div", "", "⚠ Lịch đã chốt còn ca của LỊCH TUẦN vào ngày lễ (có thể do chốt lịch tuần trước khi biết là lễ). "
        + "Rà soát có thể đẩy những người này lên CCS – mở tuần đó ở Xếp lịch, bỏ người khỏi các ca dưới rồi ✔ Chốt lại:"));
      h.stale.forEach((t) => w.append(el("div", "", `• ${t}`)));
      s1.append(w);
    }
    s1.append(el("div", "rs-chip", `Đợt lễ: ${plan.title} · file: ${plan.source || "?"}${assigned ? " · FILE ĐÃ XẾP TÊN: tool lấy đúng tên trong file" : ""}`));
    const tbl = el("table", "rs-table");
    const hr = el("tr");
    hr.append(el("th", "", assigned ? "Số người (theo tên trong file)" : "Số người (sửa được)"));
    plan.days.forEach((x) => {
      const th = el("th", "is-holiday", `${h.day_labels[x.date] || x.date}${x.lunar ? ` · ÂL ${x.lunar}` : ""}`);
      if (x.shared) th.title = "Cả 2 phòng chỉ cần 1 người → Phòng 1 xếp, làm Ca 3 (8h-17h).";
      hr.append(th);
    });
    tbl.append(hr);
    const countInputs = {};
    [["ca1", h.rows[0].name], ["ca2", h.rows[1].name]].forEach(([key, name]) => {
      const tr = el("tr");
      tr.append(el("th", "rs-shift", name));
      plan.days.forEach((x) => {
        const td = el("td");
        const inp = el("input"); inp.type = "number"; inp.min = "0"; inp.className = "rs-num";
        inp.value = x[key] ?? 0; inp.disabled = assigned;
        inp.title = assigned ? "File đã xếp tên: số người chỉ để xem" : "Số người ca này ngày này (lưu khi bấm 🎲 Xếp lịch lễ)";
        countInputs[`${x.date}|${key}`] = inp;
        td.append(inp); tr.append(td);
      });
      tbl.append(tr);
    });
    const wrap1 = el("div", "rs-table-wrap"); wrap1.append(tbl);
    s1.append(wrap1);
    const acts1 = el("div", "rs-actions");
    const sugBox = el("div");
    acts1.append(
      button("🎲 Xếp lịch lễ", "button-primary", assigned ? "Lấy đúng tên đã xếp trong file vào bảng nháp." : "Xếp người cho từng ca từng ngày theo số người ở trên (cân đối theo các đợt lễ đã chốt).", async (e) => {
        if (hol.cells && !window.confirm("Xếp lại từ đầu? Phần đã sửa tay chưa chốt sẽ mất.")) return;
        const btn = e.currentTarget; btn.disabled = true;
        const counts = {};
        plan.days.forEach((x) => { counts[x.date] = {ca1: countInputs[`${x.date}|ca1`].value, ca2: countInputs[`${x.date}|ca2`].value}; });
        try {
          const res = await api(groupPath("/holiday/schedule"), {method: "POST", body: {counts}});
          hol.cells = res.cells; hol.work = res.work; hol.warnings = res.warnings; hol.dirty = true; hol.viewing = "new";
          hol.data.plan = res.plan;
          renderPlan(); holCheck();
          toast("Đã xếp lịch lễ – kiểm tra, sửa tay rồi chốt.");
        } catch (error) { toast(error.message, true); }
        btn.disabled = false;
      }),
      button("💡 Đề xuất số người", "button-secondary", "Đề xuất số người từng ca dựa vào số liệu các đợt lễ đã lưu (cùng kỳ năm trước).", async () => {
        try {
          const res = await api(groupPath("/holiday/suggest"), {method: "POST", body: {}});
          sugBox.replaceChildren();
          const panel = el("details", "rs-suggest"); panel.open = true;
          panel.append(el("summary", "", `💡 Đề xuất số người – ${plan.title}`), el("pre", "rs-pre", (res.lines || []).join("\n")));
          const ap = button("✔ Áp dụng vào bảng số người", "button-primary small-button", "Điền số đề xuất (Ca 3 = Nghe + gọi, Ca 4 = Nghe); ngày chưa đề xuất được giữ nguyên.", () => {
            let n = 0;
            Object.entries(res.suggest || {}).forEach(([iso, s]) => {
              if (!s) return;
              if (countInputs[`${iso}|ca1`]) { countInputs[`${iso}|ca1`].value = s.ca1; n += 1; }
              if (countInputs[`${iso}|ca2`]) countInputs[`${iso}|ca2`].value = s.ca2;
            });
            toast(`Đã điền số đề xuất cho ${n} ngày. Bấm 🎲 Xếp lịch lễ.`);
          });
          ap.disabled = !res.can_apply;
          panel.append(ap);
          sugBox.append(panel);
        } catch (error) { toast(error.message, true); }
      }),
    );
    if (h.finalized && hol.viewing !== "finalized") {
      acts1.append(button("📂 Mở lịch lễ đã chốt", "button-secondary", `Lịch đã chốt lúc ${h.finalized.at || "?"}`, () => {
        if (hol.dirty && !window.confirm("Thay bảng nháp đang mở bằng lịch đã chốt?")) return;
        hol.cells = h.finalized.cells; hol.work = h.finalized.work || {}; hol.viewing = "finalized"; hol.dirty = false; hol.warnings = [];
        renderPlan(); holCheck();
      }));
    }
    if (h.finalized) {
      acts1.append(button("🗑 Bỏ chốt đợt lễ", "button-secondary", "Chốt nhầm (vd sai ngày): xóa ca lễ của đợt này khỏi Lịch đã chốt, "
        + "gỡ ảnh ở trang /lich-truc, bỏ các ngày khỏi danh sách ngày lễ, xóa mốc Tự động cấu hình trực của các ngày này.", async (e) => {
        const days = plan.days.map((x) => h.day_labels[x.date] || x.date).join(", ");
        if (!window.confirm(`Bỏ chốt đợt lễ ${plan.title} (${days})?\n\n• Xóa Ca 3 / Ca 4 / Dự phòng lễ của các ngày này khỏi Lịch đã chốt\n`
          + "• Gỡ ảnh đợt này ở trang /lich-truc\n• Bỏ các ngày khỏi danh sách ngày lễ (ngày lễ cố định dd/mm giữ nguyên)\n"
          + "• Xóa các mốc tổng đài / Work 59 ngày lễ đã lập cho các ngày này\n\nKhông hoàn tác được (muốn lại thì Chốt lại).")) return;
        const btn = e.currentTarget; btn.disabled = true;
        try {
          const res = await api(groupPath("/holiday/unfinalize"), {method: "POST", body: {}});
          toast(res.notice);
          hol.dirty = false; hol.data = null; hol.cells = null;
          await loadState(); await loadHoliday(); renderPlan();
        } catch (error) { toast(error.message, true); btn.disabled = false; }
      }));
    }
    s1.append(acts1, sugBox);
    root.append(s1);

    // ---- 2. Bản nháp ----
    const s2 = el("section", "task-panel rs-section");
    const h2 = el("div", "rs-head");
    h2.append(el("h2", "", "2. Bản nháp lịch lễ"));
    h2.append(el("span", "rs-chip", hol.viewing === "finalized" ? `Lịch ĐÃ CHỐT lúc ${h.finalized?.at || "?"}` : hol.cells ? "Bản nháp – chưa chốt" : "Chưa xếp"));
    s2.append(h2);
    s2.append(help("Mỗi ô = 1 ca của 1 ngày. Bấm ＋ để chọn người, ✖ để bỏ. Dòng Dự phòng chỉ hiện trên ảnh, không nhập CCS."));
    if (!hol.cells) {
      s2.append(el("p", "rs-muted", "Chưa xếp – bấm 🎲 Xếp lịch lễ (hoặc 📂 Mở lịch lễ đã chốt)."));
      root.append(s2);
      renderHolStatsSection();
      return;
    }
    const t2 = el("table", "rs-table");
    const r0 = el("tr"); r0.append(el("th", "", "Ca"));
    plan.days.forEach((x) => r0.append(el("th", "is-holiday", h.day_labels[x.date] || x.date)));
    t2.append(r0);
    const shiftCfg = (sid) => d.cfg.shifts.find((s) => s.id === sid);
    h.rows.forEach((row) => {
      const tr = el("tr");
      tr.append(el("th", "rs-shift", row.name));
      plan.days.forEach((x) => {
        const key = `${x.date}|${row.id}`;
        const td = el("td");
        const box = el("div", "rs-cell");
        (hol.cells[key] || []).forEach((acc) => {
          const chip = el("span", "rs-acc", acc);
          if (row.id !== "le_reserve" && hol.dup.some((dd) => dd === `${x.date}: ${lower(acc)}`)) chip.classList.add("is-conflict");
          chip.append(button("✖", "rs-x", `Bỏ ${acc}`, () => {
            hol.cells[key] = (hol.cells[key] || []).filter((a) => lower(a) !== lower(acc));
            hol.dirty = true; holSyncWork(); renderPlan(); holCheck();
          }));
          box.append(chip);
        });
        box.append(button("＋", "rs-add", "Chọn người cho ô này", () => pickPeople({
          title: `${row.name} · ${h.day_labels[x.date] || x.date}`, current: hol.cells[key] || [],
          listed: shiftCfg(row.id)?.staff || [], iso: x.date,
          onApply: (accs) => { hol.cells[key] = accs; hol.dirty = true; holSyncWork(); renderPlan(); holCheck(); },
        })));
        td.append(box); tr.append(td);
      });
      t2.append(tr);
    });
    const wrap2 = el("div", "rs-table-wrap"); wrap2.append(t2);
    const warn = el("div", "rs-warn"); warn.dataset.holWarn = "";
    s2.append(wrap2, warn);
    paintHolWarnings(warn);
    root.append(s2);

    // ---- 3. Phân việc ----
    const s3 = el("section", "task-panel rs-section");
    const h3 = el("div", "rs-head");
    h3.append(el("h2", "", "3. Phân việc ngày lễ"));
    const rewk = (keep) => async () => {
      try {
        const res = await api(groupPath("/holiday/work"), {method: "POST", body: {...holPayload(), keep}});
        hol.work = res.work; hol.warnings = res.warnings; hol.dirty = true; renderPlan();
      } catch (error) { toast(error.message, true); }
    };
    h3.append(button("🎲 Chọn lại người kiêm", "button-secondary small-button", "Giữ việc chính, chọn lại người kiêm Chat / Mail.", rewk(true)),
      button("↺ Lấy lại theo cấu hình", "button-secondary small-button", "Việc chính theo cấu hình NV, chọn lại người kiêm.", rewk(false)));
    s3.append(h3, help("Kéo thẻ tên sang cột ca khác để chuyển người (giữ Ctrl khi thả = sao chép). Kéo từ cột 'Chưa có ca' vào ca "
      + "để thêm; kéo ra cột đó hoặc '🗑 Bỏ khỏi ca' để bỏ. Trên mỗi thẻ: ô việc chính, +Chat / +Mail = kiêm thêm (bấm để bật / tắt). "
      + "Phân việc hiện trên ảnh lịch lễ và dùng cho tự động cấu hình trực ngày lễ (người Nghe / Gọi đi), KHÔNG nhập lên CCS. "
      + "Dòng Dự phòng không phân việc."));
    holSyncWork();
    const board3 = el("div", "rs-table-wrap");
    plan.days.forEach((x) => board3.append(holBoard(x.date, h)));
    s3.append(board3);
    root.append(s3);

    // ---- 4. Chốt / ảnh / CCS ----
    const s4 = el("section", "task-panel rs-section");
    s4.append(el("h2", "", "4. Chốt, xuất ảnh, nhập CCS"));
    const pushStatus = el("div", "rs-run-status");
    const confirmDup = (action) => !hol.dup.length || window.confirm(`Có người làm cả 2 ca lễ cùng ngày:\n${hol.dup.slice(0, 15).join("\n")}\n\nVẫn ${action}?`);
    const a4 = el("div", "rs-actions");
    a4.append(
      button("🖼 Tải ảnh lịch lễ", "button-secondary", "Ảnh lịch trực lễ để gửi NV.", async (e) => {
        if (!confirmDup("xuất ảnh")) return;
        e.currentTarget.disabled = true;
        try { await downloadFrom(groupPath("/holiday/image"), holPayload(), "Lich_truc_Le.png"); } catch (error) { toast(error.message, true); }
        e.currentTarget.disabled = false;
      }),
      button("✔ Chốt lịch lễ", "button-primary", "Lưu lịch lễ + phân việc (các đợt lễ sau dựa vào đây để cân đối).", async (e) => {
        if (!window.confirm(`Chốt lịch trực lễ ${plan.title}?`)) return;
        const btn = e.currentTarget; btn.disabled = true;
        try {
          let res;
          try { res = await api(groupPath("/holiday/finalize"), {method: "POST", body: holPayload()}); }
          catch (error) {
            if (!String(error.message).includes("cả 2 ca") || !window.confirm(`${error.message}\n\nVẫn chốt?`)) throw error;
            res = await api(groupPath("/holiday/finalize"), {method: "POST", body: {...holPayload(), force: true}});
          }
          toast(res.notice);
          hol.dirty = false; hol.data = null; hol.cells = null;
          await loadHoliday(); renderPlan();
        } catch (error) { toast(error.message, true); }
        btn.disabled = false;
      }),
      button("⬆ Nhập lên CCS", "button-secondary", "Thêm người vào ca lễ trên CCS (chỉ thêm, không xóa). Chạy bằng tài khoản của bạn.", async (e) => {
        if (!confirmDup("nhập lên CCS")) return;
        const btn = e.currentTarget; btn.disabled = true;
        try {
          const pre = await api(groupPath("/holiday/push-preview"), {method: "POST", body: holPayload()});
          if (!pre.items.length) { toast(["Không có ô nào cần nhập.", ...pre.notes].join("\n"), true); btn.disabled = false; return; }
          const mode = await choosePushMode(pre.items.map((it) => `• ${it.day} | ${it.row} | ${it.accs.join(", ")}`), pre.notes);
          if (!mode) { btn.disabled = false; return; }
          const res = await api(groupPath("/holiday/push"), {method: "POST", body: {...holPayload(), replace: mode === "replace"}});
          watchRun(res.run, pushStatus, () => { btn.disabled = false; });
        } catch (error) { toast(error.message, true); btn.disabled = false; }
      }),
    );
    s4.append(a4, pushStatus);
    root.append(s4);
    renderHolStatsSection();
  };

  // ---- 5. Số liệu sau lễ ----
  const renderHolStatsSection = () => {
    const h = hol.data;
    const s5 = el("section", "task-panel rs-section");
    s5.append(el("h2", "", "5. Số liệu sau lễ"));
    s5.append(help("Sau đợt lễ: lấy số cuộc gọi từng ngày (MySQL) + người trực, tổng xử lý (CCS) → lưu để lần sau đề xuất số người, xuất Excel. "
      + "Chạy nền bằng tài khoản của bạn, xem tiến độ ở dòng trạng thái."));
    const st = el("div", "rs-run-status");
    const runStats = async (extra, btn) => {
      btn.disabled = true;
      try {
        const res = await api(groupPath("/ccs/hol_stats"), {method: "POST", body: {extra}});
        watchRun(res.run, st, async (ok) => { btn.disabled = false; if (ok) { hol.data = null; await loadHoliday(); renderPlan(); } });
      } catch (error) { toast(error.message, true); btn.disabled = false; }
    };
    const grid = el("div", "rs-prep-grid");
    const field = (label, input) => { const f = el("label", "rs-field"); f.append(el("span", "", label), input); return f; };
    // Khung 1: lấy số liệu
    const b1 = el("div", "rs-box");
    b1.append(el("h3", "", "📈 Lấy số liệu"));
    if (h?.plan) {
      b1.append(el("div", "rs-muted", `Đợt đang mở: ${h.plan.title}`));
      const r = el("div", "rs-row");
      r.append(button("Lấy số liệu đợt đang mở", "button-primary small-button",
        "Các ngày đã qua của đợt lễ đang mở; nhân sự theo lịch lễ đã chốt (chưa chốt thì đọc lịch CCS).", (e) => runStats({mode: "plan"}, e.currentTarget)));
      b1.append(r);
    }
    b1.append(el("div", "rs-muted rs-mt-s", "Hoặc lấy số liệu một đợt cũ (nhân sự theo lịch CCS các ngày đó):"));
    const nm = el("input"); nm.placeholder = "vd Lễ 30/4 - 1/5/2026";
    const f0 = el("input"); f0.type = "date";
    const f1 = el("input"); f1.type = "date"; f1.title = "Tối đa 21 ngày, các ngày phải đã qua";
    const form = el("div", "rs-form");
    form.append(field("Tên đợt", nm), field("Từ ngày", f0), field("Đến ngày", f1));
    const r2 = el("div", "rs-row");
    r2.append(button("Lấy số liệu đợt cũ", "button-secondary small-button", "Nhân sự lấy theo lịch CCS các ngày đó.", (e) => {
      if (!f0.value || !f1.value) { toast("Chọn từ ngày / đến ngày.", true); return; }
      runStats({mode: "range", name: nm.value.trim(), from: f0.value, to: f1.value}, e.currentTarget);
    }));
    b1.append(form, r2, st);
    grid.append(b1);
    s5.append(grid);
    if (h) {
      // Khung 2: tự động + cài đặt
      const b2 = el("div", "rs-box");
      b2.append(el("h3", "", "⚙ Tự động & cài đặt"));
      const ar = el("label", "rs-check");
      const auto = el("input"); auto.type = "checkbox"; auto.checked = !!h.stats_auto;
      auto.addEventListener("change", async () => {
        try {
          const res = await api(groupPath("/holiday/auto"), {method: "POST", body: {on: auto.checked}});
          h.stats_auto = res.auto; auto.checked = res.auto;
          toast(res.auto ? "Đã bật tự lấy số liệu sau lễ." : "Đã tắt tự lấy số liệu sau lễ.");
        } catch (error) { auto.checked = !auto.checked; toast(error.message, true); }
      });
      const txt = el("span");
      txt.append(el("b", "", "🔁 Tự lấy số liệu sau lễ"), el("small", "rs-muted",
        "Sáng ngày làm việc đầu tiên sau đợt lễ đã ✔ Chốt, lượt Báo cáo đầu ngày tự tạo lượt lấy số liệu. Đợt đã có số liệu thì bỏ qua."));
      ar.append(auto, txt);
      const q = el("input"); q.value = (h.queues || []).join(", ");
      q.title = "Hàng đợi dự phòng ngày lễ (vd Tết tổng đài không vào 6801 / 6803), cách nhau dấu phẩy. Mặc định 9201, 9202.";
      const qr = el("div", "rs-row");
      qr.append(field("Hàng đợi dự phòng ngày lễ (Tết)", q), button("Lưu", "button-secondary small-button", "", async () => {
        try {
          const res = await api(groupPath("/holiday/queues"), {method: "POST", body: {queues: q.value.split(/[,;\s]+/).filter(Boolean)}});
          h.queues = res.queues; toast("Đã lưu hàng đợi dự phòng.");
        } catch (error) { toast(error.message, true); }
      }));
      qr.classList.add("rs-row-end");
      const link = el("a", "", "📊 Mở tab Số liệu trực Lễ (trang NV xem) ↗");
      link.href = `/lich-truc/${encodeURIComponent(state.groupId)}/so-lieu-truc-le`; link.target = "_blank";
      b2.append(ar, qr, link);
      grid.append(b2);
      // Khung 3: số liệu đã lưu
      const b3 = el("div", "rs-box rs-mt-s");
      b3.append(el("h3", "", "🗂 Số liệu đã lưu"));
      s5.append(b3);
      const periods = h.periods || [];
      if (!periods.length) b3.append(el("p", "rs-muted", "Chưa lưu số liệu đợt lễ nào."));
      else {
        const pr = el("div", "rs-row");
        const sel = el("select");
        periods.forEach((p) => sel.add(new Option(`${p.title} (lấy lúc ${p.run_at || "?"})`, p.id)));
        const tableBox = el("div", "rs-table-wrap");
        const show = () => {
          const p = periods.find((x) => x.id === sel.value);
          const t = el("table", "rs-table");
          const tr0 = el("tr");
          ["Ngày", "ÂL", "Gọi", "CĐƯ", "Nháy", "ĐƯ", "Tỷ lệ", "NV Nghe", "TB", "NV gọi", "Tổng XL", "TB XL", "NV Nghe / NV gọi"].forEach((x) => tr0.append(el("th", "", x)));
          t.append(tr0);
          p.days.forEach((r) => {
            const tr = el("tr");
            const tb = r.nghe ? Math.round(r.du / r.nghe) : "-";
            const tbxl = r.xl !== null && r.xl !== undefined && r.goi ? Math.round(r.xl / r.goi) : "-";
            [fmtDate(r.date), r.lunar, r.total, r.cdu, r.nhay, r.du, r.rate !== null ? `${(r.rate * 100).toFixed(2)}%` : "-", r.nghe, tb, r.goi,
              r.xl ?? "?", tbxl, `${r.nghe_list.join(", ") || "-"} / ${r.goi_list.join(", ") || "-"}${r.note ? ` [${r.note}]` : ""}`]
              .forEach((v) => tr.append(el("td", "", String(v))));
            t.append(tr);
          });
          tableBox.replaceChildren(el("p", "rs-muted", `Nhân sự theo ${p.staff_source || "?"}`), t);
        };
        sel.addEventListener("change", show);
        pr.append(sel,
          button("📄 Xuất Excel", "button-secondary small-button", "", async () => {
            try { await downloadFrom(groupPath(`/holiday/stats/${encodeURIComponent(sel.value)}/excel`), null, "So_lieu_truc_le.xlsx"); }
            catch (error) { toast(error.message, true); }
          }),
          button("🗑 Xóa đợt này", "button-secondary small-button danger-text", "Xóa số liệu đã lưu của đợt này", async () => {
            const p = periods.find((x) => x.id === sel.value);
            if (!window.confirm(`Xóa số liệu đã lưu của đợt '${p.title}'?`)) return;
            try {
              await api(groupPath(`/holiday/stats/${encodeURIComponent(sel.value)}`), {method: "DELETE"});
              hol.data = null; await loadHoliday(); renderPlan();
            } catch (error) { toast(error.message, true); }
          }));
        b3.append(pr, tableBox);
        show();
      }
    }
    root.append(s5);
  };

  // =====================================================================================
  //                                   THỐNG KÊ
  // =====================================================================================
  const renderStats = async () => {
    root.replaceChildren(viewTabs(), el("div", "empty-state", "Đang tải thống kê…"));
    let data;
    try { data = await api(groupPath("/stats")); } catch (error) {
      root.replaceChildren(viewTabs(), el("div", "empty-state", error.message)); return;
    }
    root.replaceChildren(viewTabs());
    const sec = el("section", "task-panel rs-section");
    sec.append(el("h2", "", "Thống kê lượt trực theo lịch CCS"));
    sec.append(help("Số lượt (ngày) mỗi NV đã làm từng ca trong các tuần đọc từ CCS – để tham khảo khi sửa tay. Đếm theo 'Dòng ca trên CCS' "
      + "của từng ca; ca không nhập CCS (vd hành chính sáng Thứ 7) không có ở đây. Cùng dữ liệu với nút 📥 Đọc lịch CCS ở Lịch tuần."));
    const bar = el("div", "rs-row");
    const weeks = el("input"); weeks.type = "number"; weeks.min = "1"; weeks.max = "26"; weeks.value = data.history?.weeks || 8; weeks.className = "rs-num";
    weeks.title = "Số tuần trước tuần đang chọn ở Lịch tuần (mỗi tuần mở 1 trang CCS, khoảng 2 giây)";
    const st = el("div", "rs-run-status");
    bar.append(el("span", "", "Đọc"), weeks, el("span", "", "tuần trước"), button("📥 Đọc lịch CCS", "button-secondary small-button",
      "Đăng nhập CCS (tài khoản của bạn), CHỈ ĐỌC trang 'Lịch làm việc' các tuần trước.", async (e) => {
        const btn = e.currentTarget; btn.disabled = true;
        try {
          const res = await api(groupPath("/ccs/read_history"), {method: "POST", body: {base: state.base, weeks: Number(weeks.value) || 8}});
          watchRun(res.run, st, async (ok) => { btn.disabled = false; if (ok) { await loadState(); renderPlan(); } });
        } catch (error) { toast(error.message, true); btn.disabled = false; }
      }));
    sec.append(bar, st);
    if (!data.history) {
      sec.append(el("p", "rs-muted", "Chưa đọc lịch CCS – bấm 📥 Đọc lịch CCS."));
      root.append(sec); return;
    }
    sec.append(el("p", "rs-muted", `Lịch CCS từ ${fmtDate(data.from)} đến ${fmtDate(data.to)} (đọc lúc ${data.history.at} bởi ${data.history.by}).`));
    const t = el("table", "rs-table rs-stats");
    const r0 = el("tr"); const r1 = el("tr");
    r0.append(el("th", "", "NV")); r1.append(el("th", "", ""));
    data.groups.forEach((g) => {
      const th = el("th", "rs-center", g.label); th.colSpan = g.shifts.length + 1; r0.append(th);
      g.shifts.forEach((s) => { const c = el("th", "", s.name); c.title = `Dòng ca CCS: ${s.row}`; r1.append(c); });
      r1.append(el("th", "", "Tổng"));
    });
    const thead = el("thead"); thead.append(r0, r1); t.append(thead);
    const tb = el("tbody");
    data.staff.forEach((acc) => {
      const row = data.rows[acc] || {};
      const tr = el("tr");
      tr.append(el("th", "", acc));
      data.groups.forEach((g) => {
        let total = 0;
        g.shifts.forEach((s) => { const n = row[s.name] || 0; total += n; tr.append(el("td", n ? "rs-center" : "rs-center rs-muted", n ? String(n) : "·")); });
        tr.append(el("td", "rs-center rs-total", total ? String(total) : "·"));
      });
      tb.append(tr);
    });
    t.append(tb);
    const wrap = el("div", "rs-table-wrap"); wrap.append(t);
    sec.append(wrap);
    if (data.duplicates.length) {
      const w = el("div", "rs-warn");
      data.duplicates.forEach((x) => w.append(el("div", "", `⚠ ${x}`)));
      sec.append(w);
    }
    root.append(sec);
  };

  // =====================================================================================
  //                               CẤU HÌNH NV & CA TRỰC
  // =====================================================================================
  let cfgTab = "staff";
  let selectedShift = null;
  const markCfgDirty = () => {
    state.dirty = true;
    root.querySelector("[data-rs-dirty]")?.removeAttribute("hidden");
  };
  const renderConfig = () => {
    const d = state.data;
    root.replaceChildren();
    const top = el("div", "rs-top");
    const gp = groupPicker();
    if (gp) top.append(gp);
    if (!d.can_edit) top.append(el("span", "rs-chip", "Chỉ xem – bạn chưa có quyền sửa cấu hình nhóm của task này."));
    root.append(top);
    const tabs = el("div", "rs-tabs");
    [["staff", "1. NV Phòng 1"], ["leads", "2. Phụ trách & mốc Thứ 7"], ["shifts", "3. Ca trực"]].forEach(([id, label]) => {
      const t = button(label, `rs-tab${cfgTab === id ? " is-active" : ""}`, "", () => { commitShiftEditor(); cfgTab = id; renderConfig(); });
      tabs.append(t);
    });
    tabs.append(helpButton());
    root.append(tabs);
    const body = el("section", "task-panel rs-section");
    if (cfgTab === "staff") renderStaffTab(body);
    else if (cfgTab === "leads") renderLeadsTab(body);
    else renderShiftsTab(body);
    root.append(body);
    if (d.hours_mismatch.length) {
      const warn = el("div", "rs-warn");
      d.hours_mismatch.forEach((m) => warn.append(el("div", "", `⚠ ${m}`)));
      root.append(warn);
    }
    const foot = el("div", "rs-footer");
    const dirty = el("span", "rs-dirty", "● Có thay đổi chưa lưu");
    dirty.dataset.rsDirty = "";
    dirty.hidden = !state.dirty;
    const save = button("💾 Lưu cấu hình (Ctrl+S)", "button-primary", "Lưu NV, phụ trách, ca trực cho cả nhóm (có lịch sử phiên bản).", saveConfig);
    save.disabled = !d.can_edit;
    foot.append(dirty, button("↺ Bỏ thay đổi", "button-secondary", "Nạp lại cấu hình đã lưu", () => {
      if (state.dirty && !window.confirm("Bỏ các thay đổi chưa lưu?")) return;
      load();
    }), save);
    root.append(foot);
    root.querySelectorAll("input, select").forEach((x) => { if (!d.can_edit && !x.matches("[type=search]")) x.disabled = true; });
  };

  const saveConfig = async () => {
    if (!state.data.can_edit) return;
    if (cfgTab === "shifts") commitShiftEditor();
    try {
      const res = await api(groupPath("/cfg"), {method: "PUT", body: {cfg: state.cfg}});
      state.cfg = JSON.parse(JSON.stringify(res.cfg));
      state.data.cfg = res.cfg;
      state.data.hours_mismatch = res.hours_mismatch;
      state.dirty = false;
      toast(res.notice);
      renderConfig();
    } catch (error) { toast(error.message, true); }
  };

  // ---- Tab NV ----
  const renderStaffTab = (body) => {
    const d = state.data;
    body.append(el("h2", "", "NV Phòng 1"));
    if (d.staff_from_common) {
      // NV + việc làm được nằm ở bảng Nhân sự dùng chung (cuối tab Cấu hình) (dùng chung nhiều task); ở đây chỉ chọn nhóm Chẵn / Lẻ
      const note = el("div", "notice tl-common-note");
      note.append(el("strong", "", "Danh sách NV, họ tên, việc làm được (Nghe / Gọi / Mail / Chat): "),
        document.createTextNode("lấy từ bảng Nhân sự chung (người Phòng 1 đang làm). Ở đây chỉ chọn nhóm Thứ 7 Chẵn / Lẻ. "));
      const link = el("a", "", "↓ Sửa ở mục Nhân sự (dùng chung) cuối trang");
      link.href = "#common-config";
      link.title = "Thêm / bớt NV, đổi việc làm được, đánh dấu nghỉ dài ngày – bảng Nhân sự dùng chung ở cuối tab này.";
      note.append(link);
      body.append(note);
      const table = el("table", "rs-table rs-staff");
      const hr = el("tr");
      ["Acc", "Họ tên", "Nhóm Thứ 7", ...d.labels.groups.map(([, l]) => l)].forEach((t) => hr.append(el("th", "", t)));
      const thead = el("thead"); thead.append(hr); table.append(thead);
      const tbody = el("tbody");
      state.cfg.staff.forEach((s) => {
        const tr = el("tr");
        tr.append(el("td", "", s.acc), el("td", "", s.name || ""));
        const par = el("select");
        [["", "–"], ["chan", "Tuần chẵn"], ["le", "Tuần lẻ"]].forEach(([v, l]) => par.add(new Option(l, v, false, s.parity === v)));
        par.title = "Nhóm đi làm Thứ 7; '–' = không đi Thứ 7";
        par.addEventListener("change", () => { s.parity = par.value; markCfgDirty(); });
        const tdp = el("td"); tdp.append(par); tr.append(tdp);
        d.labels.groups.forEach(([g]) => tr.append(el("td", "rs-center", s.groups.includes(g) ? "✔" : "")));
        tbody.append(tr);
      });
      table.append(tbody);
      const wrap = el("div", "rs-table-wrap"); wrap.append(table);
      body.append(wrap);
      return;
    }
    body.append(help("Chẵn / Lẻ = nhóm đi làm Thứ 7 (xen kẽ theo mốc ở tab 2). Tick việc NV làm được: Nghe, Gọi đi, Mail, Chat "
      + "(việc chính trên ảnh lấy theo thứ tự Nghe > Gọi đi > Mail > Chat; người kiêm Chat / Mail chỉ chọn trong người có tick)."));
    const bar = el("div", "rs-row");
    const search = el("input"); search.type = "search"; search.placeholder = "Lọc acc / tên…"; search.title = "Lọc danh sách NV";
    const count = el("span", "rs-muted");
    bar.append(search, count, button("＋ Thêm NV", "button-secondary small-button", "Thêm 1 dòng NV mới", () => {
      state.cfg.staff.push({acc: "", name: "", parity: "", groups: ["nghe"]});
      markCfgDirty(); renderConfig();
      root.querySelector(".rs-staff tbody tr:last-child input")?.focus();
    }));
    body.append(bar);
    const table = el("table", "rs-table rs-staff");
    const hr = el("tr");
    ["Acc", "Họ tên", "Nhóm Thứ 7", ...d.labels.groups.map(([, l]) => l), ""].forEach((t) => hr.append(el("th", "", t)));
    const thead = el("thead"); thead.append(hr); table.append(thead);
    const tbody = el("tbody");
    state.cfg.staff.forEach((s, idx) => {
      const tr = el("tr");
      tr.dataset.search = lower(`${s.acc} ${s.name}`);
      const acc = el("input"); acc.value = s.acc; acc.placeholder = "vd TaoDV"; acc.title = "Acc Bkav (duy nhất)";
      acc.addEventListener("input", () => { s.acc = acc.value.trim(); markCfgDirty(); });
      const name = el("input"); name.value = s.name; name.placeholder = "Họ tên (không bắt buộc)";
      name.addEventListener("input", () => { s.name = name.value; markCfgDirty(); });
      const par = el("select");
      [["", "–"], ["chan", "Tuần chẵn"], ["le", "Tuần lẻ"]].forEach(([v, l]) => par.add(new Option(l, v, false, s.parity === v)));
      par.title = "Nhóm đi làm Thứ 7; '–' = không đi Thứ 7";
      par.addEventListener("change", () => { s.parity = par.value; markCfgDirty(); });
      [acc, name, par].forEach((x) => { const td = el("td"); td.append(x); tr.append(td); });
      d.labels.groups.forEach(([g, l]) => {
        const td = el("td", "rs-center");
        const cb = el("input"); cb.type = "checkbox"; cb.checked = s.groups.includes(g); cb.title = `${s.acc || "NV"} làm được ${l}`;
        cb.addEventListener("change", () => {
          s.groups = cb.checked ? [...new Set([...s.groups, g])] : s.groups.filter((x) => x !== g);
          markCfgDirty();
        });
        td.append(cb); tr.append(td);
      });
      const td = el("td");
      td.append(button("✖", "rs-x", "Xóa NV này khỏi danh sách", () => {
        if (!window.confirm(`Xóa ${s.acc || "dòng này"}?`)) return;
        state.cfg.staff.splice(idx, 1); markCfgDirty(); renderConfig();
      }));
      tr.append(td);
      tbody.append(tr);
    });
    table.append(tbody);
    const wrap = el("div", "rs-table-wrap"); wrap.append(table);
    body.append(wrap);
    const refresh = () => {
      const q = lower(search.value.trim());
      let shown = 0;
      tbody.querySelectorAll("tr").forEach((tr) => { tr.hidden = q && !tr.dataset.search.includes(q); if (!tr.hidden) shown += 1; });
      count.textContent = `${shown} / ${state.cfg.staff.length} NV`;
    };
    search.addEventListener("input", refresh);
    refresh();
  };

  // ---- Tab phụ trách + mốc ----
  const renderLeadsTab = (body) => {
    body.append(el("h2", "", "Người phụ trách Thứ 7"));
    body.append(help("Mỗi Thứ 7 có 1 người phụ trách theo nhóm Chẵn / Lẻ (không xếp vào ca). Đổi lịch phụ trách khai báo ở tab Lập lịch tuần."));
    const list = el("div", "rs-leads");
    state.cfg.leads.forEach((x, idx) => {
      const row = el("div", "rs-row");
      const acc = el("input"); acc.value = x.acc; acc.placeholder = "acc"; acc.title = "Acc người phụ trách";
      acc.addEventListener("input", () => { x.acc = acc.value.trim(); markCfgDirty(); });
      const par = el("select");
      [["chan", "Tuần chẵn"], ["le", "Tuần lẻ"], ["", "–"]].forEach(([v, l]) => par.add(new Option(l, v, false, x.parity === v)));
      par.addEventListener("change", () => { x.parity = par.value; markCfgDirty(); });
      row.append(acc, par, button("✖", "rs-x", "Xóa người phụ trách", () => { state.cfg.leads.splice(idx, 1); markCfgDirty(); renderConfig(); }));
      list.append(row);
    });
    body.append(list, button("＋ Thêm người phụ trách", "button-secondary small-button", "", () => {
      state.cfg.leads.push({acc: "", parity: "chan"}); markCfgDirty(); renderConfig();
    }));
    body.append(el("h2", "rs-mt", "Mốc tuần Chẵn / Lẻ"));
    body.append(help("Nhóm Thứ 7 xen kẽ đều từ mốc này (qua năm mới vẫn đúng). Ví dụ: Thứ 7 03/10/2026 là nhóm Tuần chẵn → 10/10 nhóm lẻ, 17/10 nhóm chẵn…"));
    const row = el("div", "rs-row");
    const date = el("input"); date.type = "date"; date.value = state.cfg.anchor.date; date.title = "Một ngày Thứ 7 làm mốc";
    date.addEventListener("change", () => { state.cfg.anchor.date = date.value; markCfgDirty(); });
    const par = el("select");
    [["chan", "là nhóm Tuần chẵn"], ["le", "là nhóm Tuần lẻ"]].forEach(([v, l]) => par.add(new Option(l, v, false, state.cfg.anchor.parity === v)));
    par.addEventListener("change", () => { state.cfg.anchor.parity = par.value; markCfgDirty(); });
    row.append(el("span", "", "Thứ 7"), date, par);
    body.append(row);
  };

  // ---- Tab ca trực ----
  let shiftEditor = null;     // {shift, inputs}
  const commitShiftEditor = () => { if (shiftEditor) shiftEditor.commit(); };
  const renderShiftsTab = (body) => {
    const d = state.data;
    const shifts = state.cfg.shifts;
    if (!selectedShift || !shifts.some((s) => s.id === selectedShift)) selectedShift = shifts[0]?.id || null;
    const layout = el("div", "rs-shift-layout");
    const left = el("div", "rs-shift-list");
    left.append(el("h3", "", "Danh sách ca"));
    const daysLabel = Object.fromEntries(d.labels.days);
    shifts.forEach((s) => {
      const item = button(`${s.name}`, `rs-shift-item${s.id === selectedShift ? " is-active" : ""}`,
        `${daysLabel[s.days]} · ${s.count} người${s.push ? "" : " · không nhập CCS"}`, () => {
          commitShiftEditor(); selectedShift = s.id; renderConfig();
        });
      item.append(el("small", "", ` ${daysLabel[s.days]} · ${s.count} người`));
      left.append(item);
    });
    const ccsStatus = el("div", "rs-run-status");
    left.append(button("＋ Thêm ca", "button-secondary small-button", "Thêm 1 ca mới (sửa tên, ngày, dòng ca CCS ở bên phải)", () => {
      commitShiftEditor();
      const id = `ca${Date.now()}`;
      shifts.push({id, name: "Ca mới", days: "wd", kind: "other", ccs_row: "", ccs_dist: "", count: 1, staff: [], push: true, chat_count: 0, mail_count: 0});
      selectedShift = id; markCfgDirty(); renderConfig();
    }), button("✖ Xóa ca đang chọn", "button-secondary small-button", "", () => {
      const s = shifts.find((x) => x.id === selectedShift);
      if (!s || !window.confirm(`Xóa ca '${s.name}'?`)) return;
      state.cfg.shifts = shifts.filter((x) => x.id !== selectedShift);
      selectedShift = null; shiftEditor = null; markCfgDirty(); renderConfig();
    }), button("🔄 Lấy danh sách ca từ CCS", "button-secondary small-button",
      "Đọc tên các dòng ca + 'Ca làm việc cho bộ chia việc' trên trang Tạo lịch làm việc của CCS (tài khoản của bạn) để chọn cho đúng.",
      async (e) => {
        if (state.dirty && !window.confirm("Lưu cấu hình trước? Bấm OK để lưu rồi lấy danh sách ca, Cancel để bỏ qua.")) return;
        if (state.dirty) await saveConfig();
        e.currentTarget.disabled = true;
        try {
          const res = await api(groupPath("/ccs/fetch_options"), {method: "POST", body: {base: ""}});
          watchRun(res.run, ccsStatus, (ok) => { if (ok) load(); });
        } catch (error) { toast(error.message, true); }
      }), ccsStatus);
    const right = el("div", "rs-shift-editor");
    const shift = shifts.find((s) => s.id === selectedShift);
    shiftEditor = null;
    if (shift) renderShiftEditor(right, shift);
    layout.append(left, right);
    body.append(layout);
  };

  const renderShiftEditor = (box, shift) => {
    const d = state.data;
    const field = (label, input, tip) => {
      const lab = el("label", "rs-field");
      lab.append(el("span", "", label), input);
      if (tip) { input.title = tip; lab.append(el("small", "rs-muted", tip)); }
      box.append(lab);
      return input;
    };
    const text = (value) => { const i = el("input"); i.value = value ?? ""; return i; };
    const select = (options, value) => { const s = el("select"); options.forEach(([v, l]) => s.add(new Option(l, v, false, v === value))); return s; };
    const num = (value) => { const i = el("input"); i.type = "number"; i.min = "0"; i.value = value ?? 0; return i; };
    const datalist = (id, options) => {
      let dl = document.getElementById(id);
      if (!dl) { dl = el("datalist"); dl.id = id; document.body.append(dl); }
      dl.replaceChildren(...options.map((o) => new Option(o, o)));
    };
    datalist("rs-row-options", state.cfg.row_options || []);
    datalist("rs-dist-options", state.cfg.dist_options || []);
    box.append(el("h3", "", `Sửa ca: ${shift.name}`));
    const name = field("Tên ca", text(shift.name), "Tên hiện trên bảng nháp và ảnh, vd 'Chiều Thứ 7 (13h-17h)'.");
    const days = field("Ngày áp dụng", select(d.labels.days, shift.days), "Thứ 2-6 / Thứ 7 / Chủ nhật / Ngày lễ.");
    const kind = field("Loại ca (tool tự xác định theo giờ ca)", select(d.labels.kinds, shift.kind),
      "Không chọn tay: tool tính từ giờ của dòng ca CCS (không có thì theo tên ca) khi Lưu – trước 8h = Trực sớm, "
      + "hết từ 22h = Tối, bắt đầu 12h = Ca 4, 13h-17h = Chiều, 8h-12h = Sáng, ca dài nhiều buổi = Khác.");
    kind.disabled = true;
    const row = field("Dòng ca trên CCS", text(shift.ccs_row), "Tên dòng ca trên bảng lịch CCS (gõ vài chữ để chọn). Ví dụ: Ca 4 (Thứ 7, CN: 12h - 20h).");
    row.setAttribute("list", "rs-row-options");
    const dist = field("Ca làm việc cho bộ chia việc", text(shift.ccs_dist), "Lựa chọn trong ô 'Ca làm việc cho bộ chia việc' khi nhập CCS.");
    dist.setAttribute("list", "rs-dist-options");
    const count = field("Số người mặc định", num(shift.count), "Hành chính sáng Thứ 7: 0 = cả nhóm đi làm.");
    const chat = field("Số người kiêm Chat (T7 / CN)", num(shift.chat_count), "Chọn ngẫu nhiên trong người có tick Chat.");
    const mail = field("Số người kiêm Mail (T7 / CN)", num(shift.mail_count), "Chọn ngẫu nhiên trong người có tick Mail.");
    const pushLab = el("label", "rs-check");
    const push = el("input"); push.type = "checkbox"; push.checked = shift.push;
    pushLab.append(push, document.createTextNode(" Nhập ca này lên CCS"));
    pushLab.title = "Bỏ tick với ca chỉ để hiển thị (vd Thứ 7 hành chính sáng).";
    box.append(pushLab);
    // Danh sách NV của ca (thứ tự = thứ tự xoay vòng Chủ nhật)
    box.append(el("h3", "rs-mt", `NV của ca (${shift.staff.length})`));
    box.append(help("Tool chỉ chọn người trong danh sách này. Chủ nhật xoay vòng theo đúng thứ tự danh sách: người mới tick được thêm vào cuối."));
    const bar = el("div", "rs-row");
    const filter = el("input"); filter.type = "search"; filter.placeholder = "Lọc…";
    const extra = el("input"); extra.setAttribute("list", "rs-staff-list"); extra.placeholder = "acc ngoài danh sách NV";
    box.append(staffDatalist());
    let order = [...shift.staff];
    const grid = el("div", "rs-staff-grid");
    const drawGrid = () => {
      grid.replaceChildren();
      const all = [...order, ...state.cfg.staff.map((s) => s.acc).filter((a) => a && !order.some((o) => lower(o) === lower(a)))];
      all.forEach((acc) => {
        const lab = el("label", "rs-pick");
        const cb = el("input"); cb.type = "checkbox"; cb.checked = order.some((o) => lower(o) === lower(acc));
        const pos = order.findIndex((o) => lower(o) === lower(acc));
        lab.append(cb, document.createTextNode(` ${pos >= 0 ? `${pos + 1}. ` : ""}${acc}`));
        lab.dataset.search = lower(acc);
        cb.addEventListener("change", () => {
          order = cb.checked ? [...order, acc] : order.filter((o) => lower(o) !== lower(acc));
          markCfgDirty(); drawGrid();
        });
        grid.append(lab);
      });
      const q = lower(filter.value.trim());
      grid.querySelectorAll(".rs-pick").forEach((lab) => { lab.hidden = q && !lab.dataset.search.includes(q); });
    };
    filter.addEventListener("input", drawGrid);
    bar.append(filter,
      button("Tick tất cả", "button-secondary small-button", "Thêm mọi NV (đang lọc) vào ca", () => {
        grid.querySelectorAll(".rs-pick:not([hidden]) input:not(:checked)").forEach((cb) => { cb.checked = true; cb.dispatchEvent(new Event("change")); });
      }),
      button("Bỏ tick", "button-secondary small-button", "Bỏ mọi NV khỏi ca", () => { order = []; markCfgDirty(); drawGrid(); }),
      extra,
      button("＋ Thêm vào ca", "button-secondary small-button", "Thêm acc không có trong danh sách NV (vd người phòng khác)", () => {
        const acc = extra.value.trim();
        if (acc && !order.some((o) => lower(o) === lower(acc))) { order.push(acc); extra.value = ""; markCfgDirty(); drawGrid(); }
      }));
    box.append(bar, grid);
    drawGrid();
    [name, days, kind, row, dist, count, chat, mail, push].forEach((x) => x.addEventListener("change", markCfgDirty));
    shiftEditor = {
      commit() {
        shift.name = name.value.trim() || shift.name;
        shift.days = days.value; shift.kind = kind.value;
        shift.ccs_row = row.value.trim(); shift.ccs_dist = dist.value.trim();
        shift.count = Math.max(0, Number(count.value) || 0);
        shift.chat_count = Math.max(0, Number(chat.value) || 0);
        shift.mail_count = Math.max(0, Number(mail.value) || 0);
        shift.push = push.checked;
        shift.staff = [...order];
      },
    };
  };

  // ---------- phím tắt + cảnh báo rời trang ----------
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && MODE === "config") {
      event.preventDefault();
      saveConfig();
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (state.dirty) { event.preventDefault(); event.returnValue = ""; }
  });

  load();
})();
