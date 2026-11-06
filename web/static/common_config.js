// Phần "🔗 Dùng chung với task khác" trong tab Cấu hình của từng task: dữ liệu nhiều task cùng dùng, LƯU 1 CHỖ (không lệch).
// Chỉ hiện các mục task đang mở dùng; mỗi mục ghi "Dùng chung với" task nào + ⓘ (dùng để làm gì, liên kết ra sao).
// Ai có quyền Sửa cấu hình task này thì sửa được (sửa ở đây = đổi cho cả các task kia). API: /api/common-config/<nhóm>?task_id=
(() => {
  const root = document.querySelector("[data-common-config]");
  if (!root) return;
  const TASK_ID = root.dataset.taskId || "";
  const TASK_QS = TASK_ID ? `?task_id=${encodeURIComponent(TASK_ID)}` : "";
  const csrf = document.body.dataset.csrf || "";
  let groups = [];
  try { groups = JSON.parse(root.dataset.groups || "[]"); } catch { groups = []; }
  const toast = (msg, isError = false) => (window.ppcToast ? window.ppcToast(msg, isError) : window.alert(msg));
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const api = async (url, options = {}) => {
    const response = await fetch(url, {...options,
      headers: {"X-CSRF-Token": csrf, ...(options.body ? {"Content-Type": "application/json"} : {})}});
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Lỗi kết nối.");
    return data;
  };
  const params = new URLSearchParams(window.location.search);
  const GROUP_KEY = "ppc-common-group";
  let saved = 0;
  try { saved = Number(window.localStorage.getItem(GROUP_KEY)) || 0; } catch { saved = 0; }
  const known = (id) => groups.some((g) => g.id === id);
  let groupId = [Number(params.get("group_id")), saved].find((id) => id && known(id)) || (groups[0] && groups[0].id);
  let tab = params.get("cc") || (TASK_ID ? "" : params.get("tab")) || "staff";
  let data = null;
  let state = null;            // bản đang sửa
  let secrets = {};            // bí mật mới nhập (chưa lưu)
  let dirty = false;
  let staffTouched = false;    // đã sửa / xem bảng Nhân sự -> lưu kèm bảng (bản gộp tự động chỉ lưu khi người dùng đồng ý)

  const info = (text) => { const i = el("span", "sch-info", "ⓘ"); i.title = text; i.tabIndex = 0; return i; };
  // Trong tab Cấu hình của 1 task: chỉ hiện các ô task đó dùng (ô khác cùng mục thuộc task khác, lưu cũng không nhận)
  const uses = (id) => !TASK_ID || (data.items || []).some((i) => i.id === id && i.used_by.some((u) => u.task_id === TASK_ID));
  const itemById = (id) => (data.items || []).find((item) => item.id === id) || {used_by: [], tooltip: ""};
  // Thẻ 1 mục: tiêu đề + ⓘ + dòng "Dùng cho:" (tên task -> link tới task đó)
  const card = (itemId, extraHelp) => {
    const item = itemById(itemId);
    const box = el("section", "sch-card cc-card");
    const head = el("h3", "", item.label || itemId);
    head.append(" ", info(item.tooltip));
    box.append(head);
    const used = el("div", "cc-used");
    const others = item.used_by.filter((u) => u.task_id !== TASK_ID);
    used.append(el("span", "cc-used-label", TASK_ID ? (others.length ? "🔗 Dùng chung với:" : "Chỉ task này dùng") : "Dùng cho:"));
    (TASK_ID ? others : item.used_by).forEach((u) => {
      const chip = u.task_id.startsWith("@") ? el("span", "cc-chip", u.task) : el("a", "cc-chip", `↗ ${u.task}`);
      // Link thật -> bấm thường = chuyển trang; Ctrl + bấm / chuột giữa = mở tab mới (trình duyệt tự xử lý)
      if (!u.task_id.startsWith("@")) chip.href = `/tasks/${encodeURIComponent(u.task_id)}?tab=config&group_id=${groupId}`;
      chip.title = u.task_id.startsWith("@") ? `${u.task}: ${u.purpose}`
        : `${u.task}: ${u.purpose}
Bấm để mở tab Cấu hình của task này (Ctrl + bấm = mở tab mới).`;
      used.append(chip);
    });
    if (TASK_ID && others.length) used.append(el("span", "cc-used-note", "– sửa ở đây là đổi cho cả các task này"));
    box.append(used);
    if (item.link) box.append(el("p", "cc-link", `🔗 ${item.link}`));
    if (extraHelp) box.append(el("p", "sch-hint", extraHelp));
    return box;
  };
  const markDirty = () => { dirty = true; if (tab === "staff") staffTouched = true; drawFooter(); };
  const timeInput = (value, onChange) => {
    const input = el("input", "sch-time"); input.type = "time"; input.value = value || "";
    input.disabled = !data.can_edit;
    input.addEventListener("input", () => { onChange(input.value); markDirty(); });
    return input;
  };

  // ---------- Tab Ngày lễ & mục tiêu
  const drawLe = (body) => {
    const grid = el("div", "sch-grid");
    const hol = card("holidays", "Mỗi dòng 1 ngày: dd/mm = năm nào cũng nghỉ (vd 30/04); dd/mm/yyyy = riêng 1 năm (Tết, Giỗ Tổ: thêm mỗi năm).");
    const area = el("textarea", "cc-textarea"); area.rows = 12; area.value = state.holidays.join("\n");
    area.disabled = !data.can_edit; area.title = "Mỗi dòng 1 ngày, vd 01/01 hoặc 17/02/2026.";
    const problem = el("p", "t7-form-error");
    const count = el("small", "muted");
    const check = () => {
      const bad = state.holidays.filter((x) => !/^\d{1,2}\/\d{1,2}(\/\d{4})?$/.test(x));
      problem.textContent = bad.length ? `Dòng sai dạng: ${bad.slice(0, 8).join(", ")}` : "";
      count.textContent = `${state.holidays.length} ngày`;
    };
    area.addEventListener("input", () => { state.holidays = area.value.split(/\r?\n/).map((x) => x.trim()).filter(Boolean); check(); markDirty(); });
    check();
    hol.append(area, count, problem);
    if (uses("holidays")) grid.append(hol);

    const right = el("div", "cc-stack");
    const thr = card("threshold");
    const thrIn = el("input", "sch-num"); thrIn.type = "number"; thrIn.step = "0.1"; thrIn.min = "0"; thrIn.max = "100";
    thrIn.value = state.rate.threshold; thrIn.disabled = !data.can_edit; thrIn.title = "Vd 95 = tỷ lệ từ 95% trở lên là đạt.";
    thrIn.addEventListener("input", () => { state.rate.threshold = thrIn.value; markDirty(); });
    const thrLine = el("div", "sch-inline"); thrLine.append("Đạt khi tỷ lệ ≥", thrIn, "%");
    thr.append(thrLine);
    if (uses("threshold")) right.append(thr);
    const inv = card("invoice_days");
    const invIn = el("input", "sch-num"); invIn.type = "number"; invIn.min = "0"; invIn.max = "15";
    invIn.value = state.rate.invoice_days; invIn.disabled = !data.can_edit; invIn.title = "Vd 3 = 3 ngày cuối tháng là cao điểm KH xuất hóa đơn.";
    invIn.addEventListener("input", () => { state.rate.invoice_days = invIn.value; markDirty(); });
    const invLine = el("div", "sch-inline"); invLine.append(invIn, "ngày cuối tháng");
    inv.append(invLine);
    if (uses("invoice_days")) right.append(inv);
    const sql = card("sql_windows", "Giờ kết thúc tính cả phút đó: 20:59 = tới trước 21:00.");
    [["sql_wd", "Thứ 2-6"], ["sql_sat", "Thứ 7"], ["sql_sun", "Chủ nhật"], ["sql_hol", "Ngày lễ"]].forEach(([key, label]) => {
      const pair = state.rate[key] || ["", ""];
      const line = el("div", "sch-line");
      const value = el("div", "sch-inline");
      value.append(timeInput(pair[0], (v) => { state.rate[key] = [v, (state.rate[key] || ["", ""])[1]]; }), "→",
        timeInput(pair[1], (v) => { state.rate[key] = [(state.rate[key] || ["", ""])[0], v]; }));
      line.append(el("span", "sch-line-label", label), value);
      sql.append(line);
    });
    const ca3 = el("div", "sch-line");
    const ca3Label = el("span", "sch-line-label", "Có trực tối: SQL tới ");
    ca3Label.append(info("Ngày có NV trực ca kết thúc sau 21h (đọc lịch CCS) → giờ SQL kéo tới giờ này. Vd 23:59."));
    ca3.append(ca3Label, timeInput(state.rate.sql_wd_ca3_end, (v) => { state.rate.sql_wd_ca3_end = v; }));
    sql.append(ca3);
    if (uses("sql_windows")) right.append(sql);
    grid.append(right);
    body.append(grid);
  };

  // ---------- Tab Nhân sự (1 bảng người dùng chung) ----------
  const STAFF_COLS = [
    ["hc", "Hành chính T2-6", "Làm HÀNH CHÍNH thứ 2-6 (ca này không xếp trên CCS). Dùng cho: Kiểm tra tỷ lệ (ai đang trong ca)."],
    ["groups:nghe", "Nghe", "Việc làm được: Nghe máy. Dùng cho: Xếp lịch (phân việc), Số liệu Thứ 7 (NV Nghe), Tự động cấu hình trực (thêm SML nghe Thứ 7 / CN, mở Work 59)."],
    ["groups:goi", "Gọi", "Việc làm được: Gọi đi. Dùng cho: Xếp lịch, Số liệu Thứ 7 (NV Gọi)."],
    ["groups:mail", "Mail", "Việc làm được: Mail. Dùng cho: Xếp lịch (người làm chính Mail không tính NV Nghe / Gọi)."],
    ["groups:chat", "Chat", "Việc làm được: Chat. Dùng cho: Xếp lịch."],
    ["work59", "Work 59", "Có trong danh sách acc Work 59. Dùng cho: Work 59 (chọn nguồn / đích), Báo cáo đầu ngày (đếm tồn), Số liệu Thứ 7. Acc ngắt buổi sáng / ca ngày chọn ở tab Work 59."],
    ["hau_kiem", "Hậu kiểm", "Có trong danh sách NV hậu kiểm. Dùng cho: Hậu kiểm ICD (mỗi lần bốc ngẫu nhiên 6 người)."],
  ];
  const staffFilter = {q: "", dept: "", status: "working"};
  const colGet = (p, key) => {
    const [field, val] = key.split(":");
    return val ? (p[field] || []).includes(val) : Boolean(p[field]);
  };
  const colSet = (p, key, on) => {
    const [field, val] = key.split(":");
    if (!val) { p[field] = on; return; }
    const list = (p[field] || []).filter((x) => x !== val);
    if (on) list.push(val);
    p[field] = list;
  };
  const todayIso = new Date().toISOString().slice(0, 10);
  const personActive = (p) => p.status === "left" ? false
    : p.status !== "long_leave" ? true
      : !((!p.leave_from || todayIso >= p.leave_from) && (!p.leave_to || todayIso <= p.leave_to));
  const drawStaffTab = (body) => {
    const meta = data.staff_meta;
    if (!data.values.staff_saved) {
      const banner = el("div", "notice warning");
      banner.append(el("strong", "", "Bản gộp tự động – CHƯA lưu. "),
        document.createTextNode("Gộp từ 4 danh sách cũ (Danh bạ SML của Kiểm tra tỷ lệ, NV Xếp lịch, acc Work 59, NV hậu kiểm), khớp theo acc. " +
          "Kiểm tra cột Phòng và các dòng có ⚠ rồi bấm 💾 Lưu. Chưa lưu thì các task vẫn dùng danh sách cũ của từng task."));
      body.append(banner);
    }
    const bar = el("div", "cc-staff-bar");
    const search = el("input"); search.type = "search"; search.placeholder = "🔍 Tìm acc / tên / SML…"; search.value = staffFilter.q;
    const dept = el("select"); dept.title = "Lọc theo phòng";
    [["", "Mọi phòng"], ...meta.depts].forEach(([v, l]) => dept.add(new Option(l, v, false, staffFilter.dept === v)));
    const status = el("select"); status.title = "Lọc theo trạng thái";
    [["working", "Đang làm (hôm nay)"], ["all", "Tất cả"], ["long_leave", "Nghỉ dài ngày"], ["left", "Đã nghỉ việc"]]
      .forEach(([v, l]) => status.add(new Option(l, v, false, staffFilter.status === v)));
    const count = el("span", "muted");
    bar.append(search, dept, status, count);
    if (data.can_edit) {
      const add = el("button", "button-secondary small-button", "＋ Thêm người"); add.type = "button";
      add.title = "Thêm 1 dòng người mới (mặc định Phòng 1, Đang làm).";
      add.addEventListener("click", () => {
        state.staff.unshift({acc: "", name: "", sml: "", dept: "p1", queues: [], hc: false, groups: [], work59: false,
          hau_kiem: false, status: "active", leave_from: "", leave_to: "", note: ""});
        staffFilter.q = ""; markDirty(); render();
        root.querySelector(".cc-staff tbody input")?.focus();
      });
      bar.append(add);
    }
    const links = el("span", "cc-staff-links");
    const roster = el("a", "", "↗ Chẵn / Lẻ, phụ trách ở Xếp lịch");
    roster.href = `/tasks/xep_lich?tab=config&group_id=${groupId}`;
    roster.title = "Nhóm đi làm Thứ 7 (Chẵn / Lẻ) và người phụ trách chỉ Xếp lịch dùng nên để ở task Xếp lịch (Ctrl + bấm = mở tab mới).";
    const breaks = el("a", "", "↗ Giờ giải lao ở Kiểm tra tỷ lệ");
    breaks.href = `/tasks/kiem_tra_tldu?tab=config&group_id=${groupId}`;
    breaks.title = "Giờ giải lao từng NV chỉ Kiểm tra tỷ lệ đáp ứng dùng (Ctrl + bấm = mở tab mới).";
    links.append(roster, breaks);
    bar.append(links);
    body.append(bar);

    const wrap = el("div", "table-wrap cc-staff-wrap");
    const table = el("table", "cc-staff");
    const hr = el("tr");
    [["Acc", "Tài khoản Bkav, viết đúng như trên CCS (vd AnhLVb). Dùng cho mọi task."],
      ["Họ tên", "Không bắt buộc, để dễ nhìn."],
      ["SML", "Số máy lẻ (chỉ chữ số, vd 7601). Dùng cho: Kiểm tra tỷ lệ (đối chiếu cuộc gọi), Tự động cấu hình trực (thêm / gỡ SML trên tổng đài)."],
      ["Phòng", "Phòng 1 / Phòng 2 / Khác. Dùng cho: Xếp lịch (chỉ NV Phòng 1), Tự động cấu hình trực (chỉ gỡ SML Phòng 1; ca kéo dài thêm SML cả Phòng 1 và Phòng 2 có trong ca)."],
      ...STAFF_COLS.map(([, l, t]) => [l, t]),
      ["Trạng thái", "Đang làm / Nghỉ dài ngày (sinh, chế độ – nhập từ ngày đến ngày, trong khoảng đó tự ẩn khỏi mọi task, hết hạn tự quay lại) / Đã nghỉ việc (ẩn hẳn, vẫn giữ lịch sử)."],
      ["Ghi chú", "Ghi chú tự do. Bản gộp tự động ghi nguồn và cảnh báo ⚠."], ["", ""]]
      .forEach(([t, tip]) => { const th = el("th", "", t); if (tip) th.title = tip; hr.append(th); });
    const thead = el("thead"); thead.append(hr); table.append(thead);
    const tbody = el("tbody");
    const drawRows = () => {
      tbody.replaceChildren();
      const q = staffFilter.q.trim().toLowerCase();
      let shown = 0;
      state.staff.forEach((p, idx) => {
        if (staffFilter.dept && p.dept !== staffFilter.dept) return;
        if (staffFilter.status === "working" && !personActive(p) && p.acc) return;
        if (["long_leave", "left"].includes(staffFilter.status) && p.status !== staffFilter.status) return;
        if (q && !`${p.acc} ${p.name} ${p.sml}`.toLowerCase().includes(q)) return;
        shown += 1;
        const tr = el("tr", personActive(p) ? "" : "is-inactive");
        const input = (field, width, placeholder) => {
          const i = el("input"); i.value = p[field] || ""; i.placeholder = placeholder; i.style.width = width; i.disabled = !data.can_edit;
          i.addEventListener("input", () => { p[field] = i.value.trim(); markDirty(); });
          const td = el("td"); td.append(i); return td;
        };
        tr.append(input("acc", "7.5rem", "vd AnhLVb"), input("name", "10rem", "Họ tên"), input("sml", "4.5rem", "vd 7601"));
        const sel = el("select"); sel.disabled = !data.can_edit;
        meta.depts.forEach(([v, l]) => sel.add(new Option(l, v, false, p.dept === v)));
        sel.addEventListener("change", () => { p.dept = sel.value; markDirty(); });
        const tdDept = el("td"); tdDept.append(sel); tr.append(tdDept);
        STAFF_COLS.forEach(([key, label]) => {
          const td = el("td", "cc-center");
          const cb = el("input"); cb.type = "checkbox"; cb.checked = colGet(p, key); cb.disabled = !data.can_edit;
          cb.title = `${p.acc || "người này"} – ${label}`;
          cb.addEventListener("change", () => { colSet(p, key, cb.checked); markDirty(); if (key === "work59") drawWork59Body(); });
          td.append(cb); tr.append(td);
        });
        const tdStatus = el("td", "cc-status");
        const st = el("select"); st.disabled = !data.can_edit;
        meta.statuses.forEach(([v, l]) => st.add(new Option(l, v, false, p.status === v)));
        st.addEventListener("change", () => { p.status = st.value; markDirty(); drawRows(); });
        tdStatus.append(st);
        if (p.status === "long_leave") {
          const range = el("div", "cc-leave");
          ["leave_from", "leave_to"].forEach((f) => {
            const d = el("input"); d.type = "date"; d.value = p[f] || ""; d.disabled = !data.can_edit;
            d.title = f === "leave_from" ? "Nghỉ từ ngày" : "Đến ngày (hết hạn tự quay lại Đang làm)";
            d.addEventListener("change", () => { p[f] = d.value; markDirty(); });
            range.append(d);
          });
          tdStatus.append(range);
        }
        tr.append(tdStatus);
        const tdNote = el("td", "cc-note");
        const note = el("input"); note.value = p.note || ""; note.placeholder = "Ghi chú"; note.disabled = !data.can_edit;
        note.addEventListener("input", () => { p.note = note.value; markDirty(); });
        tdNote.append(note);
        if (p._from && p._from.length) tdNote.append(el("small", "muted", `Từ: ${p._from.join(", ")}`));
        (p._flags || []).forEach((f) => tdNote.append(el("small", "cc-flag", `⚠ ${f}`)));
        tr.append(tdNote);
        const tdX = el("td");
        if (data.can_edit) {
          const x = el("button", "rs-x", "✖"); x.type = "button";
          x.title = "Xóa hẳn dòng này. Người đã nghỉ nên chọn Trạng thái 'Đã nghỉ việc' để giữ lịch sử thay vì xóa.";
          x.addEventListener("click", () => {
            if (!window.confirm(`Xóa hẳn ${p.acc || "dòng này"}? (Người đã nghỉ nên chọn 'Đã nghỉ việc' thay vì xóa)`)) return;
            state.staff.splice(idx, 1); markDirty(); drawRows();
          });
          tdX.append(x);
        }
        tr.append(tdX);
        tbody.append(tr);
      });
      const working = state.staff.filter((p) => p.acc && personActive(p)).length;
      count.textContent = `Hiện ${shown} · ${working} người đang làm / ${state.staff.filter((p) => p.acc).length} người`;
    };
    search.addEventListener("input", () => { staffFilter.q = search.value; drawRows(); });
    dept.addEventListener("change", () => { staffFilter.dept = dept.value; drawRows(); });
    status.addEventListener("change", () => { staffFilter.status = status.value; drawRows(); });
    table.append(tbody);
    wrap.append(table);
    body.append(wrap);
    drawRows();
  };
  // Danh sách acc Work 59: có bảng Nhân sự (đã lưu hoặc bản gộp) -> lấy theo cột Work 59
  const work59Accs = () => (state.staff && state.staff.length
    ? state.staff.filter((p) => p.acc && p.work59 && personActive(p)).map((p) => p.acc) : state.work59_all_accs);

  // ---------- Tab Work 59
  const accPicker = (title, help, selected, others, onChange) => {
    const wrap = el("div", "cc-picker");
    const head = el("div", "cc-picker-head");
    const name = el("strong", "", title);
    name.append(" ", info(help));
    const count = el("small", "muted");
    head.append(name, count);
    const list = el("div", "cc-checklist");
    const draw = () => {
      list.replaceChildren();
      work59Accs().forEach((acc) => {
        const lab = el("label", "check-label");
        const box = el("input"); box.type = "checkbox"; box.checked = selected().includes(acc);
        box.disabled = !data.can_edit;
        const taken = others().find((o) => o.list().includes(acc));
        if (taken && !box.checked) { lab.classList.add("is-taken"); lab.title = `${acc} đang ở "${taken.name}" – tick ở đây sẽ bỏ khỏi bên kia.`; }
        box.addEventListener("change", () => { onChange(acc, box.checked); markDirty(); drawWork59Body(); });
        lab.append(box, document.createTextNode(acc));
        list.append(lab);
      });
      if (!work59Accs().length) list.append(el("p", "muted", "Chưa có acc – tick cột Work 59 ở tab Nhân sự."));
      count.textContent = `đã chọn ${selected().length}`;
    };
    draw();
    wrap.append(head, list);
    return wrap;
  };
  const toggle = (arr, acc, on) => (on ? [...new Set([...arr, acc])] : arr.filter((x) => x !== acc));
  let work59Body = null;
  const drawWork59Body = () => {
    if (!work59Body) return;
    work59Body.replaceChildren();
    const grid = el("div", "sch-grid");
    const all = card("work59_all_accs");
    if (state.staff && state.staff.length) {
      // Có bảng Nhân sự: danh sách acc Work 59 = người đang làm có tick cột Work 59
      const chips = el("div", "cc-acc-chips");
      work59Accs().forEach((acc) => chips.append(el("span", "cc-chip", acc)));
      const link = el("a", "", "↗ Sửa ở mục Nhân sự (cột Work 59)");
      link.href = `#common-config`;
      link.title = "Thêm / bớt acc Work 59 bằng cột Work 59 của bảng Nhân sự (Ctrl + bấm = mở tab mới).";
      link.addEventListener("click", (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault(); tab = "staff"; window.history.replaceState(null, "", link.href); render();
      });
      all.append(chips, el("small", "muted", `${work59Accs().length} acc · `), link);
    } else {
      const area = el("textarea", "cc-textarea"); area.rows = 12; area.value = state.work59_all_accs.join("\n");
      area.disabled = !data.can_edit;
      area.addEventListener("change", () => {
        state.work59_all_accs = [...new Set(area.value.split(/\r?\n/).map((x) => x.trim()).filter(Boolean))];
        markDirty(); drawWork59Body();
      });
      all.append(area, el("small", "muted", `${state.work59_all_accs.length} acc · sửa xong bấm ra ngoài ô để cập nhật các ô chọn`));
    }
    if (uses("work59_all_accs")) grid.append(all);

    const hand = card("daily_night_accs");
    const handPick = el("div", "cc-pickers");
    const night = {name: "Acc ngắt buổi sáng", list: () => state.daily_night_accs};
    const day = {name: "Acc CA NGÀY", list: () => state.daily_day_accs};
    handPick.append(
      accPicker("1. Acc ngắt Work 59 buổi sáng (về 0%)", itemById("daily_night_accs").tooltip, night.list, () => [day], (acc, on) => {
        state.daily_night_accs = toggle(state.daily_night_accs, acc, on);
        if (on) state.daily_day_accs = toggle(state.daily_day_accs, acc, false);
      }),
      accPicker("2. Acc CA NGÀY (nhận hồ sơ còn lại)", itemById("daily_day_accs").tooltip, day.list, () => [night], (acc, on) => {
        state.daily_day_accs = toggle(state.daily_day_accs, acc, on);
        if (on) state.daily_night_accs = toggle(state.daily_night_accs, acc, false);
      }));
    hand.querySelector("h3").firstChild.textContent = "Bàn giao Work 59 buổi sáng ";
    hand.append(handPick);
    if (uses("daily_night_accs") || uses("daily_day_accs")) grid.append(hand);

    const eve = card("work59_config");
    const cfg = state.work59_config;
    const src = {name: "nguồn", list: () => cfg.source_users};
    const dst = {name: "đích", list: () => cfg.target_users};
    const evePick = el("div", "cc-pickers");
    evePick.append(
      accPicker("Acc NGUỒN (mở nhận việc, hồ sơ được chia đi)", "Task Work 59 mở nhận việc 100% cho acc này rồi chia hồ sơ mới cho acc đích.",
        src.list, () => [dst], (acc, on) => {
          cfg.source_users = toggle(cfg.source_users, acc, on);
          if (on) cfg.target_users = toggle(cfg.target_users, acc, false);
        }),
      accPicker("Acc ĐÍCH (nhận hồ sơ)", "Hồ sơ mới của acc nguồn được chia đều cho các acc này.", dst.list, () => [src], (acc, on) => {
        cfg.target_users = toggle(cfg.target_users, acc, on);
        if (on) cfg.source_users = toggle(cfg.source_users, acc, false);
      }));
    eve.append(evePick);
    const intIn = el("input", "sch-num"); intIn.type = "number"; intIn.min = "10"; intIn.max = "3600"; intIn.value = cfg.interval_seconds;
    intIn.disabled = !data.can_edit; intIn.title = "10 - 3600 giây. Vd 60 = mỗi phút quét 1 lần.";
    intIn.addEventListener("input", () => { cfg.interval_seconds = Number(intIn.value); markDirty(); });
    const intLine = el("div", "sch-inline"); intLine.append("Quét mỗi", intIn, "giây");
    eve.append(intLine);
    if (uses("work59_config")) grid.append(eve);
    work59Body.append(grid);
  };
  const drawWork59 = (body) => { work59Body = el("div"); body.append(work59Body); drawWork59Body(); };

  // ---------- Tab Chứng thư số
  const secretStatus = (name) => {
    const st = data.values.secrets[name] || {};
    if (secrets[name]) return el("span", "cc-secret is-new", "● sẽ lưu khi bấm Lưu");
    return el("span", `cc-secret ${st.set ? "is-set" : "is-empty"}`, st.set ? (st.label || "●●●● đã đặt") : "CHƯA đặt");
  };
  const drawCert = (body) => {
    const grid = el("div", "sch-grid");
    const login = card("ejbca_login", "Chứng thư (.p12 / .pfx) của tài khoản quản trị EJBCA. Hết hạn thì chọn file mới rồi Lưu.");
    const fileLine = el("div", "sch-line");
    const file = el("input"); file.type = "file"; file.accept = ".p12,.pfx"; file.disabled = !data.can_edit;
    file.title = "Chọn file .p12 / .pfx trên máy của bạn – lưu mã hóa trên máy chủ, không hiển thị lại.";
    file.addEventListener("change", () => {
      const f = file.files[0];
      if (!f) return;
      if (f.size > 44000) { toast("File quá lớn (tối đa ~44 KB).", true); file.value = ""; return; }
      const reader = new FileReader();
      reader.onload = () => { secrets.ejbca_login_p12 = String(reader.result).split(",")[1] || ""; markDirty(); render(); };
      reader.readAsDataURL(f);
    });
    const fileVal = el("div", "sch-inline"); fileVal.append(file, secretStatus("ejbca_login_p12"));
    fileLine.append(el("span", "sch-line-label", "File chứng thư"), fileVal);
    login.append(fileLine);
    login.append(passwordLine("ejbca_login_password", "Mật khẩu file", "Mật khẩu của file .p12 đăng nhập EJBCA."));
    if (uses("ejbca_login")) grid.append(login);
    const pass = card("cert_password");
    pass.append(passwordLine("cert_password", "Mật khẩu", "Mật khẩu chung đặt cho chứng thư số gia hạn / xuất VPN."));
    if (uses("cert_password")) grid.append(pass);
    body.append(grid);
  };
  const passwordLine = (name, label, help) => {
    const line = el("div", "sch-line");
    const input = el("input"); input.type = "password"; input.autocomplete = "new-password";
    input.placeholder = "Nhập để đổi (để trống = giữ nguyên)"; input.disabled = !data.can_edit; input.title = help;
    input.value = secrets[name] || "";
    input.addEventListener("input", () => { if (input.value) secrets[name] = input.value; else delete secrets[name]; markDirty(); });
    const value = el("div", "sch-inline"); value.append(input, secretStatus(name));
    line.append(el("span", "sch-line-label", label), value);
    return line;
  };

  // ---------- Tab Tổng đài ----------
  const WD_VI = {mon: "T2", tue: "T3", wed: "T4", thu: "T5", fri: "T6", sat: "T7", sun: "CN"};
  const wdText = (v) => WD_VI[String(v || "").toLowerCase().slice(0, 3)] || v || "?";
  const hm = (h, m) => `${String(h || 0).padStart(2, "0")}:${String(m || 0).padStart(2, "0")}`;
  const drawPbx = (body) => {
    const x = state.pbx;
    const grid = el("div", "sch-grid");
    const conn = card("pbx", "Mật khẩu lưu mã hóa, không hiển thị lại. 2 server làm giống hệt nhau.");
    const line = (label, control, tip) => {
      const row = el("div", "sch-line");
      const name = el("span", "sch-line-label", label);
      if (tip) { name.append(" ", info(tip)); control.title = tip; }
      const v = el("div", "sch-line-value"); v.append(control);
      row.append(name, v);
      return row;
    };
    const text = (value, onChange, placeholder) => {
      const i = el("input"); i.type = "text"; i.value = value || ""; i.placeholder = placeholder || ""; i.disabled = !data.can_edit;
      i.addEventListener("input", () => { onChange(i.value.trim()); markDirty(); });
      return i;
    };
    const servers = el("textarea", "cc-textarea"); servers.rows = 2; servers.value = (x.servers || []).join("\n");
    servers.disabled = !data.can_edit;
    servers.addEventListener("input", () => { x.servers = servers.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean); markDirty(); });
    conn.append(line("Server", servers, "Mỗi dòng 1 server, vd https://voipca.bkav.com và https://voipcg.bkav.com."));
    conn.append(line("Tài khoản", text(x.user, (v) => { x.user = v; }, "username trang quản trị"),
      "Tài khoản đăng nhập trang quản trị tổng đài (cùng 1 tài khoản cho cả 2 server)."));
    conn.append(passwordLine("pbx_password", "Mật khẩu", "Mật khẩu trang quản trị tổng đài – lưu mã hóa, không hiển thị lại."));
    const q = el("div", "sch-inline");
    const qMain = text(x.queue_main, (v) => { x.queue_main = v; }); qMain.className = "sch-num";
    const qOver = text(x.queue_overflow, (v) => { x.queue_overflow = v; }); qOver.className = "sch-num";
    q.append("chính", qMain, "tràn", qOver);
    conn.append(line("Hàng đợi", q, "6801 = hàng đợi chính Phòng 1; cuộc gọi chờ quá 45 giây tràn sang 6803."));
    // Phòng 2: chưa lưu ô nào thì hiện mặc định 6805 / 6901 (lưu trống = không làm hàng đợi đó)
    if (x.p2_queue_main === undefined) x.p2_queue_main = "6805";
    if (x.p2_queue_overflow === undefined) x.p2_queue_overflow = "6901";
    const q2 = el("div", "sch-inline");
    const q2Main = text(x.p2_queue_main, (v) => { x.p2_queue_main = v; }); q2Main.className = "sch-num";
    const q2Over = text(x.p2_queue_overflow, (v) => { x.p2_queue_overflow = v; }); q2Over.className = "sch-num";
    q2.append("chính", q2Main, "tràn", q2Over);
    conn.append(line("Hàng đợi Phòng 2", q2, "Tool CHỈ đụng SML Phòng 1 trong 2 hàng đợi này, KHÔNG thêm / gỡ SML Phòng 2. " +
      "Gỡ NV Phòng 1 (không Nghe) ở cả 2; thêm người Nghe chỉ vào hàng đợi tràn (6901 – ngày thường Phòng 1 có trong đó); " +
      "hàng đợi chính 6805 không thêm (chỉ cấu hình tay khi sự vụ). Sáng hôm sau trả phần Phòng 1 của 6901 về bình thường. " +
      "Xóa trống ô = tool không làm hàng đợi đó."));
    const tg = text(x.timegroup_id, (v) => { x.timegroup_id = v; }, "vd 213"); tg.className = "sch-num";
    conn.append(line("Nhóm giờ", tg, "Mã nhóm giờ trên trang Time Groups – '1854-082018 <213>' là 213."));
    grid.append(conn);

    const normal = el("section", "sch-card cc-card");
    const h = el("h3", "", "Cấu hình BÌNH THƯỜNG (để trả lại) ");
    h.append(info("Sáng hôm sau tool đưa hàng đợi + giờ tổng đài về đúng các giá trị dưới đây. Bấm 'Lấy từ tổng đài hiện tại' " +
      "lúc tổng đài đang ở cấu hình ngày thường để chụp lại, kiểm tra rồi Lưu."));
    normal.append(h);
    const actions = el("div", "sch-inline");
    const progress = el("div"); progress.hidden = true;
    if (data.can_edit) {
      const take = el("button", "button-secondary small-button", "⤓ Lấy từ tổng đài hiện tại"); take.type = "button";
      take.title = "Tạo 1 lượt chỉ ĐỌC hàng đợi + nhóm giờ trên server đầu tiên (không sửa gì). Cần lưu tài khoản / mật khẩu trước.";
      take.addEventListener("click", async () => {
        if (dirty && !window.confirm("Có thay đổi chưa lưu – lượt đọc dùng cấu hình ĐÃ LƯU. Tiếp tục?")) return;
        take.disabled = true;
        try {
          const res = await api(`/api/common-config/${groupId}/pbx-snapshot${TASK_QS}`, {method: "POST"});
          if (window.ppcRunProgress) window.ppcRunProgress(res.run, progress, {onDone: (ok) => { take.disabled = false; if (ok) useSnapshot(); }});
        } catch (error) { toast(error.message, true); take.disabled = false; }
      });
      const use = el("button", "button-secondary small-button", "Dùng kết quả vừa lấy"); use.type = "button";
      use.title = "Điền kết quả lần lấy gần nhất vào ô dưới (chưa lưu – kiểm tra rồi bấm Lưu).";
      use.addEventListener("click", () => useSnapshot());
      actions.append(take, use);
    }
    normal.append(actions, progress);
    [x.queue_main, x.queue_overflow, x.p2_queue_overflow].filter(Boolean).forEach((qid) => {
      const area = el("textarea", "cc-textarea"); area.rows = 3;
      area.value = ((x.normal_queues || {})[qid] || []).join(", "); area.disabled = !data.can_edit;
      area.addEventListener("input", () => {
        x.normal_queues = {...(x.normal_queues || {}), [qid]: area.value.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean)};
        markDirty();
      });
      const who = el("small", "cc-sml-names");
      const showNames = () => {
        const byS = Object.fromEntries((state.staff || []).filter((p) => p.sml).map((p) => [String(p.sml), p.acc]));
        const smls = ((x.normal_queues || {})[qid] || []);
        const p2 = qid === x.p2_queue_overflow && qid !== x.queue_main && qid !== x.queue_overflow;
        const shown = p2 ? smls.filter((sm) => byS[sm]) : smls;      // hàng đợi Phòng 2: chỉ hiện người có trong Nhân sự
        who.textContent = shown.length ? `${p2 ? "Phòng 1 " : ""}${shown.length} người: ` + shown.map((sm) => byS[sm] ? `${byS[sm]} (${sm})` : `SML ${sm} (chưa có trong Nhân sự)`).join(", ")
          + (p2 && smls.length > shown.length ? ` · ${smls.length - shown.length} SML Phòng 2 (tool không đụng)` : "") : "";
      };
      area.addEventListener("input", showNames);
      showNames();
      const cell = el("div"); cell.append(area, who);
      normal.append(line(`SML ${qid}`, cell, qid === x.p2_queue_overflow && qid !== x.queue_main && qid !== x.queue_overflow
        ? `Hàng đợi Phòng 2 – sáng hôm sau tool chỉ trả PHẦN PHÒNG 1 (SML có trong Nhân sự, Phòng 1) về đúng danh sách này; SML Phòng 2 giữ như đang có trên tổng đài.`
        : `SML nghe NGÀY THƯỜNG của hàng đợi ${qid} – sáng hôm sau tool ghi đúng danh sách này lên tổng đài để trả lại. ` +
        "Danh sách RIÊNG của Tự động cấu hình trực (khác cột 'Nghe chính' của Kiểm tra tỷ lệ). Cách nhau dấu phẩy, vd 3293, 3945, 7601."));
    });
    const rows = Object.entries(x.normal_rows || {});
    if (rows.length) {
      const table = el("table", "sch-table");
      // không hiện mã dòng: FreePBX đổi mã mỗi lần Submit nhóm giờ, tool tìm dòng theo Thứ (pbx.row_sig)
      table.innerHTML = "<thead><tr><th>Thứ</th><th>Giờ bình thường</th></tr></thead>";
      const tb = el("tbody");
      rows.forEach(([, r]) => {
        const tr = el("tr");
        tr.append(el("td", "", `${wdText(r.wday_start)} → ${wdText(r.wday_finish)}`),
          el("td", "", `${hm(r.hour_start, r.minute_start)} – ${hm(r.hour_finish, r.minute_finish)}`));
        tb.append(tr);
      });
      table.append(tb);
      normal.append(line("Giờ tổng đài", table, "Các dòng của nhóm giờ lúc bình thường (lấy từ tổng đài). Tool tìm dòng trên tổng đài theo cột Thứ, " +
        "nên sửa tay / Submit trên tổng đài (đổi mã dòng) không ảnh hưởng. Chỉ cần lấy lại khi đổi giờ bình thường hoặc đổi cách chia thứ."));
    } else {
      normal.append(el("p", "sch-hint", "Chưa có giờ tổng đài bình thường – bấm 'Lấy từ tổng đài hiện tại'."));
    }
    if (TASK_ID !== "cau_hinh_truc") {
      const duty = el("a", "", "↗ Bật / tắt từng bước, chạy thử ở task Tự động cấu hình trực");
      duty.href = `/tasks/cau_hinh_truc?tab=config&group_id=${groupId}`;
      duty.title = "Các bước tự động, chế độ Thêm / Ghi đè, chạy trước giờ ca, chạy thử (Ctrl + bấm = mở tab mới).";
      normal.append(el("p", "sch-hint"), duty);
    }
    grid.append(normal);
    body.append(grid);
  };
  const useSnapshot = async () => {
    try {
      const snap = await api(`/api/common-config/${groupId}/pbx-snapshot${TASK_QS}`);
      state.pbx.normal_queues = snap.queues || {};
      state.pbx.normal_rows = snap.rows || {};
      markDirty();
      tab = "pbx";
      render();
      toast(`Đã điền cấu hình lấy lúc ${snap.at} (${snap.server}) – kiểm tra rồi bấm Lưu.`);
    } catch (error) { toast(error.message, true); }
  };

  let footer = null;
  const drawFooter = () => {
    if (!footer) return;
    footer.replaceChildren();
    if (!data.can_edit) {
      footer.append(el("p", "notice", TASK_ID ? "Bạn chỉ xem được – cần quyền 'Sửa cấu hình' của task này (nhờ quản trị cấp)."
        : "Bạn chỉ xem được."));
      return;
    }
    const draftPending = !data.values.staff_saved && tab === "staff" && state.staff.length;
    const save = el("button", "button-primary", draftPending && !dirty ? "💾 Lưu bảng Nhân sự (bản gộp)" : "💾 Lưu phần dùng chung");
    save.type = "button"; save.disabled = !dirty && !draftPending;
    save.title = "Lưu mọi tab (Ctrl+S). Mỗi lần lưu tạo 1 phiên bản cấu hình, các task dùng mục đó lấy giá trị mới từ lượt chạy tiếp theo (Work 59 đang chạy: áp dụng ngay từ vòng quét sau).";
    save.addEventListener("click", saveAll);
    footer.append(save);
    if (dirty) footer.append(el("span", "sch-dirty", "● Có thay đổi chưa lưu"));
  };
  const saveAll = async () => {
    const withStaff = data.values.staff_saved || staffTouched || tab === "staff";
    if ((!dirty && !(withStaff && !data.values.staff_saved)) || !data.can_edit) return;
    const payload = {holidays: state.holidays, rate: state.rate, pbx: state.pbx,
      work59: {work59_all_accs: state.work59_all_accs, daily_night_accs: state.daily_night_accs,
        daily_day_accs: state.daily_day_accs, work59_config: state.work59_config},
      secrets};
    if (withStaff) {
      payload.staff = state.staff.map(({_from, _flags, ...p}) => p);   // bỏ ghi chú nguồn của bản gộp
    }
    try {
      const res = await api(`/api/common-config/${groupId}${TASK_QS}`, {method: "PUT", body: JSON.stringify(payload)});
      toast(res.notice || "Đã lưu.");
      secrets = {};
      await load();
    } catch (error) { toast(error.message, true); }
  };

  const render = () => {
    root.replaceChildren();
    const top = el("div", "cc-top");
    if (groups.length > 1) {
      const box = el("label", "sch-next sch-group-box");
      const sel = el("select", "sch-group");
      groups.forEach((g) => { const o = el("option", "", g.name); o.value = g.id; if (g.id === groupId) o.selected = true; sel.append(o); });
      sel.addEventListener("change", () => {
        if (dirty && !window.confirm("Có thay đổi chưa lưu. Bỏ qua và chuyển nhóm?")) { sel.value = groupId; return; }
        groupId = Number(sel.value);
        try { window.localStorage.setItem(GROUP_KEY, String(groupId)); } catch { /* bỏ qua */ }
        load();
      });
      box.append(el("small", "", "Nhóm"), sel);
      top.append(box);
    }
    if (TASK_ID) {
      const h = el("h2", "cc-embed-title", "🔗 Dùng chung với task khác ");
      h.append(info("Các mục dưới đây nhiều task cùng dùng và chỉ LƯU 1 CHỖ, nên dữ liệu không bao giờ lệch giữa các task. " +
        "Sửa ở task nào cũng được (cần quyền Sửa cấu hình task đó) – các task còn lại tự lấy giá trị mới từ lượt chạy sau."));
      top.prepend(h);
    }
    const nav = el("nav", "task-tabs cc-tabs");
    if (!data.tabs.some((t) => t.id === tab)) tab = data.tabs[0] ? data.tabs[0].id : "";
    data.tabs.forEach((t) => {
      const a = el("a", t.id === tab ? "is-active" : "", t.label);
      a.href = TASK_ID ? `/tasks/${TASK_ID}?tab=config&group_id=${groupId}&cc=${t.id}#common-config`
        : `/common-config?group_id=${groupId}&tab=${t.id}`;
      a.title = `${t.help}
(Ctrl + bấm = mở tab mới)`;
      a.addEventListener("click", (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;       // để trình duyệt mở tab mới
        e.preventDefault();
        tab = t.id;
        window.history.replaceState(null, "", a.href);
        render();
      });
      nav.append(a);
    });
    if (data.tabs.length > 1 || !TASK_ID) top.append(nav);
    root.append(top);
    const current = data.tabs.find((t) => t.id === tab);
    if (current) root.append(el("p", "sch-help-block", current.help));
    const body = el("div", "cc-body");
    ({staff: drawStaffTab, le: drawLe, work59: drawWork59, cert: drawCert, pbx: drawPbx}[tab] || drawStaffTab)(body);
    root.append(body);
    footer = el("div", "sch-actions");
    root.append(footer);
    drawFooter();
  };

  const load = async () => {
    if (!groups.length) { root.replaceChildren(el("div", "empty-state", "Bạn chưa thuộc nhóm nào.")); return; }
    root.replaceChildren(el("div", "empty-state", "Đang tải phần dùng chung…"));
    try {
      data = await api(`/api/common-config/${groupId}${TASK_QS}`);
      if (TASK_ID && !data.tabs.length) { root.replaceChildren(); return; }
      const v = data.values;
      state = {holidays: [...v.holidays], rate: JSON.parse(JSON.stringify(v.rate)),
        staff: JSON.parse(JSON.stringify(v.staff_saved ? v.staff : (v.staff_draft || []))),
        pbx: JSON.parse(JSON.stringify(v.pbx || {})),
        work59_all_accs: [...v.work59_all_accs], daily_night_accs: [...v.daily_night_accs], daily_day_accs: [...v.daily_day_accs],
        work59_config: JSON.parse(JSON.stringify(v.work59_config))};
      dirty = false;
      staffTouched = false;
      render();
    } catch (error) { root.replaceChildren(el("div", "notice warning", error.message)); }
  };
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && dirty) { event.preventDefault(); saveAll(); }
  });
  window.addEventListener("beforeunload", (event) => { if (dirty) { event.preventDefault(); event.returnValue = ""; } });
  load();
})();
