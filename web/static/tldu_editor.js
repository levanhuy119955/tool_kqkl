/* Task 2.2 – Cài đặt kiểm tra tỷ lệ đáp ứng thấp. Giống cửa sổ "⚙ Cài đặt 2.2" của tool desktop (main_app_v2.open_tldu_settings_popup):
   6 tab Danh bạ SML · Lịch trực · Giải lao · Giờ ca & SQL · Ngày lễ · Nâng cao, 1 nút Lưu chung. Máy chủ kiểm tra lại như desktop. */
(() => {
  const root = document.querySelector("[data-tldu-editor]");
  if (!root) return;
  const csrf = document.body.dataset.csrf || "";
  const toast = (message, isError = false) => (window.ppcToast ? window.ppcToast(message, isError) : window.alert(message));
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const button = (text, className, tip, onClick) => {
    const node = el("button", className || "button-secondary small-button", text);
    node.type = "button";
    if (tip) node.dataset.ppcTitle = tip;
    if (onClick) node.addEventListener("click", onClick);
    return node;
  };
  const input = (value, tip, options = {}) => {
    const node = el("input");
    node.type = options.type || "text";
    node.value = value ?? "";
    if (tip) node.dataset.ppcTitle = tip;
    if (options.placeholder) node.placeholder = options.placeholder;
    if (options.width) node.style.width = options.width;
    return node;
  };
  const clone = (value) => JSON.parse(JSON.stringify(value ?? null));
  let groups = [];
  try { groups = JSON.parse(root.dataset.groups || "[]"); } catch { groups = []; }

  const ADVANCED = [
    ["threshold", "Ngưỡng tỷ lệ đạt (%)",
      "Tỷ lệ đáp ứng ≥ ngưỡng này là đạt (không cần giải trình). Mặc định 95. Ví dụ: đặt 96 thì ngày 95,5% vẫn phải giải trình."],
    ["troi_sec", "Trôi cuộc gọi: chuông reo quá (giây)",
      "Lượt đổ chuông NO ANSWER dài hơn số giây này = NV không nhấc máy dù máy online (trôi cuộc gọi). Mặc định 13 giây (theo cdrlog.NoAnswer_AC). " +
      "NO ANSWER 0 giây = máy không online; 1 tới mốc này = vừa đổ chuông thì KH ngắt."],
    ["break_tolerance_min", "Giờ giải lao: cho xê dịch ± (phút)",
      "NV nghỉ sớm / muộn hơn giờ nghỉ đã cấu hình bao nhiêu phút mà vẫn tính là 'đang giờ giải lao'. Mặc định 5. Ví dụ nghỉ 09:05–09:20, xê dịch 5 → 09:00–09:25 vẫn tính."],
    ["hc_grace_min", "Ca hành chính: cho online muộn tối đa (phút đầu ca)",
      "NV hành chính chưa online trong số phút đầu ca này (vd 8h00–8h05, quẹt thẻ 8h05) → ghi 'vừa vào ca, chưa kịp online'. Ca trực CCS không được lùi. Mặc định 5."],
    ["offline_alert_min", "SML cần kiểm tra: không online liên tục ≥ (phút)",
      "Trong giờ trực, tổng đài vẫn quét tới SML mà máy không online liên tục quá số phút này → ghi 'Cần check Acc - SML'. Mặc định 120."],
    ["lookup_before_min", "Tra từng cuộc: số phút TRƯỚC giờ nhỡ", "Khi tra đường đi của 1 cuộc nhỡ theo SĐT: lấy dữ liệu từ bao nhiêu phút trước giờ nhỡ. Mặc định 30."],
    ["lookup_after_min", "Tra từng cuộc: số phút SAU giờ nhỡ", "Lấy dữ liệu tới bao nhiêu phút sau giờ nhỡ. Mặc định 120."],
    ["cluster_gap_min", "Gom 1 mốc nếu các cuộc nhỡ cách nhau ≤ (phút)",
      "Các cuộc nhỡ gần nhau gom thành 1 mốc (sheet 'Mốc thời gian'). Số nhỏ → nhiều mốc lẻ; số lớn → ít mốc, mỗi mốc dài hơn. Mặc định 30."],
    ["compare_days", "So tải thứ 2-6: số ngày làm việc trước", "Ngày thường so lượng cuộc gọi với bao nhiêu ngày làm việc liền trước (bỏ T7, CN, lễ). Mặc định 3."],
    ["compare_weeks", "So tải thứ 7 / CN / lễ: số tuần trước", "Thứ 7 / CN / ngày lễ so với cùng thứ của bao nhiêu tuần trước. Mặc định 3."],
    ["invoice_days", "Cao điểm xuất hóa đơn: số ngày cuối tháng", "Bao nhiêu ngày cuối tháng coi là cao điểm KH xuất hóa đơn (nêu trong đoạn gửi sếp). Mặc định 3."],
  ];
  const TABS = [
    ["staff", "Danh bạ SML", "Acc, tên, số máy lẻ (SML) và queue của từng người."],
    ["roster", "Lịch trực", "Tick NV làm HÀNH CHÍNH thứ 2-6 (ca này không xếp trên CCS)."],
    ["breaks", "Giải lao", "Giờ nghỉ giải lao của từng NV theo các 'ca nghỉ'."],
    ["hours", "Giờ ca", "Giờ các ca không xếp trên CCS (hành chính, ca sáng Thứ 7)."],
    ["advanced", "Nâng cao", "Ngưỡng tỷ lệ đạt, mốc trôi cuộc gọi, các tham số phân tích."],
    ["vala", "Gửi Vala", "Người nhận đoạn tổng quan + file Excel chi tiết qua Vala."],
  ];

  const state = {groupId: groups[0]?.id || null, data: null, saved: "", tab: "staff", dirty: false, canEdit: false, errors: []};
  root.replaceChildren();
  if (!groups.length) { root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền cấu hình task này.")); return; }
  const panel = el("section", "t7-main task-panel tl-panel");
  root.append(panel);
  const body = el("div", "t7-body");
  const footer = el("div", "t7-footer");

  const markDirty = () => {
    state.dirty = JSON.stringify(state.data) !== state.saved;
    drawFooter();
  };
  const matches = (query, person) => {
    const q = query.trim().toLowerCase();
    return !q || `${person.acc} ${person.name} ${person.sml}`.toLowerCase().includes(q);
  };
  const queueMatch = (filter, person) => !filter || (person.queues || []).includes(filter);
  const searchBar = (onInput, withQueue) => {
    const bar = el("div", "t7-table-toolbar");
    const search = input("", "Gõ một phần acc, tên hoặc số máy lẻ để lọc nhanh (không phân biệt hoa thường). Ví dụ: 7601 hoặc AnhLVb.",
      {type: "search", placeholder: "🔍 Tìm theo acc, tên hoặc SML…"});
    search.addEventListener("input", onInput);
    bar.append(search);
    let queue = null;
    if (withQueue) {
      queue = el("select");
      queue.dataset.ppcTitle = "Chỉ hiện người thuộc queue đã chọn.";
      [["", "Tất cả queue"], ...state.data.queues.map((item) => [item, `Queue ${item}`])].forEach(([value, text]) => queue.add(new Option(text, value)));
      queue.addEventListener("change", onInput);
      bar.append(queue);
    }
    const count = el("span", "muted");
    bar.append(count);
    return {bar, search, queue, count};
  };

  const drawFooter = () => {
    footer.replaceChildren();
    footer.append(el("span", `t7-footer-status${state.dirty ? " is-dirty" : ""}`,
      state.dirty ? "● Có thay đổi chưa lưu" : `Đã lưu · phiên bản ${state.data?.version ?? 0}`));
    const revert = button("Hủy thay đổi", "button-secondary", "Bỏ mọi thay đổi chưa lưu, nạp lại cài đặt đang dùng.", () => {
      if (state.dirty && window.confirm("Bỏ mọi thay đổi chưa lưu?")) load();
    });
    const save = button("💾 Lưu cài đặt (Ctrl+S)", "button-primary", "Kiểm tra rồi lưu các tab; mỗi lần lưu tạo 1 phiên bản cấu hình.", () => saveAll());
    revert.disabled = !state.dirty;
    save.disabled = !state.dirty || !state.canEdit;
    footer.append(revert, save);
  };

  const draw = () => {
    panel.replaceChildren();
    const head = el("div", "t7-main-head");
    const title = el("div", "t7-title");
    title.append(el("h2", "", "⚙ Cài đặt kiểm tra tỷ lệ đáp ứng thấp"));
    const badges = el("div", "t7-badges");
    badges.append(el("span", "t7-badge", `Phiên bản ${state.data.version ?? 0}`));
    if (!state.canEdit) badges.append(el("span", "t7-badge is-readonly", "Chỉ xem"));
    title.append(badges);
    head.append(title);
    const tools = el("div", "t7-head-actions");
    if (groups.length > 1) {
      const select = el("select");
      select.dataset.ppcTitle = "Mỗi nhóm có cấu hình Kiểm tra tỷ lệ riêng.";
      groups.forEach((group) => select.add(new Option(group.name, group.id, false, String(group.id) === String(state.groupId))));
      select.addEventListener("change", () => {
        if (state.dirty && !window.confirm("Bỏ thay đổi chưa lưu và chuyển nhóm?")) { select.value = state.groupId; return; }
        state.groupId = select.value;
        load();
      });
      tools.append(select);
    }
    tools.append(button("?", "help-button", "Giải thích các tab cấu hình Kiểm tra tỷ lệ", () => openHelp()));
    head.append(tools);
    panel.append(head);
    if (state.errors.length) {
      const box = el("div", "notice error t7-errors");
      box.append(el("strong", "", "Chưa lưu được – cần sửa:"));
      const list = el("ul");
      state.errors.forEach((item) => list.append(el("li", "", item)));
      box.append(list);
      panel.append(box);
    }
    const nav = el("nav", "t7-tabs");
    TABS.forEach(([key, label, tip]) => nav.append(button(label, `t7-tab${state.tab === key ? " is-active" : ""}`, tip, () => {
      state.tab = key;
      draw();
    })));
    panel.append(nav);
    body.replaceChildren();
    ({staff: drawStaff, roster: drawRoster, breaks: drawBreaks, hours: drawHours, holidays: drawHolidays, advanced: drawAdvanced,
      vala: drawVala}[state.tab])(body);
    body.querySelectorAll("input, select, textarea, button").forEach((node) => {
      if (!state.canEdit && !node.matches("[type=search], .t7-tab, .help-button, select:not([data-edit])")) node.disabled = true;
    });
    panel.append(body, footer);
    drawFooter();
  };

  // ---------- Tab 1: Danh bạ SML ----------
  const fromCommon = (container, what, editQueues = false) => {
    container.append(commonNote(what, "staff",
      "Bảng Nhân sự dùng chung: Kiểm tra tỷ lệ (danh bạ SML, hành chính), Xếp lịch, Work 59, Hậu kiểm, Số liệu Thứ 7, Tự động cấu hình trực."));
    if (editQueues) {
      container.append(el("p", "muted", "Cột 'Nghe chính 6801 / 6803' là danh sách RIÊNG của task này: chỉ tick người NGHE CHÍNH hàng đợi đó – " +
        "dùng để giải trình cuộc gọi nhỡ (ai lẽ ra phải nghe). Không ảnh hưởng tổng đài; danh sách SML ghi lên tổng đài là của task " +
        "Tự động cấu hình trực."));
    }
    const table = el("table", "t7-grid");
    const head = el("tr");
    [["Acc", ""], ["Tên", ""], ["SML", ""],
      ...state.data.queues.map((q) => [`Nghe chính ${q}`, `Tick = người này NGHE CHÍNH hàng đợi ${q} (giải trình cuộc gọi nhỡ ở ${q}). ` +
        "Không tick hàng đợi nào thì tool không coi là người nghe máy."]),
      ["Hành chính T2-6", "Sửa ở bảng Nhân sự (dùng chung)."]].forEach(([t, tip]) => {
      const th = el("th", "", t); if (tip) th.title = tip; head.append(th);
    });
    const thead = el("thead"); thead.append(head); table.append(thead);
    const tb = el("tbody");
    state.data.staff.forEach((p) => {
      const tr = el("tr");
      tr.append(el("td", "", p.acc), el("td", "", p.name || ""), el("td", "", p.sml || ""));
      state.data.queues.forEach((q) => {
        const td = el("td", "tl-center");
        if (editQueues) {
          const box = el("input"); box.type = "checkbox"; box.checked = (p.queues || []).includes(q);
          box.dataset.edit = "1"; box.disabled = !state.canEdit;
          box.title = `${p.acc} nghe chính hàng đợi ${q}`;
          box.addEventListener("change", () => {
            p.queues = state.data.queues.filter((x) => (x === q ? box.checked : (p.queues || []).includes(x)));
            markDirty();
          });
          td.append(box);
        } else {
          td.textContent = (p.queues || []).includes(q) ? "✔" : "";
        }
        tr.append(td);
      });
      tr.append(el("td", "", (p.shifts || []).includes(state.data.hc_key) ? "✔" : ""));
      tb.append(tr);
    });
    table.append(tb);
    const wrap = el("div", "table-wrap t7-grid-wrap"); wrap.append(table);
    container.append(wrap);
  };
  const drawStaff = (container) => {
    const data = state.data;
    if (data.staff_from_common) { fromCommon(container, "Danh bạ SML (acc, tên, SML)", true); return; }
    container.append(el("p", "muted", "Mỗi người khai 1 lần: acc, tên, số máy lẻ (SML) và queue người đó được cấu hình (tick được cả 2: queue chính 6801 và " +
      "hàng đợi tràn 6803). Chỉ acc có trong danh bạ mới được lấy từ lịch trực CCS. Rê chuột lên tiêu đề cột để xem giải thích."));
    const {bar, search, count} = searchBar(() => drawRows(), false);
    container.append(bar);
    const wrap = el("div", "table-wrap t7-grid-wrap");
    const table = el("table", "t7-grid");
    const headRow = el("tr");
    [["#", ""], ["Acc", "Tài khoản NV, viết đúng như trên lịch làm việc CCS (vd AnhLVb) để tool ghép được lịch trực."],
      ["Tên", "Họ tên (chỉ để dễ nhìn, không bắt buộc)."],
      ["SML", "Số máy lẻ của NV (chỉ gồm chữ số, vd 7601). Người chưa có SML bị bỏ qua khi đối chiếu."],
      ...data.queues.map((queue) => [`Queue ${queue}`, queue === "6801"
        ? "Queue chính 6801 (thường Phòng 1). Tick được cả 2 queue. Không tick queue nào thì tool bỏ qua người này."
        : "Queue chặn / tràn 6803 (thường Phòng 2): cuộc gọi đổ sang sau 45 giây ở queue chính."]),
      ["", ""]].forEach(([text, tip]) => {
      const th = el("th", "", text);
      if (tip) { th.title = tip; th.dataset.tooltip = ""; }
      headRow.append(th);
    });
    const thead = el("thead");
    thead.append(headRow);
    const tbody = el("tbody");
    table.append(thead, tbody);
    wrap.append(table);
    container.append(wrap);
    const drawRows = () => {
      tbody.replaceChildren();
      const accs = new Map();
      data.staff.forEach((person) => {
        const key = String(person.acc || "").trim().toLowerCase();
        if (key) accs.set(key, (accs.get(key) || 0) + 1);
      });
      let shown = 0;
      data.staff.forEach((person, index) => {
        if (!matches(search.value, person)) return;
        shown += 1;
        const tr = el("tr");
        tr.append(el("td", "t7-num", String(index + 1)));
        const accInput = input(person.acc, "Acc CCS, vd AnhLVb.");
        accInput.classList.toggle("is-invalid", !person.acc.trim() || accs.get(person.acc.trim().toLowerCase()) > 1);
        accInput.addEventListener("input", () => { person.acc = accInput.value.trim(); markDirty(); });
        accInput.addEventListener("change", drawRows);
        const nameInput = input(person.name, "Họ tên, vd Lê Văn Anh.");
        nameInput.addEventListener("input", () => { person.name = nameInput.value; markDirty(); });
        const smlInput = input(person.sml, "Số máy lẻ, chỉ chữ số, vd 7601.", {width: "6rem"});
        smlInput.classList.toggle("is-invalid", Boolean(person.sml) && !/^\d+$/.test(person.sml));
        smlInput.addEventListener("input", () => {
          person.sml = smlInput.value.trim();
          smlInput.classList.toggle("is-invalid", Boolean(person.sml) && !/^\d+$/.test(person.sml));
          markDirty();
        });
        [accInput, nameInput, smlInput].forEach((node) => { const td = el("td"); td.append(node); tr.append(td); });
        data.queues.forEach((queue) => {
          const td = el("td", "t7-center");
          const box = input("", `Tick nếu SML của ${person.acc || "người này"} nghe queue ${queue}.`, {type: "checkbox"});
          box.checked = (person.queues || []).includes(queue);
          box.addEventListener("change", () => {
            person.queues = data.queues.filter((item) => (item === queue ? box.checked : (person.queues || []).includes(item)));
            markDirty();
          });
          td.append(box);
          tr.append(td);
        });
        const td = el("td", "t7-center");
        td.append(button("✖", "icon-button t7-danger-icon", `Xóa ${person.acc || "(trống)"} khỏi danh bạ.`, () => {
          if (!window.confirm(`Xóa '${person.acc || "(trống)"}' khỏi danh bạ?`)) return;
          data.staff.splice(index, 1);
          markDirty();
          drawRows();
        }));
        tr.append(td);
        tbody.append(tr);
      });
      const noSml = data.staff.filter((person) => !person.sml).length;
      count.textContent = `Đang hiện ${shown} / ${data.staff.length} người${noSml ? ` · ${noSml} người chưa có SML` : ""}`;
    };
    const actions = el("div", "t7-inline-row");
    actions.append(
      button("＋ Thêm người", "button-secondary small-button", "Thêm 1 dòng trống ở cuối danh sách.", () => {
        search.value = "";
        data.staff.push({acc: "", name: "", sml: "", queues: ["6801"], shifts: [data.hc_key]});
        markDirty();
        drawRows();
        tbody.lastElementChild?.querySelector("input")?.focus();
      }),
      button("＋ Thêm SML lạ (lần chạy gần nhất)", "button-secondary small-button",
        "Lần chạy Kiểm tra tỷ lệ gần nhất, tổng đài đã đổ chuông tới các SML chưa có trong danh bạ. Bấm để thêm các SML đó vào cuối danh sách; acc tự nhập tay.",
        () => {
          const have = new Set(data.staff.map((person) => person.sml));
          const fresh = (data.unknown_smls || []).filter((item) => !have.has(String(item.sml)));
          if (!fresh.length) { toast("Lần chạy gần nhất không có SML lạ nào (hoặc đã có hết trong danh bạ)."); return; }
          search.value = "";
          fresh.forEach((item) => data.staff.push({acc: item.acc || "", name: "", sml: String(item.sml), queues: [], shifts: []}));
          markDirty();
          drawRows();
          toast(`Đã thêm ${fresh.length} dòng ở cuối danh sách (chỉ có SML). Nhập acc, tick queue rồi Lưu; dòng chưa có acc sẽ không được lưu.`);
        }),
    );
    container.append(actions);
    drawRows();
  };

  // ---------- Tab 2: Lịch trực (chỉ ca hành chính thứ 2-6) ----------
  const drawRoster = (container) => {
    const data = state.data;
    if (data.staff_from_common) { fromCommon(container, "NV làm hành chính Thứ 2-6"); return; }
    container.append(el("p", "muted", "Chỉ tick NV làm HÀNH CHÍNH thứ 2-6 (ca này không xếp trên CCS). Mọi ca khác (Ca 4, Ca 5, Ca 6, Ca 3 Plus, ca trực thứ 7 / CN / lễ…) " +
      "tool tự đọc từ 'Lịch làm việc' trên CCS theo ngày kiểm tra. Thứ 7: NV không có trên CCS mà có nghe / gọi → tính ca sáng 8h–12h. " +
      "NV cả ngày không nghe / bận / gọi cuộc nào → coi là nghỉ."));
    const tools = searchBar(() => drawRows(), true);
    tools.bar.append(
      button("☑ Tick tất cả đang hiện", "button-secondary small-button", "Tick Hành chính cho mọi người đang hiện (sau khi lọc).", () => tickShown(true)),
      button("☐ Bỏ tick tất cả đang hiện", "button-secondary small-button", "Bỏ tick Hành chính cho mọi người đang hiện (sau khi lọc).", () => tickShown(false)),
    );
    container.append(tools.bar);
    const wrap = el("div", "table-wrap t7-grid-wrap tl-narrow");
    const table = el("table", "t7-grid");
    table.innerHTML = "<thead><tr><th>Người (SML) • queue</th><th title='Tick = NV làm hành chính thứ 2-6 (giờ ở tab Giờ ca, mặc định 08:00–17:00). Ngày nào NV có ca trên CCS chồng giờ này thì dùng giờ ca CCS.'>Hành chính (Thứ 2-6)</th></tr></thead>";
    const tbody = el("tbody");
    table.append(tbody);
    wrap.append(table);
    container.append(wrap);
    const shownPeople = () => data.staff.filter((person) => person.acc && matches(tools.search.value, person) && queueMatch(tools.queue.value, person));
    const tickShown = (value) => {
      shownPeople().forEach((person) => {
        const has = (person.shifts || []).includes(data.hc_key);
        if (value && !has) person.shifts = [...(person.shifts || []), data.hc_key];
        if (!value && has) person.shifts = person.shifts.filter((item) => item !== data.hc_key);
      });
      markDirty();
      drawRows();
    };
    const drawRows = () => {
      tbody.replaceChildren();
      const people = shownPeople();
      people.forEach((person) => {
        const tr = el("tr");
        const warn = !person.sml || !(person.queues || []).length;
        const label = el("td", warn ? "tl-warn" : "", `${person.acc} (${person.sml || "chưa có SML"}) • ${(person.queues || []).join("+") || "chưa có queue"}`);
        if (warn) label.title = "Chưa có SML hoặc chưa tick queue – tool bỏ qua người này.";
        const td = el("td", "t7-center");
        const box = input("", `Tick nếu ${person.acc} làm hành chính thứ 2-6.`, {type: "checkbox"});
        box.checked = (person.shifts || []).includes(data.hc_key);
        box.addEventListener("change", () => {
          person.shifts = box.checked ? [...new Set([...(person.shifts || []), data.hc_key])]
            : (person.shifts || []).filter((item) => item !== data.hc_key);
          markDirty();
        });
        td.append(box);
        tr.append(label, td);
        tbody.append(tr);
      });
      tools.count.textContent = `Đang hiện ${people.length} / ${data.staff.filter((person) => person.acc).length} người`;
    };
    drawRows();
  };

  // ---------- Tab 3: Giải lao ----------
  const drawBreaks = (container) => {
    const data = state.data;
    const breaks = data.breaks;
    container.append(el("p", "muted", "Mỗi cột là 1 'ca nghỉ'. Tick ô của NV ở cột nào thì giờ nghỉ của cột đó áp dụng cho NV đó MỌI NGÀY. Tick xong ô giờ tự điền giờ mặc định của cột, " +
      "sửa riêng cho từng NV được. NV không tick cột nào → nghỉ theo 'Hành chính Tập đoàn'. Cú pháp: 09:05-09:20; 14:05-14:20 (nhận cả 9h05 - 9h20)."));
    const tools = searchBar(() => drawRows(), true);
    tools.bar.append(button("＋ Thêm ca nghỉ", "button-secondary small-button",
      "Thêm 1 cột ca nghỉ (đặt tên, nhập giờ mặc định), rồi tick cho NV. Ví dụ: 'Nghỉ giữa ca tối' 19:45-20:00.", () => {
        const name = window.prompt("Tên ca nghỉ mới (vd: Nghỉ giữa ca tối):", "");
        if (!name || !name.trim()) return;
        breaks.columns.push({id: `c${Date.now()}`, name: name.trim(), default: ""});
        markDirty();
        drawBreaks(container.replaceChildren() || container);
      }));
    container.append(tools.bar);
    const wrap = el("div", "table-wrap t7-grid-wrap tl-breaks-wrap");
    const table = el("table", "t7-grid tl-breaks");
    const thead = el("thead");
    const nameRow = el("tr");
    const defRow = el("tr");
    const corner = el("th", "", "Ca nghỉ →");
    corner.title = "Tên các cột ca nghỉ (sửa trực tiếp trong ô). Nút ✖ cạnh tên để xóa cột.";
    nameRow.append(corner);
    const defCorner = el("th", "", "Giờ mặc định của cột");
    defCorner.title = "Tick ô của NV thì ô giờ tự điền giá trị này. Cột 'Hành chính Tập đoàn' còn là giờ nghỉ của NV không tick cột nào.";
    defRow.append(defCorner);
    breaks.columns.forEach((column, index) => {
      const th = el("th");
      const name = input(column.name, "Tên ca nghỉ (chỉ để dễ nhìn).", {width: "11rem"});
      name.addEventListener("input", () => { column.name = name.value; markDirty(); });
      th.append(name);
      if (column.id !== data.tapdoan_col) {
        th.append(button("✖", "icon-button t7-danger-icon", "Xóa cột ca nghỉ này (giờ đã nhập ở cột này cho các NV cũng bị xóa).", () => {
          if (!window.confirm(`Xóa cột '${column.name}'?`)) return;
          breaks.columns.splice(index, 1);
          Object.values(breaks.staff).forEach((cells) => delete cells[column.id]);
          markDirty();
          container.replaceChildren();
          drawBreaks(container);
        }));
      }
      nameRow.append(th);
      const def = el("th");
      const defInput = input(column.default, "Giờ nghỉ mặc định của cột, vd 10:00-10:15; 15:00-15:15", {width: "11rem", placeholder: "(nhập theo từng NV)"});
      defInput.addEventListener("input", () => { column.default = defInput.value.trim(); markDirty(); });
      def.append(defInput);
      defRow.append(def);
    });
    thead.append(nameRow, defRow);
    const tbody = el("tbody");
    table.append(thead, tbody);
    wrap.append(table);
    container.append(wrap);
    const drawRows = () => {
      tbody.replaceChildren();
      const people = data.staff.filter((person) => person.acc && matches(tools.search.value, person) && queueMatch(tools.queue.value, person));
      people.forEach((person) => {
        const key = person.acc.toLowerCase();
        const tr = el("tr");
        tr.append(el("td", "tl-person", `${person.acc} (${person.sml || "chưa có SML"})`));
        breaks.columns.forEach((column) => {
          const td = el("td", "tl-break-cell");
          const cells = breaks.staff[key] || {};
          const box = input("", `Tick để ${person.acc} nghỉ theo cột '${column.name}'.`, {type: "checkbox"});
          box.checked = Object.prototype.hasOwnProperty.call(cells, column.id);
          const time = input(cells[column.id] || "", `Giờ nghỉ của ${person.acc}, vd 09:05-09:20; 14:05-14:20`, {width: "9.5rem"});
          time.disabled = !box.checked;
          box.addEventListener("change", () => {
            const current = breaks.staff[key] || (breaks.staff[key] = {});
            if (box.checked) {
              if (!time.value.trim()) time.value = column.default || "";
              current[column.id] = time.value.trim();
              time.disabled = false;
              time.focus();
            } else {
              delete current[column.id];
              if (!Object.keys(current).length) delete breaks.staff[key];
              time.disabled = true;
            }
            markDirty();
          });
          time.addEventListener("input", () => {
            (breaks.staff[key] || (breaks.staff[key] = {}))[column.id] = time.value.trim();
            markDirty();
          });
          td.append(box, time);
          tr.append(td);
        });
        tbody.append(tr);
      });
      tools.count.textContent = `Đang hiện ${people.length} / ${data.staff.filter((person) => person.acc).length} người`;
    };
    drawRows();
  };

  // ---------- Tab 4: Giờ ca & SQL ----------
  const timePair = (grid, label, tip, pair, onChange) => {
    const row = el("div", "tl-time-row");
    const name = el("span", "tl-time-label", label);
    name.title = tip;
    name.dataset.tooltip = "";
    const start = input(pair[0], `${label}: giờ bắt đầu (HH:MM), vd 07:30.`, {width: "5.5rem", placeholder: "HH:MM"});
    const end = input(pair[1], `${label}: giờ kết thúc (HH:MM, 24:00 = hết ngày), vd 20:59.`, {width: "5.5rem", placeholder: "HH:MM"});
    const check = () => [start, end].forEach((node) => node.classList.toggle("is-invalid", !/^\s*\d{1,2}:\d{2}\s*$/.test(node.value)));
    [start, end].forEach((node) => node.addEventListener("input", () => { onChange([start.value.trim(), end.value.trim()]); check(); markDirty(); }));
    check();
    row.append(name, start, el("span", "", "→"), end);
    grid.append(row);
  };
  const drawHours = (container) => {
    const data = state.data;
    const grid = el("div", "tl-time-grid");
    grid.append(el("h3", "t7-section-title", "Giờ các ca KHÔNG xếp trên CCS (HH:MM, 24:00 = hết ngày)"));
    const tips = {
      wd_hc: "Giờ hành chính thứ 2-6 của NV tick ở tab Lịch trực (mặc định 08:00–17:00; 7h30–8h do Ca 3 Plus trên CCS trực sớm).",
      sat_am: "Thứ 7: NV không có ca trên CCS nhưng có nghe / gọi → coi là làm ca sáng này. Ca chiều thứ 7 luôn xếp trên CCS.",
    };
    data.shift_defs.forEach((shift) => timePair(grid, shift.name, tips[shift.key] || "", data.hours[shift.key] || [shift.start, shift.end],
      (pair) => { data.hours[shift.key] = pair; }));
    container.append(grid);
    container.append(commonNote("Giờ chạy SQL theo loại ngày (Thứ 2-6 / Thứ 7 / CN / ngày lễ) và giờ SQL khi có trực tối", "le",
      "Dùng chung cho Kiểm tra tỷ lệ đáp ứng và Báo cáo đầu ngày (tính tỷ lệ bằng SQL)."));
  };

  // ---------- Tab 5: Ngày lễ ----------
  // Ô ghi chú: mục này là mục DÙNG CHUNG (sửa ở phần dùng chung cuối tab, nhiều task dùng)
  const commonNote = (what, tab, usedBy) => {
    const box = el("div", "notice tl-common-note");
    box.append(el("strong", "", `${what}: `), document.createTextNode("lấy từ mục DÙNG CHUNG của nhóm (sửa 1 chỗ, các task cùng đổi). "));
    const link = el("a", "", "↓ Sửa ở phần 'Dùng chung với task khác' bên dưới");
    link.href = `#common-config`;
    link.title = `${usedBy}
Bấm để cuộn xuống phần dùng chung (mục ${tab}).`;
    box.append(link, el("small", "muted", ` – ${usedBy}`));
    return box;
  };
  const drawHolidays = (container) => {
    const data = state.data;
    container.append(el("p", "muted", "Mỗi dòng 1 ngày: 'dd/mm' = năm nào cũng nghỉ (vd 30/04); 'dd/mm/yyyy' = riêng 1 năm (Tết Nguyên đán, Giỗ Tổ theo âm lịch: thêm mỗi năm, " +
      "vd 17/02/2026). Dùng để tính lịch trực ngày lễ và bỏ qua ngày lễ khi so sánh tải."));
    const area = el("textarea", "t7-context tl-holidays");
    area.rows = 16;
    area.value = data.holidays.join("\n");
    area.dataset.ppcTitle = "Mỗi dòng 1 ngày, vd 01/01 hoặc 17/02/2026.";
    const problem = el("p", "t7-form-error");
    const check = () => {
      const bad = area.value.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !/^\d{1,2}\/\d{1,2}(\/\d{4})?$/.test(line));
      problem.textContent = bad.length ? `Dòng sai dạng (đúng: dd/mm hoặc dd/mm/yyyy): ${bad.slice(0, 8).join(", ")}` : "";
    };
    area.addEventListener("input", () => {
      data.holidays = area.value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
      check();
      markDirty();
    });
    check();
    container.append(area, problem);
  };

  // ---------- Tab 7: Gửi Vala (cùng form "Người nhận Vala" với Báo cáo đầu ngày / Số liệu HTKH Thứ 7) ----------
  const drawVala = (container) => {
    const data = state.data;
    container.append(el("p", "muted",
      "Chạy xong (bấm tay có tick 'Gửi Vala', hoặc lượt TỰ GỌI khi Báo cáo đầu ngày / Số liệu Thứ 7 có tỷ lệ dưới ngưỡng): " +
      "gửi đoạn tổng quan + các mục cần kiểm tra, rồi file Excel chi tiết qua Vala cho người nhận dưới đây."));
    const card = el("section", "config-field-card");
    card.append(el("h3", "", "Gửi Vala"));
    const label = el("label", "tl-vala-field");
    label.append(el("strong", "", "Người nhận Vala"));
    const input = el("input");
    input.type = "text";
    input.value = data.vala_recipients || "";
    input.placeholder = "vd: HuyLV; Nhóm trực HTKH Phòng 1";
    input.disabled = !state.canEdit;
    input.dataset.ppcTitle = "Acc (vd HuyLV) hoặc ĐÚNG nguyên tên nhóm chat Vala, nhiều người cách nhau dấu ; " +
      "(vd: HuyLV; Nhóm trực HTKH Phòng 1). Để trống = gửi cho chính người chạy.";
    input.addEventListener("input", () => { data.vala_recipients = input.value; markDirty(); });
    label.append(input, el("small", "muted", "Để trống = gửi cho chính người chạy (lượt ↪ tự gọi: acc đã chạy Báo cáo đầu ngày / Số liệu Thứ 7 gây ra lượt đó)."));
    card.append(label);
    container.append(card);
  };

  // ---------- Tab 6: Nâng cao ----------
  const drawAdvanced = (container) => {
    const data = state.data;
    container.append(commonNote("Ngưỡng tỷ lệ đạt (%) và Cao điểm xuất hóa đơn", "le",
      "Ngưỡng dùng chung cho Báo cáo đầu ngày, Số liệu HTKH Thứ 7, KPI, Kiểm tra tỷ lệ, Đề xuất số người (Xếp lịch); " +
      "tỷ lệ dưới ngưỡng → tự gọi Kiểm tra tỷ lệ đáp ứng thấp."));
    container.append(el("p", "muted", "Các tham số dưới đây chỉ dùng cho task Kiểm tra tỷ lệ đáp ứng."));
    const grid = el("div", "tl-adv-grid");
    ADVANCED.filter(([key]) => !["threshold", "invoice_days"].includes(key)).forEach(([key, label, tip]) => {
      const name = el("span", "tl-time-label", label);
      name.title = tip;
      name.dataset.tooltip = "";
      const value = input(data.params[key], tip, {width: "6rem", type: "number"});
      value.min = "0";
      if (key === "threshold") value.step = "0.1";
      value.addEventListener("input", () => {
        data.params[key] = value.value === "" ? "" : Number(value.value);
        value.classList.toggle("is-invalid", value.value === "" || Number(value.value) < 0);
        markDirty();
      });
      grid.append(name, value, el("small", "muted", tip));
    });
    container.append(grid);
  };

  const openHelp = () => {
    const dialog = el("dialog", "t7-dialog is-wide");
    const heading = el("div", "dialog-heading");
    heading.append(el("h2", "", "Cấu hình Kiểm tra tỷ lệ – hướng dẫn"), button("×", "icon-button", "Đóng", () => dialog.close()));
    const content = el("div", "t7-dialog-body");
    [
      "Danh bạ SML và NV hành chính Thứ 2-6 lấy từ bảng Nhân sự dùng chung (cuối tab). Ở đây chỉ tick ai NGHE CHÍNH hàng đợi 6801 / 6803. Chỉ acc có trong danh bạ mới được ghép với lịch trực CCS.",
      "Giải lao: mỗi cột là 1 ca nghỉ; tick ô của NV để áp giờ nghỉ cột đó cho NV mọi ngày.",
      "Giờ ca: giờ hành chính, Thứ 7 sáng… (các ca không có trên lịch CCS).",
      "Nâng cao: mốc trôi cuộc gọi và các tham số phân tích. Gửi Vala: người nhận tóm tắt + file Excel.",
      "Ngày lễ, ngưỡng tỷ lệ đạt, giờ chạy SQL theo loại ngày: tab Cấu hình → Ngày lễ & mục tiêu.",
      "Sửa xong bấm 💾 Lưu (hoặc Ctrl+S) – lưu mọi tab cùng lúc. Lỗi nhập sai sẽ hiện thành danh sách phía trên.",
    ].forEach((line) => content.append(el("p", "", line)));
    const table = el("table", "t7-grid");
    table.innerHTML = "<thead><tr><th>Tình huống</th><th>Cách làm</th></tr></thead>";
    const tbody = el("tbody");
    [["NV mới vào Phòng 1", "Nhân sự (dùng chung, cuối tab) → ＋ thêm người: acc, SML, tick Hành chính → Lưu; rồi tab Danh bạ SML tick Nghe chính 6801"],
      ["Log báo có SML lạ", "tab Cấu hình → Nhân sự → thêm người có SML đó → Lưu"],
      ["Nhóm A nghỉ 09:05–09:20", "Giải lao → tick cột Sáng cho từng NV, sửa giờ 09:05-09:20"],
      ["Thêm nghỉ Tết 2027", "tab Cấu hình → Ngày lễ & mục tiêu → thêm 05/02/2027, 06/02/2027…"]].forEach(([a, b]) => {
      const tr = el("tr");
      tr.append(el("td", "", a), el("td", "", b));
      tbody.append(tr);
    });
    table.append(tbody);
    content.append(table);
    dialog.append(heading, content);
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove());
    dialog.showModal();
  };

  const saveAll = async () => {
    if (!state.dirty || !state.canEdit) return;
    const data = state.data;
    const payload = {
      staff: data.staff.filter((person) => person.acc.trim()),
      hours: data.hours, holidays: data.holidays, params: data.params, breaks: data.breaks,
      vala_recipients: data.vala_recipients || "",
    };
    try {
      const response = await fetch(`/api/tldu/groups/${encodeURIComponent(state.groupId)}/settings`, {
        method: "PUT", headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf}, body: JSON.stringify(payload),
      });
      let result = {};
      try { result = await response.json(); } catch { result = {}; }
      if (!response.ok) {
        const detail = result.detail || {};
        state.errors = Array.isArray(detail.errors) ? detail.errors : [typeof detail === "string" ? detail : (detail.message || "Không lưu được cài đặt.")];
        draw();
        toast("Chưa lưu được – xem danh sách lỗi phía trên.", true);
        return;
      }
      state.errors = [];
      toast(result.notice || "Đã lưu cấu hình Kiểm tra tỷ lệ.");
      await load();
    } catch (error) { toast(error.message, true); }
  };

  const load = async () => {
    panel.replaceChildren(el("div", "empty-state", "Đang tải cấu hình Kiểm tra tỷ lệ…"));
    try {
      const response = await fetch(`/api/tldu/groups/${encodeURIComponent(state.groupId)}/settings`);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không tải được cấu hình Kiểm tra tỷ lệ.");
      data.staff.forEach((person) => { person.queues = person.queues || []; person.shifts = person.shifts || []; });
      data.breaks.staff = data.breaks.staff || {};
      state.data = data;
      state.saved = JSON.stringify(data);
      state.canEdit = Boolean(data.can_edit);
      state.dirty = false;
      state.errors = [];
      draw();
    } catch (error) {
      panel.replaceChildren(el("div", "notice error", error.message));
    }
  };

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && state.dirty) {
      event.preventDefault();
      saveAll();
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (state.dirty) { event.preventDefault(); event.returnValue = ""; }
  });
  load();
})();
