// 📅 Tab "Hôm nay & sắp tới" của task Tự động cấu hình trực: các mốc hôm nay (giờ, trạng thái, kết quả, link log),
// lượt rà soát gộp 1 dòng, 7 ngày tới, việc chờ trả lại, acc Work 59 đang mở, liên kết với task khác.
// Dữ liệu: GET /api/duty/groups/<nhóm>/today (tự tải lại mỗi 60 giây); chạy ngay 1 mốc: POST .../run-event (quản trị).
(() => {
  const root = document.querySelector("[data-duty-today]");
  if (!root) return;
  const TASK_ID = "cau_hinh_truc";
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
  const link = (href, text, title) => {
    const a = el("a", "", text);
    a.href = href;
    if (title) a.title = `${title}\nBấm để mở (Ctrl + bấm = mở tab mới)`;
    return a;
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
  const KEY = window.ppcGroupKey ? window.ppcGroupKey(TASK_ID) : `ppc-group-${TASK_ID}`;
  let groupId = 0;
  try { groupId = Number(window.localStorage.getItem(KEY)) || 0; } catch { groupId = 0; }
  const urlGroup = Number(new URLSearchParams(window.location.search).get("group_id"));
  if (urlGroup && groups.some((g) => g.id === urlGroup)) groupId = urlGroup;
  if (!groups.some((g) => g.id === groupId)) groupId = groups[0] ? groups[0].id : 0;

  const ICON = {wait: "⏳", due: "⏳", running: "▶", done: "✔", warn: "⚠", failed: "✖", skipped: "⏭", missed: "⏭", off: "⏸"};
  const TIP = {
    wait: "Chưa tới giờ – bộ hẹn giờ tự chạy đúng giờ.",
    due: "Đã tới giờ, bộ hẹn giờ đang tạo lượt (kiểm tra mỗi 30 giây).",
    running: "Lượt đang chạy – bấm 'xem log' để theo dõi.",
    done: "Đã chạy xong, không có gì cần kiểm tra.",
    warn: "Đã chạy xong nhưng có mục cần anh kiểm tra – xem log (cuối log, mục CẦN ANH KIỂM TRA).",
    failed: "Lượt lỗi – bộ hẹn giờ tự chạy lại theo 'Chạy lại khi lỗi' ở tab Hẹn giờ. Xem log để biết lý do.",
    skipped: "Không chạy mốc này.",
    missed: "Quá 2 tiếng sau giờ mốc mà chưa chạy (máy chủ tắt?) – không chạy bù, cần thì bấm Chạy ngay.",
    off: "Lịch ⏰ Hẹn giờ đang tắt – mốc này sẽ không tự chạy.",
  };
  const logHref = (runId) => `/tasks/${TASK_ID}?run=${runId}`;

  let timer = null;
  let firstRender = true;          // chỉ lần tải đầu mới có hiệu ứng hiện dần; tự tải lại thì chỉ nháy dòng đổi trạng thái
  const lastStatus = new Map();    // id mốc -> trạng thái lần tải trước
  const openBoxes = new Set(["7 ngày tới"]);   // mục đang mở (giữ nguyên khi tự tải lại)
  const load = async () => {
    if (!groupId) { root.replaceChildren(el("div", "empty-state", "Bạn chưa thuộc nhóm nào dùng task này.")); return; }
    try {
      const data = await api(`/api/duty/groups/${groupId}/today`);
      render(data);
    } catch (err) {
      root.replaceChildren(el("div", "empty-state", `Không tải được: ${err.message}`));
    }
    clearTimeout(timer);
    timer = setTimeout(load, 60000);
  };

  const runNow = async (ev, btn) => {
    if (!window.confirm(`Chạy ngay mốc ${ev.time} – ${ev.label}?\nChạy bằng tài khoản của lịch hẹn giờ, theo các ô 'Chạy THẬT' ở tab Cấu hình. Tới giờ mốc này sẽ không chạy lại.`)) return;
    btn.disabled = true;
    try {
      const res = await api(`/api/duty/groups/${groupId}/run-event`, {method: "POST", body: JSON.stringify({event_id: ev.id})});
      toast(res.notice || "Đã tạo lượt.");
      load();
    } catch (err) {
      toast(err.message, true);
      btn.disabled = false;
    }
  };

  const eventRow = (ev, canRun, index) => {
    const row = el("div", `dt-row dt-${ev.status}`);
    if (firstRender) row.style.animationDelay = `${Math.min(index, 12) * 40}ms`;
    const before = lastStatus.get(ev.id);
    if (!firstRender && before && before !== ev.status) row.classList.add("dt-changed");
    lastStatus.set(ev.id, ev.status);
    row.append(el("span", "dt-time", ev.time));
    const icon = el("span", "dt-icon", ICON[ev.status] || "•");
    icon.title = TIP[ev.status] || "";
    row.append(icon);
    const body = el("div", "dt-body");
    const title = el("div", "dt-title");
    if (ev.kind_label) title.append(el("span", "dt-kind", ev.kind_label));
    title.append(el("span", "", ev.label));
    body.append(title);
    const st = el("div", "dt-status", ev.status_text + (ev.manual ? ` (bấm tay: ${ev.manual})` : ""));
    st.title = TIP[ev.status] || "";
    body.append(st);
    const left = /còn (?:(\d+) giờ )?(\d+) phút/.exec(ev.status_text);
    if (ev.status === "wait" && left && !left[1]) {
      // Còn dưới 1 tiếng: thanh đếm ngược (đầy dần tới giờ chạy)
      const bar = el("div", "dt-countdown");
      const fill = el("span");
      fill.style.width = `${Math.max(3, 100 - Number(left[2]) / 60 * 100)}%`;
      bar.title = ev.status_text;
      bar.append(fill);
      body.append(bar);
    }
    if (ev.run && (ev.run.summary || ev.run.error)) {
      body.append(el("div", ev.status === "failed" ? "dt-result dt-err" : "dt-result", ev.run.error || ev.run.summary));
    }
    row.append(body);
    const acts = el("div", "dt-acts");
    if (ev.run) acts.append(link(logHref(ev.run.id), `xem log #${ev.run.id}`, `Mở log lượt #${ev.run.id}`));
    if (canRun && ev.id !== "plan" && ["wait", "missed", "failed", "off"].includes(ev.status)) {
      const btn = el("button", "button-secondary small-button", ev.status === "failed" ? "↻ Chạy lại" : "▶ Chạy ngay");
      btn.type = "button";
      btn.title = "Tạo lượt cho mốc này ngay bây giờ (tài khoản của lịch, theo ô Chạy THẬT ở tab Cấu hình).";
      btn.addEventListener("click", () => runNow(ev, btn));
      acts.append(btn);
    }
    row.append(acts);
    return row;
  };

  const details = (summary, build) => {
    const box = el("details", "dt-more");
    box.open = openBoxes.has(summary);
    box.addEventListener("toggle", () => (box.open ? openBoxes.add(summary) : openBoxes.delete(summary)));
    box.append(el("summary", "", summary));
    build(box);
    return box;
  };

  const render = (d) => {
    root.replaceChildren();
    // ---- đầu trang: nhóm, ngày, chạy thật / thử, lịch đã chốt
    const head = el("div", "dt-head");
    if (groups.length > 1) {
      const sel = el("select");
      sel.title = "Nhóm";
      groups.forEach((g) => sel.add(new Option(g.name, g.id, false, g.id === groupId)));
      sel.addEventListener("change", () => {
        groupId = Number(sel.value);
        try { window.localStorage.setItem(KEY, String(groupId)); } catch { /* bỏ qua */ }
        load();
      });
      head.append(sel);
    }
    head.append(el("h2", "", `Hôm nay – ${d.day_label}`));
    const mode = el("span", `dt-chip ${Object.values(d.modes).some((v) => v === "real") ? "dt-chip-real" : "dt-chip-dry"}`, d.mode_text);
    mode.title = "Mỗi mục chọn Tắt / Chạy thử (chỉ ghi log) / Chạy thật ở tab Cấu hình (nhóm mục 1–7, ngày lễ).";
    head.append(mode);
    if (d.today_roster) {
      head.append(el("span", `dt-chip ${d.today_roster.startsWith("chưa") ? "dt-chip-warn" : ""}`, `Lịch hôm nay ${d.today_roster}`));
    }
    const refresh = el("button", "button-secondary small-button", "↻ Tải lại");
    refresh.type = "button";
    refresh.title = "Trang tự tải lại mỗi phút.";
    refresh.addEventListener("click", load);
    head.append(refresh);
    root.append(head);

    if (!d.schedule.exists || !d.schedule.enabled) {
      const warn = el("div", "dt-banner dt-banner-warn");
      warn.append(`⏸ Lịch ⏰ Hẹn giờ ${d.schedule.exists ? "đang TẮT" : "chưa lưu"} cho nhóm này – các mốc dưới đây sẽ KHÔNG tự chạy. `,
        link(`/tasks/${TASK_ID}?tab=schedule&group_id=${groupId}`, "↗ Mở tab Hẹn giờ", "Bật lịch hẹn giờ"));
      root.append(warn);
    }
    if (d.roster_error) root.append(el("div", "dt-banner dt-banner-warn", `Không đọc được lịch đã chốt: ${d.roster_error}`));

    // ---- các mốc hôm nay
    const today = el("section", "task-panel dt-section");
    const h = el("h3", "", "Các mốc hôm nay");
    const sub = [d.plan_made_at && `lập kế hoạch lúc ${d.plan_made_at}`, d.synced_at && `cập nhật theo lịch chốt lúc ${d.synced_at}`]
      .filter(Boolean).join(" · ");
    if (sub) h.append(el("span", "dt-sub", ` (${sub})`));
    today.append(h);
    const list = el("div", "dt-list");
    d.events.forEach((ev, i) => list.append(eventRow(ev, d.can_run, i)));
    if (d.events.length <= 1) {
      list.append(el("div", "dt-empty", d.plan_made_at ? "Hôm nay không có việc gì cần tự cấu hình."
        : "Chưa lập kế hoạch hôm nay – tới giờ hẹn, lượt Lập kế hoạch sẽ lập các mốc."));
    }
    // rà soát gộp 1 dòng
    const c = d.checks;
    if (c.total) {
      const runs = c.runs || [];
      const bad = runs.some((x) => x.status !== "done");
      const row = el("div", `dt-row dt-checks ${bad ? "dt-warn" : ""}`);
      row.append(el("span", "dt-time", `${c.first}–${c.last}`));
      row.append(el("span", "dt-icon", bad ? "⚠" : "🔍"));
      const body = el("div", "dt-body");
      body.append(el("div", "dt-title", `Rà soát tổng đài: ${c.done}/${c.total} lượt đã chạy`
        + (c.next ? ` · lượt tới ${c.next}` : "")));
      // mỗi lượt 1 dòng (mới nhất trên cùng): giờ · có gì thay đổi · link log; lượt có thay đổi kèm vài dòng chi tiết
      const MAX_LINES = 4;
      runs.forEach((x) => {
        const head = x.head ? (x.head.length ? x.head.join(" · ") : "không có gì mới")
          : x.text.replace(/^Rà soát \d\d:\d\d:\s*/, "");          // lượt chạy trước bản này: dùng tóm tắt cũ
        const line = el("div", `dt-result ${x.status === "done" ? "" : "dt-err"}`);
        line.append(`${ICON[x.status] || ""} ${x.time} – ${head.charAt(0).toUpperCase()}${head.slice(1)}`
          + (x.still ? ` (còn ${x.still} chỗ đã báo trước)` : "") + (x.dry ? " [chạy thử]" : "") + " · ");
        line.append(link(logHref(x.run), `xem log #${x.run}`, `Log đầy đủ lượt rà soát #${x.run}`));
        body.append(line);
        const sub = (t) => {
          const d = el("div", "dt-result dt-sub", t);
          d.style.paddingLeft = "22px";
          body.append(d);
        };
        (x.lines || []).slice(0, MAX_LINES).forEach((t) => sub(`• ${t}`));
        if ((x.lines || []).length > MAX_LINES) sub(`… còn ${x.lines.length - MAX_LINES} dòng – xem log`);
      });
      if (!runs.length) body.append(el("div", "dt-status", "Chưa có lượt rà soát nào chạy hôm nay."));
      row.append(body);
      row.append(el("div", "dt-acts"));
      row.title = "Chỉ đọc 2 server, so với lần trước; có người sửa tay thì ghi lại + gửi Vala (không sửa lại). Danh sách từng lượt: tab Lịch sử.";
      list.append(row);
    }
    today.append(list);
    root.append(today);

    // ---- trạng thái chờ
    const side = el("section", "task-panel dt-section");
    side.append(el("h3", "", "Đang chờ"));
    const pend = d.pending;
    side.append(el("div", "dt-line", pend ? `↩ Chờ trả về bình thường (lượt Lập kế hoạch sáng mai): ${(pend.what || []).join("; ")}`
      : "↩ Không có gì chờ trả về bình thường."));
    const w59 = d.w59_opened;
    side.append(el("div", "dt-line", w59 && (w59.accs || []).length
      ? `🗂 Acc Work 59 mở cuối tuần (sáng Thứ 2 Báo cáo đầu ngày ngắt 0%): ${w59.accs.join(", ")}`
      : "🗂 Không có acc Work 59 nào đang chờ ngắt."));
    root.append(side);

    // ---- 7 ngày tới
    root.append(details("7 ngày tới", (box) => {
      d.upcoming.forEach((day) => {
        const block = el("div", "dt-day");
        block.append(el("div", "dt-day-title", day.label));
        day.items.forEach((it) => block.append(el("div", "dt-line", `⏰ ${it.time} – ${it.label}`)));
        if (!day.items.length) block.append(el("div", "dt-line dt-faint", "Không có mốc."));
        day.notes.forEach((n) => block.append(el("div", `dt-line ${n.startsWith("⚠") ? "dt-err" : "dt-faint"}`, n)));
        box.append(block);
      });
    }));

    // ---- liên kết
    root.append(details("Liên kết với task khác", (box) => {
      const ul = el("ul", "cc-flows");
      (d.links || []).forEach((f) => {
        const li = el("li");
        li.append(link(`/tasks/${f.from_id}`, `↗ ${f.from}`, "Mở task"), ` → `, link(`/tasks/${f.to_id}`, `↗ ${f.to}`, "Mở task"),
          el("span", "dt-faint", ` · ${f.kind}: ${f.when}`));
        ul.append(li);
      });
      box.append(ul);
    }));
    root.classList.toggle("dt-static", !firstRender);
    firstRender = false;
  };

  load();
})();
