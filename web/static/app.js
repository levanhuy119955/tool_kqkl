(() => {
  // ===== Khung tiến độ dùng chung cho các chức năng chạy nền (Xếp lịch, đọc CCS, số liệu lễ...) =====
  // window.ppcRunProgress(run, box, {onDone}) – vẽ vào box: trạng thái + thời gian chạy + 5 dòng log mới nhất
  // + nút Xem log đầy đủ / Dừng. Xong -> khung xanh (OK) / đỏ (lỗi) kèm tóm tắt kết quả.
  const RUN_DONE = ["completed", "failed", "stopped"];
  // linh vật làm màu (nhện + người que) – gọi cùng sự kiện cho cả hai
  const mascots = (name, ...args) => [window.ppcSpider, window.ppcCrab, window.ppcStick].filter(Boolean).map((m) => m[name]?.(...args));
  const RUN_LABEL = {queued: "Đang xếp hàng", running: "Đang chạy", waiting_input: "Chờ bạn trả lời ở 🔔", paused: "Tạm dừng",
    stopping: "Đang dừng", completed: "Hoàn tất", failed: "Lỗi", stopped: "Đã dừng"};
  const fmtElapsed = (sec) => {
    sec = Math.max(0, Math.floor(sec));
    const m = Math.floor(sec / 60), s = sec % 60;
    return m ? `${m} phút ${String(s).padStart(2, "0")} giây` : `${s} giây`;
  };
  const runApi = async (url, options = {}) => {
    const response = await fetch(url, {headers: {"X-CSRF-Token": document.body.dataset.csrf || ""}, ...options});
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) throw new Error(data.detail || "Lỗi kết nối.");
    return data;
  };
  const progressBoxes = new WeakMap();
  window.ppcRunProgress = (run, box, {onDone = null} = {}) => {
    if (!run || !box) return;
    const prev = progressBoxes.get(box);
    if (prev) prev.cancelled = true;
    const me = {cancelled: false};
    progressBoxes.set(box, me);
    const opened = Date.now();
    box.hidden = false;
    box.className = "run-progress-card is-active";
    box.dataset.runId = run.id;
    box.replaceChildren();
    const make = (tag, cls, text) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const head = make("div", "rpc-head");
    const spin = make("span", "rpc-spinner");
    spin.setAttribute("aria-hidden", "true");
    const title = make("strong", "", `Lượt #${run.id}${run.task_name ? ` · ${run.task_name}` : ""}`);
    const pill = make("span", "rpc-pill", RUN_LABEL[run.status] || "Đang xếp hàng");
    const time = make("span", "rpc-time");
    const tools = make("span", "rpc-tools");
    const view = make("a", "button-secondary small-button", "📄 Xem log đầy đủ");
    view.href = `/tasks/${encodeURIComponent(run.task_id || "")}?run=${run.id}`;
    view.target = "_blank";
    view.rel = "noopener";
    view.title = "Mở log chi tiết của lượt này ở tab mới (trang đang làm giữ nguyên).";
    const stop = make("button", "button-secondary small-button", "⏹ Dừng");
    stop.type = "button";
    stop.title = "Dừng hẳn lượt chạy này.";
    stop.addEventListener("click", async () => {
      if (!window.confirm(`Dừng hẳn lượt #${run.id}?`)) return;
      stop.disabled = true;
      try { await runApi(`/api/runs/${run.id}/stop`, {method: "POST"}); }
      catch (error) { stop.disabled = false; window.alert(error.message); }
    });
    tools.append(view, stop);
    head.append(spin, title, pill, time, tools);
    const lines = make("div", "rpc-lines");
    lines.append(make("div", "rpc-line rpc-muted", "Đang khởi động… (chạy nền bằng Chrome ẩn, có thể mất vài giây)"));
    box.append(head, lines);
    box.scrollIntoView({behavior: "smooth", block: "nearest"});
    let t0 = null;
    let finished = false;
    const clock = window.setInterval(() => {
      if (me.cancelled || finished) { window.clearInterval(clock); return; }
      time.textContent = `⏱ ${fmtElapsed((Date.now() - (t0 || opened)) / 1000)}`;
    }, 1000);
    const renderLines = (records) => {
      if (!records.length) return;
      lines.replaceChildren(...records.slice(-5).map((r) => {
        const level = typeof r === "object" ? r.level : "info";
        return make("div", `rpc-line rpc-${["success", "warning", "error"].includes(level) ? level : "info"}`,
          typeof r === "object" ? (r.text || "") : String(r));
      }));
    };
    const tick = async () => {
      if (me.cancelled) return;
      try {
        const [info, log] = await Promise.all([
          runApi(`/api/runs/${run.id}`),
          runApi(`/api/runs/${run.id}/log?tail=5`).catch(() => ({lines: []})),
        ]);
        if (me.cancelled) return;
        const r = info.run || {};
        const status = r.status === "running" && r.waiting_prompt_id ? "waiting_input" : r.status;
        const parsed = Date.parse(r.started_at || "");
        if (Number.isFinite(parsed)) t0 = parsed;
        if (title.textContent.indexOf("·") < 0 && r.task_name) title.textContent = `Lượt #${run.id} · ${r.task_name}`;
        pill.textContent = r.status === "queued" && r.queue_position
          ? `Đang xếp hàng (thứ ${r.queue_position})` : (RUN_LABEL[status] || status);
        renderLines(log.lines || []);
        box.classList.toggle("is-waiting", status === "waiting_input");
        if (RUN_DONE.includes(status)) {
          finished = true;
          const ok = status === "completed";
          const end = Date.parse(r.ended_at || r.finished_at || "");
          if (t0 && Number.isFinite(end)) time.textContent = `⏱ ${fmtElapsed((end - t0) / 1000)}`;
          box.className = `run-progress-card ${ok ? "is-ok" : "is-error"}`;
          spin.remove();
          stop.remove();
          const msg = r.summary || r.error || "";
          if (msg) lines.append(make("div", `rpc-line rpc-${ok ? "success" : "error"} rpc-final`, `${ok ? "✔" : "✖"} ${msg}`));
          if (onDone) onDone(ok, r);
          return;
        }
      } catch { /* mạng chập chờn: thử lại */ }
      window.setTimeout(tick, 2000);
    };
    tick();
  };

  // Nhớ nhóm chọn gần nhất cho từng task (tab Chạy / Cấu hình / Hẹn giờ dùng chung 1 khóa), lưu trên trình duyệt.
  // Chạy TRƯỚC các phần khác của trang để chúng đọc đúng nhóm ngay từ đầu.
  window.ppcGroupKey = (taskId) => `ppc-group-${taskId}`;
  document.querySelectorAll("select[data-run-group], select[data-config-group]").forEach((select) => {
    const taskId = select.closest("[data-task-id]")?.dataset.taskId || select.closest("[data-config-task]")?.dataset.configTask;
    if (!taskId) return;
    const key = window.ppcGroupKey(taskId);
    let saved = "";
    try { saved = window.localStorage.getItem(key) || ""; } catch { saved = ""; }
    const fromLink = new URLSearchParams(window.location.search).get("group_id") || "";
    const pick = [fromLink, saved].find((value) => value && [...select.options].some((option) => option.value === value));
    if (pick) select.value = pick;          // link từ mục khác (vd ⚙ Cấu hình chung) > nhóm chọn gần nhất
    select.addEventListener("change", () => {
      try { window.localStorage.setItem(key, select.value); } catch { /* chặn lưu trữ: bỏ qua */ }
    });
  });

  // Quản trị → Nhóm: hộp thoại Đổi tên / Xóa nhóm
  document.querySelectorAll("[data-group-dialog-open]").forEach((button) => {
    button.addEventListener("click", () => document.querySelector(`[data-group-dialog="${button.dataset.groupDialogOpen}"]`)?.showModal());
  });
  document.querySelectorAll("[data-group-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });

  const sidebar = document.getElementById("sidebar");
  const toggle = document.querySelector("[data-sidebar-toggle]");
  const backdrop = document.querySelector("[data-sidebar-close]");
  const profileMenu = document.querySelector(".profile-menu");
  const helpDialog = document.getElementById("help");

  const closeSidebar = () => {
    document.body.classList.remove("sidebar-open");
    if (toggle) toggle.setAttribute("aria-expanded", "false");
  };

  if (sidebar && toggle) {
    toggle.addEventListener("click", () => {
      const isOpen = document.body.classList.toggle("sidebar-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });
  }
  if (backdrop) backdrop.addEventListener("click", closeSidebar);

  document.querySelectorAll(".nav-task").forEach((link) => {
    link.addEventListener("click", closeSidebar);
  });

  // Menu gom theo Loại: nhớ nhóm nào đang mở (theo từng trình duyệt); nhóm chứa task đang xem luôn mở
  const NAV_STATE_KEY = "ppc-web-nav-open";
  let navOpen = {};
  try { navOpen = JSON.parse(window.localStorage.getItem(NAV_STATE_KEY) || "{}") || {}; } catch { navOpen = {}; }
  document.querySelectorAll("details[data-nav-category]").forEach((group) => {
    const name = group.dataset.navCategory;
    if (!group.hasAttribute("data-has-active") && Object.prototype.hasOwnProperty.call(navOpen, name)) {
      group.open = Boolean(navOpen[name]);
    }
    group.addEventListener("toggle", () => {
      navOpen[name] = group.open;
      try { window.localStorage.setItem(NAV_STATE_KEY, JSON.stringify(navOpen)); } catch { /* chế độ riêng tư */ }
    });
  });
  // Ô số liệu ở Tổng quan: bấm để mở danh sách tương ứng (Xong / Lỗi hôm nay) hoặc hộp 🔔
  document.querySelectorAll("[data-metric-target]").forEach((card) => {
    card.addEventListener("click", (event) => {
      const target = document.getElementById(card.dataset.metricTarget);
      if (!target) return;
      event.preventDefault();
      if (target.tagName === "DETAILS") target.open = true;
      target.scrollIntoView({behavior: "smooth", block: "start"});
    });
  });
  // Số ở các ô Tổng quan đếm tăng dần khi mở trang (máy bật "giảm chuyển động" thì hiện luôn)
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.querySelectorAll("[data-count-up]").forEach((node) => {
      const target = Number.parseInt(node.textContent.trim(), 10);
      if (!Number.isFinite(target) || target <= 0) return;
      const started = performance.now();
      const duration = Math.min(900, 350 + target * 60);
      const step = (now) => {
        const t = Math.min(1, (now - started) / duration);
        node.textContent = String(Math.round(target * (1 - Math.pow(1 - t, 3))));
        if (t < 1) window.requestAnimationFrame(step);
      };
      node.textContent = "0";
      window.requestAnimationFrame(step);
    });
  }
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-metric-prompts]")) document.querySelector(".topbar [data-prompt-open]")?.click();
  });
  // Tổng quan: bộ lọc bảng "Task của bạn" (Tất cả / Có lỗi / Đang chạy) – giữ nguyên khi vùng bảng tự làm mới
  let homeFilter = "";
  const applyHomeFilter = () => {
    const rows = [...document.querySelectorAll(".ov-row")];
    // data-state có thể nhiều giá trị ("ok err": xong nhưng log có Lỗi)
    rows.forEach((row) => row.classList.toggle("is-hidden",
      Boolean(homeFilter) && !row.dataset.state.split(" ").includes(homeFilter)));
    const empty = document.querySelector("[data-ov-empty]");
    if (empty) empty.hidden = rows.some((row) => !row.classList.contains("is-hidden"));
  };
  document.querySelector("[data-ov-filter]")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-filter]");
    if (!button) return;
    homeFilter = button.dataset.filter;
    button.parentElement.querySelectorAll("[data-filter]").forEach((b) => b.classList.toggle("is-on", b === button));
    applyHomeFilter();
  });
  // Tổng quan: làm mới các vùng [data-home-live] (Cần xử lý ngay, bảng task, Lịch hôm nay) mỗi phút khi tab đang hiện
  const homeLive = [...document.querySelectorAll("[data-home-live]")];
  // Lịch hôm nay cuộn trong khung: đưa vạch 'bây giờ' lên khoảng 1/3 trên để thấy cả việc vừa chạy lẫn sắp chạy
  const scrollTodayToNow = () => {
    const box = document.querySelector("#today-plan > [data-home-live]");
    const now = box?.querySelector(".ov-now");
    if (!box || !now || box.scrollHeight <= box.clientHeight || box.matches(":hover")) return;
    // offsetTop tính từ khung (CSS đặt position: relative) -> không lệch vì hiệu ứng hiện dần (transform) lúc mới tải
    box.scrollTop = Math.max(0, now.offsetTop - box.clientHeight / 3);
  };
  // khung đổi cỡ (lúc tải trang chưa đủ cao để cuộn, font xong, đổi cỡ cửa sổ) -> cuộn lại; lần gọi đầu chạy ngay khi gắn
  const todayBox = document.querySelector("#today-plan > [data-home-live]");
  if (todayBox && window.ResizeObserver) new ResizeObserver(scrollTodayToNow).observe(todayBox);
  else scrollTodayToNow();
  if (homeLive.length) {
    window.setInterval(async () => {
      if (document.hidden) return;
      try {
        const response = await fetch(window.location.pathname, {credentials: "same-origin"});
        if (!response.ok) return;
        const fresh = new DOMParser().parseFromString(await response.text(), "text/html").querySelectorAll("[data-home-live]");
        if (fresh.length !== homeLive.length) return;
        homeLive.forEach((region, index) => {
          // bỏ hiệu ứng hiện dần ở lần làm mới (chỉ chạy lúc mở trang)
          fresh[index].querySelectorAll("[style*='--i']").forEach((node) => { node.style.animation = "none"; });
          fresh[index].querySelectorAll(".result-bar span").forEach((node) => { node.style.animation = "none"; });
          region.replaceChildren(...fresh[index].childNodes);
        });
        applyHomeFilter();
        scrollTodayToNow();
      } catch { /* mất mạng tạm thời: lần sau thử lại */ }
    }, 60000);
  }
  // Menu dài (mở hết các Loại): cuộn sẵn tới task đang mở để không phải tìm
  const navScroller = document.querySelector(".sidebar-nav");
  const activeTask = navScroller?.querySelector(".nav-task.is-active");
  if (navScroller && activeTask) {
    const box = navScroller.getBoundingClientRect();
    const item = activeTask.getBoundingClientRect();
    if (item.top < box.top || item.bottom > box.bottom) {
      navScroller.scrollTop += item.top - box.top - box.height / 3;
    }
  }

  document.addEventListener("click", (event) => {
    if (profileMenu && !profileMenu.contains(event.target)) {
      profileMenu.removeAttribute("open");
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSidebar();
  });

  const helpOpen = document.querySelector("[data-help-open]");
  const helpClose = document.querySelector("[data-help-close]");
  const helpTexts = window.PPC_HELP_TEXTS || {topics: {}, tooltips: {}};
  const helpContent = helpDialog?.querySelector("[data-help-content]");
  const openHelp = (topic = "") => {
    if (!helpDialog) return;
    // "task.<mã task>" chưa có trang riêng -> trang chung "task"
    const help = helpTexts.topics?.[topic] || (topic.startsWith("task.") ? helpTexts.topics?.task : null);
    const heading = helpDialog.querySelector(".dialog-heading h2");
    if (heading) heading.textContent = help?.title || "Hướng dẫn";
    if (helpContent && help) {
      helpContent.replaceChildren();
      (help.paragraphs || []).forEach((text) => {
        const paragraph = document.createElement("p");
        paragraph.textContent = text;
        helpContent.append(paragraph);
      });
      if (help.examples?.length) {
        const table = document.createElement("table");
        table.className = "help-examples";
        const head = document.createElement("thead");
        const headRow = document.createElement("tr");
        ["Tình huống", "Cách làm"].forEach((text) => {
          const cell = document.createElement("th");
          cell.scope = "col";
          cell.textContent = text;
          headRow.append(cell);
        });
        head.append(headRow);
        const body = document.createElement("tbody");
        help.examples.forEach(([situation, action]) => {
          const row = document.createElement("tr");
          const first = document.createElement("th");
          first.scope = "row";
          first.textContent = situation;
          const second = document.createElement("td");
          second.textContent = action;
          row.append(first, second);
          body.append(row);
        });
        table.append(head, body);
        helpContent.append(table);
      }
    }
    if (profileMenu) profileMenu.removeAttribute("open");
    helpDialog.showModal();
  };
  if (helpOpen && helpDialog) {
    helpOpen.addEventListener("click", () => {
      const params = new URLSearchParams(window.location.search);
      const topic = window.location.pathname === "/admin"
        ? `admin.${params.get("section") || "users"}`
        : window.location.pathname.startsWith("/tasks/")
          ? params.get("tab") === "config" ? "config" : params.get("tab") === "history" ? "history" : "task"
          : "overview";
      openHelp(topic);
    });
  }
  if (helpClose && helpDialog) helpClose.addEventListener("click", () => helpDialog.close());
  if (helpDialog) {
    helpDialog.addEventListener("click", (event) => {
      if (event.target === helpDialog) helpDialog.close();
    });
  }

  const themeToggle = document.querySelector("[data-theme-toggle]");
  let savedTheme = null;
  try {
    const storedTheme = window.localStorage.getItem("ppc-web-theme");
    if (storedTheme === "light" || storedTheme === "dark") savedTheme = storedTheme;
  } catch (error) {
    console.error("Không thể đọc tùy chọn giao diện đã lưu.", error);
  }
  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  const applyTheme = (theme, persist) => {
    document.documentElement.dataset.theme = theme;
    if (themeToggle) themeToggle.setAttribute("aria-checked", String(theme === "dark"));
    if (persist) {
      try {
        window.localStorage.setItem("ppc-web-theme", theme);
      } catch (error) {
        console.error("Không thể lưu tùy chọn giao diện.", error);
      }
    }
  };
  applyTheme(savedTheme || systemTheme, false);
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const currentTheme = document.documentElement.dataset.theme;
      applyTheme(currentTheme === "dark" ? "light" : "dark", true);
    });
  }

  document.querySelectorAll("[data-admin-help]").forEach((button) => {
    button.addEventListener("click", () => {
      openHelp(`admin.${button.dataset.adminHelp}`);
    });
  });
  // Bắt cả nút ? tạo sau khi tải trang (bảng xếp lịch, trình sửa cấu hình chấm...)
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-help-topic]");
    if (button) openHelp(button.dataset.helpTopic);
  });
  window.ppcOpenHelp = openHelp;

  const userRows = Array.from(document.querySelectorAll("[data-user-row]"));
  const userSearch = document.querySelector("[data-user-search]");
  const userEmpty = document.querySelector("[data-user-empty]");
  const userFilters = Array.from(document.querySelectorAll("[data-user-filter]"));
  if (userFilters.length) {
    const pendingFilter = userFilters.find((button) => button.dataset.userFilter === "pending");
    const pendingCount = pendingFilter ? Number(pendingFilter.querySelector("span")?.textContent || 0) : 0;
    let selectedStatus = pendingCount > 0 ? "pending" : "active";
    const query = new URLSearchParams(window.location.search);
    const requestedStatus = query.get("status");
    if (requestedStatus && userFilters.some((button) => button.dataset.userFilter === requestedStatus)) {
      selectedStatus = requestedStatus;
    }
    if (userSearch && query.get("acc")) userSearch.value = query.get("acc");
    const applyUserFilters = () => {
      const query = userSearch ? userSearch.value.trim().toLocaleLowerCase("vi") : "";
      let visibleCount = 0;
      userRows.forEach((row) => {
        const matchesStatus = row.dataset.status === selectedStatus;
        const matchesSearch = !query || row.dataset.account.includes(query);
        const visible = matchesStatus && matchesSearch;
        row.hidden = !visible;
        if (visible) visibleCount += 1;
      });
      if (userEmpty) userEmpty.hidden = visibleCount > 0;
    };
    userFilters.forEach((button) => {
      button.classList.toggle("is-active", button.dataset.userFilter === selectedStatus);
      button.setAttribute("aria-pressed", String(button.dataset.userFilter === selectedStatus));
      button.addEventListener("click", () => {
        selectedStatus = button.dataset.userFilter;
        userFilters.forEach((filter) => {
          const active = filter === button;
          filter.classList.toggle("is-active", active);
          filter.setAttribute("aria-pressed", String(active));
        });
        applyUserFilters();
      });
    });
    if (userSearch) userSearch.addEventListener("input", applyUserFilters);
    applyUserFilters();
    if (requestedStatus === "pending" && query.get("acc")) {
      const account = query.get("acc").toLocaleLowerCase("vi");
      const row = userRows.find((item) => item.dataset.account === account);
      row?.querySelector("[data-user-detail-open]")?.click();
    }
  }
  document.querySelectorAll("[data-notification-read]").forEach((link) => {
    link.addEventListener("click", async (event) => {
      event.preventDefault();
      try {
        await fetch(`/api/notifications/${encodeURIComponent(link.dataset.notificationRead)}/read`, {
          method: "POST",
          headers: {"X-CSRF-Token": document.body.dataset.csrf || ""},
        });
        window.location.assign(link.href);
      } catch (error) {
        toast(error.message || "Không mở được thông báo.", true);
      }
    });
  });

  document.querySelectorAll("[data-user-detail-open]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.querySelector(`[data-user-detail="${button.dataset.userDetailOpen}"]`);
      if (dialog) dialog.showModal();
    });
  });
  document.querySelectorAll("[data-user-detail]").forEach((dialog) => {
    const close = dialog.querySelector("[data-user-detail-close]");
    if (close) close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  document.querySelectorAll("[data-permissions-form]").forEach((form) => {
    const useBoxes = Array.from(form.querySelectorAll(".permission-use"));
    const editBoxes = Array.from(form.querySelectorAll(".permission-edit"));
    form.querySelectorAll("[data-column-toggle]").forEach((button) => {
      button.addEventListener("click", () => {
        const boxes = button.dataset.columnToggle === "edit" ? editBoxes : useBoxes;
        const shouldCheck = boxes.some((checkbox) => !checkbox.checked);
        boxes.forEach((checkbox) => {
          checkbox.checked = shouldCheck;
          if (checkbox.classList.contains("permission-edit") && checkbox.checked) {
            checkbox.closest("tr").querySelector(".permission-use").checked = true;
          }
          if (checkbox.classList.contains("permission-use") && !checkbox.checked) {
            checkbox.closest("tr").querySelector(".permission-edit").checked = false;
          }
        });
      });
    });
    form.querySelectorAll("[data-category-toggle]").forEach((button) => {
      button.addEventListener("click", () => {
        const category = button.closest(".permission-category");
        const rows = Array.from(category.querySelectorAll("tbody tr"));
        const shouldCheck = rows.some((row) =>
          !row.querySelector(".permission-use").checked ||
          !row.querySelector(".permission-edit").checked
        );
        rows.forEach((row) => {
          row.querySelector(".permission-use").checked = shouldCheck;
          row.querySelector(".permission-edit").checked = shouldCheck;
        });
      });
    });
    editBoxes.forEach((checkbox) => {
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) checkbox.closest("tr").querySelector(".permission-use").checked = true;
      });
    });
    useBoxes.forEach((checkbox) => {
      checkbox.addEventListener("change", () => {
        if (!checkbox.checked) checkbox.closest("tr").querySelector(".permission-edit").checked = false;
      });
    });
  });

  const today = document.querySelector("[data-today]");
  if (today) {
    today.textContent = new Intl.DateTimeFormat("vi-VN", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    }).format(new Date());
  }

  document.querySelectorAll("[data-countdown]").forEach((element) => {
    const expiry = Date.parse(element.dataset.countdown);
    if (!Number.isFinite(expiry)) return;
    const update = () => {
      const remaining = Math.max(0, Math.floor((expiry - Date.now()) / 1000));
      const minutes = Math.floor(remaining / 60);
      const seconds = remaining % 60;
      element.textContent = `${minutes}:${String(seconds).padStart(2, "0")}`;
      if (remaining === 0) element.textContent = "đã hết hạn";
    };
    update();
    window.setInterval(update, 1000);
  });

  const csrfToken = document.body.dataset.csrf || "";
  const toastRegion = document.querySelector("[data-toast-region]");
  const toast = (message, isError = false, requestedKind = "") => {
    if (!toastRegion || !message) return;
    const kind = requestedKind || (isError ? "error" : "success");
    const icons = {success: "✓", error: "×", warning: "!", info: "i"};
    const node = document.createElement("article");
    node.className = "toast-card";
    node.dataset.kind = kind;
    node.setAttribute("role", kind === "error" ? "alert" : "status");
    node.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = icons[kind] || icons.info;
    const text = document.createElement("span");
    text.className = "toast-message";
    text.textContent = message;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Đóng thông báo");
    close.title = "Đóng thông báo này";
    close.textContent = "×";
    node.append(icon, text, close);

    const lifetime = ["error", "warning"].includes(kind) ? 10000 : 4000;
    let remaining = lifetime;
    let startedAt = Date.now();
    let timer = null;
    const dismiss = () => {
      window.clearTimeout(timer);
      node.remove();
    };
    const scheduleDismiss = () => {
      startedAt = Date.now();
      timer = window.setTimeout(dismiss, remaining);
    };
    close.addEventListener("click", dismiss);
    node.addEventListener("mouseenter", () => {
      window.clearTimeout(timer);
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
    });
    node.addEventListener("mouseleave", () => {
      if (node.isConnected) scheduleDismiss();
    });
    toastRegion.prepend(node);
    while (toastRegion.children.length > 4) toastRegion.lastElementChild.remove();
    scheduleDismiss();
  };
  window.ppcToast = toast;      // dùng chung cho task7_editor.js

  const tooltip = document.querySelector("[data-custom-tooltip]");
  const tooltipTargetSelector = [
    "button", "a[href]", "summary", "input:not([type=hidden])", "select", "textarea",
    ".status-light", ".status-badge", ".phase-badge", ".nav-task-phase", ".run-state-pill",
    ".config-source-badge", ".config-lock-badge", ".member-chip", ".phase-label", ".badge",
    ".count-badge", ".run-count", ".config-version-badge", ".log-count-success",
    ".log-count-warning", ".log-count-error", "[data-tooltip]"
  ].join(",");
  let tooltipTarget = null;
  let tooltipTimer = null;
  const resolveTooltipText = (target) => {
    const key = target.dataset.helpKey;
    const value = key ? helpTexts.tooltips?.[key] : null;
    if (typeof value === "function") return value(target);
    if (typeof value === "string") return value;
    if (target.matches("[data-run-action]")) {
      const action = target.dataset.runAction;
      const actions = {
        pause: helpTexts.tooltips["run.pause"],
        resume: helpTexts.tooltips["run.resume"],
        stop: target.closest(".admin-runs-panel") ? helpTexts.tooltips["admin.run.stop"] : helpTexts.tooltips["run.stop"],
        kill: target.closest(".admin-runs-panel") ? helpTexts.tooltips["admin.run.kill"] : helpTexts.tooltips["run.kill"],
      };
      return actions[action];
    }
    if (target.matches("[data-view-run]")) return helpTexts.tooltips["run.log"];
    if (target.matches("[data-log-filter]")) return helpTexts.tooltips["log.filter"](target);
    if (target.matches("[data-config-reset]")) return helpTexts.tooltips["config.reset"];
    if (target.matches("[data-config-lock]")) return helpTexts.tooltips["config.lock"];
    if (target.matches("[data-config-locked]")) return helpTexts.tooltips["config.locked"](target);
    if (target.matches("[data-config-secret]")) return helpTexts.tooltips["config.secret"];
    if (target.matches("[data-config-source]")) return helpTexts.tooltips["config.source"](target);
    if (target.matches("[data-log-autoscroll]")) return helpTexts.tooltips["log.autoscroll"];
    if (target.matches("[data-copy-log]")) return helpTexts.tooltips["log.copy"];
    if (target.matches("[data-download-log]")) return helpTexts.tooltips["log.download"];
    if (target.matches("[data-log-new-lines]")) return helpTexts.tooltips["log.new"];
    if (target.matches("[data-history-run] a[href*='/files/']")) return helpTexts.tooltips["run.file"];
    if (target.matches(".phase-badge[title]")) return target.getAttribute("title");     // ⏰ Hẹn giờ / ↪ Tự gọi: có giải thích riêng
    if (target.matches(".status-light, .status-badge, .phase-badge, .nav-task-phase, .run-state-pill, .phase-label, .badge")) {
      return helpTexts.tooltips["generic.status"](target);
    }
    const ownTitle = target.getAttribute("title") || target.dataset.ppcTitle;
    if (ownTitle) return ownTitle;
    if (target.matches("select")) return helpTexts.tooltips["generic.select"](target);
    if (target.matches('input[type="checkbox"], input[type="radio"]')) return helpTexts.tooltips["generic.checkbox"](target);
    if (target.matches("input:not([type=hidden]), textarea")) return helpTexts.tooltips["generic.input"](target);
    const label = target.getAttribute("aria-label") || target.textContent.trim() || target.title;
    const keyFromDataset = target.dataset.tooltip;
    return keyFromDataset && helpTexts.tooltips[keyFromDataset]
      ? helpTexts.tooltips[keyFromDataset]
      : helpTexts.tooltips["generic.button"](target) || label;
  };
  const hideTooltip = () => {
    window.clearTimeout(tooltipTimer);
    tooltipTimer = null;
    tooltipTarget?.removeAttribute("aria-describedby");
    tooltipTarget = null;
    if (tooltip) tooltip.hidden = true;
  };
  const positionTooltip = (target) => {
    if (!tooltip || tooltip.hidden || !target.isConnected) return;
    const rect = target.getBoundingClientRect();
    const bounds = tooltip.getBoundingClientRect();
    const margin = 10;
    const left = Math.min(
      Math.max(margin, rect.left + rect.width / 2 - bounds.width / 2),
      window.innerWidth - bounds.width - margin
    );
    let top = rect.bottom + 8;
    if (top + bounds.height > window.innerHeight - margin) top = rect.top - bounds.height - 8;
    tooltip.style.left = `${Math.max(margin, left)}px`;
    tooltip.style.top = `${Math.max(margin, top)}px`;
  };
  const showTooltip = (target) => {
    if (!tooltip || !target) return;
    const text = resolveTooltipText(target);
    if (!text) return;
    // Cất title gốc để trình duyệt không hiện thêm ô chú thích mặc định chồng lên tooltip
    if (target.hasAttribute("title")) {
      target.dataset.ppcTitle = target.getAttribute("title");
      target.removeAttribute("title");
    }
    tooltipTarget = target;
    // Nút nằm trong hộp thoại đang mở (lớp trên cùng, vd chi tiết người dùng): đưa tooltip vào hộp thoại đó,
    // không thì tooltip nằm dưới hộp thoại và bị che
    const host = target.closest("dialog[open]") || document.body;
    if (tooltip.parentElement !== host) host.append(tooltip);
    tooltip.id = "ppc-custom-tooltip";
    tooltip.textContent = text;
    target.setAttribute("aria-describedby", tooltip.id);
    tooltip.hidden = false;
    positionTooltip(target);
  };
  document.addEventListener("pointerover", (event) => {
    const target = event.target.closest?.(tooltipTargetSelector);
    if (!target || target === tooltipTarget) return;
    hideTooltip();
    tooltipTarget = target;
    tooltipTimer = window.setTimeout(() => showTooltip(target), 300);
  });
  document.addEventListener("pointerout", (event) => {
    if (tooltipTarget && !tooltipTarget.contains(event.relatedTarget)) hideTooltip();
  });
  document.addEventListener("focusin", (event) => {
    const target = event.target.closest?.(tooltipTargetSelector);
    if (!target) return;
    hideTooltip();
    tooltipTarget = target;
    tooltipTimer = window.setTimeout(() => showTooltip(target), 300);
  });
  document.addEventListener("focusout", (event) => {
    if (tooltipTarget && !tooltipTarget.contains(event.relatedTarget)) hideTooltip();
  });
  window.addEventListener("scroll", () => tooltipTarget && positionTooltip(tooltipTarget), true);
  window.addEventListener("resize", () => tooltipTarget && positionTooltip(tooltipTarget));

  document.querySelectorAll(".notice").forEach((notice) => {
    const kind = notice.classList.contains("error") ? "error" :
      notice.classList.contains("warning") ? "warning" :
        notice.classList.contains("success") ? "success" : "info";
    toast(notice.textContent.trim(), kind === "error", kind);
    notice.remove();
  });
  const toastAfterReload = (message, kind = "success") => {
    try {
      window.sessionStorage.setItem("ppc-web-next-toast", JSON.stringify({message, kind}));
    } catch (error) {
      console.error("Không thể giữ thông báo sau khi chuyển trang.", error);
    }
  };
  try {
    const pendingToast = window.sessionStorage.getItem("ppc-web-next-toast");
    if (pendingToast) {
      window.sessionStorage.removeItem("ppc-web-next-toast");
      const parsedToast = JSON.parse(pendingToast);
      if (typeof parsedToast.message === "string" && parsedToast.message) {
        toast(parsedToast.message, parsedToast.kind === "error", parsedToast.kind);
      }
    }
  } catch (error) {
    console.error("Không thể khôi phục thông báo sau khi chuyển trang.", error);
  }
  const currentUrl = new URL(window.location.href);
  let removedQueryNotice = false;
  ["notice", "error"].forEach((key) => {
    if (currentUrl.searchParams.has(key)) {
      currentUrl.searchParams.delete(key);
      removedQueryNotice = true;
    }
  });
  if (removedQueryNotice) {
    const query = currentUrl.searchParams.toString();
    window.history.replaceState({}, "", `${currentUrl.pathname}${query ? `?${query}` : ""}${currentUrl.hash}`);
  }

  const formatElapsed = (value, endValue = "") => {
    const start = Date.parse(value || "");
    if (!Number.isFinite(start)) return "—";
    const end = Date.parse(endValue || "");
    const seconds = Math.max(0, Math.floor(((Number.isFinite(end) ? end : Date.now()) - start) / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = seconds % 60;
    return hours ? `${hours} giờ ${minutes} phút` : `${minutes} phút ${rest} giây`;
  };
  const updateRunTimers = () => {
    document.querySelectorAll("[data-run-started]").forEach((element) => {
      // Lượt đã kết thúc: đứng yên ở tổng thời gian chạy (đến lúc kết thúc), không đếm tiếp
      const card = element.closest("[data-run-status]");
      const finished = card && ["completed", "failed", "stopped"].includes(card.dataset.runStatus);
      if (finished && !element.dataset.runEnded) {
        if (!element.dataset.runFrozen) element.dataset.runFrozen = "1";
        else return;
      }
      element.textContent = formatElapsed(element.dataset.runStarted, element.dataset.runEnded);
    });
  };
  updateRunTimers();
  window.setInterval(updateRunTimers, 1000);

  // Xóa 1 lượt / xóa toàn bộ lượt đã kết thúc của task (tab Chạy + Lịch sử)
  const deleteRuns = async (url, method, question, button) => {
    if (!window.confirm(question)) return;
    button.disabled = true;
    try {
      const response = await fetch(url, {method, headers: {"X-CSRF-Token": document.body.dataset.csrf || ""}});
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Không xóa được.");
      toastAfterReload(data.notice || "Đã xóa.");
      window.location.reload();
    } catch (error) {
      toast(error.message || "Không xóa được.", true);
      button.disabled = false;
    }
  };
  document.querySelectorAll("[data-delete-run]").forEach((button) => {
    button.addEventListener("click", () => {
      const runId = button.dataset.deleteRun;
      deleteRuns(`/api/runs/${encodeURIComponent(runId)}`, "DELETE",
        `Xóa hẳn lượt #${runId}? Log, file kết quả và ảnh chụp của lượt này sẽ mất, không khôi phục được.`, button);
    });
  });
  document.querySelectorAll("[data-clear-runs]").forEach((button) => {
    button.addEventListener("click", () => {
      deleteRuns(`/api/tasks/${encodeURIComponent(button.dataset.clearRuns)}/runs/clear`, "POST",
        "Xóa hẳn TOÀN BỘ lượt đã kết thúc của bạn trong task này (Hoàn tất / Lỗi / Đã dừng)?\n" +
        "Log, file kết quả, ảnh chụp sẽ mất, không khôi phục được. Lượt đang chạy / xếp hàng được giữ lại.", button);
    });
  });

  // keepLog: bấm từ khung Log -> tải lại trang mở lại đúng log lượt đó (?run=)
  const postRunAction = async (button, runId, runAction, keepLog = false) => {
      if (runAction === "stop" && !window.confirm("Dừng hẳn lượt chạy này?")) return;
      if (runAction === "kill" && !window.confirm("Ngắt cứng toàn bộ tiến trình của lượt này?")) return;
      button.disabled = true;
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/${runAction}`, {
          method: "POST",
          headers: {"X-CSRF-Token": csrfToken},
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Không thể cập nhật lượt chạy.");
        const notice = runAction === "pause" ? "Đã yêu cầu tạm dừng." :
          runAction === "resume" ? "Đã tiếp tục lượt chạy." :
            runAction === "kill" ? "Đã gửi yêu cầu ngắt cứng." : "Đã yêu cầu dừng lượt chạy.";
        toastAfterReload(notice);
        toast(notice);
        const url = new URL(window.location.href);
        if (keepLog) url.searchParams.set("run", runId);
        window.setTimeout(() => (keepLog ? window.location.assign(url) : window.location.reload()), 600);
      } catch (error) {
        toast(error.message || "Không thể cập nhật lượt chạy.", true);
        button.disabled = false;
      }
  };
  document.querySelectorAll("[data-run-action]").forEach((button) => {
    button.addEventListener("click", () => postRunAction(button, button.dataset.runId, button.dataset.runAction));
  });

  const logPanel = document.querySelector("[data-log-panel]");
  let activeLogSocket = null;
  let selectedLogRun = null;
  let logLoaded = false;
  let logTaskId = "";          // task của lượt đang xem – log 'Tự động cấu hình trực' chia khung riêng
  let logSupportsPause = false;  // task của lượt đang xem có điểm tạm dừng an toàn (nút ⏸ trong khung Log)
  // Nút ⏸ / ⏹ ngay trong khung Log (đỡ phải cuộn lên danh sách lượt); hiện theo trạng thái lượt đang xem
  const syncLogActions = (status) => {
    const pause = logPanel?.querySelector('[data-log-action="pause"]');
    const stop = logPanel?.querySelector('[data-log-action="stop"]');
    if (!pause || !stop) return;
    const paused = status === "paused";
    pause.hidden = !(logSupportsPause && ["running", "paused"].includes(status));
    pause.dataset.mode = paused ? "resume" : "pause";
    pause.title = paused ? "Tiếp tục lượt đang tạm dừng." : "Tạm dừng lượt tại điểm an toàn.";
    pause.querySelector("use").setAttribute("href", paused ? "#icon-play" : "#icon-pause");
    stop.hidden = !["queued", "running", "paused", "waiting_input"].includes(status);
    pause.disabled = stop.disabled = false;
  };
  logPanel?.querySelectorAll("[data-log-action]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!selectedLogRun) return;
      const action = button.dataset.logAction === "stop" ? "stop" : button.dataset.mode || "pause";
      postRunAction(button, selectedLogRun, action, true);
    });
  });
  let dutyPlanRow = null;      // dòng đang ghi trong bảng "Việc tool sẽ làm" (mốc ⏰ hiện tại)
  let bufferedLogMessages = [];
  let runClock = null;
  const statusDetails = {
    queued: ["Đang xếp hàng", "◷"],
    running: ["Đang chạy", ""],
    waiting_input: ["Chờ nhập", "⌨"],
    paused: ["Tạm dừng", "Ⅱ"],
    stopping: ["Đang dừng", "■"],
    suspected_hung: ["Nghi treo", "!"],
    completed: ["Hoàn tất", "✓"],
    stopped: ["Đã dừng", "■"],
    failed: ["Lỗi", "×"],
  };
  const statusIsActive = (status) => ["queued", "running", "waiting_input"].includes(status);
  const setRunStatus = (status, error = "") => {
    if (!logPanel) return;
    const normalized = statusDetails[status] ? status : "failed";
    const [label, symbol] = statusDetails[normalized];
    const pill = logPanel.querySelector("[data-run-state-pill]");
    pill.dataset.status = normalized;
    pill.querySelector("[data-status-label]").textContent = label;
    pill.querySelector("[data-status-icon] .run-state-symbol").textContent = symbol;
    logPanel.dataset.status = normalized;
    syncLogActions(status);
    mascots("running", ["queued", "running", "paused"].includes(normalized));
    const message = logPanel.querySelector("[data-log-run-state]");
    if (error) message.textContent = error;
    const empty = logPanel.querySelector("[data-log-empty]");
    if (empty) {
      const spinner = empty.querySelector(".run-log-empty-spinner");
      spinner.hidden = !statusIsActive(normalized);
      empty.lastElementChild.textContent = statusIsActive(normalized)
        ? "Đang chờ dòng log đầu tiên…"
        : "Lượt này chưa có log";
    }
    if (runClock) {
      const now = Date.now();
      if (normalized === "paused" && runClock.status !== "paused") runClock.pausedAt = now;
      if (normalized === "running" && runClock.status === "paused" && runClock.pausedAt) {
        runClock.pausedTotal += now - runClock.pausedAt;
        runClock.pausedAt = null;
      }
      if (["completed", "failed", "stopped"].includes(normalized) && runClock.pausedAt) {
        runClock.pausedTotal += now - runClock.pausedAt;
        runClock.pausedAt = null;
      }
      runClock.status = normalized;
      if (["completed", "failed", "stopped"].includes(normalized) && !runClock.endedAt) {
        runClock.endedAt = now;
      }
    }
    updateRunLogElapsed();
  };
  const updateRunLogElapsed = () => {
    if (!runClock || !logPanel) return;
    const end = runClock.endedAt || runClock.pausedAt || Date.now();
    const elapsed = Math.max(0, Math.floor((end - runClock.startedAt - runClock.pausedTotal) / 1000));
    const hours = String(Math.floor(elapsed / 3600)).padStart(2, "0");
    const minutes = String(Math.floor((elapsed % 3600) / 60)).padStart(2, "0");
    const seconds = String(elapsed % 60).padStart(2, "0");
    logPanel.querySelector("[data-log-elapsed]").textContent = `${hours}:${minutes}:${seconds}`;
  };
  const logViewport = () => logPanel?.querySelector("[data-log-viewport]");
  const isLogAtBottom = (element) => element.scrollHeight - element.scrollTop - element.clientHeight < 32;
  const scrollLogToBottom = () => {
    const viewport = logViewport();
    if (!viewport) return;
    viewport.scrollTop = viewport.scrollHeight;
    logPanel.querySelector("[data-log-new-lines]").hidden = true;
  };
  const updateLogEmptyState = () => {
    const empty = logPanel?.querySelector("[data-log-empty]");
    if (empty) empty.hidden = Boolean(logPanel.querySelector(".log-line"));
  };
  // Link http(s) trong log -> thẻ <a> mở tab mới (link hồ sơ CCS: chữ ngắn "↗ Mở hồ sơ"); data-raw giữ nguyên văn để Tải log.
  const linkifyLog = (el, value) => {
    el.dataset.raw = value;
    const parts = value.split(/(https?:\/\/[^\s<>"']+)/);
    if (parts.length === 1) {
      el.textContent = value;
      return;
    }
    el.replaceChildren(...parts.map((part, i) => {
      if (i % 2 === 0) return document.createTextNode(part);
      const a = document.createElement("a");
      a.href = part;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.title = part;
      a.className = "log-link";
      a.textContent = /\/Support\.aspx\?/i.test(part) ? "↗ Mở hồ sơ" : part;
      return a;
    }));
  };
  // Log 'Tự động cấu hình trực': mỗi tiêu đề "===== … =====", "Bước n/m – …", "⏰ giờ – mốc …", "🔍 Rà soát …" mở 1 khung
  // (bấm tiêu đề để thu gọn). Các mốc ⏰ còn được gom lên bảng "Việc tool sẽ làm" ở đầu log: giờ – mốc – việc có thay đổi.
  const dutyHeadKind = (raw) => {
    if (/^\s*=====.*=====\s*$/.test(raw)) {
      return /KẾT QUẢ|VIỆC SẼ LÀM/.test(raw) ? "result" : /CẦN ANH KIỂM TRA/.test(raw) ? "check" : "title";
    }
    if (/^\s*Bước \d+\/\d+/.test(raw)) return "step";
    if (/^\s*(⏰|🔍)/.test(raw)) return "moc";
    return "";
  };
  const dutyPlanBox = (log) => {
    let box = log.querySelector(":scope > .duty-plan");
    if (!box) {
      box = document.createElement("section");
      box.className = "duty-plan";
      const title = document.createElement("h4");
      title.textContent = "📋 Việc tool sẽ làm ";
      const hint = document.createElement("small");
      hint.textContent = "(task này tự làm đúng giờ ghi bên trái; chỗ có ↪ là phần do task / lượt khác làm)";
      title.append(hint);
      box.append(title);
      const empty = log.querySelector(":scope > [data-log-empty]");
      if (empty) empty.after(box);
      else log.prepend(box);
    }
    return box;
  };
  const addDutyPlanRow = (log, raw) => {
    const row = document.createElement("div");
    row.className = "duty-plan-row";
    const m = raw.trim().match(/^⏰\s*(\d{1,2}:\d{2})\s*[–-]\s*(.*?):?\s*$/);
    const time = document.createElement("b");
    time.textContent = m ? m[1] : "🔍";
    const label = document.createElement("span");
    label.textContent = m ? m[2] : raw.trim().replace(/^🔍\s*/, "");
    const list = document.createElement("ul");
    row.append(time, label, list);
    if (!m) row.classList.add("is-scan");
    dutyPlanBox(log).append(row);
    return m ? row : null;              // dòng 🔍 không có mục con
  };
  // "TRẢ TỔNG ĐÀI VỀ BÌNH THƯỜNG" làm NGAY trong lượt (Bước 1 của Lập kế hoạch / bấm tay) -> cũng là 1 dòng của bảng, giờ = giờ chạy
  const addDutyRestoreRow = (log, title, hhmm) => {
    const row = document.createElement("div");
    row.className = "duty-plan-row";
    row.dataset.kind = "restore";
    const time = document.createElement("b");
    time.textContent = hhmm;
    const label = document.createElement("span");
    label.textContent = `${title} – làm ngay trong lượt này`;
    row.append(time, label, document.createElement("ul"));
    dutyPlanBox(log).append(row);
    return row;
  };
  const addDutyRestoreItem = (item) => {
    const add = (text) => {
      const li = document.createElement("li");
      li.textContent = text;
      dutyPlanRow.querySelector("ul").append(li);
    };
    const queue = item.match(/^\[(\w+)\] Hàng đợi (.+?) – đang có/);
    if (queue) { dutyPlanRow.dataset.queue = `${queue[1]} · Hàng đợi ${queue[2]}`; return; }
    const change = item.match(/^(➕|➖) (Thêm|Gỡ) \((\d+)\): (.*)$/);
    if (change) { if (Number(change[3]) > 0) add(`${dutyPlanRow.dataset.queue || "Hàng đợi"}: ${change[1]} ${change[2].toLowerCase()} ${change[4]}`); return; }
    // giờ tổng đài đổi, hàng đợi Tết trả về, Work 59 ngày thường trả lại
    if (/^\[\w+\] Giờ tổng đài .*→|^\[\w+\] Hàng đợi Tết|^\[Work 59\] Trả lại/.test(item)) add(item.replace(/\s*⇒.*$/, ""));
  };
  // Phần việc KHÔNG do lượt mốc này làm -> ghi chú ai làm (theo code: Báo cáo đầu ngày ngắt / trả Work 59 sáng hôm sau,
  // lượt Lập kế hoạch sáng mai của chính task này trả tổng đài về bình thường)
  const dutyDoneBy = (text) => {
    if (/Sáng hôm sau: trả giờ tổng đài/i.test(text)) return "sáng mai: lượt Lập kế hoạch của task này trả";
    if (/Báo cáo đầu ngày/i.test(text)
        || /(sáng hôm sau|sáng mai|sáng ngày làm việc kế tiếp)[^·]*(ngắt|chia)|(ngắt|chia)[^·]*(sáng hôm sau|sáng mai|sáng ngày làm việc kế tiếp)/i.test(text)) {
      return "phần ngắt / chia hồ sơ sáng hôm sau: task 'Báo cáo số liệu HTKH đầu ngày'";
    }
    return "";
  };
  const addDutyPlanItem = (log, raw, hhmm) => {
    const item = raw.trim();
    // trả Work 59 ngày thường khi KHÔNG có đoạn trả tổng đài -> dòng riêng
    if (!dutyPlanRow && /^\[Work 59\] Trả lại/.test(item)) dutyPlanRow = addDutyRestoreRow(log, "TRẢ WORK 59 NGÀY THƯỜNG", hhmm);
    if (dutyPlanRow?.dataset.kind === "restore") { addDutyRestoreItem(item); return; }
    // chỉ việc tool LÀM: bỏ 'không đổi', 'bỏ qua', 'không mở' (thông tin, không phải thay đổi);
    // xét phần ngoài ngoặc – vd. "CCS …: thêm X (ai đã có thì bỏ qua)" vẫn là việc làm
    if (!dutyPlanRow || !/^•/.test(item) || /không đổi|bỏ qua|không mở/i.test(item.replace(/\([^)]*\)/g, ""))) return;
    const li = document.createElement("li");
    li.textContent = item.replace(/^•\s*/, "");
    const by = dutyDoneBy(item);
    if (by) {
      const note = document.createElement("small");
      note.className = "duty-by";
      note.textContent = `↪ ${by}`;
      li.append(note);
    }
    dutyPlanRow.querySelector("ul").append(li);
  };
  const appendLogLine = (record) => {
    const log = logPanel?.querySelector("[data-run-log]");
    if (!log || !record || typeof record.text !== "string") return;
    const viewport = logViewport();
    const wasAtBottom = isLogAtBottom(viewport);
    const level = ["success", "warning", "error"].includes(record.level) ? record.level : "info";
    const line = document.createElement("div");
    line.className = `log-line log-${level}`;
    line.dataset.level = level;
    const time = document.createElement("time");
    const parsed = Date.parse(record.at || "");
    time.textContent = Number.isFinite(parsed)
      ? new Intl.DateTimeFormat("vi-VN", {
        hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Ho_Chi_Minh",
      }).format(parsed)
      : "";
    time.dateTime = Number.isFinite(parsed) ? new Date(parsed).toISOString() : "";
    const marker = document.createElement("span");
    marker.className = "log-line-marker";
    marker.setAttribute("aria-hidden", "true");
    marker.textContent = level === "success" ? "✓" : level === "warning" ? "!" : level === "error" ? "×" : "•";
    const text = document.createElement("span");
    const raw = record.text.replace(/^\n+/, "");
    linkifyLog(text, raw);
    line.append(time, marker, text);
    // Dòng "── ..." mở 1 khung riêng (vd. từng thư của task Gán thư); "=====" (tổng kết) đóng khung.
    let block = log.lastElementChild?.classList.contains("log-block") && !log.lastElementChild.dataset.closed
      ? log.lastElementChild : null;
    const dutyKind = logTaskId === "cau_hinh_truc" ? dutyHeadKind(raw) : "";
    if (dutyKind) {
      if (block) block.dataset.closed = "1";
      block = document.createElement("section");
      block.className = `log-block log-duty log-duty-${dutyKind}`;
      line.classList.add("log-block-head");
      if (dutyKind !== "step" && dutyKind !== "moc") linkifyLog(text, raw.replace(/^\s*=+\s*|\s*=+\s*$/g, ""));
      log.append(block);
      const title = raw.replace(/^\s*=+\s*|\s*=+\s*$/g, "");
      // dòng trả lại kéo tới tiêu đề kế tiếp (gồm cả '[Work 59] Trả lại mức nhận việc ngày thường' ngay sau nó)
      if (dutyKind === "moc") dutyPlanRow = addDutyPlanRow(log, raw);
      else if (/^TRẢ TỔNG ĐÀI VỀ BÌNH THƯỜNG/.test(title)) dutyPlanRow = addDutyRestoreRow(log, title, time.textContent.slice(0, 5));
      else dutyPlanRow = null;
    } else if (logTaskId === "cau_hinh_truc") {
      addDutyPlanItem(log, raw, time.textContent.slice(0, 5));
    } else if (/^\s*──\s/.test(raw)) {
      if (block) block.dataset.closed = "1";
      block = document.createElement("section");
      block.className = "log-block";
      line.classList.add("log-block-head");
      linkifyLog(text, raw.replace(/^\s*──\s*/, ""));
      log.append(block);
    } else if (/^\s*(=====|··)/.test(raw) && block) {     // "··" = dòng gộp ngoài khung (vd thư bỏ qua)
      block.dataset.closed = "1";
      block = null;
    }
    (block || log).append(line);
    if (block) {
      if (level === "error" || level === "warning") block.classList.add(`has-${level}`);
      const result = raw.match(/^\s*=>\s*(.*)$/);
      if (result) {
        line.classList.add("log-block-result");
        const r = result[1];
        const kind = /^LỖI/.test(r) ? "error" : /^(Đã gán|Tạo HS|AI xử lý xong)/.test(r) ? "ok" : /^Chạy thử/.test(r) ? "dry"
          : /^Thư rác/.test(r) ? "spam" : /^(Điểm thấp|Không|Chuyển NV|Để NV)/.test(r) ? "manual" : "";
        if (kind) block.dataset.result = kind;
      }
    }
    const count = logPanel.querySelector(`[data-log-count="${level}"]`);
    if (count) count.textContent = String(Number(count.textContent || 0) + 1);
    // cộng dồn như bộ đếm theo mức (trước 11/11 đếm lại toàn bộ dòng sau MỖI dòng -> lượt dài như Mail AI chậm dần)
    const total = logPanel.querySelector("[data-log-line-count]");
    total.textContent = String(Number(total.textContent || 0) + 1);
    updateLogEmptyState();
    // Tick "Tự cuộn" = luôn bám dòng cuối; bỏ tick thì chỉ bám khi đang đứng ở cuối.
    if (logPanel.querySelector("[data-log-autoscroll]")?.checked || wasAtBottom) scrollLogToBottom();
    else logPanel.querySelector("[data-log-new-lines]").hidden = false;
    return line;
  };
  const processLiveMessage = (message) => {
    if (message.type === "log") {
      const line = appendLogLine({
        at: message.at || new Date().toISOString(),
        level: message.level || "info",
        text: message.text || message.line || "",
      });
      // Nhện chỉ làm màu: tha "kết quả" của dòng mới về đúng ô đếm theo mức của dòng (số đếm vẫn do code trên).
      const spiderKind = {success: "ok", warning: "chk", error: "err"}[line?.dataset.level];
      if (spiderKind) {
        mascots("result", line, logPanel.querySelector(`[data-log-count="${line.dataset.level}"]`)?.closest("span"), spiderKind);
      }
    }
    if (message.type === "result") {
      logPanel.querySelector("[data-log-run-state]").textContent = message.summary || "Đã nhận kết quả.";
    }
    if (message.type === "screenshot") {
      refreshRunFiles(selectedLogRun).catch((error) => toast(error.message || "Không tải được ảnh chụp.", true));
    }
    if (message.type === "status") {
      setRunStatus(message.status, message.error || "");
      if (["completed", "failed", "stopped"].includes(message.status)) {
        const errors = Number(logPanel.querySelector('[data-log-count="error"]')?.textContent || 0);
        mascots("finish", message.status === "completed" && !errors ? "ok" : message.status === "completed" ? "chk" : "err");
        refreshRunFiles(selectedLogRun).catch((error) => toast(error.message || "Không tải được file kết quả.", true));
      }
    }
  };
  const sameLogRecord = (snapshot, live) =>
    snapshot.level === live.level &&
    snapshot.text === (live.text || live.line || "") &&
    (!live.at || snapshot.at === live.at);
  const overlapCount = (snapshot, liveMessages) => {
    const liveLogs = liveMessages.filter((message) => message.type === "log");
    const maximum = Math.min(snapshot.length, liveLogs.length);
    for (let overlap = maximum; overlap > 0; overlap -= 1) {
      const snapshotTail = snapshot.slice(-overlap);
      const liveHead = liveLogs.slice(0, overlap);
      if (snapshotTail.every((line, index) => sameLogRecord(line, liveHead[index]))) return overlap;
    }
    return 0;
  };
  const refreshRunFiles = async (runId) => {
    if (!runId || String(runId) !== selectedLogRun) return;
    const response = await fetch(`/api/runs/${encodeURIComponent(runId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Không tải được thông tin lượt chạy.");
    const files = logPanel.querySelector("[data-run-files]");
    files.replaceChildren();
    data.files.forEach((file) => {
      const link = document.createElement("a");
      link.href = `/api/runs/${encodeURIComponent(runId)}/files/${encodeURIComponent(file.id)}`;
      link.textContent = `Tải ${file.name}`;
      link.className = "button-secondary";
      files.append(link);
    });
    const screenshotButton = logPanel.querySelector("[data-run-screenshot]");
    if (screenshotButton) {
      screenshotButton.hidden = !data.run.supports_screenshot;
      screenshotButton.title = data.run.supports_screenshot
        ? "Chụp ảnh màn hình trình duyệt của lượt này (vài giây sau)."
        : "Task này không chụp ảnh màn hình được.";
    }
    const shotResponse = await fetch(`/api/runs/${encodeURIComponent(runId)}/shots`);
    const shotData = await shotResponse.json();
    if (!shotResponse.ok) throw new Error(shotData.detail || "Không tải được ảnh chụp.");
    const gallery = logPanel.querySelector("[data-run-shots]");
    gallery.replaceChildren();
    shotData.shots.forEach((shot) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "run-shot-thumb";
      button.title = "Phóng to ảnh chụp màn hình";
      const image = document.createElement("img");
      image.src = `/api/runs/${encodeURIComponent(runId)}/shots/${encodeURIComponent(shot.id)}`;
      image.alt = `Ảnh chụp ${shot.name}`;
      button.append(image);
      button.addEventListener("click", () => {
        const dialog = logPanel.querySelector("[data-run-shot-dialog]");
        const fullImage = dialog.querySelector("[data-run-shot-image]");
        fullImage.src = image.src;
        fullImage.alt = image.alt;
        dialog.showModal();
      });
      gallery.append(button);
    });
  };
  const connectRunSocket = (runId) => new Promise((resolve, reject) => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${window.location.host}/ws?run_id=${encodeURIComponent(runId)}`);
    activeLogSocket = socket;
    const timeout = window.setTimeout(() => resolve(false), 5000);
    socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.type === "connected") {
        window.clearTimeout(timeout);
        resolve(true);
        return;
      }
      if (String(message.run_id) !== selectedLogRun) return;
      if (!logLoaded) bufferedLogMessages.push(message);
      else processLiveMessage(message);
    });
    socket.addEventListener("error", () => {
      window.clearTimeout(timeout);
      if (String(runId) === selectedLogRun) {
        logPanel.querySelector("[data-log-run-state]").textContent =
          "Kết nối trực tiếp bị gián đoạn; các dòng đã lưu vẫn hiển thị.";
      }
      reject(new Error("Kết nối trực tiếp bị gián đoạn."));
    });
    // Server khởi động lại / mất mạng làm đứt kết nối -> tự mở lại log (4403 = hết phiên đăng nhập: không thử lại)
    socket.addEventListener("close", (event) => {
      if (socket !== activeLogSocket || String(runId) !== selectedLogRun || event.code === 4403) return;
      if (!logLoaded || (runClock && runClock.endedAt)) return;
      logPanel.querySelector("[data-log-run-state]").textContent = "Mất kết nối máy chủ – tự kết nối lại sau 5 giây…";
      window.setTimeout(() => { if (String(runId) === selectedLogRun && socket === activeLogSocket) openRunLog(runId); }, 5000);
    });
  });
  const openRunLog = async (runId) => {
    if (!logPanel) return;
    selectedLogRun = String(runId);
    if (activeLogSocket) activeLogSocket.close();
    logLoaded = false;
    bufferedLogMessages = [];
    runClock = null;
    logTaskId = "";
    dutyPlanRow = null;
    logSupportsPause = false;
    syncLogActions("");
    logPanel.hidden = false;
    mascots("watch", logViewport());
    logPanel.querySelector("[data-log-run-id]").textContent = `#${runId}`;
    logPanel.querySelector("[data-log-run-state]").textContent = "Đang tải log…";
    const log = logPanel.querySelector("[data-run-log]");
    log.replaceChildren(logPanel.querySelector("[data-log-empty]"));
    logPanel.querySelector("[data-log-empty]").hidden = false;
    logPanel.querySelector("[data-log-line-count]").textContent = "0";
    logPanel.querySelectorAll("[data-log-count]").forEach((element) => { element.textContent = "0"; });
    logPanel.querySelector("[data-run-files]").replaceChildren();
    logPanel.querySelector("[data-run-shots]").replaceChildren();
    try {
      let socketReady = false;
      try {
        socketReady = await connectRunSocket(runId);
      } catch (socketError) {
        logPanel.querySelector("[data-log-run-state]").textContent = `${socketError.message} Đang tải log đã lưu…`;
      }
      const [logResponse, runResponse] = await Promise.all([
        fetch(`/api/runs/${encodeURIComponent(runId)}/log?tail=500`),
        fetch(`/api/runs/${encodeURIComponent(runId)}`),
      ]);
      const logData = await logResponse.json();
      const runData = await runResponse.json();
      if (!logResponse.ok) throw new Error(logData.detail || "Không tải được log.");
      if (!runResponse.ok) throw new Error(runData.detail || "Không tải được lượt chạy.");
      if (String(runId) !== selectedLogRun) return;
      logTaskId = runData.run.task_id || "";
      logSupportsPause = Boolean(runData.run.supports_pause);
      dutyPlanRow = null;
      logData.lines.forEach(appendLogLine);
      const start = runData.run.started_at || runData.run.created_at;
      const startDate = new Date(start);
      logPanel.querySelector("[data-log-start]").textContent = Number.isNaN(startDate.getTime())
        ? "—"
        : new Intl.DateTimeFormat("vi-VN", {
          hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Ho_Chi_Minh",
        }).format(startDate);
      runClock = {
        startedAt: Number.isNaN(startDate.getTime()) ? Date.now() : startDate.getTime(),
        pausedTotal: 0,
        pausedAt: runData.run.status === "paused" ? Date.now() : null,
        endedAt: ["completed", "failed", "stopped"].includes(runData.run.status)
          ? (Date.parse(runData.run.ended_at || "") || Date.now())
          : null,
        status: runData.run.status,
      };
      setRunStatus(runData.run.status, runData.run.error || "");
      if (runData.run.summary && !runData.run.error) {
        logPanel.querySelector("[data-log-run-state]").textContent = runData.run.summary;
      }
      await refreshRunFiles(runId);
      const overlap = overlapCount(logData.lines, bufferedLogMessages);
      let skippedBufferedLogs = 0;
      bufferedLogMessages.forEach((message) => {
        if (message.type === "log" && skippedBufferedLogs < overlap) {
          skippedBufferedLogs += 1;
          return;
        }
        processLiveMessage(message);
      });
      bufferedLogMessages = [];
      logLoaded = true;
      updateLogEmptyState();
      scrollLogToBottom();
      if (!socketReady) {
        logPanel.querySelector("[data-log-run-state]").textContent += " · Chưa kết nối được cập nhật trực tiếp.";
      }
    } catch (error) {
      // "Failed to fetch" = không tới được máy chủ (đang khởi động lại / mạng chập chờn) -> tự thử lại thay vì treo
      if (error instanceof TypeError && /fetch|network/i.test(error.message || "")) {
        logPanel.querySelector("[data-log-run-state]").textContent = "Chưa kết nối được máy chủ – tự thử lại sau 5 giây…";
        window.setTimeout(() => { if (String(runId) === selectedLogRun) openRunLog(runId); }, 5000);
        return;
      }
      logPanel.querySelector("[data-log-run-state]").textContent = error.message || "Không tải được log.";
      toast(error.message || "Không tải được log.", true);
    }
    logPanel.scrollIntoView({behavior: "smooth", block: "nearest"});
  };
  document.querySelectorAll("[data-view-run]").forEach((button) => {
    button.addEventListener("click", () => openRunLog(button.dataset.viewRun));
  });
  document.querySelectorAll("[data-copy-log]").forEach((button) => {
    button.addEventListener("click", async () => {
      const text = Array.from(logPanel.querySelectorAll(".log-line"))
        .map((line) => `${line.querySelector("time").textContent} ${line.lastElementChild.dataset.raw ?? line.lastElementChild.textContent}`)
        .join("\n");
      try {
        await navigator.clipboard.writeText(text);
        toast("Đã sao chép log.");
      } catch (error) {
        toast("Không sao chép được log trong trình duyệt này.", true);
      }
    });
  });
  document.querySelectorAll("[data-download-log]").forEach((button) => {
    button.addEventListener("click", () => {
      const text = Array.from(logPanel.querySelectorAll(".log-line"))
        .map((line) => `${line.querySelector("time").textContent} ${line.lastElementChild.dataset.raw ?? line.lastElementChild.textContent}`)
        .join("\r\n");
      const blob = new Blob([text], {type: "text/plain;charset=utf-8"});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `run-${selectedLogRun}-log.txt`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    });
    logPanel?.querySelector("[data-run-screenshot]")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      if (!selectedLogRun) return;
      button.disabled = true;
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(selectedLogRun)}/screenshot`, {
          method: "POST",
          headers: {"X-CSRF-Token": csrfToken},
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không yêu cầu được ảnh chụp.");
        toast(data.notice || "Đã yêu cầu chụp ảnh.", false, "info");
      } catch (error) {
        toast(error.message || "Không yêu cầu được ảnh chụp.", true);
      } finally {
        button.disabled = false;
      }
    });
    logPanel?.querySelector("[data-run-shot-close]")?.addEventListener("click", () => {
      logPanel.querySelector("[data-run-shot-dialog]")?.close();
    });
  });
  logPanel?.querySelector("[data-log-viewport]")?.addEventListener("scroll", (event) => {
    if (isLogAtBottom(event.currentTarget)) logPanel.querySelector("[data-log-new-lines]").hidden = true;
  });
  logPanel?.querySelector("[data-log-new-lines]")?.addEventListener("click", scrollLogToBottom);
  // Bấm tiêu đề khung (log 'Tự động cấu hình trực') để thu gọn / mở lại; bấm vào link trong dòng thì không
  logPanel?.querySelector("[data-run-log]")?.addEventListener("click", (event) => {
    const head = event.target.closest(".log-duty > .log-block-head");
    if (head && !event.target.closest("a")) head.parentElement.classList.toggle("is-collapsed");
  });
  logPanel?.querySelector("[data-log-autoscroll]")?.addEventListener("change", (event) => {
    if (event.currentTarget.checked) scrollLogToBottom();
  });
  logPanel?.querySelectorAll("[data-log-filter]").forEach((button) => {
    button.addEventListener("click", () => {
      const filter = button.dataset.logFilter;
      logPanel.querySelectorAll("[data-log-filter]").forEach((item) => {
        const active = item === button;
        item.classList.toggle("is-active", active);
        item.setAttribute("aria-pressed", String(active));
      });
      // Khung (vd 1 hồ sơ Mail AI) có dòng khớp lọc -> hiện CẢ khung để xem diễn biến; khung không khớp ẩn hẳn
      logPanel.querySelectorAll(".log-line").forEach((line) => {
        line.hidden = filter !== "all" && line.dataset.level !== filter
          && !line.closest(".log-block")?.classList.contains(`has-${filter}`);
      });
      logPanel.querySelectorAll(".log-block").forEach((block) => {
        block.hidden = filter !== "all" && !block.querySelector(".log-line:not([hidden])");
      });
    });
  });
  window.setInterval(updateRunLogElapsed, 1000);
  const selectedRun = new URLSearchParams(window.location.search).get("run");
  if (selectedRun && logPanel) openRunLog(selectedRun);

  const configEditor = document.querySelector("[data-config-editor]");
  if (configEditor) {
    const editorFields = configEditor.querySelector("[data-config-fields]");
    const scopeSelect = configEditor.querySelector("[data-config-scope]");
    const groupSelect = configEditor.querySelector("[data-config-group]");
    const groupWrap = configEditor.querySelector("[data-config-group-wrap]");
    const configForm = configEditor.querySelector("[data-config-form]");
    const csrf = configEditor.dataset.csrf;
    if (configEditor.dataset.configUi === "task7") {
      scopeSelect.value = "group";
      scopeSelect.closest("label")?.setAttribute("hidden", "");
      configEditor.querySelector(".config-personal-scope")?.setAttribute("hidden", "");
    }
    let configSchema = [];
    let configToken = 0;
    let removedKeys = new Set();
    // Chế độ đơn giản (mặc định): chỉ hiện các ô cấu hình, quản trị sửa ở phạm vi Nhóm (trang Cấu hình hệ thống: Hệ thống).
    // Chế độ nâng cao (quản trị bật): chọn phạm vi, nhãn nguồn, Bỏ ghi đè, Khóa cấp dưới.
    const ADVANCED_KEY = "ppc-web-config-advanced";
    const advancedBox = configEditor.querySelector("[data-config-advanced]");
    let advancedMode = false;
    try { advancedMode = window.localStorage.getItem(ADVANCED_KEY) === "1"; } catch { advancedMode = false; }
    if (advancedBox) advancedBox.checked = advancedMode;
    const defaultScope = configEditor.dataset.configTask === "_system" ? "system" : "group";
    if (configEditor.dataset.admin === "true" && scopeSelect && configEditor.dataset.configUi !== "task7") {
      scopeSelect.value = defaultScope;
    }
    const applyConfigMode = () => {
      configEditor.classList.toggle("is-simple", !advancedMode);
      if (!advancedMode && configEditor.dataset.admin === "true" && scopeSelect) scopeSelect.value = defaultScope;
      if (groupWrap) groupWrap.hidden = scopeSelect?.value === "system";
    };
    applyConfigMode();
    const dirtyBadge = configEditor.querySelector("[data-config-dirty]");
    const revertButton = configEditor.querySelector("[data-config-revert]");
    let configDirty = false;
    const setConfigDirty = (dirty) => {
      configDirty = dirty;
      if (dirtyBadge) dirtyBadge.hidden = !dirty;
      if (revertButton) revertButton.disabled = !dirty;
    };
    const currentScope = () => scopeSelect.value;
    const currentScopeId = () => currentScope() === "system"
      ? "0"
      : currentScope() === "user" ? configEditor.dataset.userId : groupSelect.value;
    const currentGroupId = () => groupSelect?.value || "";
    const endpoint = (tail = "") => {
      const base = `/api/config/${encodeURIComponent(currentScope())}/${encodeURIComponent(currentScopeId())}/${encodeURIComponent(configEditor.dataset.configTask)}`;
      const params = new URLSearchParams();
      if (currentGroupId()) params.set("group_id", currentGroupId());
      return `${base}${tail}${params.size ? `?${params}` : ""}`;
    };
    const element = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    // Chú thích ô cấu hình: dòng đầu = tóm tắt luôn hiện, phần sau (sau xuống dòng) bấm "chi tiết" mới hiện
    const configHelp = (text) => {
      const [summary, ...rest] = String(text).split("\n");
      const box = element("small", "config-field-help", summary);
      if (!rest.join("").trim()) return box;
      const more = element("span", "config-help-more");
      more.textContent = " " + rest.join(" ");
      more.hidden = true;
      const toggle = element("button", "config-help-toggle", "chi tiết");
      toggle.type = "button";
      toggle.addEventListener("click", () => {
        more.hidden = !more.hidden;
        toggle.textContent = more.hidden ? "chi tiết" : "thu gọn";
      });
      box.append(more, " ", toggle);
      return box;
    };
    const buildListEditor = (items, field, fieldState, onChange) => {
      const box = element("div", "config-list-editor");
      const toolbar = element("div", "config-list-toolbar");
      const search = document.createElement("input");
      search.type = "search";
      search.placeholder = "🔍 Tìm…";
      search.title = "Gõ một phần để lọc nhanh danh sách (không phân biệt hoa thường).";
      const counter = element("span", "config-list-count");
      const add = element("button", "button-secondary small-button", "＋ Thêm");
      add.type = "button";
      add.title = `Thêm 1 dòng ở cuối danh sách. Ví dụ: ${field.example || "TuanTT"}.`;
      add.disabled = Boolean(fieldState.locked);
      toolbar.append(search, counter, add);
      const list = element("ol", "config-list-rows");
      box.append(toolbar, list);
      const emit = () => onChange(items.map((item) => item.trim()).filter(Boolean));
      const draw = () => {
        list.replaceChildren();
        const query = search.value.trim().toLowerCase();
        const seen = new Map();
        items.forEach((item) => {
          const key = item.trim().toLowerCase();
          if (key) seen.set(key, (seen.get(key) || 0) + 1);
        });
        let shown = 0;
        items.forEach((item, index) => {
          if (query && !item.toLowerCase().includes(query)) return;
          shown += 1;
          const row = element("li", "config-list-row");
          const text = document.createElement("input");
          text.value = item;
          text.disabled = Boolean(fieldState.locked);
          text.title = field.help || field.label;
          text.classList.toggle("is-invalid", seen.get(item.trim().toLowerCase()) > 1);
          text.addEventListener("input", () => { items[index] = text.value; emit(); });
          text.addEventListener("change", draw);
          const remove = element("button", "icon-button config-list-remove", "✖");
          remove.type = "button";
          remove.title = `Xóa “${item || "dòng trống"}” khỏi danh sách (nhớ bấm Lưu).`;
          remove.disabled = Boolean(fieldState.locked);
          remove.addEventListener("click", () => { items.splice(index, 1); emit(); draw(); });
          row.append(text, remove);
          list.append(row);
        });
        const duplicates = Array.from(seen.values()).some((count) => count > 1);
        counter.textContent = `${items.filter((item) => item.trim()).length} mục${query ? ` · đang hiện ${shown}` : ""}${duplicates ? " · ⚠ có mục trùng" : ""}`;
        if (!items.length) list.append(element("li", "config-list-empty", "Danh sách trống – bấm “＋ Thêm”."));
      };
      add.addEventListener("click", () => {
        search.value = "";
        items.push("");
        draw();
        list.querySelector(".config-list-row:last-child input")?.focus();
      });
      search.addEventListener("input", draw);
      draw();
      return box;
    };
    const createConfigControl = (field, value, fieldState) => {
      const holder = element("div", "config-field-control");
      let input;
      if (field.type === "bool") {
        input = document.createElement("input");
        input.type = "checkbox";
        input.checked = Boolean(value);
        input.className = "config-bool-input";
      } else if (field.type === "select") {
        input = document.createElement("select");
        (field.options || []).forEach((optionValue) => {
          const option = document.createElement("option");
          option.value = optionValue;
          option.textContent = optionValue;
          input.append(option);
        });
        input.value = value ?? "";
      } else if (field.type === "list") {
        // Danh sách (vd danh sách acc): bảng thêm / sửa / ✖ xóa như hộp "Sửa danh sách acc" của tool desktop
        input = document.createElement("textarea");
        input.hidden = true;
        const items = Array.isArray(value) ? value.map((item) => String(item)) : [];
        input.value = items.join("\n");
        holder.append(buildListEditor(items, field, fieldState, (next) => {
          input.value = next.join("\n");
          input.dataset.dirty = "true";
          input.dispatchEvent(new Event("change", {bubbles: true}));
        }));
      } else if (field.type === "json") {
        input = document.createElement("textarea");
        input.rows = 8;
        input.value = JSON.stringify(value ?? {}, null, 2);
        input.spellcheck = false;
        input.className = "config-json-input";
        input.placeholder = "Nhập JSON hợp lệ";
        // Ô JSON có bộ sửa trực quan riêng (vd Nhãn / ICD liên kết của task Xử lý mail AI – mail_ai_config_editor.js)
        const visualEditor = window.ppcConfigEditors?.[field.key];
        if (visualEditor) {
          input.hidden = true;
          holder.append(visualEditor(value ?? {}, (next) => {
            input.value = JSON.stringify(next, null, 2);
            input.dataset.dirty = "true";
            input.dispatchEvent(new Event("change", {bubbles: true}));
          }, {disabled: Boolean(fieldState.locked)}));
        }
      } else if (field.type === "secret") {
        const state = element("span", "config-secret-state",
          fieldState.secret?.label || fieldState.secret?.effective_label || "Chưa đặt bí mật");
        state.dataset.helpKey = "config.secret";
        const inputLabel = element("label", "config-secret-entry");
        input = document.createElement("input");
        if (field.options?.length) {
          // Bí mật dạng file (vd chứng thư .p12): đọc file thành base64 ngay khi chọn, gửi như 1 bí mật thường
          input.type = "file";
          input.accept = field.options.join(",");
          input.title = `Chọn file ${field.options.join(" / ")} – lưu mã hóa, không ai tải lại được.`;
          input.addEventListener("change", () => {
            const file = input.files?.[0];
            input.dataset.fileValue = "";
            if (!file) return;
            if (file.size > 40 * 1024) {
              toast(`File ${file.name} quá lớn (tối đa 40 KB).`, true);
              input.value = "";
              return;
            }
            const reader = new FileReader();
            reader.onload = () => {
              input.dataset.fileValue = String(reader.result || "").split(",", 2)[1] || "";
              input.dataset.dirty = "true";     // ô file đã báo "change" lên trình sửa -> nút Lưu sáng
            };
            reader.readAsDataURL(file);
          });
        } else {
          input.type = "password";
          input.autocomplete = "new-password";
          input.placeholder = "Nhập giá trị mới";
          input.title = "Bí mật được mã hóa và không bao giờ hiển thị lại.";
        }
        input.dataset.helpKey = "config.secret";
        if (fieldState.secret?.set) input.hidden = true;
        inputLabel.append(input);
        holder.append(state, inputLabel);
        if (fieldState.secret?.set) {
          const change = element("button", "button-secondary", "Đổi");
          change.type = "button";
          change.dataset.helpKey = "config.secret";
          change.title = "Nhập giá trị mới để thay bí mật hiện tại; giá trị cũ không được hiển thị.";
          change.disabled = Boolean(fieldState.locked);
          change.addEventListener("click", () => {
            input.hidden = false;
            input.focus();
            change.hidden = true;
          });
          holder.append(change);
        }
        if (fieldState.secret?.set) {
          const remove = element("button", "button-secondary", "Xóa");
          remove.type = "button";
          remove.dataset.helpKey = "config.secret";
          remove.title = "Xóa bí mật ở phạm vi này để dùng cấp trên";
          remove.disabled = Boolean(fieldState.locked);
          remove.addEventListener("click", () => {
            removedKeys.add(field.key);
            holder.dataset.remove = "true";
            remove.classList.add("is-selected");
          });
          holder.append(remove);
        }
      } else {
        input = document.createElement("input");
        input.type = field.type === "number" ? "number" : "text";
        if (field.type === "number") input.min = "0";
        input.value = value ?? "";
      }
      input.dataset.configKey = field.key;
      input.dataset.configType = field.type;
      input.dataset.dirty = "false";
      if (field.type !== "secret") input.title = field.help || field.label;
      input.addEventListener("input", () => { input.dataset.dirty = "true"; });
      input.addEventListener("change", () => { input.dataset.dirty = "true"; });
      if (fieldState.locked) input.disabled = true;
      holder.append(input);
      return holder;
    };
    const customField = (field, value, data, input, type, options = {}) => {
      const wrapper = element("div", `config-field${field.locked ? " is-locked" : ""}`);
      const heading = element("div", "config-field-heading");
      const label = element("label", "", options.label || field.label);
      if (input.type !== "hidden") {
        input.id = `ppc-config-${field.key}-${Math.random().toString(36).slice(2, 8)}`;
        label.htmlFor = input.id;
      }
      heading.append(label);
      const source = element("span", "config-source-badge", options.source || data.sources?.[field.key] || "Mặc định");
      source.dataset.helpKey = "config.source";
      heading.append(source);
      if (field.locked) {
        const lock = element("span", "config-lock-badge", `🔒 Khóa bởi ${field.locked_by}`);
        lock.dataset.helpKey = "config.locked";
        wrapper.classList.add("is-locked");
        heading.append(lock);
      }
      wrapper.append(heading, input);
      if (field.help) wrapper.append(configHelp(field.help));
      input.dataset.configKey = field.key;
      input.dataset.configType = type;
      input.dataset.dirty = "false";
      input.dataset.ppcTitle = options.tooltip || field.help || field.label;
      input.disabled = Boolean(field.locked);
      input.addEventListener("input", () => { input.dataset.dirty = "true"; });
      input.addEventListener("change", () => { input.dataset.dirty = "true"; });
      const actions = element("div", "config-field-actions");
      if (field.has_override) {
        const reset = element("button", "button-secondary", "Bỏ ghi đè");
        reset.type = "button";
        reset.dataset.configReset = "true";
        reset.dataset.ppcTitle = "Xóa giá trị riêng ở tầng này để dùng lại giá trị của tầng trên.";
        reset.disabled = Boolean(field.locked);
        reset.addEventListener("click", () => saveConfig({
          values: {}, secrets: {}, remove_keys: [field.key],
          ...(configEditor.dataset.admin === "true" && currentScope() !== "user"
            ? {locked_keys: Array.from(configEditor.querySelectorAll("[data-lock-key]:checked")).map((item) => item.dataset.lockKey)}
            : {}),
        }).catch((error) => toast(error.message || "Không bỏ được ghi đè.", true)));
        actions.append(reset);
      }
      if (configEditor.dataset.admin === "true") {
        const label = element("label", "config-lock-control");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.dataset.lockKey = field.key;
        checkbox.dataset.helpKey = "config.lock";
        checkbox.checked = Boolean(field.locked_here);
        checkbox.disabled = currentScope() === "user";
        label.append(checkbox, document.createTextNode(" Khóa cấp dưới"));
        actions.append(label);
      }
      wrapper.append(actions);
      return wrapper;
    };
    const jsonControl = (field, value, data, label, tooltip, source) => {
      const input = document.createElement("textarea");
      input.hidden = true;
      input.value = JSON.stringify(value ?? {}, null, 2);
      return {input, wrapper: customField(field, value, data, input, "json", {label, tooltip, source})};
    };
    const task7Profiles = (value) => Array.isArray(value)
      ? value.filter((profile) => profile && typeof profile === "object" && ["", "task7", null, undefined].includes(profile.task))
      : [];
    const renderAdvancedJson = (fields) => {
      if (configEditor.dataset.admin !== "true") return null;
      const details = element("details", "config-advanced-json");
      details.append(element("summary", "", "Nâng cao: xem / sửa JSON"));
      details.append(element("p", "muted", "Chỉ quản trị. JSON được kiểm tra trước khi lưu; ưu tiên dùng biểu mẫu phía trên."));
      fields.forEach(({key, label, input}) => {
        const block = element("label", "config-advanced-json-field", label);
        const editor = document.createElement("textarea");
        editor.rows = 8;
        editor.spellcheck = false;
        editor.value = input.value;
        editor.dataset.advancedKey = key;
        editor.dataset.advancedDirty = "false";
        block.append(editor);
        details.append(block);
      });
      return details;
    };
    const renderWork59Config = (data) => {
      const fields = Object.fromEntries(data.fields.map((field) => [field.key, field]));
      const valueFor = (key) => {
        const field = fields[key];
        return field.has_override ? field.value : (data.effective?.[key] ?? field.default);
      };
      let accounts = Array.isArray(valueFor("work59_all_accs")) ? valueFor("work59_all_accs").map(String) : [];
      let workConfig = valueFor("work59_config");
      if (!workConfig || typeof workConfig !== "object" || Array.isArray(workConfig)) workConfig = {};
      workConfig = {
        source_users: Array.isArray(workConfig.source_users) ? [...workConfig.source_users] : [],
        target_users: Array.isArray(workConfig.target_users) ? [...workConfig.target_users] : [],
        interval_seconds: Number(workConfig.interval_seconds || 60),
      };
      const hiddenAccounts = jsonControl(fields.work59_all_accs, accounts, data, "Danh sách tài khoản Work 59");
      const hiddenConfig = jsonControl(fields.work59_config, workConfig, data, "Cấu hình phân chia Work 59");
      const content = element("div", "custom-config-stack");
      // Giống hộp "⚙ Cấu hình phân công Work 59" của desktop: 1. Nguồn · 2. Đích · nút "✏ Sửa danh sách acc" (thu gọn)
      const accountCard = element("details", "config-field-card work59-account-card");
      const accountSummary = element("summary", "", `✏ Sửa danh sách acc (${accounts.length} acc)`);
      accountSummary.title = "Danh sách acc hiện trong 2 ô Nguồn / Đích phía trên (dùng chung Work 59 và Bàn giao Work 59 của Báo cáo ngày). Bấm để mở, thêm / sửa / xóa acc.";
      accountCard.append(accountSummary);
      accountCard.append(element("p", "config-field-help", "Thêm tài khoản CCS, sửa tên hoặc xóa. Tên tài khoản không dấu, không có khoảng trắng, không trùng. Ví dụ: AnhLVb."));
      const search = document.createElement("input");
      search.type = "search";
      search.placeholder = "Tìm tài khoản…";
      search.dataset.ppcTitle = "Lọc nhanh danh sách tài khoản Work 59.";
      accountCard.append(search);
      const accountTable = element("div", "table-wrap");
      const table = element("table", "custom-config-table");
      table.innerHTML = "<thead><tr><th>Tài khoản CCS</th><th></th></tr></thead>";
      const body = document.createElement("tbody");
      table.append(body);
      accountTable.append(table);
      accountCard.append(accountTable);
      const addAccount = element("button", "button-secondary", "＋ Thêm tài khoản");
      addAccount.type = "button";
      addAccount.dataset.ppcTitle = "Thêm một tài khoản CCS vào danh sách dùng cho Work 59.";
      accountCard.append(addAccount);
      accountCard.append(hiddenAccounts.wrapper);

      const distributionCard = element("section", "config-field-card");
      distributionCard.append(element("h3", "", "Phân công Work 59"));
      distributionCard.append(element("p", "config-field-help", "Tool mở nhận việc cho các acc Nguồn, rồi chia đều hồ sơ Work 59 cho các acc Đích. " +
        "Một acc chỉ được ở 1 bên (không chuyển việc cho chính acc nguồn). Ví dụ: Nguồn = acc trực tối, Đích = các NV ca ngày."));
      const emptyWarning = element("p", "notice error work59-empty-warning", "Cần chọn ít nhất một tài khoản ở cả hai bên.");
      emptyWarning.hidden = true;
      const columns = element("div", "work59-distribution-columns");
      const makeAccountPicker = (key, title) => {
        const panel = element("section", "work59-picker");
        panel.append(element("h4", "", title));
        const count = element("p", "muted", "Đã chọn 0");
        count.dataset.pickerCount = key;
        panel.append(count);
        const filter = document.createElement("input");
        filter.type = "search";
        filter.placeholder = key === "source_users" ? "🔍 Tìm acc nguồn…" : "🔍 Tìm acc đích…";
        filter.dataset.ppcTitle = "Gõ một phần acc để lọc nhanh danh sách tick bên dưới. Ví dụ: AnhLVb.";
        panel.append(filter);
        const tools = element("div", "selection-toolbar");
        const all = element("button", "button-secondary small-button", "Chọn tất cả");
        all.type = "button";
        all.dataset.ppcTitle = `Chọn toàn bộ tài khoản hiện có cho nhóm ${key === "source_users" ? "mở nhận việc" : "nhận hồ sơ"}. Tài khoản đã chọn ở bên kia sẽ được bỏ qua.`;
        const none = element("button", "button-secondary small-button", "Bỏ chọn");
        none.type = "button";
        none.dataset.ppcTitle = `Bỏ chọn toàn bộ tài khoản ở danh sách ${key === "source_users" ? "mở nhận việc" : "nhận hồ sơ"}.`;
        tools.append(all, none);
        panel.append(tools);
        const list = element("div", "work59-account-checklist");
        panel.append(list);
        return {panel, list, count, all, none, key, filter};
      };
      const sourcePicker = makeAccountPicker("source_users", "1. Acc MỞ NHẬN VIỆC (Nguồn)");
      const targetPicker = makeAccountPicker("target_users", "2. Acc NHẬN VIỆC CHUYỂN ĐẾN (Đích)");
      columns.append(sourcePicker.panel, targetPicker.panel);
      const intervalField = fields.work59_config;
      const interval = document.createElement("input");
      interval.type = "number";
      interval.min = "10";
      interval.max = "3600";
      interval.step = "1";
      interval.value = String(workConfig.interval_seconds);
      interval.dataset.ppcTitle = "Bao lâu quét hàng đợi Work 59 một lần (giây, từ 10 đến 3600; mặc định 60). Đổi khi đang chạy vẫn có tác dụng từ vòng quét kế tiếp. Ví dụ: 90.";
      // Thứ tự từ trên xuống: Chu kỳ quét → 1. Nguồn / 2. Đích → Sửa danh sách acc
      distributionCard.append(customField(
        intervalField, workConfig, data, interval, "number",
        {label: "Quét hàng đợi mỗi (giây)", tooltip: interval.dataset.ppcTitle},
      ));
      distributionCard.append(columns, emptyWarning);
      content.append(distributionCard, accountCard, hiddenConfig.wrapper);

      const advanced = renderAdvancedJson([
        {key: "work59_all_accs", label: "work59_all_accs", input: hiddenAccounts.input},
        {key: "work59_config", label: "work59_config", input: hiddenConfig.input},
      ]);
      if (advanced) content.append(advanced);
      const syncHidden = () => {
        hiddenAccounts.input.value = JSON.stringify(accounts, null, 2);
        hiddenConfig.input.value = JSON.stringify(workConfig, null, 2);
        hiddenAccounts.input.dataset.dirty = "true";
        hiddenConfig.input.dataset.dirty = "true";
        advanced?.querySelector('[data-advanced-key="work59_all_accs"]')?.setAttribute("data-advanced-dirty", "false");
        advanced?.querySelector('[data-advanced-key="work59_config"]')?.setAttribute("data-advanced-dirty", "false");
        const advancedAccountsEditor = advanced?.querySelector('[data-advanced-key="work59_all_accs"]');
        const advancedConfigEditor = advanced?.querySelector('[data-advanced-key="work59_config"]');
        if (advancedAccountsEditor) advancedAccountsEditor.value = hiddenAccounts.input.value;
        if (advancedConfigEditor) advancedConfigEditor.value = hiddenConfig.input.value;
      };
      const drawAccounts = () => {
        body.replaceChildren();
        accounts.forEach((account, index) => {
          const row = document.createElement("tr");
          if (search.value && !account.toLocaleLowerCase().includes(search.value.toLocaleLowerCase())) row.hidden = true;
          const cell = document.createElement("td");
          const input = document.createElement("input");
          input.type = "text";
          input.value = account;
          input.autocomplete = "off";
          input.dataset.ppcTitle = "Sửa tên tài khoản CCS. Chỉ dùng chữ không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới.";
          input.disabled = Boolean(fields.work59_all_accs.locked);
          input.addEventListener("input", () => {
            const previous = accounts[index];
            accounts[index] = input.value.trim();
            if (previous !== accounts[index]) {
              workConfig.source_users = workConfig.source_users.map((item) => item === previous ? accounts[index] : item);
              workConfig.target_users = workConfig.target_users.map((item) => item === previous ? accounts[index] : item);
            }
            syncHidden();
            drawPickers();
          });
          cell.append(input);
          row.append(cell);
          const actions = document.createElement("td");
          const remove = element("button", "button-secondary small-button", "Xóa");
          remove.type = "button";
          remove.dataset.ppcTitle = `Xóa ${account} khỏi danh sách và hai danh sách phân chia.`;
          remove.disabled = Boolean(fields.work59_all_accs.locked);
          remove.addEventListener("click", () => {
            accounts.splice(index, 1);
            workConfig.source_users = workConfig.source_users.filter((item) => item !== account);
            workConfig.target_users = workConfig.target_users.filter((item) => item !== account);
            syncHidden();
            drawAccounts();
            drawPickers();
          });
          actions.append(remove);
          row.append(actions);
          body.append(row);
        });
      };
      const drawPickers = () => {
        accountSummary.textContent = `✏ Sửa danh sách acc (${accounts.filter(Boolean).length} acc)`;
        [sourcePicker, targetPicker].forEach((picker) => {
          const selected = new Set(workConfig[picker.key]);
          picker.list.replaceChildren();
          const query = picker.filter.value.trim().toLocaleLowerCase();
          accounts.forEach((account) => {
            if (!account || (query && !account.toLocaleLowerCase().includes(query))) return;
            const label = element("label", "check-label");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.checked = selected.has(account);
            checkbox.disabled = Boolean(fields.work59_config.locked);
            checkbox.dataset.ppcTitle = `${picker.key === "source_users" ? "Mở nhận việc cho" : "Chia việc cho"} ${account}. Một tài khoản không được chọn ở cả hai bên.`;
            checkbox.addEventListener("change", () => {
              const oppositeKey = picker.key === "source_users" ? "target_users" : "source_users";
              if (checkbox.checked && workConfig[oppositeKey].includes(account)) {
                workConfig[oppositeKey] = workConfig[oppositeKey].filter((item) => item !== account);
              }
              workConfig[picker.key] = checkbox.checked
                ? [...new Set([...workConfig[picker.key], account])]
                : workConfig[picker.key].filter((item) => item !== account);
              syncHidden();
              drawPickers();
            });
            label.append(checkbox, document.createTextNode(account));
            picker.list.append(label);
          });
          picker.count.textContent = `Đã chọn ${selected.size}`;
        });
        emptyWarning.hidden = Boolean(workConfig.source_users.length && workConfig.target_users.length);
      };
      [sourcePicker, targetPicker].forEach((picker) => picker.filter.addEventListener("input", drawPickers));
      sourcePicker.all.addEventListener("click", () => {
        workConfig.source_users = accounts.filter((account) => !workConfig.target_users.includes(account));
        syncHidden();
        drawPickers();
      });
      sourcePicker.none.addEventListener("click", () => { workConfig.source_users = []; syncHidden(); drawPickers(); });
      targetPicker.all.addEventListener("click", () => {
        workConfig.target_users = accounts.filter((account) => !workConfig.source_users.includes(account));
        syncHidden();
        drawPickers();
      });
      targetPicker.none.addEventListener("click", () => { workConfig.target_users = []; syncHidden(); drawPickers(); });
      addAccount.disabled = Boolean(fields.work59_all_accs.locked);
      addAccount.addEventListener("click", () => {
        accounts.push("");
        drawAccounts();
        drawPickers();
        body.lastElementChild?.querySelector("input")?.focus();
      });
      search.addEventListener("input", drawAccounts);
      interval.addEventListener("input", () => {
        workConfig.interval_seconds = Number(interval.value);
        syncHidden();
      });
      advanced?.querySelectorAll("[data-advanced-key]").forEach((editor) => {
        editor.addEventListener("input", () => {
          editor.dataset.advancedDirty = "true";
          const input = editor.dataset.advancedKey === "work59_all_accs" ? hiddenAccounts.input : hiddenConfig.input;
          input.value = editor.value;
          input.dataset.dirty = "true";
        });
      });
      editorFields.append(content);
      drawAccounts();
      drawPickers();
      configEditor._validateCustomConfig = () => {
        const advancedAccounts = advanced?.querySelector('[data-advanced-key="work59_all_accs"]');
        if (advancedAccounts?.dataset.advancedDirty === "true") {
          try {
            accounts = JSON.parse(advancedAccounts.value);
          } catch {
            throw new Error("work59_all_accs chưa phải JSON hợp lệ.");
          }
          if (!Array.isArray(accounts) || accounts.some((account) => typeof account !== "string")) {
            throw new Error("work59_all_accs phải là danh sách tài khoản dạng chữ.");
          }
          hiddenAccounts.input.value = JSON.stringify(accounts, null, 2);
          hiddenAccounts.input.dataset.dirty = "true";
        }
        const advancedConfig = advanced?.querySelector('[data-advanced-key="work59_config"]');
        if (advancedConfig?.dataset.advancedDirty === "true") {
          try {
            workConfig = JSON.parse(advancedConfig.value);
          } catch {
            throw new Error("work59_config chưa phải JSON hợp lệ.");
          }
          if (!workConfig || typeof workConfig !== "object" || Array.isArray(workConfig)) {
            throw new Error("work59_config phải là object JSON.");
          }
          hiddenConfig.input.value = JSON.stringify(workConfig, null, 2);
          hiddenConfig.input.dataset.dirty = "true";
        }
        if (accounts.some((account) => !/^[A-Za-z0-9_.-]+$/.test(account))) {
          throw new Error("Tài khoản CCS không hợp lệ. Chỉ dùng chữ không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới.");
        }
        if (new Set(accounts.map((account) => account.toLocaleLowerCase())).size !== accounts.length) {
          throw new Error("Danh sách tài khoản Work 59 bị trùng.");
        }
        if (!Number.isInteger(workConfig.interval_seconds) || workConfig.interval_seconds < 10 || workConfig.interval_seconds > 3600) {
          throw new Error("Chu kỳ quét phải từ 10 đến 3600 giây.");
        }
        if (!workConfig.source_users.length || !workConfig.target_users.length) {
          throw new Error("Cần chọn ít nhất một tài khoản ở cả danh sách mở nhận việc và danh sách chia việc.");
        }
        if ([...workConfig.source_users, ...workConfig.target_users].some((account) => !accounts.includes(account))) {
          throw new Error("Danh sách phân chia còn tài khoản không có trong Danh sách tài khoản Work 59.");
        }
        if (workConfig.source_users.some((account) => workConfig.target_users.includes(account))) {
          throw new Error("Một tài khoản không thể cùng là nguồn và đích.");
        }
      };
    };
    const renderTask7Config = (data) => {
      const fields = Object.fromEntries(data.fields.map((field) => [field.key, field]));
      const profileField = fields.cau_hinh_cham_profiles;
      const activeField = fields.cau_hinh_cham_active_id;
      const modelField = fields.ai_model;
      let profiles = Array.isArray(profileField.value) ? structuredClone(profileField.value) : [];
      const visibleProfiles = task7Profiles(profiles);
      let activeId = String(activeField.value || "");
      if (!visibleProfiles.some((profile) => String(profile.id) === activeId)) {
        activeId = String(visibleProfiles[0]?.id || "");
      }
      const hiddenProfiles = jsonControl(
        profileField, profiles, data, "Kho cấu hình chấm Task 7", "",
        profileField.has_override ? "Nhóm" : "Mặc định",
      );
      const hiddenActive = document.createElement("input");
      hiddenActive.type = "hidden";
      hiddenActive.value = activeId;
      const panel = element("div", "custom-config-stack task7-config");
      const profileCard = element("section", "config-field-card");
      profileCard.append(element("h3", "", "Cấu hình chấm của nhóm"));
      profileCard.append(element("p", "config-field-help", "Chọn một hồ sơ Task 7 để chỉnh danh sách nhân viên và nguồn log. Lịch sử phiên bản cấu hình chung vẫn được lưu mỗi lần bấm Lưu."));
      const chooseRow = element("div", "task7-profile-toolbar");
      const profileSelect = document.createElement("select");
      profileSelect.dataset.ppcTitle = "Chọn hồ sơ chấm Task 7 của nhóm để xem hoặc sửa nhân viên và nguồn log.";
      profileSelect.disabled = Boolean(profileField.locked);
      visibleProfiles.forEach((profile) => {
        profileSelect.add(new Option(
          `${profile.ten || profile.id} · v${Number(profile.phien_ban || 0)}`,
          profile.id,
          false,
          profile.id === activeId,
        ));
      });
      if (!visibleProfiles.length) profileSelect.add(new Option("Nhóm chưa có hồ sơ Task 7", ""));
      chooseRow.append(profileSelect);
      const setDefault = element("button", "button-secondary", "Đặt làm mặc định của nhóm");
      setDefault.type = "button";
      setDefault.dataset.ppcTitle = "Lưu hồ sơ đang chọn làm mặc định cho các lượt Task 7 mới của nhóm.";
      setDefault.disabled = Boolean(activeField.locked) || !visibleProfiles.length;
      chooseRow.append(setDefault);
      profileCard.append(chooseRow);
      const profileContent = element("div", "task7-profile-content");
      profileCard.append(profileContent);
      profileCard.append(hiddenProfiles.wrapper);
      const activeWrapper = customField(activeField, activeId, data, hiddenActive, "text", {
        label: activeField.label,
        tooltip: "Mã hồ sơ được chọn sẵn cho Task 7 trong nhóm.",
        source: activeField.has_override ? "Nhóm" : "Mặc định",
      });
      activeWrapper.hidden = true;
      profileCard.append(activeWrapper);
      panel.append(profileCard);

      const modelSelect = document.createElement("select");
      (modelField.options || []).forEach((model) => {
        modelSelect.add(new Option(model || "Chưa có model trong Cấu hình hệ thống", model));
      });
      const configuredModel = modelField.has_override
        ? modelField.value
        : data.effective?.[modelField.key];
      const modelValue = (modelField.options || []).includes(configuredModel)
        ? configuredModel
        : (modelField.default ?? "");
      modelSelect.value = modelValue ?? "";
      const modelCard = element("section", "config-field-card");
      modelCard.append(element("h3", "", "Mô hình AI"));
      modelCard.append(customField(modelField, modelValue, data, modelSelect, "select", {
        label: "Mô hình AI (ai_model)",
        tooltip: "Chọn một model đã được khai báo trong Cấu hình hệ thống. Nếu danh sách trống, quản trị cần cấu hình model trước.",
      }));
      panel.append(modelCard);

      const advanced = renderAdvancedJson([
        {key: "cau_hinh_cham_profiles", label: "cau_hinh_cham_profiles (chỉ hồ sơ Task 7 được cập nhật)", input: hiddenProfiles.input},
      ]);
      if (advanced) panel.append(advanced);
      const writeProfiles = () => {
        hiddenProfiles.input.value = JSON.stringify(profiles, null, 2);
        hiddenProfiles.input.dataset.dirty = "true";
      };
      const showProfile = () => {
        activeId = profileSelect.value;
        profileContent.replaceChildren();
        const profile = visibleProfiles.find((item) => String(item.id) === activeId);
        if (!profile) {
          profileContent.append(element("p", "empty-state", "Chưa có cấu hình chấm Task 7 trong kho của nhóm. Hãy nhập cấu hình desktop ở trang Quản trị."));
          return;
        }
        const editable = !profileField.locked;
        const staffSection = element("section", "task7-subsection");
        staffSection.append(element("h4", "", "Nhân viên và chỉ tiêu"));
        const staffTable = element("div", "table-wrap");
        const table = element("table", "custom-config-table task7-staff-table");
        table.innerHTML = "<thead><tr><th>Acc</th><th>Máy lẻ</th><th>Bật</th><th>Số log cần chấm</th><th>SĐT ưu tiên</th><th></th></tr></thead>";
        const body = document.createElement("tbody");
        table.append(body);
        staffTable.append(table);
        staffSection.append(staffTable);
        const staffRows = Array.isArray(profile.nhan_vien) ? profile.nhan_vien : [];
        const updateStaff = () => {
          profile.nhan_vien = staffRows;
          writeProfiles();
        };
        const staffInput = (value, type, title, onChange) => {
          const input = document.createElement("input");
          input.type = type;
          input.value = value ?? "";
          input.dataset.ppcTitle = title;
          input.disabled = !editable;
          input.addEventListener("input", () => onChange(input.value));
          input.addEventListener("change", () => onChange(input.value));
          return input;
        };
        staffRows.forEach((staff, index) => {
          const row = document.createElement("tr");
          const columns = [
            ["acc", "text", "Tài khoản CCS của nhân viên."],
            ["ext", "text", "Máy lẻ CCS gắn với nhân viên."],
          ];
          columns.forEach(([key, type, tooltip]) => {
            const cell = document.createElement("td");
            cell.append(staffInput(staff[key], type, tooltip, (value) => {
              staff[key] = value.trim();
              updateStaff();
            }));
            row.append(cell);
          });
          const enabled = document.createElement("td");
          const enabledInput = document.createElement("input");
          enabledInput.type = "checkbox";
          enabledInput.checked = staff.bat !== false;
          enabledInput.disabled = !editable;
          enabledInput.dataset.ppcTitle = "Bật hoặc tắt nhân viên này trong lượt rà soát.";
          enabledInput.addEventListener("change", () => { staff.bat = enabledInput.checked; updateStaff(); });
          enabled.append(enabledInput);
          row.append(enabled);
          const count = document.createElement("td");
          count.append(staffInput(staff.so_log || 1, "number", "Số cuộc gọi cần lấy mẫu cho nhân viên này (tối thiểu 1).", (value) => {
            staff.so_log = Number(value);
            updateStaff();
          }));
          row.append(count);
          const phone = document.createElement("td");
          phone.append(staffInput(staff.sdt || "", "tel", "Số điện thoại ưu tiên nếu hồ sơ cuộc gọi có nhiều số.", (value) => {
            staff.sdt = value.trim();
            updateStaff();
          }));
          row.append(phone);
          const actions = document.createElement("td");
          const remove = element("button", "button-secondary small-button", "Xóa");
          remove.type = "button";
          remove.disabled = !editable;
          remove.dataset.ppcTitle = `Xóa ${staff.acc || "nhân viên này"} khỏi hồ sơ Task 7.`;
          remove.addEventListener("click", () => {
            staffRows.splice(index, 1);
            updateStaff();
            showProfile();
          });
          actions.append(remove);
          row.append(actions);
          body.append(row);
        });
        const addStaff = element("button", "button-secondary small-button", "＋ Thêm nhân viên");
        addStaff.type = "button";
        addStaff.disabled = !editable;
        addStaff.dataset.ppcTitle = "Thêm một nhân viên vào hồ sơ chấm Task 7.";
        addStaff.addEventListener("click", () => {
          staffRows.push({acc: "", ext: "", bat: true, so_log: 1, sdt: ""});
          updateStaff();
          showProfile();
        });
        staffSection.append(addStaff);
        profileContent.append(staffSection);

        const source = profile.nguon && typeof profile.nguon === "object" ? profile.nguon : {};
        const sourceSection = element("section", "task7-subsection");
        sourceSection.append(element("h4", "", "Nguồn log"));
        const sourceGrid = element("div", "task7-source-grid");
        const numberField = (label, key, min, max, tip) => {
          const fieldLabel = element("label", "", label);
          const input = document.createElement("input");
          input.type = "number";
          input.min = String(min);
          input.max = String(max);
          input.value = String(source[key] ?? "");
          input.disabled = !editable;
          input.dataset.ppcTitle = tip;
          input.addEventListener("input", () => {
            source[key] = Number(input.value);
            profile.nguon = source;
            writeProfiles();
          });
          fieldLabel.append(input);
          sourceGrid.append(fieldLabel);
        };
        numberField("Dung lượng tối thiểu (KB)", "min_kb", 0, 100000, "Bỏ qua file ghi âm nhỏ hơn dung lượng tối thiểu.");
        numberField("Dung lượng tối đa (KB)", "max_kb", 0, 100000, "Bỏ qua file ghi âm lớn hơn dung lượng tối đa.");
        const shiftLabel = element("label", "", "Ca làm việc");
        const shift = document.createElement("select");
        [
          ["", "Cả ngày / không giới hạn"],
          ["Cả ngày (07h30 - 18h00)", "Cả ngày (07h30 - 18h00)"],
          ["Ca sáng (07h30 - 12h00)", "Ca sáng (07h30 - 12h00)"],
          ["Ca chiều (13h00 - 17h00)", "Ca chiều (13h00 - 17h00)"],
          ["Ngoài giờ (Từ 17h00)", "Ngoài giờ (Từ 17h00)"],
        ].forEach(([value, label]) => shift.add(new Option(label, value)));
        shift.value = source.ca || "";
        shift.disabled = !editable;
        shift.dataset.ppcTitle = "Chỉ lấy cuộc gọi thuộc ca làm việc đã chọn.";
        shift.addEventListener("change", () => {
          source.ca = shift.value;
          profile.nguon = source;
          writeProfiles();
        });
        shiftLabel.append(shift);
        sourceGrid.append(shiftLabel);
        const directionLabel = element("label", "", "Chiều gọi");
        const direction = document.createElement("select");
        [["ca_hai", "Cả gọi vào và gọi ra"], ["goi_vao", "Chỉ cuộc khách hàng gọi vào"], ["goi_ra", "Chỉ cuộc nhân viên gọi ra"]]
          .forEach(([value, label]) => direction.add(new Option(label, value)));
        direction.value = source.chieu || "ca_hai";
        direction.disabled = !editable;
        direction.dataset.ppcTitle = "Lọc file theo chiều cuộc gọi.";
        direction.addEventListener("change", () => {
          source.chieu = direction.value;
          profile.nguon = source;
          writeProfiles();
        });
        directionLabel.append(direction);
        sourceGrid.append(directionLabel);
        sourceSection.append(sourceGrid);
        profileContent.append(sourceSection);

        const readonly = element("section", "task7-subsection task7-readonly");
        readonly.append(element("h4", "", "Cột chấm và prompt — chỉ xem"));
        readonly.append(element("p", "config-field-help", "Sửa cột chấm/prompt: làm ở Đợt 3. Phần này được giữ nguyên khi lưu nhân viên hoặc nguồn log."));
        if (profile.boi_canh) {
          readonly.append(element("h5", "", "Bối cảnh"));
          readonly.append(element("pre", "task7-readonly-text", profile.boi_canh));
        }
        const scoringColumns = Array.isArray(profile.cot) ? profile.cot : [];
        if (scoringColumns.length) {
          const colTable = element("table", "custom-config-table");
          colTable.innerHTML = "<thead><tr><th>Cột</th><th>Kiểu</th><th>Điều kiện / prompt</th><th>Điểm trừ</th><th>Trạng thái</th></tr></thead>";
          const colBody = document.createElement("tbody");
          scoringColumns.forEach((column) => {
            const row = document.createElement("tr");
            [column.ten || column.id, column.kieu || "", column.dieu_kien || "", String(column.diem_tru || 0),
              `${column.bat === false ? "Tắt" : "Bật"}${column.nghiem_trong ? " · nghiêm trọng" : ""}`]
              .forEach((value) => row.append(element("td", "", value)));
            colBody.append(row);
          });
          colTable.append(colBody);
          readonly.append(element("div", "table-wrap"));
          readonly.lastElementChild.append(colTable);
        } else {
          readonly.append(element("p", "muted", "Hồ sơ này chưa có cột chấm."));
        }
        profileContent.append(readonly);
      };
      profileSelect.addEventListener("change", showProfile);
      setDefault.addEventListener("click", async () => {
        if (!profileSelect.value) return;
        activeId = profileSelect.value;
        hiddenActive.value = activeId;
        hiddenActive.dataset.dirty = "true";
        try { await saveConfig(); }
        catch (error) { toast(error.message || "Không lưu được cấu hình mặc định.", true); }
      });
      advanced?.querySelectorAll("[data-advanced-key]").forEach((editor) => {
        editor.addEventListener("input", () => {
          editor.dataset.advancedDirty = "true";
          hiddenProfiles.input.value = editor.value;
          hiddenProfiles.input.dataset.dirty = "true";
        });
      });
      editorFields.append(panel);
      showProfile();
      configEditor._validateCustomConfig = () => {
        if (visibleProfiles.length && !visibleProfiles.some((profile) => String(profile.id) === profileSelect.value)) {
          throw new Error("Hãy chọn một hồ sơ Task 7 hợp lệ.");
        }
        const profile = visibleProfiles.find((item) => String(item.id) === profileSelect.value);
        if (profile && profileField.locked !== true) {
          const staff = Array.isArray(profile.nhan_vien) ? profile.nhan_vien : [];
          const accounts = staff.map((row) => String(row.acc || "").trim().toLocaleLowerCase());
          const extensions = staff.map((row) => String(row.ext || "").trim().toLocaleLowerCase()).filter(Boolean);
          if (accounts.some((account) => !account || !/^[a-z0-9_.-]+$/.test(account))) {
            throw new Error("Mỗi nhân viên cần một tài khoản CCS hợp lệ.");
          }
          if (new Set(accounts).size !== accounts.length || new Set(extensions).size !== extensions.length) {
            throw new Error("Tài khoản CCS hoặc máy lẻ bị trùng trong hồ sơ.");
          }
          if (staff.some((row) => !Number.isInteger(Number(row.so_log)) || Number(row.so_log) < 1 || Number(row.so_log) > 1000)) {
            throw new Error("Số log cần chấm phải từ 1 đến 1000.");
          }
          if (Number(profile.nguon?.max_kb) < Number(profile.nguon?.min_kb)) {
            throw new Error("Dung lượng log tối đa phải lớn hơn hoặc bằng tối thiểu.");
          }
        }
        advanced?.querySelectorAll("[data-advanced-key]").forEach((editor) => {
          if (editor.dataset.advancedDirty === "true") {
            try { JSON.parse(editor.value); }
            catch { throw new Error(`${editor.dataset.advancedKey} chưa phải JSON hợp lệ.`); }
          }
        });
      };
    };
    // ---- Task 2 Báo cáo ngày: 2 ô tick acc (giống "⚙ Cài đặt acc" của desktop) + người nhận Vala ----
    const renderDailyConfig = (data) => {
      const fields = Object.fromEntries(data.fields.map((field) => [field.key, field]));
      const valueFor = (key) => (fields[key].has_override ? fields[key].value : (data.effective?.[key] ?? fields[key].default));
      const accounts = (Array.isArray(data.effective?.work59_all_accs) ? data.effective.work59_all_accs : []).map(String).filter(Boolean);
      const lists = {
        daily_night_accs: (valueFor("daily_night_accs") || []).map(String),
        daily_day_accs: (valueFor("daily_day_accs") || []).map(String),
      };
      const hidden = {};
      Object.keys(lists).forEach((key) => {
        const input = document.createElement("textarea");
        input.hidden = true;
        input.value = lists[key].join("\n");
        input.dataset.configKey = key;
        input.dataset.configType = "list";
        input.dataset.dirty = "false";
        hidden[key] = input;
      });
      const card = element("section", "config-field-card");
      card.append(element("h3", "", "Bàn giao Work 59 buổi sáng"));
      card.append(element("p", "config-field-help",
        "Sáng ra tool ngắt nhận việc Work 59 của các acc ở ô 1 về 0% rồi chia hồ sơ còn lại cho acc CA NGÀY. Một acc chỉ được ở 1 bên. " +
        "Danh sách acc lấy từ task 6 Work 59 (sửa ở task 6 → Cấu hình → ✏ Sửa danh sách acc)."));
      const columns = element("div", "work59-distribution-columns");
      const pickers = [
        ["daily_night_accs", "1. Acc ngắt Work 59 buổi sáng (về 0%)", "🔍 Tìm acc…"],
        ["daily_day_accs", "2. Acc CA NGÀY (nhận hồ sơ còn lại)", "🔍 Tìm acc ca ngày…"],
      ].map(([key, title, placeholder]) => {
        const panel = element("section", "work59-picker");
        panel.append(element("h4", "", title));
        const count = element("p", "muted");
        const filter = document.createElement("input");
        filter.type = "search";
        filter.placeholder = placeholder;
        filter.dataset.ppcTitle = "Gõ một phần acc để lọc nhanh. Ví dụ: AnhLVb.";
        const list = element("div", "work59-account-checklist");
        panel.append(count, filter, list);
        panel.append(hidden[key]);
        columns.append(panel);
        return {key, count, filter, list};
      });
      const draw = () => {
        pickers.forEach((picker) => {
          const other = picker.key === "daily_night_accs" ? "daily_day_accs" : "daily_night_accs";
          const query = picker.filter.value.trim().toLocaleLowerCase();
          picker.list.replaceChildren();
          const names = [...new Set([...accounts, ...lists[picker.key]])];
          names.forEach((account) => {
            if (query && !account.toLocaleLowerCase().includes(query)) return;
            const label = element("label", "check-label");
            const box = document.createElement("input");
            box.type = "checkbox";
            box.checked = lists[picker.key].includes(account);
            box.disabled = Boolean(fields[picker.key].locked);
            box.dataset.ppcTitle = `${picker.key === "daily_night_accs" ? "Ngắt nhận việc về 0% cho" : "Chia hồ sơ còn lại cho"} ${account}.`;
            box.addEventListener("change", () => {
              lists[picker.key] = box.checked ? [...new Set([...lists[picker.key], account])] : lists[picker.key].filter((item) => item !== account);
              if (box.checked) lists[other] = lists[other].filter((item) => item !== account);
              Object.keys(lists).forEach((key) => {
                hidden[key].value = lists[key].join("\n");
                hidden[key].dataset.dirty = "true";
              });
              draw();
            });
            label.append(box, document.createTextNode(account));
            picker.list.append(label);
          });
          if (!names.length) picker.list.append(element("p", "muted", "Chưa có danh sách acc – vào task 6 Work 59 → Cấu hình để thêm."));
          picker.count.textContent = `Đã chọn ${lists[picker.key].length}`;
        });
      };
      pickers.forEach((picker) => picker.filter.addEventListener("input", draw));
      card.append(columns);
      const recipientsField = fields.daily_vala_recipients;
      const recipients = document.createElement("input");
      recipients.type = "text";
      recipients.value = String(valueFor("daily_vala_recipients") || "");
      recipients.placeholder = "trống = chính người chạy; acc hoặc tên nhóm, cách nhau ;";
      const valaCard = element("section", "config-field-card");
      valaCard.append(element("h3", "", "Gửi Vala"));
      valaCard.append(customField(recipientsField, recipients.value, data, recipients, "text", {
        label: "Người nhận Vala",
        tooltip: "Acc (vd HuyLV) hoặc ĐÚNG nguyên tên nhóm chat Vala; nhiều người cách nhau dấu ; (vd: HuyLV; Nhóm trực HTKH Phòng 1). " +
          "Để trống = gửi cho chính người bấm Chạy. Người nào lỗi thì ghi log và vẫn gửi người khác.",
      }));
      editorFields.append(card, valaCard);
      draw();
      configEditor._validateCustomConfig = () => {
        if (lists.daily_night_accs.some((account) => lists.daily_day_accs.includes(account))) {
          throw new Error("Một acc không thể vừa là Trực đêm vừa là Ca ngày.");
        }
      };
    };

    // ---- Task 8 Vala relay: form giống tab "Cấu hình" của cửa sổ Task 8 trên desktop ----
    const renderValaRelayConfig = (data) => {
      const field = data.fields.find((item) => item.key === "vala_relay");
      const defaults = {
        boxes: ["VĐ HT/CS KH CA, eHD, IVAN"], works: ["59", "439", "566", "170"], default_acc: "", interval_min: 3,
        baseline: true, do_like: true, like_clicks: 1, max_scan: 40,
        phone_search: true, wait_link_min: 2, match_percent: 50, phone_tries: 3, text_window_min: 120,
        reply_chase: true, priority_line: "A/E ưu tiên nhé", reply_cooldown_min: 10,
      };
      const saved = field.has_override ? field.value : (data.effective?.vala_relay ?? field.default);
      const cfg = {...defaults, ...(saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {})};
      const hidden = document.createElement("textarea");
      hidden.hidden = true;
      const sync = () => {
        hidden.value = JSON.stringify(cfg);
        hidden.dataset.dirty = "true";
      };
      hidden.value = JSON.stringify(cfg);
      hidden.dataset.configKey = "vala_relay";
      hidden.dataset.configType = "json";
      hidden.dataset.dirty = "false";
      const card = element("section", "config-field-card vr-config");
      card.append(element("h3", "", "Cấu hình chuyển hồ sơ Vala"));
      card.append(element("p", "config-field-help", "Chế độ Chạy thử / Chạy thật chọn ở tab Chạy khi bấm Chạy. Sửa cấu hình khi đang chạy có tác dụng từ lượt quét sau."));
      const row = (label, tip, control, hint) => {
        const wrap = element("div", "vr-row");
        const name = element("span", "vr-label", label);
        name.title = tip;
        name.dataset.tooltip = "";
        control.dataset.ppcTitle = tip;
        control.disabled = Boolean(field.locked);
        wrap.append(name, control);
        if (hint) wrap.append(element("small", "config-field-help", hint));
        card.append(wrap);
        return control;
      };
      const section = (title) => card.append(element("h4", "vr-section", title));
      const textList = (key, rows) => {
        const area = document.createElement("textarea");
        area.rows = rows;
        area.value = (cfg[key] || []).join("\n");
        area.addEventListener("input", () => { cfg[key] = area.value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean); sync(); });
        return area;
      };
      const number = (key, min, max) => {
        const input = document.createElement("input");
        input.type = "number";
        input.min = String(min);
        input.max = String(max);
        input.value = String(cfg[key] ?? "");
        input.className = "vr-number";
        input.addEventListener("input", () => { cfg[key] = Number(input.value); sync(); });
        return input;
      };
      const text = (key, width) => {
        const input = document.createElement("input");
        input.type = "text";
        input.value = String(cfg[key] ?? "");
        if (width) input.style.width = width;
        input.addEventListener("input", () => { cfg[key] = input.value.trim(); sync(); });
        return input;
      };
      const check = (key, label) => {
        const wrap = element("label", "check-label");
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = Boolean(cfg[key]);
        box.addEventListener("change", () => { cfg[key] = box.checked; sync(); });
        wrap.append(box, document.createTextNode(` ${label}`));
        wrap.dataset.box = key;
        return {wrap, box};
      };
      section("Box chat & hồ sơ");
      row("Box chat cần theo dõi", "Mỗi dòng 1 box. NÊN ghi kèm LINK của box (mở box trên Vala rồi copy địa chỉ) để tool mở thẳng, không phụ thuộc ô tìm kiếm của Vala: "
        + "Tên box | link – vd: VĐ HT/CS KH CA, eHD, IVAN | https://vala.bkav.com/messenger/gid.71811853248543. "
        + "Chỉ ghi tên (đúng nguyên văn) thì tool tìm theo tên.", textList("boxes", 4));
      const works = document.createElement("input");
      works.type = "text";
      works.value = (cfg.works || []).join(", ");
      works.addEventListener("input", () => { cfg.works = works.value.split(/[,;\s]+/).map((item) => item.trim()).filter(Boolean); sync(); });
      row("Work_Id nhận diện", "Chỉ xử lý tin có link hồ sơ chứa Work_Id=... trong danh sách này, cách nhau dấu phẩy. Mặc định 59, 439, 566, 170.", works);
      row("Acc nhận mặc định", "Hồ sơ đang mở nhưng chưa chia cho ai (NV XLC trống) → chuyển cho acc này (vd HuyLV). Để trống: ghi lỗi, không chuyển.", text("default_acc", "14rem"));
      row("Nghỉ giữa 2 lượt quét (phút)", "Số phút nghỉ sau mỗi lượt quét các box (1 – 60). Ví dụ: 3.", number("interval_min", 1, 60));
      row("Số lần bấm like", "Số lần bấm vào biểu tượng like của tin. Mặc định 1; nếu thử thấy 1 lần chưa ra like thì đặt 2.", number("like_clicks", 1, 3));
      row("Xét tối đa (tin cuối khung chat)", "Chỉ xét tối đa N tin có link ở cuối khung chat mỗi box. Mặc định 40.", number("max_scan", 5, 200));
      const like = check("do_like", "Bấm like tin gốc khi đã tiếp nhận");
      const base = check("baseline", "Box MỚI thêm: lần quét đầu tiên bỏ qua các tin có sẵn");
      const opts = element("div", "vr-checks");
      opts.append(like.wrap, base.wrap);
      row("Tùy chọn", "Like: tắt thì tool chỉ chuyển tiếp, không bấm like. Box mới thêm (khuyên bật): lần ĐẦU TIÊN tool theo dõi 1 box chỉ ghi nhận các tin đang có, chỉ xử lý tin mới từ đó về sau. Khác ô 'Bắt đầu mới' ở tab Chạy (áp dụng MỖI lần bấm Chạy, cho mọi box).", opts);
      section("Tin chỉ có text (chưa có link hồ sơ)");
      const phone = check("phone_search", "Tra hồ sơ bằng SĐT khi tin chỉ có text");
      row("Tra SĐT", "NV chat 'MST ..., SĐT ..., Vấn đề KH ...' mà chưa chat link hồ sơ: tool tra CCS bằng SĐT, tìm ICD đang mở có MST + SĐT khớp và nội dung đúng ngữ cảnh rồi nhắn riêng cho NV XLC (link ICD + text), like tin text. Tắt: chỉ xử lý tin có link.", phone.wrap);
      row("Chờ link trước khi tra SĐT (phút)", "Tin text vừa đăng: chờ N phút xem NV có chat link không rồi mới tra SĐT. Đặt 0 để tra ngay.", number("wait_link_min", 0, 60));
      row("Độ giống nội dung vấn đề (%)", "MST và SĐT phải khớp HẾT. 'Vấn đề KH' chỉ cần đúng ngữ cảnh: ít nhất bấy nhiêu % ý chính trong tin chat có trong 'Nội dung xử lý' (NKXL) của ICD. Mặc định 50.", number("match_percent", 10, 100));
      row("Thử tra lại tối đa (lượt)", "Tra SĐT không ra hồ sơ / không có ICD khớp: thử lại ở các lượt quét sau, tối đa N lượt rồi ghi 'cần xử lý tay'.", number("phone_tries", 1, 20));
      row("Chỉ xét tin text trong (phút)", "Chỉ xét tin text đăng trong N phút gần nhất (tránh xử lý tin quá cũ). Mặc định 120.", number("text_window_min", 10, 1440));
      section("Reply nhắc gấp vào tin link");
      const reply = check("reply_chase", "Xử lý tin reply nhắc gấp");
      row("Reply nhắc gấp", "Có người reply vào tin link hồ sơ kiểu 'Chưa có ai hỗ trợ, KH cần gấp': tool nhắn riêng cho NV XLC 1 tin gồm link hồ sơ + nội dung nhắc nguyên văn + dòng ưu tiên, rồi like tin reply. Hồ sơ đã đóng chỉ like.", reply.wrap);
      row("Dòng ưu tiên cuối tin", "Dòng cuối của tin gửi NV: link hồ sơ, nội dung nhắc, rồi dòng này. Mặc định: A/E ưu tiên nhé.", text("priority_line", "22rem"));
      row("Không nhắc trùng trong (phút)", "Cùng 1 hồ sơ bị nhắc lại trong khoảng này thì chỉ like, không gửi thêm tin cho NV. Đặt 0 để luôn gửi.", number("reply_cooldown_min", 0, 240));
      card.append(hidden);
      editorFields.append(card);
      configEditor._validateCustomConfig = () => {
        if (!(cfg.boxes || []).length) throw new Error("Cần ít nhất 1 box chat cần theo dõi.");
        if (!(cfg.works || []).length || cfg.works.some((work) => !/^\d+$/.test(work))) throw new Error("Work_Id phải là số, cách nhau dấu phẩy (vd 59, 439).");
        if (cfg.default_acc && !/^[A-Za-z0-9_.-]+$/.test(cfg.default_acc)) throw new Error("Acc nhận mặc định chỉ gồm chữ, số, . _ - (vd HuyLV).");
        [["interval_min", 1, 60], ["like_clicks", 1, 3], ["max_scan", 5, 200], ["wait_link_min", 0, 60], ["match_percent", 10, 100],
          ["phone_tries", 1, 20], ["text_window_min", 10, 1440], ["reply_cooldown_min", 0, 240]].forEach(([key, min, max]) => {
          if (!Number.isInteger(cfg[key]) || cfg[key] < min || cfg[key] > max) throw new Error(`Giá trị '${key}' phải là số nguyên từ ${min} đến ${max}.`);
        });
        hidden.value = JSON.stringify(cfg);
      };
    };
    const renderConfig = (data) => {
      configSchema = data.fields;
      configEditor.querySelector("[data-config-version]").textContent = data.version;
      editorFields.replaceChildren();
      configEditor._validateCustomConfig = null;
      if (configEditor.dataset.configUi === "work59") {
        renderWork59Config(data);
      } else if (configEditor.dataset.configUi === "daily") {
        renderDailyConfig(data);
      } else if (configEditor.dataset.configUi === "vala_relay") {
        renderValaRelayConfig(data);
      } else if (configEditor.dataset.configUi === "task7") {
        renderTask7Config(data);
      } else {
      const groups = new Map();
      data.fields.forEach((field) => {
        if (field.type === "secret" && data.effective_secrets?.[field.key]) {
          field.secret.effective_label = data.effective_secrets[field.key].label;
        }
        const category = field.category || "Cấu hình";
        if (!groups.has(category)) groups.set(category, []);
        groups.get(category).push(field);
      });
      groups.forEach((fields, category) => {
        const card = element("article", "config-field-card");
        card.append(element("h3", "", category));
        fields.forEach((field) => {
          const fieldState = field;
          const wrapper = element("div", `config-field${field.locked ? " is-locked" : ""}`);
          const heading = element("div", "config-field-heading");
          const label = element("label", "", field.label);
          const source = data.sources?.[field.key] || "Mặc định";
          const sourceBadge = element("span", "config-source-badge", source);
          sourceBadge.dataset.helpKey = "config.source";
          heading.append(label, sourceBadge);
          if (field.locked) {
            const lockedBadge = element("span", "config-lock-badge", `🔒 Khóa bởi ${field.locked_by}`);
            lockedBadge.dataset.helpKey = "config.locked";
            heading.append(lockedBadge);
          }
          wrapper.append(heading);
          const value = field.type === "secret"
            ? undefined
            : field.has_override ? field.value : (data.effective?.[field.key] ?? field.value ?? field.default);
          wrapper.append(createConfigControl(field, value, fieldState));
          if (field.help) wrapper.append(configHelp(field.help));
          const actions = element("div", "config-field-actions");
          if (field.type !== "secret" && field.has_override) {
            const reset = element("button", "button-secondary", "Bỏ ghi đè");
            reset.type = "button";
            reset.dataset.helpKey = "config.reset";
            reset.title = "Xóa giá trị ở phạm vi này và dùng cấp trên";
            reset.addEventListener("click", async () => {
              removedKeys.add(field.key);
              try {
                await saveConfig({values: {}, secrets: {}, remove_keys: [field.key]});
              } catch (error) {
                toast(error.message || "Không bỏ được ghi đè.", true);
              }
            });
            actions.append(reset);
          }
          if (configEditor.dataset.admin === "true") {
            const lockLabel = element("label", "config-lock-control");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.dataset.lockKey = field.key;
            checkbox.dataset.helpKey = "config.lock";
            checkbox.checked = Boolean(field.locked_here);
            checkbox.title = "Khóa cứng giá trị ở tầng này: tầng dưới (Nhóm/Cá nhân) không sửa được, ô hiện 🔒. Dùng cho mục quan trọng như khóa API, MySQL, link báo cáo chính thức.";
            lockLabel.append(checkbox, document.createTextNode(" Khóa cấp dưới"));
            actions.append(lockLabel);
          }
          wrapper.append(actions);
          card.append(wrapper);
        });
        editorFields.append(card);
      });
      }
      const lockedHint = configEditor.querySelector("[data-config-locked-hint]");
      lockedHint.hidden = !data.fields.some((field) => field.locked);
      const canLock = configEditor.dataset.admin === "true" && currentScope() !== "user";
      configEditor.querySelector("[data-config-lock-controls]").hidden = !canLock;
    };
    const renderHistory = async (token) => {
      const response = await fetch(endpoint("/versions"));
      const data = await response.json();
      if (token !== configToken) return;
      if (!response.ok) throw new Error(data.detail || "Không tải được lịch sử cấu hình.");
      const list = configEditor.querySelector("[data-config-history-list]");
      list.replaceChildren();
      const first = configEditor.querySelector("[data-config-compare-first]");
      const second = configEditor.querySelector("[data-config-compare-second]");
      first.replaceChildren(new Option("Phiên bản", ""));
      second.replaceChildren(new Option("Phiên bản", ""));
      data.versions.forEach((version) => {
        const label = `v${version.version} · ${version.note || "cập nhật"}`;
        first.add(new Option(label, version.version));
        second.add(new Option(label, version.version));
        const row = element("li", "config-history-item");
        const details = element("span", "", `${label} · ${version.changed_by || "Hệ thống"}`);
        const date = element("time", "", formatDateTime(version.changed_at));
        row.append(details, date);
        if (version.version < Number(configEditor.querySelector("[data-config-version]").textContent)) {
          const restore = element("button", "button-secondary", "Khôi phục");
          restore.type = "button";
          restore.dataset.helpKey = "config.history";
          restore.title = `Khôi phục phiên bản ${version.version}; sẽ tạo phiên bản mới`;
          restore.addEventListener("click", async () => {
            if (!window.confirm(`Khôi phục v${version.version}? Lịch sử hiện tại vẫn được giữ.`)) return;
            restore.disabled = true;
            try {
              const response = await fetch(endpoint(`/restore/${version.version}`), {
                method: "POST",
                headers: {"X-CSRF-Token": csrf},
              });
              const result = await response.json();
              if (!response.ok) throw new Error(result.detail || "Không khôi phục được cấu hình.");
              toast(result.notice);
              await loadConfig();
            } catch (error) {
              toast(error.message || "Không khôi phục được cấu hình.", true);
            } finally {
              restore.disabled = false;
            }
          });
          row.append(restore);
        }
        list.append(row);
      });
    };
    const loadConfig = async () => {
      const token = ++configToken;
      removedKeys = new Set();
      setConfigDirty(false);
      editorFields.replaceChildren(element("div", "empty-state", "Đang tải cấu hình…"));
      const response = await fetch(endpoint());
      const data = await response.json();
      if (token !== configToken) return;
      if (!response.ok) throw new Error(data.detail || "Không tải được cấu hình.");
      renderConfig(data);
      await renderHistory(token);
    };
    const saveConfig = async (extra = null) => {
      configEditor._validateCustomConfig?.();
      const values = {};
      const secrets = {};
      configEditor.querySelectorAll("[data-config-key]").forEach((input) => {
        if (input.dataset.dirty !== "true") return;
        if (input.dataset.configType === "secret") {
          const secretValue = input.type === "file" ? input.dataset.fileValue : input.value;
          if (secretValue) secrets[input.dataset.configKey] = secretValue;
        } else if (input.dataset.configType === "bool") {
          values[input.dataset.configKey] = input.checked;
        } else if (input.dataset.configType === "number") {
          values[input.dataset.configKey] = Number(input.value);
        } else if (input.dataset.configType === "list") {
          values[input.dataset.configKey] = input.value.split(/\r?\n|,/).map((item) => item.trim()).filter(Boolean);
        } else if (input.dataset.configType === "json") {
          try {
            values[input.dataset.configKey] = JSON.parse(input.value);
          } catch (error) {
            throw new Error(`Mục ${input.dataset.configKey} chưa phải JSON hợp lệ.`);
          }
        } else {
          values[input.dataset.configKey] = input.value;
        }
      });
      const payload = extra || {
        values,
        secrets,
        remove_keys: Array.from(removedKeys),
        ...(configEditor.dataset.admin === "true" && currentScope() !== "user"
          ? {locked_keys: Array.from(configEditor.querySelectorAll("[data-lock-key]:checked")).map((item) => item.dataset.lockKey)}
          : {}),
      };
      const response = await fetch(endpoint(), {
        method: "PUT",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Không lưu được cấu hình.");
      configEditor.querySelector("[data-config-message]").textContent = data.notice;
      toast(data.notice);
      await loadConfig();
    };
    configForm.addEventListener("submit", (event) => {
      event.preventDefault();
      saveConfig().catch((error) => {
        configEditor.querySelector("[data-config-message]").textContent = error.message;
        toast(error.message, true);
      });
    });
    const markConfigDirty = (event) => {
      if (event.target?.type === "search") return;      // ô tìm nhanh không phải thay đổi cấu hình
      setConfigDirty(true);
    };
    editorFields.addEventListener("input", markConfigDirty);
    editorFields.addEventListener("change", markConfigDirty);
    revertButton?.addEventListener("click", () => {
      if (!configDirty || !window.confirm("Bỏ các thay đổi chưa lưu?")) return;
      loadConfig().catch((error) => toast(error.message, true));
    });
    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && configDirty) {
        event.preventDefault();
        configForm.requestSubmit();
      }
    });
    window.addEventListener("beforeunload", (event) => {
      if (configDirty) { event.preventDefault(); event.returnValue = ""; }
    });
    advancedBox?.addEventListener("change", () => {
      if (configDirty && !window.confirm("Đổi chế độ sẽ nạp lại cấu hình và bỏ thay đổi chưa lưu. Tiếp tục?")) {
        advancedBox.checked = advancedMode;
        return;
      }
      advancedMode = advancedBox.checked;
      try { window.localStorage.setItem(ADVANCED_KEY, advancedMode ? "1" : "0"); } catch { /* bỏ qua */ }
      applyConfigMode();
      loadConfig().catch((error) => toast(error.message, true));
    });
    scopeSelect?.addEventListener("change", () => {
      if (configDirty && !window.confirm("Đổi phạm vi sẽ bỏ thay đổi chưa lưu. Tiếp tục?")) return;
      groupWrap.hidden = currentScope() === "system";
      loadConfig().catch((error) => toast(error.message, true));
    });
    groupSelect?.addEventListener("change", () => loadConfig().catch((error) => toast(error.message, true)));
    configEditor.querySelector("[data-config-compare]")?.addEventListener("click", async () => {
      try {
        const first = configEditor.querySelector("[data-config-compare-first]").value;
        const second = configEditor.querySelector("[data-config-compare-second]").value;
        if (!first || !second) return toast("Chọn đủ hai phiên bản để so sánh.", true);
        const compareUrl = new URL(endpoint("/compare"), window.location.origin);
        compareUrl.searchParams.set("first", first);
        compareUrl.searchParams.set("second", second);
        const response = await fetch(compareUrl);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không so sánh được phiên bản.");
        const diff = configEditor.querySelector("[data-config-diff]");
        diff.replaceChildren();
        if (!data.changes.length) diff.append(element("p", "", "Hai phiên bản không có thay đổi."));
        data.changes.forEach((change) => {
          const item = element("p", "config-diff-item");
          item.append(element("strong", "", change.key));
          item.append(document.createTextNode(`: ${JSON.stringify(change.from) ?? "—"} → ${JSON.stringify(change.to) ?? "—"}`));
          diff.append(item);
        });
        diff.hidden = false;
      } catch (error) {
        toast(error.message || "Không so sánh được phiên bản.", true);
      }
    });
    const formatDateTime = (value) => {
      const date = new Date(value || "");
      return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("vi-VN", {
        day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
        timeZone: "Asia/Ho_Chi_Minh",
      }).format(date);
    };
    groupWrap.hidden = currentScope() === "system";
    loadConfig().catch((error) => {
      editorFields.replaceChildren(element("p", "notice error", error.message));
      toast(error.message || "Không tải được cấu hình.", true);
    });
  }

  const importDialog = document.querySelector("[data-desktop-import-dialog]");
  if (importDialog) {
    let previewToken = "";
    const results = importDialog.querySelector("[data-desktop-import-results]");
    const element = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const showImportPlan = (data) => {
      previewToken = data.token;
      results.replaceChildren();
      const items = element("div", "desktop-import-table");
      data.items.forEach((item) => {
        const row = element("div", `desktop-import-row${item.has_existing ? " has-existing" : ""}`);
        const availability = element("span", "", item.has_existing ? "Đã có" : "Mới");
        availability.dataset.helpKey = item.has_existing ? "config.import.existing" : "config.import.new";
        availability.title = item.has_existing
          ? "Mục này đã có cấu hình trên web; mặc định sẽ giữ nguyên nếu không bật Ghi đè."
          : "Mục này chưa có cấu hình trên web; xác nhận sẽ thêm vào phạm vi được ghi bên cạnh.";
        row.append(
          element("strong", "", item.item),
          element("span", "", `${item.scope}${item.task_id !== "_system" ? ` · ${item.task_id}` : ""}`),
          element("span", "", item.secret ? "Bí mật · chỉ tên mục" : item.source),
          availability,
        );
        items.append(row);
      });
      if (!data.items.length) items.append(element("p", "", "Không tìm thấy mục nào có thể nhập."));
      if (data.skipped.length) {
        const skipped = element("details", "desktop-import-skipped");
        skipped.append(element("summary", "", `${data.skipped.length} mục bỏ qua`));
        data.skipped.forEach((item) => skipped.append(element("p", "", `${item.item}: ${item.reason}`)));
        items.append(skipped);
      }
      results.append(items);
      importDialog.querySelector("[data-desktop-import-overwrite]").hidden = !data.overwrite_confirmation_required;
      importDialog.querySelector("[data-desktop-import-overwrite-choice]").checked = false;
      importDialog.querySelector("[data-desktop-import-confirm]").disabled = !data.items.length;
      importDialog.querySelector("[data-desktop-import-message]").textContent =
        data.overwrite_confirmation_required ? "Có mục đã tồn tại. Chọn ghi đè hoặc để mặc định bỏ qua trước khi xác nhận." : "";
    };
    document.querySelector("[data-desktop-import-open]")?.addEventListener("click", async () => {
      const button = document.querySelector("[data-desktop-import-open]");
      button.disabled = true;
      try {
        const response = await fetch("/api/admin/import-desktop-config/preview", {
          method: "POST",
          headers: {"X-CSRF-Token": csrfToken},
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể xem cấu hình desktop.");
        showImportPlan(data);
        importDialog.showModal();
      } catch (error) {
        toast(error.message || "Không thể xem cấu hình desktop.", true);
      } finally {
        button.disabled = false;
      }
    });
    importDialog.querySelector("[data-desktop-import-close]")?.addEventListener("click", () => importDialog.close());
    importDialog.querySelector("[data-desktop-import-cancel]")?.addEventListener("click", () => importDialog.close());
    importDialog.querySelector("[data-desktop-import-confirm]")?.addEventListener("click", async (event) => {
      const confirmButton = event.currentTarget;
      confirmButton.disabled = true;
      try {
        const response = await fetch("/api/admin/import-desktop-config/confirm", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
          body: JSON.stringify({
            token: previewToken,
            overwrite_existing: importDialog.querySelector("[data-desktop-import-overwrite-choice]").checked,
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không nhập được cấu hình.");
        importDialog.close();
        toastAfterReload(data.notice);
        toast(data.notice);
        window.location.reload();
      } catch (error) {
        importDialog.querySelector("[data-desktop-import-message]").textContent = error.message;
        toast(error.message || "Không nhập được cấu hình.", true);
        confirmButton.disabled = false;
      }
    });
  }

  const runForm = document.querySelector("[data-run-form]");
  if (runForm) {
    // Ô chỉ dùng cho 1 số lựa chọn (vd Buổi chỉ cho 'Cấu hình 1 buổi'): chọn khác thì ẩn đi cho đỡ điền nhầm
    const toggleShowIf = () => runForm.querySelectorAll("[data-show-if]").forEach((label) => {
      const source = runForm.querySelector(`[name="${label.dataset.showIf}"]`);
      label.hidden = !!source && !label.dataset.showValues.split("|").includes(source.value);
    });
    runForm.addEventListener("change", toggleShowIf);
    toggleShowIf();
    const profileSelect = runForm.querySelector("[data-profile-param]");
    const groupSelect = runForm.querySelector("[data-run-group]");
    groupSelect?.addEventListener("change", async () => {
      if (!profileSelect) return;
      profileSelect.replaceChildren(new Option("Đang tải cấu hình…", ""));
      try {
        const taskId = runForm.closest("[data-task-id]").dataset.taskId;
        const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/profiles?group_id=${encodeURIComponent(groupSelect.value)}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không tải được cấu hình chấm.");
        profileSelect.replaceChildren();
        (data.profiles || []).forEach((profile) => {
          profileSelect.add(new Option(profile.name, profile.id, false, profile.id === data.active_id));
        });
        if (!profileSelect.options.length) profileSelect.add(new Option("Chưa có cấu hình chấm trong nhóm", ""));
      } catch (error) {
        profileSelect.replaceChildren(new Option("Không tải được cấu hình chấm", ""));
        toast(error.message || "Không tải được cấu hình chấm.", true);
      }
    });
    runForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = runForm.querySelector('button[type="submit"]');
      const message = runForm.querySelector("[data-run-form-message]");
      submit.disabled = true;
      const spiderTap = Promise.all(mascots("tap", submit));   // nhện / người que bật thì chờ gõ nút (≤1,2 giây) rồi mới chuyển trang
      message.textContent = "Đang gửi vào hàng đợi…";
      const formData = new FormData(runForm);
      const params = {};
      let groupId = null;
      for (const [key, value] of formData.entries()) {
        if (value instanceof File) continue;          // file tải lên riêng ở dưới
        if (key === "group_id") groupId = Number(value);
        else params[key] = runForm.elements[key]?.type === "checkbox"
          ? runForm.elements[key].checked
          : value;
      }
      // Ô tick bị bỏ tick không có trong FormData -> gửi rõ false (không thì máy chủ lấy giá trị mặc định, vd 'Bàn giao Work 59' = có)
      for (const box of runForm.querySelectorAll('input[type="checkbox"][name]')) {
        params[box.name] = box.checked;
      }
      for (const input of runForm.querySelectorAll('input[type="number"]')) {
        params[input.name] = Number(params[input.name]);
      }
      // Tham số kiểu file: tải từng file lên máy chủ trước, gửi mã file kèm lượt chạy
      const taskIdForUpload = runForm.closest("[data-task-id]").dataset.taskId;
      try {
        for (const fileInput of runForm.querySelectorAll("input[type=file][data-upload-param]")) {
          const progress = runForm.querySelector(`[data-upload-progress="${fileInput.dataset.uploadParam}"]`);
          const tokens = [];
          const files = Array.from(fileInput.files || []);
          for (const [index, file] of files.entries()) {
            message.textContent = `Đang tải file ${index + 1}/${files.length}: ${file.name}…`;
            if (progress) progress.textContent = `${index}/${files.length} file đã tải`;
            const upload = new FormData();
            upload.append("task_id", taskIdForUpload);
            upload.append("param_id", fileInput.dataset.uploadParam);
            upload.append("file", file);
            const uploadResponse = await fetch("/api/uploads", {method: "POST", headers: {"X-CSRF-Token": csrfToken}, body: upload});
            const uploaded = await uploadResponse.json();
            if (!uploadResponse.ok) throw new Error(uploaded.detail || `Không tải được file ${file.name}.`);
            tokens.push(uploaded.token);
          }
          if (progress) progress.textContent = files.length ? `${files.length}/${files.length} file đã tải` : "";
          params[fileInput.dataset.uploadParam] = tokens;
        }
      } catch (error) {
        message.textContent = error.message;
        toast(error.message, true);
        submit.disabled = false;
        return;
      }
      message.textContent = "Đang gửi vào hàng đợi…";
      try {
        const response = await fetch(`/api/tasks/${encodeURIComponent(runForm.closest("[data-task-id]").dataset.taskId)}/runs`, {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
          body: JSON.stringify({params, group_id: groupId}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Không thể khởi chạy task.");
        toast(result.run?.queue_position ? `Đã thêm vào hàng đợi, vị trí ${result.run.queue_position}.` : "Đã thêm lượt vào hàng đợi.");
        toastAfterReload(result.run?.queue_position ? `Đã thêm vào hàng đợi, vị trí ${result.run.queue_position}.` : "Đã thêm lượt vào hàng đợi.");
        await spiderTap;
        window.location.href = `/tasks/${encodeURIComponent(runForm.closest("[data-task-id]").dataset.taskId)}?run=${result.run.id}`;
      } catch (error) {
        message.textContent = error.message || "Không thể khởi chạy task.";
        message.classList.add("text-danger");
        toast(error.message || "Không thể khởi chạy task.", true);
        submit.disabled = false;
      }
    });
  }

  const historyDate = document.querySelector("[data-history-date]");
  const historyStatus = document.querySelector("[data-history-status]");
  const historyRows = Array.from(document.querySelectorAll("[data-history-run]"));
  const hideQuiet = document.querySelector("[data-history-hide-quiet]");
  try {
    if (hideQuiet && localStorage.getItem("ppc-hide-quiet-runs") === "0") hideQuiet.checked = false;
  } catch (error) { /* trình duyệt chặn lưu cục bộ: dùng mặc định (ẩn) */ }
  const applyHistoryFilter = () => {
    const date = historyDate?.value || "";
    const status = historyStatus?.value || "";
    const skipQuiet = Boolean(hideQuiet?.checked);
    historyRows.forEach((row) => {
      row.hidden = (date && row.dataset.runDate !== date) || (status && row.dataset.runStatus !== status)
        || (skipQuiet && row.dataset.runQuiet === "1" && row.dataset.runStatus !== "failed");
    });
  };
  historyDate?.addEventListener("change", applyHistoryFilter);
  historyStatus?.addEventListener("change", applyHistoryFilter);
  hideQuiet?.addEventListener("change", () => {
    try { localStorage.setItem("ppc-hide-quiet-runs", hideQuiet.checked ? "1" : "0"); } catch (error) { /* bỏ qua */ }
    applyHistoryFilter();
  });
  applyHistoryFilter();

  const adminStatus = document.querySelector("[data-admin-run-status]");
  const adminTask = document.querySelector("[data-admin-run-task]");
  const adminUser = document.querySelector("[data-admin-run-user]");
  const adminRows = Array.from(document.querySelectorAll("[data-admin-run-row]"));
  const applyAdminRunFilters = () => {
    const status = adminStatus?.value || "active";
    const task = adminTask?.value || "";
    const user = (adminUser?.value || "").trim().toLocaleLowerCase("vi");
    let count = 0;
    adminRows.forEach((row) => {
      const active = ["queued", "running", "paused", "stopping", "waiting_input"].includes(row.dataset.runStatus);
      const visible = (status === "active" ? active : !status || row.dataset.runStatus === status) &&
        (!task || row.dataset.runTask === task) && (!user || row.dataset.runUser.includes(user));
      row.hidden = !visible;
      if (visible) count += 1;
    });
    const empty = document.querySelector("[data-admin-run-empty]");
    if (empty) empty.hidden = count > 0;
  };
  adminStatus?.addEventListener("change", applyAdminRunFilters);
  adminTask?.addEventListener("change", applyAdminRunFilters);
  adminUser?.addEventListener("input", applyAdminRunFilters);
  // Mở từ nút "Xem lượt chạy" của 1 người (?user=acc): hiện mọi trạng thái của người đó
  if (adminStatus && adminUser?.value && [...adminStatus.options].some((o) => o.value === "")) adminStatus.value = "";
  if (adminStatus) applyAdminRunFilters();

  if (document.body.dataset.csrf) {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    let updatesSocket = null;
    let updatesRetry = null;
    let reloadTimer = null;
    const promptsDialog = document.querySelector("#prompts-dialog");
    const promptList = document.querySelector("[data-prompt-list]");
    const notificationList = document.querySelector("[data-notification-list]");
    const notificationElement = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const promptButton = document.querySelector("[data-prompt-open]");
    const promptCount = document.querySelector("[data-prompt-count]");
    let ownOpenPromptCount = 0;
    let unreadNotificationCount = 0;
    let notificationsSeen = false;
    const pendingCountNodes = document.querySelectorAll("[data-pending-user-count]");
    const setBellCount = () => {
      const count = ownOpenPromptCount + unreadNotificationCount;
      if (promptCount) promptCount.textContent = String(count);
      promptButton?.setAttribute("aria-label", `Thông báo, ${count} mục cần chú ý`);
    };
    const makePromptField = (prompt) => {
      if (prompt.kind === "confirm") {
        const select = document.createElement("select");
        select.dataset.promptAnswer = "";
        select.dataset.helpKey = "prompt.answer";
        select.add(new Option("Chọn Có hoặc Không", ""));
        select.add(new Option("Có", "true"));
        select.add(new Option("Không", "false"));
        return select;
      }
      if (prompt.kind === "choice") {
        const select = document.createElement("select");
        select.dataset.promptAnswer = "";
        select.dataset.helpKey = "prompt.answer";
        select.add(new Option("Chọn một mục", ""));
        (prompt.options || []).forEach((option) => select.add(new Option(option, option)));
        return select;
      }
      const field = document.createElement(prompt.kind === "text" ? "textarea" : "input");
      field.dataset.promptAnswer = "";
      field.dataset.helpKey = "prompt.answer";
      field.required = true;
      if (prompt.kind === "otp") {
        field.type = "text";
        field.inputMode = "numeric";
        field.pattern = "[0-9]{4,8}";
        field.maxLength = 8;
        field.placeholder = "Nhập mã OTP gồm 4–8 số";
      } else {
        field.maxLength = 1000;
        field.placeholder = "Nhập câu trả lời";
      }
      return field;
    };
    const renderPrompts = (prompts, autoOpen = false) => {
      if (!promptList) return;
      promptList.replaceChildren();
      if (promptCount) {
        ownOpenPromptCount = prompts.filter((prompt) => Number(prompt.user_id) === Number(document.body.dataset.userId)).length;
        setBellCount();
      }
      if (!prompts.length) {
        const empty = document.createElement("p");
        empty.className = "prompt-readonly";
        empty.textContent = "Hiện không có yêu cầu nào đang chờ.";
        promptList.append(empty);
      }
      prompts.forEach((prompt) => {
        const card = document.createElement("article");
        card.className = "prompt-card";
        const heading = document.createElement("h3");
        // Tên task dễ đọc lấy từ menu trái (vd "4. Tự động lập Báo cáo KPI…") thay cho mã task
        const navName = prompt.task_id
          ? document.querySelector(`.nav-task[href="/tasks/${CSS.escape(prompt.task_id)}"] .nav-task-name`)?.textContent
          : "";
        heading.textContent = `${navName || prompt.task_id || "Task"} · Lượt #${prompt.run_id}`;
        const message = document.createElement("p");
        message.textContent = prompt.message;
        card.append(heading, message);
        if (prompt.user_acc && document.body.dataset.isAdmin === "true") {
          const owner = document.createElement("p");
          owner.className = "prompt-readonly";
          owner.textContent = `Người chạy: ${prompt.user_acc}`;
          card.append(owner);
        }
        if (document.body.dataset.isAdmin === "true" && Number(prompt.user_id) !== Number(document.body.dataset.userId)) {
          const note = document.createElement("p");
          note.className = "prompt-readonly";
          note.textContent = "Quản trị chỉ xem được; người chạy cần tự trả lời.";
          card.append(note);
        } else {
          const field = makePromptField(prompt);
          card.append(field);
          const actions = document.createElement("div");
          actions.className = "prompt-actions";
          const submit = document.createElement("button");
          submit.type = "button";
          submit.className = "button-primary";
          submit.dataset.helpKey = "prompt.answer";
          submit.textContent = "Gửi câu trả lời";
          submit.addEventListener("click", async () => {
            let answer = field.value;
            if (prompt.kind === "confirm") answer = answer === "true" ? true : answer === "false" ? false : null;
            submit.disabled = true;
            try {
              const response = await fetch(`/api/prompts/${encodeURIComponent(prompt.id)}/answer`, {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-CSRF-Token": csrfToken},
                body: JSON.stringify({answer}),
              });
              const data = await response.json();
              if (!response.ok) throw new Error(data.detail || "Không gửi được câu trả lời.");
              toast(data.notice || "Đã gửi câu trả lời.");
              await loadPrompts(false);
            } catch (error) {
              toast(error.message || "Không gửi được câu trả lời.", true);
              submit.disabled = false;
            }
          });
          actions.append(submit);
          card.append(actions);
        }
        promptList.append(card);
      });
      if (autoOpen && prompts.some((prompt) => Number(prompt.user_id) === Number(document.body.dataset.userId))) {
        promptsDialog?.showModal();
      }
    };
    const loadPrompts = async (autoOpen = false) => {
      const response = await fetch("/api/prompts?open=1");
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Không tải được yêu cầu.");
      renderPrompts(data.prompts || [], autoOpen);
    };
    promptButton?.addEventListener("click", () => {
      Promise.all([loadPrompts(), loadNotifications()])
        .then(() => promptsDialog?.showModal())
        .catch((error) => toast(error.message, true));
    });
    document.querySelector("[data-prompts-close]")?.addEventListener("click", () => promptsDialog?.close());
    promptsDialog?.addEventListener("click", (event) => {
      if (event.target === promptsDialog) promptsDialog.close();
    });
    const notificationIcon = {
      user_pending: "👤", user_approved: "✓", user_locked: "🔒", user_unlocked: "🔓",
      run_finished: "✓", run_failed: "✕", run_stopped: "■", run_hung: "⚠", ui_changed: "⚠",
      run_files: "📎", schedule_changed: "⏰", schedule_note: "⏰",
      prompt_open: "🔔", admin_stopped_run: "■", config_changed_live: "⚙",
    };
    const relativeTime = (value) => {
      const age = Math.max(0, (Date.now() - Date.parse(value || "")) / 1000);
      if (!Number.isFinite(age)) return "";
      if (age < 60) return "vừa xong";
      if (age < 3600) return `${Math.floor(age / 60)} phút trước`;
      if (age < 86400) return `${Math.floor(age / 3600)} giờ trước`;
      return `${Math.floor(age / 86400)} ngày trước`;
    };
    // Ảnh thu nhỏ của ảnh chụp lỗi mới nhất của lượt; bấm ảnh = mở ảnh to ở tab mới (không mở trang của thông báo)
    const attachErrorShot = async (container, runId) => {
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/files`);
        if (!response.ok) return;
        const data = await response.json();
        const shots = (data.files || data || []).filter((f) => /^Anh_loi_.*\.(png|jpe?g)$/i.test(f.name || ""));
        if (!shots.length) return;
        const shot = shots.sort((a, b) => String(b.name).localeCompare(String(a.name)))[0];
        const url = `/api/runs/${encodeURIComponent(runId)}/files/${encodeURIComponent(shot.id || shot.name)}?inline=1`;
        // Dòng thông báo là <button> -> không lồng <a>; dùng span tự mở ảnh ở tab mới, không mở trang của thông báo
        const link = document.createElement("span");
        link.setAttribute("role", "link");
        link.tabIndex = 0;
        link.className = "notification-shot";
        link.dataset.ppcTitle = `Ảnh chụp màn hình lúc lỗi (${shot.name}) – bấm để xem to`;
        const open = (event) => { event.preventDefault(); event.stopPropagation(); window.open(url, "_blank", "noopener"); };
        link.addEventListener("click", open);
        link.addEventListener("keydown", (event) => { if (event.key === "Enter") open(event); });
        const img = document.createElement("img");
        img.src = url;
        img.alt = "Ảnh chụp lỗi";
        img.loading = "lazy";
        link.append(img, document.createTextNode(shots.length > 1 ? ` 📷 ${shots.length} ảnh lỗi – xem ảnh mới nhất` : " 📷 Xem ảnh lỗi"));
        container.append(link);
      } catch { /* không có ảnh thì thôi */ }
    };
    const attachRunFiles = async (container, runId) => {
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/files`);
        if (!response.ok) return;
        const data = await response.json();
        const files = (data.files || data || []).filter((f) => !/^Anh_loi_/i.test(f.name || ""));
        if (!files.length) return;
        const box = document.createElement("span");
        box.className = "notification-files";
        files.slice(0, 8).forEach((file) => {
          const url = `/api/runs/${encodeURIComponent(runId)}/files/${encodeURIComponent(file.id || file.name)}`;
          const chip = document.createElement("span");
          chip.setAttribute("role", "link");
          chip.tabIndex = 0;
          chip.className = "notification-file";
          chip.textContent = `⬇ ${file.name}`;
          chip.dataset.ppcTitle = `Tải ${file.name} về máy`;
          const open = (event) => { event.preventDefault(); event.stopPropagation(); window.location.assign(url); };
          chip.addEventListener("click", open);
          chip.addEventListener("keydown", (event) => { if (event.key === "Enter") open(event); });
          box.append(chip);
        });
        container.append(box);
      } catch { /* không tải được danh sách file thì thôi */ }
    };
    const loadNotifications = async () => {
      const response = await fetch("/api/notifications?page=1");
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Không tải được thông báo.");
      const unreadBefore = unreadNotificationCount;
      unreadNotificationCount = Number(data.unread || 0);
      if (notificationsSeen && unreadNotificationCount > unreadBefore) mascots("bell");
      notificationsSeen = true;
      setBellCount();
      pendingCountNodes.forEach((node) => {
        node.textContent = String(data.pending_users || 0);
        node.hidden = !Number(data.pending_users || 0);
      });
      if (notificationList) {
        notificationList.replaceChildren();
        if (!(data.notifications || []).length) {
          notificationList.append(notificationElement("p", "prompt-readonly", "Chưa có thông báo."));
        }
        (data.notifications || []).forEach((notice) => {
          const row = notificationElement("button", `notification-row${notice.read_at ? "" : " is-unread"}`);
          row.type = "button";
          row.dataset.kind = notice.kind || "";        // chỉ để tô màu theo loại (CSS)
          row.dataset.ppcTitle = `${notice.title}. ${notice.body || ""}`;
          row.append(notificationElement("span", "notification-row-icon", notificationIcon[notice.kind] || "•"));
          const copy = notificationElement("span", "notification-row-copy");
          copy.append(notificationElement("strong", "", notice.title));
          if (notice.body) copy.append(notificationElement("span", "", notice.body));
          copy.append(notificationElement("time", "", relativeTime(notice.created_at)));
          row.append(copy);
          // Cảnh báo lỗi của lượt chạy: kèm ảnh chụp màn hình lúc lỗi (Anh_loi_….png trong file kết quả) nếu có
          if (["ui_changed", "run_failed"].includes(notice.kind) && notice.ref_type === "run" && notice.ref_id) {
            attachErrorShot(copy, notice.ref_id);
          }
          // File kết quả gửi kèm (lịch hẹn giờ): nút tải từng file ngay trong thông báo
          if (notice.kind === "run_files" && notice.ref_type === "run" && notice.ref_id) {
            attachRunFiles(copy, notice.ref_id);
          }
          if (!notice.read_at) row.append(notificationElement("span", "notification-unread-dot", "●"));
          row.addEventListener("click", async () => {
            try {
              await fetch(`/api/notifications/${encodeURIComponent(notice.id)}/read`, {
                method: "POST",
                headers: {"X-CSRF-Token": document.body.dataset.csrf},
              });
              if (notice.link) window.location.assign(notice.link);
              else await loadNotifications();
            } catch (error) {
              toast(error.message || "Không mở được thông báo.", true);
            }
          });
          notificationList.append(row);
        });
      }
    };
    document.querySelector("[data-notifications-read-all]")?.addEventListener("click", async () => {
      try {
        const response = await fetch("/api/notifications/read-all", {
          method: "POST",
          headers: {"X-CSRF-Token": document.body.dataset.csrf},
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không cập nhật được thông báo.");
        toast(data.notice || "Đã đánh dấu tất cả đã đọc.");
        await loadNotifications();
      } catch (error) {
        toast(error.message || "Không cập nhật được thông báo.", true);
      }
    });
    // Trang tự tải lại khi 1 lượt chạy đổi trạng thái (để cập nhật danh sách lượt) – NHƯNG không tải lại khi đang làm dở:
    // đang ở màn Xếp lịch / sửa cấu hình, đang mở hộp thoại, đang gõ, hoặc đang theo dõi 1 khung tiến độ
    const visible = (node) => Boolean(node && node.offsetParent !== null);
    const pageSafeToReload = () => {
      if (document.querySelector("dialog[open]")) return false;
      const active = document.activeElement;
      if (active && active.matches && active.matches("input, textarea, select, [contenteditable='true']")) return false;
      return ![...document.querySelectorAll(
        "[data-roster-app], [data-task7-editor], [data-config-editor], [data-schedule-app], .config-editor, .run-progress-card.is-active",
      )].some(visible);
    };
    const connectUpdates = () => {
      updatesSocket = new WebSocket(`${protocol}//${window.location.host}/ws/updates`);
      updatesSocket.addEventListener("open", () => {
        window.clearTimeout(updatesRetry);
        Promise.all([loadPrompts(), loadNotifications()])
          .catch((error) => toast(error.message || "Không tải được cập nhật.", true));
      });
      updatesSocket.addEventListener("message", (event) => {
        const message = JSON.parse(event.data);
        if (message.type === "status" && message.status !== "waiting_input" && pageSafeToReload()) {
          window.clearTimeout(reloadTimer);
          reloadTimer = window.setTimeout(() => { if (pageSafeToReload()) window.location.reload(); }, 450);
        }
        if (message.type === "prompt") {
          toast(message.prompt?.user_acc
            ? `Có yêu cầu mới cho lượt #${message.prompt.run_id} của ${message.prompt.user_acc}.`
            : `Có yêu cầu cần trả lời ở lượt #${message.prompt?.run_id || ""}.`, false, "info");
          loadPrompts(true).catch((error) => toast(error.message, true));
        }
        if (message.type === "prompt_closed") {
          loadPrompts(false).catch((error) => toast(error.message, true));
        }
        if (message.type === "notification") {
          const notice = message.notification || {};
          promptButton?.classList.add("has-new");
          window.setTimeout(() => promptButton?.classList.remove("has-new"), 1600);
          toast(notice.title || "Bạn có thông báo mới.", false, "info");
          loadNotifications().catch((error) => toast(error.message, true));
          if (notice.kind === "user_approved" && document.querySelector("[data-pending-access]")) {
            window.location.reload();
          }
        }
      });
      updatesSocket.addEventListener("close", () => {
        updatesRetry = window.setTimeout(connectUpdates, 1500);
      });
      updatesSocket.addEventListener("error", () => updatesSocket?.close());
    };
    connectUpdates();
  }
})();
