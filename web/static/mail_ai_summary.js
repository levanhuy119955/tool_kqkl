/* Xử lý mail tự động – tab 📊 Tổng kết: ô số theo khoảng ngày (AI xử lý xong / Chuyển NV / Lỗi... TÁCH riêng),
   lý do chuyển NV, theo ngày, từng hồ sơ */
(() => {
  const root = document.querySelector("[data-mail-ai-summary]");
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
    const m = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
    return m ? `${m[3]}/${m[2]}${m[4] ? ` ${m[4]}:${m[5]}` : ""}` : String(value || "");
  };
  const state = {groupId: groups[0].id};

  const head = el("div", "section-heading");
  const title = el("div");
  title.append(el("h2", "", "Tổng kết – Xử lý mail tự động"),
    el("p", "", "Ghi ngay sau từng hồ sơ. 'AI xử lý xong' và 'Chuyển NV' tính riêng – không gộp chung thành 'đã xử lý'."));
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
      columns.forEach(([key]) => tr.append(el("td", `gtx-${key}${key === "result" ? " t7-cond" : ""}`, String(row[key] ?? ""))));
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
  const kindClass = (row) => ({done: "vr-ok", nv: "vr-like", wait: "vr-like", error: "vr-err", dry: "vr-dry"}[row.kind] || "");

  const from = dateInput(iso(today));
  const to = dateInput(iso(today));
  const kindSelect = el("select");
  const hideDry = el("input");
  hideDry.type = "checkbox";
  const dryLabel = el("label", "check-label");
  hideDry.dataset.ppcTitle = "Ẩn các hồ sơ của lượt chạy thử (chỉ ghi 'sẽ làm gì').";
  dryLabel.append(hideDry, document.createTextNode(" Ẩn dòng chạy thử"));

  const draw = async () => {
    content.replaceChildren();
    const filters = el("div", "t7-history-filters");
    filters.append(field("Từ ngày", from, "Tính các hồ sơ tool xử lý từ ngày này."), field("Đến ngày", to, "Tới hết ngày này."));
    [["Hôm nay", 0, 0], ["Hôm qua", 1, 1], ["7 ngày", 6, 0], ["30 ngày", 29, 0]].forEach(([label, a, b]) =>
      filters.append(button(label, "button-secondary small-button", `Lọc nhanh: ${label.toLowerCase()}.`, () => {
        from.value = iso(daysAgo(a));
        to.value = iso(daysAgo(b));
        draw();
      })));
    filters.append(field("Kết quả", kindSelect, "Lọc bảng từng hồ sơ theo kết quả."), dryLabel,
      button("Lọc", "button-primary", "Áp dụng bộ lọc.", () => draw()));
    content.append(filters);
    try {
      const params = new URLSearchParams({date_from: from.value, date_to: to.value, kind: kindSelect.value,
        hide_dry: hideDry.checked ? "true" : "false"});
      const response = await fetch(`/api/mail-ai/groups/${encodeURIComponent(state.groupId)}/summary?${params}`);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không tải được tổng kết.");
      if (kindSelect.options.length === 0) {
        kindSelect.add(new Option("Tất cả kết quả", ""));
        (data.kinds || []).forEach(([key, label]) => kindSelect.add(new Option(label, key)));
      }
      const t = data.totals;
      const real = t.done + t.nv + t.wait + t.error;
      const stats = el("div", "gtx-stats");
      [["is-accent", "Tỷ lệ AI tự xử lý", real ? `${Math.round((t.done * 100) / real)}%` : "–", "AI xử lý xong / hồ sơ chạy thật"],
        ["is-ok", "AI xử lý xong", t.done, "đã đóng hồ sơ / tạo ICD liên kết"],
        ["is-warn", "Chuyển NV", t.nv, "đã chuyển hồ sơ cho NV"],
        ["is-warn", "Để NV (chưa chuyển)", t.wait, "chưa cấu hình chuyển / không chuyển được"],
        ["is-err", "Lỗi", t.error, "vòng sau thử lại, quá số lần thì chuyển NV"],
        ["", "Chạy thử", t.dry, "chỉ ghi 'sẽ làm gì'"],
        ["", "Lượt chạy", data.runs, `${real + t.dry} hồ sơ`]].forEach(([cls, label, value, sub]) => {
        const card = el("div", `gtx-stat ${cls}`);
        card.append(el("span", "gtx-stat-label", label), el("strong", "", String(value)), el("small", "", sub));
        stats.append(card);
      });
      content.append(stats);
      if (data.last) content.append(el("p", "muted", `Hồ sơ gần nhất tool xử lý: ${fmt(data.last.at)} (lượt #${data.last.run}).`));

      if (data.nv_reasons.length) {
        const why = el("section");
        why.append(el("h3", "t7-section-title", "Lý do chuyển / để NV"));
        why.append(tableOf([["reason", "Lý do"], ["count", "Số hồ sơ"]],
          data.nv_reasons.map(([reason, count]) => ({reason, count}))));
        content.append(why);
      }

      const day = el("section");
      day.append(el("h3", "t7-section-title", "Theo ngày"));
      day.append(tableOf([["day", "Ngày"], ...data.kinds.filter(([k]) => k !== "skip")],
        data.by_day.map((row) => ({...row, day: fmt(row.day)}))));
      content.append(day);

      const list = el("section");
      list.append(el("h3", "t7-section-title", `Từng hồ sơ (${data.rows.length}${data.rows.length >= 2000 ? ", tối đa 2000 dòng mới nhất" : ""})`));
      const legend = el("div", "vr-legend");
      [["vr-ok", "AI xử lý xong"], ["vr-like", "Chuyển / để NV"], ["vr-err", "Lỗi"], ["vr-dry", "Chạy thử"]].forEach(([cls, text]) =>
        legend.append(el("span", cls, `■ ${text}`)));
      list.append(legend);
      list.append(tableOf([["at", "Thời gian"], ["run", "Lượt"], ["incident", "Hồ sơ"], ["subject", "Tiêu đề thư"],
        ["category", "Nhãn AI"], ["label", "Kết quả"], ["result", "Chi tiết"]],
      data.rows.map((row) => ({...row, at: fmt(row.at), run: `#${row.run}`,
        category: row.category ? `${row.category}${row.confidence !== "" ? ` (${row.confidence})` : ""}` : ""})), kindClass));
      content.append(list);
    } catch (error) {
      content.append(el("p", "notice error", error.message));
    }
  };
  draw();
})();
