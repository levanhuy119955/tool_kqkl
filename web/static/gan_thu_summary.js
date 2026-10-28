/* Gán thư chưa xác định – tab 📊 Tổng kết: số liệu theo khoảng ngày, thư đang chờ NV xử lý tay, theo ngày, từng thư */
(() => {
  const root = document.querySelector("[data-gtx-summary]");
  if (!root) return;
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
    node.addEventListener("click", onClick);
    return node;
  };
  let groups = [];
  try { groups = JSON.parse(root.dataset.groups || "[]"); } catch { groups = []; }
  root.replaceChildren();
  if (!groups.length) { root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền dùng task này.")); return; }
  const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  const today = new Date();
  const daysAgo = (count) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - count);
  const fmt = (value) => {
    if (!value) return "";
    const m = String(value).match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
    return m ? `${m[3]}/${m[2]}${m[4] ? ` ${m[4]}:${m[5]}` : ""}` : String(value);
  };
  const state = {groupId: groups[0].id};

  const head = el("div", "section-heading");
  const title = el("div");
  title.append(el("h2", "", "Tổng kết – Gán thư chưa xác định"),
    el("p", "", "Ghi ngay sau từng thư: server dừng giữa lượt thì số liệu vẫn tính tới thư cuối cùng đã làm. Thư rác mặc định ẩn."));
  head.append(title);
  if (groups.length > 1) {
    const select = el("select");
    select.dataset.ppcTitle = "Mỗi nhóm có số liệu riêng.";
    groups.forEach((group) => select.add(new Option(group.name, group.id)));
    select.addEventListener("change", () => { state.groupId = select.value; draw(); });
    head.append(select);
  }
  root.append(head);
  const content = el("div", "t7-history-content");
  root.append(content);

  const field = (labelText, input, tip) => {
    const label = el("label", "t7-field");
    label.append(el("span", "t7-field-label", labelText), input);
    if (tip) input.dataset.ppcTitle = tip;
    return label;
  };
  const dateInput = (value) => {
    const input = el("input");
    input.type = "date";
    input.value = value;
    return input;
  };
  const check = (text, tip) => {
    const input = el("input");
    input.type = "checkbox";
    const label = el("label", "check-label");
    input.dataset.ppcTitle = tip;
    label.append(input, document.createTextNode(` ${text}`));
    return [label, input];
  };
  const tableOf = (columns, rows, rowClass) => {
    const wrap = el("div", "table-wrap t7-grid-wrap");
    const table = el("table", "t7-grid");
    const headRow = el("tr");
    columns.forEach(([, label]) => headRow.append(el("th", "", label)));
    const thead = el("thead");
    thead.append(headRow);
    const tbody = el("tbody");
    rows.forEach((row) => {
      const tr = el("tr", rowClass ? rowClass(row) : "");
      columns.forEach(([key]) => tr.append(el("td", `gtx-${key}${key === "note" ? " t7-cond" : ""}`, String(row[key] ?? ""))));
      tbody.append(tr);
    });
    if (!rows.length) {
      const tr = el("tr");
      const td = el("td", "muted", "Không có dữ liệu.");
      td.colSpan = columns.length;
      tr.append(td);
      tbody.append(tr);
    }
    table.append(thead, tbody);
    wrap.append(table);
    return wrap;
  };
  const kindClass = (row) => ({assigned: "vr-ok", created: "vr-ok", manual: "vr-err", error: "vr-err", dry: "vr-dry", spam: "vr-like"}[row.kind] || "");

  const from = dateInput(iso(today));
  const to = dateInput(iso(today));
  const resultSelect = el("select");
  const [spamLabel, showSpam] = check("Hiện thư rác", "Thư rác tool bỏ qua (NV tự xóa) – mặc định ẩn khỏi bảng từng thư.");
  const [dryLabel, hideDry] = check("Ẩn dòng chạy thử", "Ẩn các thư của lượt chạy thử (chỉ ghi 'sẽ gán', chưa bấm).");

  const draw = async () => {
    content.replaceChildren();
    const filters = el("div", "t7-history-filters");
    filters.append(field("Từ ngày", from, "Tính các thư tool xử lý từ ngày này."), field("Đến ngày", to, "Tới hết ngày này."));
    [["Hôm nay", 0, 0], ["Hôm qua", 1, 1], ["7 ngày", 6, 0], ["30 ngày", 29, 0]].forEach(([label, a, b]) =>
      filters.append(button(label, "button-secondary small-button", `Lọc nhanh: ${label.toLowerCase()}.`, () => {
        from.value = iso(daysAgo(a));
        to.value = iso(daysAgo(b));
        draw();
      })));
    filters.append(field("Kết quả", resultSelect, "Lọc bảng từng thư theo kết quả."), spamLabel, dryLabel,
      button("Lọc", "button-primary", "Áp dụng bộ lọc.", () => draw()));
    content.append(filters);
    try {
      const params = new URLSearchParams({date_from: from.value, date_to: to.value, result: resultSelect.value,
        show_spam: showSpam.checked ? "true" : "false", hide_dry: hideDry.checked ? "true" : "false"});
      const response = await fetch(`/api/gan-thu/groups/${encodeURIComponent(state.groupId)}/summary?${params}`);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không tải được tổng kết.");
      if (resultSelect.options.length === 0) {
        resultSelect.add(new Option("Tất cả kết quả", ""));
        (data.results || []).forEach(([key, label]) => resultSelect.add(new Option(label, key)));
      }
      const t = data.totals;
      const done = t.assigned + t.created;
      const handled = done + t.manual + t.error + t.dry;
      // các ô số (cùng số liệu như dòng tổng cũ)
      const stats = el("div", "gtx-stats");
      const rate = handled ? `${Math.round((done * 100) / Math.max(1, handled - t.dry))}%` : "–";
      [["is-accent", "Tỷ lệ tự gán", rate, "Đã gán / (thư cần xử lý trừ chạy thử)"],
        ["is-ok", "Đã gán", done, `trong đó ${t.created} tạo hồ sơ mới`],
        ["is-warn", "NV xử lý tay", t.manual, "đã nhắn Vala cho NV"],
        ["is-err", "Lỗi đang thử lại", t.error, "lượt sau thử lại, tối đa 3 lần"],
        ["", "Chạy thử", t.dry, "chỉ ghi 'sẽ gán', chưa bấm"],
        ["is-muted", "Thư rác bỏ qua", t.spam, "NV tự xóa"],
        ["", "Lượt chạy", data.runs, `${handled} thư cần xử lý`]].forEach(([cls, label, value, sub]) => {
        const card = el("div", `gtx-stat ${cls}`);
        card.append(el("span", "gtx-stat-label", label), el("strong", "", String(value)), el("small", "", sub));
        stats.append(card);
      });
      content.append(stats);
      if (data.last) content.append(el("p", "muted", `Thư gần nhất tool xử lý: ${fmt(data.last.at)} (lượt #${data.last.run}).`));

      const pend = el("section");
      pend.append(el("h3", "t7-section-title", `Thư để NV xử lý tay (${data.pending.length}) – tất cả ngày`));
      pend.append(el("p", "muted", "Tool không gán được (không tìm ra hồ sơ / điểm thấp / lỗi sau 3 lượt) → đã nhắn Vala cho NV ở " +
        "cột 'Nhắn NV lúc'. Thư NV đã gán tay sẽ rời mục Thư Chưa xác định trên CCS."));
      pend.append(tableOf([["at", "Tool xét lúc"], ["subject", "Tiêu đề"], ["sender", "Người gửi"], ["recv", "Ngày nhận"],
        ["label", "Kết quả"], ["note", "Lý do"], ["notified", "Nhắn NV lúc"]],
      data.pending.map((row) => ({...row, at: fmt(row.at), notified: row.notified ? fmt(row.notified) : "chưa (chạy thử)"})),
      () => "vr-err"));
      content.append(pend);

      const day = el("section");
      day.append(el("h3", "t7-section-title", "Theo ngày"));
      day.append(tableOf([["day", "Ngày"], ["assigned", "Đã gán"], ["created", "Tạo HS mới + gán"], ["manual", "NV xử lý tay"],
        ["error", "Lỗi"], ["dry", "Chạy thử"], ["spam", "Thư rác"]], data.by_day.map((row) => ({...row, day: fmt(row.day)}))));
      content.append(day);

      const list = el("section");
      list.append(el("h3", "t7-section-title", `Từng thư (${data.rows.length}${data.rows.length >= 2000 ? ", tối đa 2000 dòng mới nhất" : ""})`));
      const legend = el("div", "vr-legend");
      [["vr-ok", "Đã gán"], ["vr-err", "NV xử lý tay / lỗi"], ["vr-dry", "Chạy thử"], ["vr-like", "Thư rác"]].forEach(([cls, text]) =>
        legend.append(el("span", cls, `■ ${text}`)));
      list.append(legend);
      list.append(tableOf([["at", "Thời gian"], ["run", "Lượt"], ["subject", "Tiêu đề"], ["sender", "Người gửi"], ["recv", "Ngày nhận"],
        ["label", "Kết quả"], ["target", "Hồ sơ gán"], ["note", "Lý do / ghi chú"]],
      data.rows.map((row) => ({...row, at: fmt(row.at), run: `#${row.run}`, label: row.result === "error" && row.attempts ?
        `${row.label} (lần ${row.attempts})` : row.label})), kindClass));
      content.append(list);
    } catch (error) {
      content.append(el("p", "notice error", error.message));
    }
  };
  draw();
})();
