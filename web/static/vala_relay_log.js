/* Task 8 – Nhật ký chuyển & Thống kê (giống 2 tab "Nhật ký chuyển" và "Thống kê" của cửa sổ Task 8 trên desktop) */
(() => {
  const root = document.querySelector("[data-vala-relay-log]");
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
    node.addEventListener("click", onClick);
    return node;
  };
  let groups = [];
  try { groups = JSON.parse(root.dataset.groups || "[]"); } catch { groups = []; }
  root.replaceChildren();
  if (!groups.length) { root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền dùng Task 8.")); return; }
  const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  const today = new Date();
  const daysAgo = (count) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - count);
  const state = {groupId: groups[0].id, tab: "log"};

  const head = el("div", "section-heading");
  const title = el("div");
  title.append(el("h2", "", "Nhật ký chuyển & Thống kê – Task 8"), el("p", "", "Mỗi dòng 1 hồ sơ tool đã xử lý. Bấm vào link để mở hồ sơ CCS."));
  head.append(title);
  if (groups.length > 1) {
    const select = el("select");
    select.dataset.ppcTitle = "Mỗi nhóm có nhật ký Task 8 riêng.";
    groups.forEach((group) => select.add(new Option(group.name, group.id)));
    select.addEventListener("change", () => { state.groupId = select.value; load(); });
    head.append(select);
  }
  root.append(head);
  const tabs = el("nav", "t7-tabs");
  const content = el("div", "t7-history-content");
  root.append(tabs, content);
  const drawTabs = () => {
    tabs.replaceChildren();
    [["log", "Nhật ký chuyển", "Danh sách hồ sơ đã chuyển / chỉ like / lỗi, lọc theo ngày và kết quả."],
      ["stats", "Thống kê", "Đếm theo ngày và theo acc nhận việc."]].forEach(([key, label, tip]) =>
      tabs.append(button(label, `t7-tab${state.tab === key ? " is-active" : ""}`, tip, () => { state.tab = key; load(); })));
  };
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

  // ---------- Nhật ký chuyển ----------
  const logFrom = dateInput(iso(today));
  const logTo = dateInput(iso(today));
  const resultSelect = el("select");
  const hideDry = el("input");
  hideDry.type = "checkbox";
  const drawLog = async () => {
    content.replaceChildren();
    const filters = el("div", "t7-history-filters");
    filters.append(field("Từ ngày", logFrom, "Chỉ hiện dòng có ngày từ đây (để trống = không giới hạn)."),
      field("Đến ngày", logTo, "Chỉ hiện dòng có ngày tới đây (gồm cả ngày này)."));
    [["Hôm nay", 0, 0], ["Hôm qua", 1, 1], ["7 ngày", 6, 0], ["30 ngày", 29, 0]].forEach(([label, from, to]) =>
      filters.append(button(label, "button-secondary small-button", `Lọc nhanh: ${label.toLowerCase()}.`, () => {
        logFrom.value = iso(daysAgo(from));
        logTo.value = iso(daysAgo(to));
        drawLog();
      })));
    filters.append(button("Tất cả ngày", "button-secondary small-button", "Bỏ lọc ngày (tối đa 2000 dòng mới nhất).", () => {
      logFrom.value = "";
      logTo.value = "";
      drawLog();
    }));
    filters.append(field("Kết quả", resultSelect, "Lọc theo kết quả: Đã chuyển, Chỉ like, Lỗi - cần xử lý tay, THỬ."));
    const dryLabel = el("label", "check-label");
    hideDry.dataset.ppcTitle = "Ẩn các dòng của lần chạy thử.";
    dryLabel.append(hideDry, document.createTextNode(" Ẩn dòng chạy thử"));
    filters.append(dryLabel, button("Lọc", "button-primary", "Áp dụng bộ lọc.", () => drawLog()));
    content.append(filters);
    const params = new URLSearchParams({date_from: logFrom.value, date_to: logTo.value, result: resultSelect.value, hide_dry: hideDry.checked ? "true" : "false"});
    try {
      const response = await fetch(`/api/vala-relay/groups/${encodeURIComponent(state.groupId)}/log?${params}`);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không tải được nhật ký.");
      if (resultSelect.options.length === 0) {
        resultSelect.add(new Option("Tất cả kết quả", ""));
        (data.results || []).forEach((item) => resultSelect.add(new Option(item, item)));
      }
      const tools = el("div", "t7-inline-row");
      tools.append(el("span", "muted", `${data.rows.length} dòng${data.rows.length >= 2000 ? " (tối đa 2000 dòng mới nhất)" : ""}`));
      const csv = el("a", "button-secondary small-button", "📥 Tải file CSV");
      csv.href = `/api/vala-relay/groups/${encodeURIComponent(state.groupId)}/log.csv`;
      csv.dataset.ppcTitle = "Tải toàn bộ nhật ký Task 8 của nhóm (mở bằng Excel).";
      tools.append(csv);
      tools.append(button("🗑 Quên các tin đã xử lý", "button-danger small-button",
        "Xóa bộ nhớ 'tin nào đã xử lý'. Lần chạy thật sau sẽ coi các box như mới (bỏ qua tin có sẵn nếu bật tùy chọn đó ở Cấu hình).", async () => {
          if (!window.confirm("Xóa bộ nhớ các tin đã xử lý của nhóm? Nhật ký vẫn giữ nguyên.")) return;
          try {
            const result = await fetch(`/api/vala-relay/groups/${encodeURIComponent(state.groupId)}/forget`, {
              method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf}, body: "{}",
            });
            const body = await result.json();
            if (!result.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Không xóa được.");
            toast(body.notice);
          } catch (error) { toast(error.message, true); }
        }));
      content.append(tools);
      const legend = el("div", "vr-legend");
      [["vr-ok", "Đã chuyển"], ["vr-like", "Chỉ like"], ["vr-err", "Lỗi - cần xử lý tay"], ["vr-dry", "Chạy thử"]].forEach(([cls, text]) =>
        legend.append(el("span", cls, `■ ${text}`)));
      content.append(legend);
      if (!data.rows.length) { content.append(el("p", "empty-state", "Không có dòng nào trong khoảng ngày / bộ lọc này.")); return; }
      const wrap = el("div", "table-wrap t7-grid-wrap");
      const table = el("table", "t7-grid");
      const headRow = el("tr");
      data.columns.forEach((column) => headRow.append(el("th", "", column)));
      const thead = el("thead");
      thead.append(headRow);
      const tbody = el("tbody");
      data.rows.forEach((row) => {
        const outcome = row["Kết quả"] || "";
        const cls = outcome.startsWith("Lỗi") ? "vr-err" : outcome.startsWith("THỬ") ? "vr-dry" : outcome.startsWith("Chỉ like") ? "vr-like"
          : outcome === "Đã chuyển" ? "vr-ok" : "";
        const tr = el("tr", cls);
        data.columns.forEach((column) => {
          const value = row[column] || "";
          const td = el("td", column === "Ghi chú" ? "t7-cond" : "");
          if (column === "Link hồ sơ" && /^https?:\/\//.test(value)) {
            const link = el("a", "", value.length > 70 ? `${value.slice(0, 70)}…` : value);
            link.href = value;
            link.target = "_blank";
            link.rel = "noopener";
            td.append(link);
          } else {
            td.textContent = value;
          }
          tr.append(td);
        });
        tbody.append(tr);
      });
      table.append(thead, tbody);
      wrap.append(table);
      content.append(wrap);
    } catch (error) {
      content.append(el("p", "notice error", error.message));
    }
  };

  // ---------- Thống kê ----------
  const statFrom = dateInput(iso(daysAgo(6)));
  const statTo = dateInput(iso(today));
  const drawStats = async () => {
    content.replaceChildren();
    const filters = el("div", "t7-history-filters");
    filters.append(field("Từ ngày", statFrom), field("Đến ngày", statTo),
      button("Xem thống kê", "button-primary", "Đếm số hồ sơ theo ngày và theo acc nhận việc (bỏ dòng chạy thử).", () => drawStats()));
    content.append(filters);
    try {
      const params = new URLSearchParams({date_from: statFrom.value, date_to: statTo.value});
      const response = await fetch(`/api/vala-relay/groups/${encodeURIComponent(state.groupId)}/stats?${params}`);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không tải được thống kê.");
      content.append(el("p", "vr-total", `Tổng: ${data.total.forward} hồ sơ đã chuyển • ${data.total.like} chỉ like (đã đóng) • ${data.total.error} lỗi cần xử lý tay`));
      const grid = el("div", "vr-stats-grid");
      const table = (titleText, columns, rows) => {
        const box = el("section");
        box.append(el("h3", "t7-section-title", titleText));
        const wrap = el("div", "table-wrap t7-grid-wrap");
        const tableNode = el("table", "t7-grid");
        const headRow = el("tr");
        columns.forEach((column) => headRow.append(el("th", "", column)));
        const thead = el("thead");
        thead.append(headRow);
        const tbody = el("tbody");
        rows.forEach((cells) => {
          const tr = el("tr");
          cells.forEach((cell) => tr.append(el("td", "", String(cell))));
          tbody.append(tr);
        });
        if (!rows.length) {
          const tr = el("tr");
          const td = el("td", "muted", "Không có dữ liệu.");
          td.colSpan = columns.length;
          tr.append(td);
          tbody.append(tr);
        }
        tableNode.append(thead, tbody);
        wrap.append(tableNode);
        box.append(wrap);
        return box;
      };
      grid.append(
        table("Theo ngày", ["Ngày", "Đã chuyển", "Chỉ like", "Lỗi"], data.by_day.map((row) => [row.day, row.forward, row.like, row.error])),
        table("Theo acc nhận việc (chỉ tính hồ sơ đã chuyển)", ["Acc", "Số hồ sơ"], data.by_acc.map((row) => [row.acc, row.count])),
      );
      content.append(grid);
    } catch (error) {
      content.append(el("p", "notice error", error.message));
    }
  };
  const load = () => {
    drawTabs();
    (state.tab === "log" ? drawLog : drawStats)();
  };
  load();
})();
