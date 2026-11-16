// ⏰ Tab "Hẹn giờ" của task: xem / sửa lịch chạy tự động (chỉ quản trị sửa; người dùng task chỉ xem).
// Mỗi task có tối đa 1 lịch / nhóm. Dữ liệu: GET/PUT /api/schedules/<task>?group_id=, chạy thử: POST .../run-now.
(() => {
  const root = document.querySelector("[data-schedule-app]");
  if (!root) return;
  const csrf = document.body.dataset.csrf || "";
  const taskId = root.dataset.taskId;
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
    const response = await fetch(url, {
      ...options,
      headers: {"X-CSRF-Token": csrf, ...(options.body ? {"Content-Type": "application/json"} : {}), ...(options.headers || {})},
    });
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Lỗi kết nối.");
    return data;
  };
  const params = new URLSearchParams(window.location.search);
  // Nhóm mở sẵn: nhóm trên link (bấm từ 🔔) > nhóm chọn gần nhất của task này (nhớ trên trình duyệt) > nhóm đầu danh sách
  const LAST_GROUP_KEY = window.ppcGroupKey ? window.ppcGroupKey(taskId) : `ppc-group-${taskId}`;   // chung với tab Chạy / Cấu hình
  const rememberGroup = (id) => { try { window.localStorage.setItem(LAST_GROUP_KEY, String(id)); } catch { /* chặn lưu trữ: bỏ qua */ } };
  let lastGroup = 0;
  try { lastGroup = Number(window.localStorage.getItem(LAST_GROUP_KEY)) || 0; } catch { lastGroup = 0; }
  const known = (id) => groups.some((g) => g.id === id);
  let groupId = [Number(params.get("group_id")), lastGroup].find((id) => id && known(id)) || (groups[0] && groups[0].id);
  let data = null;
  let dirty = false;

  const DAY_NAMES = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"];
  const STATUS = {queued: ["Đang xếp hàng", "wait"], running: ["Đang chạy", "run"], paused: ["Tạm dừng", "wait"],
    stopping: ["Đang dừng", "wait"], completed: ["Hoàn tất", "ok"], failed: ["Lỗi", "err"], stopped: ["Đã dừng", "wait"]};

  // Nhãn + ⓘ (giải thích hiện khi di chuột) – thay cho các dòng chú thích dài dưới mỗi ô
  const info = (text) => {
    const icon = el("span", "sch-info", "ⓘ");
    icon.title = text;
    icon.tabIndex = 0;
    return icon;
  };
  const row = (label, control, help) => {
    const line = el("div", "sch-line");
    const name = el("span", "sch-line-label", label);
    if (help) { name.append(" ", info(help)); control.title = help; }
    const value = el("div", "sch-line-value");
    value.append(control);
    line.append(name, value);
    return line;
  };
  const toggle = (checked, text) => {
    const wrap = el("label", "sch-toggle");
    const input = el("input"); input.type = "checkbox"; input.checked = Boolean(checked);
    wrap.append(input, el("span", "sch-toggle-track"), el("span", "sch-toggle-text", text || ""));
    return {wrap, input};
  };
  const card = (title, help) => {
    const box = el("section", "sch-card");
    const h = el("h3", "", title);
    if (help) h.append(" ", info(help));
    box.append(h);
    return box;
  };
  const summaryText = (days, time, stop, skip) => {
    const picked = [...days].sort((a, b) => a - b);
    let dayText = picked.length === 7 ? "Mọi ngày" : picked.length ? picked.map((d) => data.weekdays[d]).join(", ") : "chưa chọn ngày";
    const isRange = picked.length > 2 && picked.every((d, i) => i === 0 || d === picked[i - 1] + 1);
    if (isRange && picked.length < 7) dayText = `${data.weekdays[picked[0]]} – ${data.weekdays[picked[picked.length - 1]]}`;
    return `${dayText} · ${time || "--:--"}${stop ? ` → tắt ${stop}` : ""}${skip ? " · bỏ qua ngày lễ" : ""}`;
  };

  const render = () => {
    root.replaceChildren();
    if (!groups.length) {
      root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào được dùng task này."));
      return;
    }
    const s = data.schedule;
    const canEdit = data.can_edit;
    let save = null;
    const dirtyFlag = el("span", "sch-dirty", "● Có thay đổi chưa lưu");
    dirtyFlag.hidden = true;
    const markDirty = () => {
      dirty = true;
      dirtyFlag.hidden = false;
      if (save) save.disabled = false;
      refreshSummary();
    };

    // ===== Đầu trang: công tắc + tóm tắt + lần chạy tới
    const head = el("section", `sch-hero ${s.enabled ? "is-on" : ""}`);
    const power = toggle(s.enabled, "");
    power.wrap.classList.add("sch-power");
    power.wrap.title = "Bật = tự chạy theo lịch. Tắt = giữ cấu hình nhưng không tự chạy.";
    const heroText = el("div", "sch-hero-text");
    const heroTitle = el("strong", "", "");
    const heroSummary = el("span", "sch-hero-summary", "");
    heroText.append(heroTitle, heroSummary);
    const next = el("div", "sch-next");
    next.append(el("small", "", "Lần chạy tới"), el("strong", "", data.saved ? data.next_run : "Chưa lưu lịch"));
    head.append(power.wrap, heroText, next);
    if (groups.length > 1) {
      const sel = el("select", "sch-group");
      groups.forEach((g) => {
        const o = el("option", "", g.name); o.value = g.id; if (g.id === groupId) o.selected = true; sel.append(o);
      });
      sel.title = "Mỗi nhóm có 1 lịch riêng cho task này.";
      sel.addEventListener("change", () => {
        if (dirty && !window.confirm("Có thay đổi chưa lưu. Bỏ qua và chuyển nhóm?")) { sel.value = groupId; return; }
        groupId = Number(sel.value); rememberGroup(groupId); load();
      });
      const groupBox = el("label", "sch-next sch-group-box");
      groupBox.append(el("small", "", "Nhóm"), sel);
      head.append(groupBox);
    }
    root.append(head);

    // ===== Hôm nay: lượt của lịch đã chạy chưa, kết quả (+ các mốc trong ngày nếu task có)
    const t = data.today;
    if (t) {
      const ICON = {wait: "⏳", due: "⏳", running: "▶", done: "✔", warn: "⚠", failed: "✖", skipped: "⏭", missed: "⏭", off: "⏸"};
      const today = el("section", `sch-today sch-today-${t.status}`);
      today.append(el("span", "sch-today-label", "Hôm nay"));
      const body = el("div", "sch-today-body");
      const line = el("div", "sch-today-line", `${ICON[t.status] || "•"} ${t.text}`);
      if (t.run) {
        const a = el("a", "", "xem log");
        a.href = `/tasks/${taskId}?run=${t.run.id}`;
        a.title = `Mở log lượt #${t.run.id}\nBấm để mở (Ctrl + bấm = mở tab mới)`;
        line.append(" · ", a);
      }
      body.append(line);
      if (t.run && (t.run.summary || t.run.error)) body.append(el("div", t.status === "failed" ? "sch-today-res sch-err" : "sch-today-res", t.run.error || t.run.summary));
      if (t.events && t.events.total) {
        const ev = el("div", "sch-today-res");
        ev.append(`Các mốc trong ngày: ${t.events.done}/${t.events.total} xong`
          + (t.events.warn ? ` · ${t.events.warn} cần xem` : "") + (t.events.next ? ` · tới: ${t.events.next}` : "") + " · ");
        const a = el("a", "", "↗ xem chi tiết");
        a.href = `/tasks/${taskId}?tab=today&group_id=${groupId}`;
        a.title = "Mở tab 📅 Hôm nay & sắp tới\nBấm để mở (Ctrl + bấm = mở tab mới)";
        ev.append(a);
        body.append(ev);
      }
      today.append(body);
      root.append(today);
    }

    const meta = el("div", "sch-meta");
    if (s.updated_by_acc) meta.append(el("span", "", `Lưu gần nhất: ${s.updated_by_acc}`));
    if (s.last_note) meta.append(el("span", "", `Ghi chú lần chạy gần nhất: ${s.last_note}`));
    if (data.task.note) {
      const how = el("span", "sch-how", "Cách hoạt động");
      how.prepend(info(data.task.note), " ");
      meta.append(how);
    }
    if (meta.childNodes.length) root.append(meta);
    if (s.paused_reason) root.append(el("p", "notice warning", `⚠ Lịch đã TỰ TẠM DỪNG: ${s.paused_reason}`));
    if (!canEdit) root.append(el("p", "notice", "Chỉ quản trị được tạo / sửa lịch hẹn giờ – bạn đang xem."));

    // ===== Lưới 4 thẻ
    const grid = el("div", "sch-grid");

    // 1. Khi nào chạy
    const when = card("Khi nào chạy");
    const days = el("div", "sch-days");
    const dayBoxes = data.weekdays.map((label, index) => {
      const lab = el("label", "sch-day");
      const box = el("input"); box.type = "checkbox"; box.value = index; box.checked = s.days.includes(index);
      lab.append(box, el("span", "", label));
      lab.title = DAY_NAMES[index];
      days.append(lab);
      return box;
    });
    when.append(row("Ngày", days, "Tick các thứ tự chạy. Ví dụ báo cáo đầu ngày: T2 → T7 (Thứ 2 báo cáo Chủ nhật)."));
    const timeIn = el("input", "sch-time"); timeIn.type = "time"; timeIn.value = s.run_time;
    when.append(row("Giờ chạy", timeIn, "Giờ trên máy chủ, vd 08:00. Lúc đó máy chủ đang tắt: bật lại trong vòng 3 tiếng thì vẫn chạy bù; quá 3 tiếng thì bỏ ngày đó và báo 🔔 'Lỡ lịch'."));
    let stopIn = null;
    if (data.task.kind === "continuous") {
      stopIn = el("input", "sch-time"); stopIn.type = "time"; stopIn.value = s.stop_time || "";
      when.append(row("Giờ tắt", stopIn, "Task chạy liên tục: tới giờ này tự Dừng. Ví dụ 21:30."));
    } else if (data.task.end_time_help) {
      stopIn = el("input", "sch-time"); stopIn.type = "time"; stopIn.value = s.stop_time || data.task.default_end || "";
      when.append(row("Giờ kết thúc", stopIn, data.task.end_time_help));
    }
    const hol = toggle(s.skip_holidays, "Bỏ qua");
    when.append(row("Ngày lễ", hol.wrap, "Bật = ngày lễ thì không chạy. Danh sách ngày lễ: tab Cấu hình → Ngày lễ & mục tiêu (dùng chung) của Kiểm tra tỷ lệ / Báo cáo đầu ngày / Xếp lịch."));
    grid.append(when);

    // 2. Khi lỗi
    const fail = card("Khi lỗi", "Lượt bị lỗi thì tự chạy lại. Chạy lại hết số lần vẫn lỗi: 🔔 báo người chạy + quản trị, kèm ảnh lỗi.");
    const retryCount = el("input", "sch-num"); retryCount.type = "number"; retryCount.min = 0; retryCount.max = 3; retryCount.value = s.retry_count;
    const retryMin = el("input", "sch-num"); retryMin.type = "number"; retryMin.min = 5; retryMin.max = 120; retryMin.value = s.retry_minutes;
    const retryLine = el("div", "sch-inline");
    retryLine.append("Chạy lại tối đa", retryCount, "lần, cách", retryMin, "phút");
    retryCount.title = "0 = không chạy lại (0 – 3).";
    retryMin.title = "5 – 120 phút. Ví dụ lỗi lúc 08:02, chạy lại sau 10 phút = 08:12.";
    fail.append(retryLine);
    fail.append(el("p", "sch-hint", "Ví dụ: MySQL / mạng chập chờn lúc 08:00 → 08:10 tự thử lại."));
    grid.append(fail);

    // 3. Tài khoản & gửi kết quả
    const who = card("Tài khoản & gửi kết quả");
    const runAs = el("input"); runAs.type = "text"; runAs.value = s.run_as_acc || "";
    runAs.placeholder = `Trống = ${data.run_as_effective || "người lưu lịch"} (người lưu lịch)`;
    who.append(row("Chạy bằng", runAs,
      "Acc Bkav mà tool dùng để đăng nhập CCS / Vala khi chạy; tin Vala gửi ĐI TỪ acc này. Để trống = người bấm Lưu lịch gần nhất. "
      + "Acc đó phải từng đăng nhập web và có quyền dùng task."));
    who.append(el("p", "sch-hint", `→ Lịch đang chạy bằng: ${data.run_as_effective || "?"}`
      + (s.run_as_acc ? "." : " (ô trên để trống nên lấy người lưu lịch gần nhất).")));
    if ((data.task.params || []).some((p) => p.id === "vala_to"))     // task không gửi Vala (vd Giữ phiên) thì bỏ dòng này
      who.append(el("p", "sch-hint", "Ai NHẬN tin Vala: ô 'Gửi tới' ở Tham số chạy → nếu trống thì 'Người nhận Vala' ở tab Cấu hình "
        + "→ cả 2 trống thì gửi cho chính acc chạy."));
    const notify = el("input"); notify.type = "text"; notify.value = (s.notify_accs || []).join("; "); notify.placeholder = "vd: HuyLV; DatNVc";
    who.append(row("Gửi file cho", notify,
      "Chạy xong, các acc này nhận 🔔 kèm nút ⬇ tải file kết quả (máy nào cũng tải được). Nhiều acc cách nhau dấu ;"));
    grid.append(who);

    // 4. Tham số chạy
    const prm = card("Tham số chạy");
    data.task.fixed.forEach((text) => {
      const chip = el("div", "sch-line");
      chip.append(el("span", "sch-line-label", text.split(":")[0]), el("span", "sch-fixed-chip", `🔒 ${text.split(":").slice(1).join(":").trim()}`));
      chip.title = "Lượt hẹn giờ luôn dùng giá trị này (không sửa được ở đây).";
      prm.append(chip);
    });
    const paramInputs = {};
    data.task.params.forEach((p) => {
      const value = s.params[p.id] !== undefined ? s.params[p.id] : p.default;
      const label = p.label.replace(/\s*\(.*\)\s*$/, "");          // "Gửi tới (để trống = ...)" -> "Gửi tới"
      if (p.type === "bool") {
        const t = toggle(value, "");
        paramInputs[p.id] = t.input;
        prm.append(row(label, t.wrap, p.help));
      } else if (p.type === "select") {
        const input = el("select");
        p.options.forEach((opt) => { const o = el("option", "", opt); o.value = opt; if (opt === value) o.selected = true; input.append(o); });
        paramInputs[p.id] = input;
        prm.append(row(label, input, p.help));
      } else {
        const input = el("input"); input.type = p.type === "number" ? "number" : "text"; input.value = value ?? "";
        if (/trống/i.test(p.label)) input.placeholder = "Trống = Người nhận Vala ở tab Cấu hình";
        paramInputs[p.id] = input;
        prm.append(row(label, input, p.help));
      }
    });
    grid.append(prm);
    root.append(grid);

    const refreshSummary = () => {
      const on = power.input.checked;
      head.classList.toggle("is-on", on);
      heroTitle.textContent = on ? "Đang tự chạy theo lịch" : "Lịch đang tắt";
      heroSummary.textContent = summaryText(dayBoxes.filter((b) => b.checked).map((b) => Number(b.value)),
        timeIn.value, stopIn ? stopIn.value : "", hol.input.checked);
    };
    refreshSummary();

    const all = [power.input, ...dayBoxes, timeIn, hol.input, retryCount, retryMin, runAs, notify, ...Object.values(paramInputs)];
    if (stopIn) all.push(stopIn);
    all.forEach((node) => {
      node.disabled = !canEdit;
      node.addEventListener("input", markDirty);
      node.addEventListener("change", markDirty);
    });

    // ===== Thanh nút (dính đáy khi cuộn)
    const progress = el("div"); progress.hidden = true;
    if (canEdit) {
      const bar = el("div", "sch-actions");
      save = el("button", "button-primary", "💾 Lưu lịch"); save.type = "button"; save.disabled = true;
      save.title = "Lưu cấu hình lịch (Ctrl+S). Mỗi lần lưu ghi nhật ký và báo 🔔 cho quản trị HuyLV.";
      save.addEventListener("click", async () => {
        const payload = {
          enabled: power.input.checked,
          days: dayBoxes.filter((b) => b.checked).map((b) => Number(b.value)),
          run_time: timeIn.value, stop_time: stopIn ? stopIn.value : "",
          skip_holidays: hol.input.checked, retry_count: Number(retryCount.value), retry_minutes: Number(retryMin.value),
          run_as_acc: runAs.value.trim(), notify_accs: notify.value,
          params: Object.fromEntries(Object.entries(paramInputs).map(([id, node]) => [id,
            node.type === "checkbox" ? node.checked : node.type === "number" ? Number(node.value) : node.value])),
        };
        save.disabled = true;
        try {
          data = await api(`/api/schedules/${encodeURIComponent(taskId)}?group_id=${groupId}`, {method: "PUT", body: JSON.stringify(payload)});
          dirty = false;
          toast(data.notice || "Đã lưu.", Boolean(data.warning));
          render();
          if (data.warning) root.querySelector(".sch-meta")?.after(el("p", "notice warning", `⚠ ${data.warning}`));
        } catch (error) { toast(error.message, true); save.disabled = false; }
      });
      const runNow = el("button", "button-secondary", "▶ Chạy ngay 1 lượt"); runNow.type = "button";
      runNow.title = "Chạy NGAY 1 lượt giống hệt lúc tới giờ (cùng tài khoản, tham số, người nhận) để kiểm tra lịch. "
        + "Lượt này chạy như lượt hẹn giờ thật (vd gửi Vala thật); task có ô 'Chạy thử' ở tab Cấu hình thì vẫn theo ô đó. "
        + "Không tính là lượt của ngày.";
      runNow.addEventListener("click", async () => {
        if (dirty) { toast("Bấm Lưu lịch trước rồi mới chạy ngay.", true); return; }
        if (!data.saved) { toast("Chưa có lịch – bấm Lưu lịch trước.", true); return; }
        if (!window.confirm("Chạy ngay 1 lượt giống lúc tới giờ? (vd Báo cáo đầu ngày sẽ gửi Vala thật)")) return;
        runNow.disabled = true;
        try {
          const res = await api(`/api/schedules/${encodeURIComponent(taskId)}/run-now?group_id=${groupId}`, {method: "POST"});
          toast(res.notice || "Đã tạo lượt.");
          if (window.ppcRunProgress) window.ppcRunProgress(res.run, progress, {onDone: () => { runNow.disabled = false; load(); }});
        } catch (error) { toast(error.message, true); runNow.disabled = false; }
      });
      bar.append(save, runNow, dirtyFlag);
      root.append(bar);
    }
    root.append(progress);

    // ===== Lượt chạy gần đây
    const hist = el("section", "sch-card sch-history");
    hist.append(el("h3", "", "Các lượt chạy theo lịch gần đây"));
    if (!data.recent_runs.length) hist.append(el("p", "sch-hint", "Chưa có lượt nào."));
    else {
      const table = el("table", "sch-table");
      table.innerHTML = "<thead><tr><th>Lượt</th><th>Lúc</th><th>Tài khoản</th><th>Trạng thái</th><th>Kết quả</th></tr></thead>";
      const body = el("tbody");
      data.recent_runs.forEach((r) => {
        const [label, tone] = r.waiting_prompt_id ? ["Chờ trả lời 🔔", "wait"] : (STATUS[r.status] || [r.status, "wait"]);
        const tr = el("tr");
        const link = el("a", "", `#${r.id}`); link.href = `/tasks/${encodeURIComponent(taskId)}?run=${r.id}`;
        const c1 = el("td"); c1.append(link);
        const c4 = el("td"); c4.append(el("span", `sch-pill is-${tone}`, label));
        const c5 = el("td", "sch-result", (r.error || r.summary || "").slice(0, 140));
        c5.title = r.error || r.summary || "";
        tr.append(c1, el("td", "", r.created_vn), el("td", "", r.user_acc), c4, c5);
        body.append(tr);
      });
      table.append(body);
      hist.append(table);
    }
    root.append(hist);

    if (canEdit) {
      document.onkeydown = (event) => {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && save && !save.disabled) {
          event.preventDefault(); save.click();
        }
      };
    }
  };

  const load = async () => {
    if (!groups.length) { render(); return; }
    root.replaceChildren(el("div", "empty-state", "Đang tải lịch…"));
    try {
      data = await api(`/api/schedules/${encodeURIComponent(taskId)}?group_id=${groupId}`);
      dirty = false;
      render();
    } catch (error) {
      root.replaceChildren(el("div", "notice warning", error.message));
    }
  };
  window.addEventListener("beforeunload", (event) => { if (dirty) { event.preventDefault(); event.returnValue = ""; } });
  load();
})();
