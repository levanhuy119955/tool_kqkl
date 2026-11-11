/* Task 7 – Cấu hình chấm (giống cau_hinh_ui.open_profile_editor của tool desktop) + Lịch sử chấm.
   Dữ liệu qua /api/task7/groups/<nhóm>/...; kiểm tra hợp lệ cuối cùng do máy chủ làm bằng cau_hinh_cham.validate. */
(() => {
  const editorRoot = document.querySelector("[data-task7-editor]");
  const historyRoot = document.querySelector("[data-task7-history]");
  if (!editorRoot && !historyRoot) return;

  const csrf = document.body.dataset.csrf || "";
  const isAdmin = document.body.dataset.isAdmin === "true";
  const toast = (message, isError = false, kind = "") => {
    if (window.ppcToast) window.ppcToast(message, isError, kind);
    else window.alert(message);
  };
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const button = (text, className, tip, onClick) => {
    const node = el("button", className || "button-secondary", text);
    node.type = "button";
    if (tip) node.dataset.ppcTitle = tip;
    if (onClick) node.addEventListener("click", onClick);
    return node;
  };
  const errorText = (detail, fallback) => {
    if (!detail) return fallback;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((item) => item.msg || String(item)).join("; ");
    if (detail.errors?.length) return `${detail.message || fallback}\n• ${detail.errors.join("\n• ")}`;
    return detail.message || fallback;
  };
  // Dùng chung cho Task 7 và Task 7.1 (mỗi task 1 kho cấu hình chấm riêng): data-scoring="task7" | "task71"
  const KIND = (editorRoot || historyRoot).dataset.scoring === "task71" ? "task71" : "task7";
  const LABEL = KIND === "task71" ? "Task 7.1" : "Task 7";
  const OTHER_LABEL = KIND === "task71" ? "Task 7" : "Task 7.1";
  const CONFIG_TASK_ID = KIND === "task71" ? "ra_soat_log_nkxl_71" : "ra_soat_log_nkxl";
  const withKind = (url) => (url.startsWith("/api/task7/") ? `${url}${url.includes("?") ? "&" : "?"}scoring=${KIND}` : url);
  const api = async (rawUrl, options = {}) => {
    const url = withKind(rawUrl);
    const init = {method: options.method || "GET", headers: {}};
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (init.method !== "GET") init.headers["X-CSRF-Token"] = csrf;
    const response = await fetch(url, init);
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) {
      const error = new Error(errorText(data.detail, "Máy chủ báo lỗi."));
      error.errors = data.detail?.errors || [];
      throw error;
    }
    return data;
  };
  const parseGroups = (root) => {
    try { return JSON.parse(root.dataset.groups || "[]"); } catch { return []; }
  };
  const formatDate = (value, withTime = true) => {
    if (!value) return "";
    const text = String(value);
    const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) || text.includes("T") ? text : text.replace(" ", "T"));
    if (Number.isNaN(date.getTime())) return text;
    return new Intl.DateTimeFormat("vi-VN", withTime
      ? {day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh"}
      : {day: "2-digit", month: "2-digit", year: "numeric", timeZone: "Asia/Ho_Chi_Minh"}).format(date);
  };
  const clone = (value) => JSON.parse(JSON.stringify(value ?? null));
  const openDialog = (title, buildBody, options = {}) => {
    const dialog = el("dialog", `t7-dialog${options.wide ? " is-wide" : ""}`);
    const heading = el("div", "dialog-heading");
    heading.append(el("h2", "", title));
    const close = button("×", "icon-button", "Đóng", () => dialog.close());
    close.setAttribute("aria-label", "Đóng");
    heading.append(close);
    const body = el("div", "t7-dialog-body");
    dialog.append(heading, body);
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove());
    buildBody(body, dialog);
    dialog.showModal();
    return dialog;
  };
  const confirmBox = (message) => window.confirm(message);

  // ===================== Hằng số giống cau_hinh_cham.py / cau_hinh_ui.py =====================
  const KIEU_LABEL = {danh_gia: "Đánh giá", phan_loai: "Phân loại", nhan_xet: "Nhận xét"};
  const SYS_COLS = [
    ["chieu_goi", "Chiều gọi", "Gọi vào / gọi ra (tool đọc từ tên file ghi âm)."],
    ["nkxl", "NKXL (CCS)", "Nhật ký xử lý tool lấy từ hồ sơ CCS khớp cuộc gọi."],
    ["link_ccs", "Link hồ sơ CCS", "Đường dẫn hồ sơ khách hàng trên CCS."],
    ["diem", "Điểm", "100 trừ điểm các cột Đánh giá KHÔNG ĐẠT."],
    ["xep_loai", "Xếp loại", "Theo thang xếp loại bên dưới (lỗi nghiêm trọng → KHÔNG ĐẠT)."],
    ["loi_tru", "Lỗi trừ điểm", "Liệt kê các cột bị trừ điểm."],
    ["ket_luan", "Kết luận chung", "AI tóm tắt 1–3 câu về cuộc gọi."],
  ];
  const SHIFTS = [
    ["", "Cả ngày (mặc định)"],
    ["Cả ngày (07h30 - 18h00)", "Cả ngày (07h30 - 18h00)"],
    ["Ca sáng (07h30 - 12h00)", "Ca sáng (07h30 - 12h00)"],
    ["Ca chiều (13h00 - 17h00)", "Ca chiều (13h00 - 17h00)"],
    ["Ngoài giờ (Từ 17h00)", "Ngoài giờ (Từ 17h00)"],
  ];
  const DIRECTIONS = [["ca_hai", "Cả gọi vào và gọi ra"], ["goi_vao", "Chỉ cuộc KH gọi vào"], ["goi_ra", "Chỉ cuộc NV gọi ra"]];
  const KIND_HELP = {
    danh_gia: [
      "ĐÁNH GIÁ – chấm NV làm ĐÚNG hay SAI 1 tiêu chí (thái độ, lời chào, chuyên môn, remote bảo mật…). AI trả 1 trong 4 kết luận: " +
      "ĐẠT · KHÔNG ĐẠT · KHÔNG PHÁT SINH (cuộc gọi không có tình huống để xét, vd không remote thì cột 'Remote bảo mật' = KHÔNG PHÁT SINH) · " +
      "CHƯA ĐỦ CĂN CỨ (nghe không rõ / không chắc chắn). Kèm nhận xét + dẫn chứng câu nói và mốc thời gian. Có thể đặt điểm trừ và lỗi nghiêm trọng.\n" +
      "Ô Excel ví dụ: KHÔNG ĐẠT (-10) | NV ngắt lời KH 2 lần | Dẫn chứng: [01:12] \"Chị để em nói đã\"",
      "Prompt / điều kiện đánh giá (không bắt buộc – để trống thì AI tự đánh giá như nhân viên hậu kiểm, dựa vào tên cột):",
      "VD: KHÔNG ĐẠT khi NV cáu gắt, to tiếng, chen lời KH, đổ lỗi cho KH. ĐẠT khi lịch sự, kiên nhẫn. KH không bức xúc → KHÔNG PHÁT SINH.",
    ],
    phan_loai: [
      "PHÂN LOẠI – KHÔNG chấm đúng / sai, chỉ XẾP cuộc gọi vào 1 nhóm để thống kê. Ví dụ cột 'Dịch vụ' (CKS / IVAN / Hóa đơn điện tử…), " +
      "'Kết quả cuộc gọi' (Đồng ý gia hạn / Hẹn gọi lại / Từ chối). Nhập các nhóm vào ô 'Danh sách giá trị', cách nhau dấu ; → AI chỉ được chọn " +
      "1 trong danh sách. Để trống danh sách → AI tự ghi ngắn gọn. Không trừ điểm; sheet Tổng hợp đếm số cuộc theo từng giá trị.",
      "Prompt / cách phân loại (không bắt buộc – dùng khi cần nói rõ chọn nhóm nào trong trường hợp nào):",
      "VD (giá trị: Đồng ý gia hạn; Hẹn gọi lại; Từ chối; Không liên lạc được): chọn theo câu trả lời CUỐI CÙNG của KH. KH nói 'để chị hỏi sếp đã' → Hẹn gọi lại.",
    ],
    nhan_xet: [
      "NHẬN XÉT – AI viết 1 đoạn văn tự do theo yêu cầu, không kết luận đạt / không đạt, không điểm. Ví dụ cột 'Tóm tắt cuộc gọi', " +
      "'Đề xuất coaching cho NV', 'Ý kiến / phàn nàn của KH'. Chỉ hiện ở sheet Chi tiết cuộc gọi, không vào thống kê.",
      "Prompt / yêu cầu nhận xét (không bắt buộc – để trống thì AI tự viết theo tên cột):",
      "VD (cột 'Đề xuất coaching'): nêu tối đa 2 điểm NV cần cải thiện nhất, mỗi điểm 1 câu, kèm mốc thời gian.",
    ],
  };
  const TABS = [
    ["info", "Thông tin", "Tên cấu hình, phòng ban, mô tả."],
    ["staff", "Nhân viên & nguồn gọi", "Danh sách NV, ca, dung lượng file, chiều gọi của riêng cấu hình này."],
    ["context", "Bối cảnh chung", "Quy định / kiến thức dùng chung cho mọi cột (viết 1 lần)."],
    ["columns", "Cột chấm", "Các cột chấm tự thêm: tên, kiểu, prompt / điều kiện, điểm trừ, Bật / Tắt."],
    ["system", "Cột hệ thống & xếp loại", "Cột tool tự điền (chiều gọi, NKXL, điểm…) và thang xếp loại."],
    ["prompt", "Xem prompt", "Prompt đầy đủ gửi AI, sinh từ cấu hình đang sửa."],
    ["versions", "Phiên bản", "Lịch sử các lần lưu: xem, so sánh, khôi phục."],
  ];

  // ===================================== TRÌNH SỬA CẤU HÌNH =====================================
  const initEditor = (root) => {
    const groups = parseGroups(root);
    const state = {
      groupId: groups[0]?.id || null, profiles: [], activeId: "", canEdit: false,
      selectedId: "", saved: null, draft: null, dirty: false, tab: "info", errors: [],
      model: {field: null, value: "", options: []},
    };
    root.replaceChildren();
    if (!groups.length) {
      root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền dùng Task 7."));
      return;
    }
    const shell = el("div", "t7-shell");
    const side = el("aside", "t7-side task-panel");
    const main = el("section", "t7-main task-panel");
    shell.append(side, main);
    root.append(shell);

    const markDirty = () => {
      state.dirty = JSON.stringify(state.draft) !== JSON.stringify(state.saved);
      renderFooter();
    };
    const selected = () => state.profiles.find((item) => String(item.id) === state.selectedId) || null;
    const canEdit = () => state.canEdit;

    // ---------- Thanh bên: nhóm, danh sách cấu hình, mô hình AI ----------
    const renderSide = () => {
      side.replaceChildren();
      const head = el("div", "section-heading");
      const title = el("div");
      title.append(el("h2", "", "Cấu hình chấm"), el("p", "", `Kho riêng ${LABEL} của nhóm.`));
      head.append(title);
      const help = button("?", "help-button", "Giải thích cấu hình chấm", () => openHelp());
      head.append(help);
      side.append(head);
      if (groups.length > 1) {
        const label = el("label", "t7-inline-label", "Nhóm");
        const select = el("select");
        groups.forEach((group) => select.add(new Option(group.name, group.id, false, String(group.id) === String(state.groupId))));
        select.dataset.ppcTitle = "Mỗi nhóm có kho cấu hình chấm riêng.";
        select.addEventListener("change", () => {
          if (state.dirty && !confirmBox("Cấu hình đang sửa chưa lưu. Bỏ thay đổi và chuyển nhóm?")) {
            select.value = state.groupId;
            return;
          }
          state.groupId = select.value;
          state.selectedId = "";
          load();
        });
        label.append(select);
        side.append(label);
      }
      const list = el("div", "t7-profile-list");
      if (!state.profiles.length) list.append(el("p", "muted", "Nhóm chưa có cấu hình chấm. Bấm “＋ Tạo mới” hoặc nhập từ tool desktop ở trang Quản trị."));
      state.profiles.forEach((profile) => {
        const item = button("", `t7-profile-item${String(profile.id) === state.selectedId ? " is-active" : ""}`,
          "Mở cấu hình này để xem / sửa.", () => selectProfile(String(profile.id)));
        const name = el("strong", "", profile.ten || profile.id);
        const meta = el("span", "t7-profile-meta",
          `v${profile.phien_ban || 0} · ${profile.enabled_columns ?? (profile.cot || []).filter((c) => c.bat !== false).length} cột · ${profile.staff_count ?? (profile.nhan_vien || []).length} NV`);
        item.append(name);
        if (profile.is_default) item.append(el("span", "t7-badge is-default", "Mặc định"));
        item.append(meta);
        if (profile.phong_ban) item.append(el("span", "t7-profile-meta", profile.phong_ban));
        list.append(item);
      });
      side.append(list);
      const actions = el("div", "t7-side-actions");
      const create = button("＋ Tạo mới", "button-primary small-button",
        "Tạo cấu hình mới từ mẫu HTKT mặc định (đủ các cột chấm cơ bản), sửa lại theo nhu cầu.", () => profileAction({action: "create"}));
      const importBtn = button("Nhập JSON", "button-secondary small-button",
        "Nhập file .cauhinh.json (xuất từ web hoặc tool desktop). Danh sách NV không đi kèm file.", () => importJson());
      create.disabled = importBtn.disabled = !canEdit();
      actions.append(create, importBtn);
      side.append(actions);

      // Mô hình AI của nhóm (lưu qua cấu hình chung của task)
      const modelBox = el("section", "t7-model-box");
      modelBox.append(el("h3", "", "Mô hình AI"));
      const modelSelect = el("select");
      const options = state.model.options.length ? state.model.options : [""];
      options.forEach((option) => modelSelect.add(new Option(option || "Chưa có model trong Cấu hình hệ thống", option)));
      modelSelect.value = state.model.value || "";
      modelSelect.disabled = !canEdit() || !state.model.field || Boolean(state.model.field?.locked);
      modelSelect.dataset.ppcTitle = "Model AI dùng để chấm cho cả nhóm. Danh sách lấy từ Cấu hình hệ thống (quản trị khai báo).";
      const saveModel = button("Lưu", "button-secondary small-button", "Lưu mô hình AI cho nhóm.", async () => {
        try {
          await api(`/api/config/group/${encodeURIComponent(state.groupId)}/${CONFIG_TASK_ID}?group_id=${encodeURIComponent(state.groupId)}`, {
            method: "PUT", body: {values: {ai_model: modelSelect.value}, secrets: {}, remove_keys: []},
          });
          state.model.value = modelSelect.value;
          toast("Đã lưu mô hình AI của nhóm.");
        } catch (error) { toast(error.message, true); }
      });
      saveModel.disabled = modelSelect.disabled;
      const row = el("div", "t7-model-row");
      row.append(modelSelect, saveModel);
      modelBox.append(row);
      side.append(modelBox);
    };

    // ---------- Khung chính ----------
    const body = el("div", "t7-body");
    const footer = el("div", "t7-footer");
    const renderFooter = () => {
      footer.replaceChildren();
      const status = el("span", `t7-footer-status${state.dirty ? " is-dirty" : ""}`,
        !state.draft ? "" : state.dirty ? "● Có thay đổi chưa lưu" : `Đã lưu · phiên bản ${state.saved?.phien_ban || 0}`);
      const revert = button("Hủy thay đổi", "button-secondary", "Bỏ mọi thay đổi chưa lưu, quay về bản đã lưu.", () => {
        if (!state.dirty || !confirmBox("Bỏ mọi thay đổi chưa lưu?")) return;
        state.draft = clone(state.saved);
        state.errors = [];
        state.dirty = false;
        renderMain();
      });
      const save = button("💾 Lưu cấu hình (Ctrl+S)", "button-primary",
        "Kiểm tra rồi lưu; mỗi lần lưu tăng phiên bản và ghi lại các thay đổi.", () => saveProfile());
      revert.disabled = !state.dirty;
      save.disabled = !state.dirty || !canEdit();
      footer.append(status, revert, save);
    };
    const renderMain = () => {
      main.replaceChildren();
      const profile = state.draft;
      if (!profile) {
        main.append(el("div", "empty-state", state.profiles.length ? "Chọn một cấu hình ở bên trái." : "Chưa có cấu hình chấm."));
        return;
      }
      const meta = selected() || {};
      const header = el("div", "t7-main-head");
      const titleWrap = el("div", "t7-title");
      titleWrap.append(el("h2", "", profile.ten || "(chưa đặt tên)"));
      const badges = el("div", "t7-badges");
      badges.append(el("span", "t7-badge", `Phiên bản ${state.saved?.phien_ban || 0}`));
      if (meta.is_default) badges.append(el("span", "t7-badge is-default", "Mặc định của nhóm"));
      if (!canEdit()) badges.append(el("span", "t7-badge is-readonly", "Chỉ xem"));
      if (meta.last_editor || meta.updated_at) {
        badges.append(el("span", "t7-badge is-muted", `Sửa ${formatDate(meta.updated_at)}${meta.last_editor ? ` · ${meta.last_editor}` : ""}`));
      }
      titleWrap.append(badges);
      const tools = el("div", "t7-head-actions");
      const id = String(meta.id || profile.id);
      const actionButtons = [
        ["Đặt làm mặc định", `Các lượt ${LABEL} mới của nhóm chọn sẵn cấu hình này.`, () => profileAction({action: "default", profile_id: id}), meta.is_default],
        ["Nhân bản", "Tạo bản sao (tên thêm '(Bản sao)') để thử nghiệm mà không đụng cấu hình đang dùng.", () => profileAction({action: "clone", profile_id: id})],
        ["Đổi tên", "Đổi tên cấu hình (tăng phiên bản).", () => renameProfile(id)],
        ["Xóa", "Xóa cấu hình và lịch sử phiên bản của nó. Không xóa được cấu hình mặc định.", () => deleteProfile(id), meta.is_default, "button-danger small-button"],
      ];
      actionButtons.forEach(([text, tip, onClick, disabled, className]) => {
        const node = button(text, className || "button-secondary small-button", tip, onClick);
        node.disabled = !canEdit() || Boolean(disabled);
        tools.append(node);
      });
      const exportLink = el("a", "button-secondary small-button", "Xuất JSON");
      exportLink.href = withKind(`/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles/${encodeURIComponent(id)}/export`);
      exportLink.dataset.ppcTitle = "Tải file .cauhinh.json để gửi phòng khác hoặc nhập vào tool desktop (không kèm danh sách NV).";
      tools.append(exportLink);
      header.append(titleWrap, tools);
      main.append(header);

      if (state.errors.length) {
        const box = el("div", "notice error t7-errors");
        box.append(el("strong", "", "Chưa lưu được – cần sửa:"));
        const list = el("ul");
        state.errors.forEach((item) => list.append(el("li", "", item)));
        box.append(list);
        main.append(box);
      }

      const nav = el("nav", "t7-tabs");
      nav.setAttribute("role", "tablist");
      TABS.forEach(([key, label, tip]) => {
        const tab = button(label, `t7-tab${state.tab === key ? " is-active" : ""}`, tip, () => {
          state.tab = key;
          renderMain();
        });
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-selected", String(state.tab === key));
        nav.append(tab);
      });
      main.append(nav);
      body.replaceChildren();
      ({info: renderInfo, staff: renderStaff, context: renderContext, columns: renderColumns,
        system: renderSystem, prompt: renderPrompt, versions: renderVersions}[state.tab] || renderInfo)(body, profile);
      main.append(body, footer);
      renderFooter();
    };

    const textField = (labelText, value, onInput, options = {}) => {
      const label = el("label", `t7-field${options.wide ? " is-wide" : ""}`);
      label.append(el("span", "t7-field-label", labelText));
      const input = options.multiline ? el("textarea") : el("input");
      if (options.multiline) input.rows = options.rows || 4;
      else input.type = options.type || "text";
      if (options.min !== undefined) input.min = String(options.min);
      if (options.max !== undefined) input.max = String(options.max);
      if (options.placeholder) input.placeholder = options.placeholder;
      input.value = value ?? "";
      input.disabled = !canEdit();
      if (options.tip) input.dataset.ppcTitle = options.tip;
      input.addEventListener("input", () => { onInput(input.value); markDirty(); });
      label.append(input);
      if (options.help) label.append(el("small", "config-field-help", options.help));
      return label;
    };
    const selectField = (labelText, value, choices, onChange, tip) => {
      const label = el("label", "t7-field");
      label.append(el("span", "t7-field-label", labelText));
      const select = el("select");
      choices.forEach(([choice, text]) => select.add(new Option(text, choice)));
      select.value = value ?? "";
      select.disabled = !canEdit();
      if (tip) select.dataset.ppcTitle = tip;
      select.addEventListener("change", () => { onChange(select.value); markDirty(); });
      label.append(select);
      return label;
    };

    // ---------- Tab: Thông tin ----------
    const renderInfo = (container, profile) => {
      const grid = el("div", "t7-form-grid");
      grid.append(
        textField("Tên cấu hình", profile.ten, (value) => { profile.ten = value; },
          {tip: "Tên hiện ở ô chọn cấu hình khi chạy Task 7, vd 'HTKT Phòng 1', 'Gia hạn CKS'."}),
        textField("Phòng ban", profile.phong_ban, (value) => { profile.phong_ban = value; },
          {tip: "Ghi vào prompt ('nhân viên hậu kiểm của …') và sheet Tổng hợp."}),
        textField("Mô tả", profile.mo_ta, (value) => { profile.mo_ta = value; },
          {multiline: true, rows: 4, wide: true, tip: "Ghi chú cho người dùng: cấu hình dùng cho việc gì."}),
      );
      container.append(grid);
      container.append(el("p", "muted", `Phiên bản hiện tại: ${state.saved?.phien_ban || 0} (tự tăng mỗi lần Lưu). ` +
        `Cấu hình thuộc kho ${LABEL} của nhóm – không ảnh hưởng ${OTHER_LABEL} và tool desktop.`));
    };

    // ---------- Tab: Nhân viên & nguồn gọi ----------
    const renderStaff = (container, profile) => {
      profile.nhan_vien = Array.isArray(profile.nhan_vien) ? profile.nhan_vien : [];
      profile.nguon = profile.nguon && typeof profile.nguon === "object" ? profile.nguon : {};
      const staff = profile.nhan_vien;
      const source = profile.nguon;
      container.append(el("p", "muted", KIND === "task71"
        ? "Task 7.1 dùng danh sách NV để nhận NV theo máy lẻ trong tên file ghi âm. Xuất cấu hình gửi phòng khác sẽ KHÔNG kèm danh sách NV."
        : "Task 7 tự quét đúng các NV này. Xuất cấu hình gửi phòng khác sẽ KHÔNG kèm danh sách NV."));
      const toolbar = el("div", "t7-table-toolbar");
      const search = el("input");
      search.type = "search";
      search.placeholder = "Tìm acc / máy lẻ…";
      search.dataset.ppcTitle = "Lọc nhanh bảng nhân viên.";
      const counter = el("span", "muted");
      const add = button("＋ Thêm nhân viên", "button-secondary small-button", "Thêm 1 dòng nhân viên ở cuối bảng.", () => {
        staff.push({acc: "", ext: "", bat: true, so_log: 1, sdt: ""});
        markDirty();
        drawRows();
        tableBody.lastElementChild?.querySelector("input")?.focus();
      });
      const allOn = button("Bật hết", "button-secondary small-button", "Tick rà soát cho mọi NV.", () => {
        staff.forEach((row) => { row.bat = true; });
        markDirty(); drawRows();
      });
      const allOff = button("Tắt hết", "button-secondary small-button", "Bỏ tick rà soát mọi NV.", () => {
        staff.forEach((row) => { row.bat = false; });
        markDirty(); drawRows();
      });
      add.disabled = allOn.disabled = allOff.disabled = !canEdit();
      toolbar.append(search, counter, allOn, allOff, add);
      container.append(toolbar);
      const wrap = el("div", "table-wrap t7-grid-wrap");
      const table = el("table", "t7-grid");
      table.innerHTML = "<thead><tr><th>#</th><th>Rà soát</th><th>Acc CCS</th><th>Máy lẻ</th><th>Số log</th><th>SĐT chỉ định</th><th></th></tr></thead>";
      const tableBody = el("tbody");
      table.append(tableBody);
      wrap.append(table);
      container.append(wrap);
      const cellInput = (row, key, type, tip, width) => {
        const input = el("input");
        input.type = type;
        input.value = row[key] ?? "";
        input.disabled = !canEdit();
        input.dataset.ppcTitle = tip;
        if (width) input.style.width = width;
        if (type === "number") { input.min = "1"; input.max = "1000"; }
        input.addEventListener("input", () => {
          row[key] = type === "number" ? Number(input.value) : input.value.trim();
          markDirty();
          validateRows();
        });
        return input;
      };
      const validateRows = () => {
        const accs = new Map();
        const exts = new Map();
        staff.forEach((row) => {
          const acc = String(row.acc || "").trim().toLowerCase();
          const ext = String(row.ext || "").trim().toLowerCase();
          if (acc) accs.set(acc, (accs.get(acc) || 0) + 1);
          if (ext) exts.set(ext, (exts.get(ext) || 0) + 1);
        });
        Array.from(tableBody.children).forEach((tr) => {
          const row = staff[Number(tr.dataset.index)];
          if (!row) return;
          const acc = String(row.acc || "").trim().toLowerCase();
          const ext = String(row.ext || "").trim().toLowerCase();
          const accInput = tr.querySelector("[data-key=acc]");
          const extInput = tr.querySelector("[data-key=ext]");
          const countInput = tr.querySelector("[data-key=so_log]");
          accInput?.classList.toggle("is-invalid", !acc || !/^[a-z0-9_.-]+$/i.test(acc) || accs.get(acc) > 1);
          extInput?.classList.toggle("is-invalid", Boolean(ext) && exts.get(ext) > 1);
          countInput?.classList.toggle("is-invalid", !(Number(row.so_log) >= 1 && Number(row.so_log) <= 1000));
        });
        const on = staff.filter((row) => row.bat !== false).length;
        counter.textContent = `${staff.length} NV · ${on} đang rà soát`;
      };
      const drawRows = () => {
        tableBody.replaceChildren();
        const query = search.value.trim().toLowerCase();
        staff.forEach((row, index) => {
          if (query && !`${row.acc} ${row.ext}`.toLowerCase().includes(query)) return;
          const tr = el("tr");
          tr.dataset.index = String(index);
          tr.append(el("td", "t7-num", String(index + 1)));
          const onCell = el("td", "t7-center");
          const on = el("input");
          on.type = "checkbox";
          on.checked = row.bat !== false;
          on.disabled = !canEdit();
          on.dataset.ppcTitle = "Tick = rà soát NV này trong lượt chạy.";
          on.addEventListener("change", () => { row.bat = on.checked; markDirty(); validateRows(); });
          onCell.append(on);
          tr.append(onCell);
          [["acc", "text", "Tài khoản CCS của NV (chữ, số, . _ -)."], ["ext", "text", "Máy lẻ của NV (dùng nhận cuộc gọi theo tên file)."],
            ["so_log", "number", "Số cuộc gọi cần chấm cho NV này (1–1000)."], ["sdt", "tel", "SĐT khách hàng chỉ định chấm (không bắt buộc)."]]
            .forEach(([key, type, tip]) => {
              const td = el("td");
              const input = cellInput(row, key, type, tip, key === "so_log" ? "5rem" : "");
              input.dataset.key = key;
              td.append(input);
              tr.append(td);
            });
          const actions = el("td", "t7-center");
          const remove = button("✖", "icon-button t7-danger-icon", `Xóa ${row.acc || "dòng này"}.`, () => {
            staff.splice(index, 1);
            markDirty();
            drawRows();
          });
          remove.disabled = !canEdit();
          actions.append(remove);
          tr.append(actions);
          tableBody.append(tr);
        });
        if (!staff.length) {
          const tr = el("tr");
          const td = el("td", "muted", "Chưa có nhân viên – bấm “＋ Thêm nhân viên”.");
          td.colSpan = 7;
          tr.append(td);
          tableBody.append(tr);
        }
        validateRows();
      };
      search.addEventListener("input", drawRows);
      drawRows();

      container.append(el("h3", "t7-section-title", "Nguồn cuộc gọi"));
      const grid = el("div", "t7-form-grid is-compact");
      grid.append(
        selectField("Ca làm việc", source.ca || "", SHIFTS, (value) => { source.ca = value; }, "Chỉ lấy cuộc gọi trong ca đã chọn."),
        textField("Dung lượng tối thiểu (KB)", source.min_kb ?? 300, (value) => { source.min_kb = Number(value); },
          {type: "number", min: 0, max: 100000, tip: "Bỏ qua file ghi âm nhỏ hơn mức này (cuộc quá ngắn)."}),
        textField("Dung lượng tối đa (KB)", source.max_kb ?? 1000, (value) => { source.max_kb = Number(value); },
          {type: "number", min: 0, max: 100000, tip: "Bỏ qua file ghi âm lớn hơn mức này (cuộc quá dài, tốn AI)."}),
        selectField("Chiều gọi", source.chieu || "ca_hai", DIRECTIONS, (value) => { source.chieu = value; },
          "Lọc theo chiều cuộc gọi (máy lẻ đứng trước trong tên file = gọi ra)."),
      );
      container.append(grid);
    };

    // ---------- Tab: Bối cảnh chung ----------
    const renderContext = (container, profile) => {
      container.append(el("p", "muted",
        "Quy định / kiến thức dùng chung cho MỌI cột (viết 1 lần, AI áp dụng khi chấm từng cột). Ví dụ: quy chuẩn lời chào, danh sách dịch vụ, " +
        "bảng giá, quy chuẩn ghi NKXL, các lưu ý nghiệp vụ. Không bắt buộc. Tool đã tự thêm sẵn: chỉ dựa vào nội dung nghe được, KHÔNG ĐẠT phải có " +
        "dẫn chứng + mốc thời gian, không rõ → CHƯA ĐỦ CĂN CỨ (không cần viết lại các ý này)."));
      const area = el("textarea", "t7-context");
      area.rows = 18;
      area.value = profile.boi_canh || "";
      area.disabled = !canEdit();
      area.dataset.ppcTitle = "Bối cảnh chung – áp dụng cho mọi cột.";
      area.addEventListener("input", () => { profile.boi_canh = area.value; markDirty(); });
      container.append(area);
    };

    // ---------- Tab: Cột chấm ----------
    const nextColId = (profile) => {
      const used = (profile.cot || []).map((col) => Number(String(col.id || "").slice(1)) || 0);
      const next = Math.max(Number(profile.next_col) || 1, ...used.map((value) => value + 1), 1);
      profile.next_col = next + 1;
      return `c${next}`;
    };
    const renderColumns = (container, profile) => {
      profile.cot = Array.isArray(profile.cot) ? profile.cot : [];
      const toolbar = el("div", "t7-table-toolbar");
      toolbar.append(el("p", "muted", "Cột cố định luôn có: Acc · Link log · Bóc băng. Các cột dưới đây do bạn tự thêm – mỗi cột 1 prompt / điều kiện riêng; " +
        "tắt ô Bật để tạm không chấm cột đó (không mất prompt)."));
      const add = button("＋ Thêm cột", "button-primary small-button", "Thêm cột chấm mới ở cuối.", () => editColumn(profile, null, () => renderMain()));
      add.disabled = !canEdit();
      toolbar.append(add);
      container.append(toolbar);
      const wrap = el("div", "table-wrap t7-grid-wrap");
      const table = el("table", "t7-grid t7-columns");
      table.innerHTML = "<thead><tr><th>#</th><th>Bật</th><th>Tên cột</th><th>Kiểu</th><th>Điểm trừ</th><th>Nghiêm trọng</th>" +
        "<th>Điều kiện / prompt</th><th>Thao tác</th></tr></thead>";
      const tbody = el("tbody");
      table.append(tbody);
      wrap.append(table);
      container.append(wrap);
      if (!profile.cot.length) {
        const tr = el("tr");
        const td = el("td", "muted", "Chưa có cột nào – bấm “＋ Thêm cột”.");
        td.colSpan = 8;
        tr.append(td);
        tbody.append(tr);
      }
      profile.cot.forEach((col, index) => {
        const on = col.bat !== false;
        const tr = el("tr", on ? "" : "is-off");
        tr.append(el("td", "t7-num", String(index + 1)));
        const onCell = el("td", "t7-center");
        const toggle = el("input");
        toggle.type = "checkbox";
        toggle.className = "t7-switch";
        toggle.checked = on;
        toggle.disabled = !canEdit();
        toggle.dataset.ppcTitle = "Bật = AI chấm và xuất cột này. Tắt = tạm bỏ cột, prompt vẫn giữ để bật lại sau.";
        toggle.addEventListener("change", () => { col.bat = toggle.checked; markDirty(); renderMain(); });
        onCell.append(toggle);
        tr.append(onCell);
        const name = el("td", "t7-col-name");
        name.append(el("strong", "", col.ten || "(chưa đặt tên)"));
        if (!on) name.append(el("span", "muted", " (đang tắt)"));
        tr.append(name);
        tr.append(el("td", "", KIEU_LABEL[col.kieu] || col.kieu));
        tr.append(el("td", "t7-center", col.kieu === "danh_gia" && col.diem_tru ? `-${col.diem_tru}` : ""));
        tr.append(el("td", "t7-center t7-serious", col.nghiem_trong ? "⚠ Có" : ""));
        let condition = String(col.dieu_kien || "").replace(/\s+/g, " ");
        if (col.kieu === "phan_loai" && col.gia_tri?.length) condition = `Giá trị: ${col.gia_tri.join(" | ")}${condition ? ` · ${condition}` : ""}`;
        const condCell = el("td", condition ? "t7-cond" : "t7-cond muted", condition ? (condition.length > 170 ? `${condition.slice(0, 170)}…` : condition) : "(trống – AI tự đánh giá)");
        if (condition.length > 170) condCell.dataset.ppcTitle = condition.slice(0, 600);
        tr.append(condCell);
        const actions = el("td", "t7-actions");
        const edit = button("✎ Sửa", "button-secondary small-button", "Sửa tên, kiểu, prompt, điểm trừ của cột.",
          () => editColumn(profile, col, () => renderMain()));
        const up = button("↑", "icon-button", "Đưa cột lên trên (thứ tự cột trong Excel).", () => {
          [profile.cot[index - 1], profile.cot[index]] = [profile.cot[index], profile.cot[index - 1]];
          markDirty(); renderMain();
        });
        const down = button("↓", "icon-button", "Đưa cột xuống dưới.", () => {
          [profile.cot[index + 1], profile.cot[index]] = [profile.cot[index], profile.cot[index + 1]];
          markDirty(); renderMain();
        });
        const remove = button("✖", "icon-button t7-danger-icon", "Xóa cột (nhớ bấm Lưu).", () => {
          if (!confirmBox(`Xóa cột "${col.ten}"?`)) return;
          profile.cot.splice(index, 1);
          markDirty(); renderMain();
        });
        edit.textContent = canEdit() ? "✎ Sửa" : "Xem";
        up.disabled = !canEdit() || index === 0;
        down.disabled = !canEdit() || index === profile.cot.length - 1;
        remove.disabled = !canEdit();
        actions.append(edit, up, down, remove);
        tr.append(actions);
        tbody.append(tr);
      });
    };
    const editColumn = (profile, existing, onDone) => {
      const isAdd = !existing;
      const col = existing ? clone(existing) : {id: "", ten: "", kieu: "danh_gia", dieu_kien: "", gia_tri: [], diem_tru: 0, nghiem_trong: false, bat: true};
      openDialog(isAdd ? "Thêm cột chấm" : `Sửa cột: ${existing.ten}`, (dialogBody, dialog) => {
        const editable = canEdit();
        const form = el("div", "t7-col-form");
        const name = el("input");
        name.value = col.ten;
        name.disabled = !editable;
        name.dataset.ppcTitle = "Tiêu đề cột trong Excel, vd 'Thái độ', 'Lời chào đầu'. Không có prompt thì AI dựa vào tên này để chấm.";
        const nameLabel = el("label", "t7-field is-wide");
        nameLabel.append(el("span", "t7-field-label", "Tên cột"), name);
        const kind = el("select");
        Object.entries(KIEU_LABEL).forEach(([value, text]) => kind.add(new Option(text, value)));
        kind.value = col.kieu;
        kind.disabled = !editable;
        kind.dataset.ppcTitle = "Đánh giá = chấm đúng / sai (có điểm trừ) · Phân loại = xếp vào 1 nhóm · Nhận xét = đoạn văn tự do.";
        const kindLabel = el("label", "t7-field");
        kindLabel.append(el("span", "t7-field-label", "Kiểu"), kind);
        const info = el("div", "t7-kind-help");
        const promptLabel = el("span", "t7-field-label");
        const prompt = el("textarea");
        prompt.rows = 7;
        prompt.value = col.dieu_kien || "";
        prompt.disabled = !editable;
        prompt.dataset.ppcTitle = "Viết như dặn 1 nhân viên hậu kiểm: khi nào ĐẠT, khi nào KHÔNG ĐẠT, khi nào KHÔNG PHÁT SINH.";
        const example = el("p", "t7-example");
        const promptWrap = el("label", "t7-field is-wide");
        promptWrap.append(promptLabel, prompt, example);
        const values = el("input");
        values.value = (col.gia_tri || []).join("; ");
        values.placeholder = "vd: CKS; IVAN; Hóa đơn điện tử; Khác   (để trống = AI tự ghi)";
        values.disabled = !editable;
        values.dataset.ppcTitle = "Các nhóm AI được chọn, cách nhau dấu chấm phẩy (;). Cần ít nhất 2 giá trị, nên có 'Khác'.";
        const valuesLabel = el("label", "t7-field is-wide");
        valuesLabel.append(el("span", "t7-field-label", "Danh sách giá trị (cách nhau dấu ;)"), values);
        const points = el("input");
        points.type = "number";
        points.min = "0";
        points.max = "100";
        points.value = col.diem_tru ? String(col.diem_tru) : "";
        points.disabled = !editable;
        points.dataset.ppcTitle = "Số điểm bị trừ (từ 100) khi cột này KHÔNG ĐẠT. Để trống = không tính điểm.";
        const pointsLabel = el("label", "t7-field");
        pointsLabel.append(el("span", "t7-field-label", "Điểm trừ nếu KHÔNG ĐẠT"), points);
        const serious = el("input");
        serious.type = "checkbox";
        serious.checked = Boolean(col.nghiem_trong);
        serious.disabled = !editable;
        const seriousLabel = el("label", "t7-check");
        serious.dataset.ppcTitle = "KHÔNG ĐẠT cột này → xếp loại 'KHÔNG ĐẠT – <tên cột>' dù còn bao nhiêu điểm, và vào sheet 'Cần xem lại'.";
        seriousLabel.append(serious, document.createTextNode(" Lỗi nghiêm trọng"));
        const scoreRow = el("div", "t7-inline-row");
        scoreRow.append(pointsLabel, seriousLabel);
        const enabled = el("input");
        enabled.type = "checkbox";
        enabled.checked = col.bat !== false;
        enabled.disabled = !editable;
        const enabledLabel = el("label", "t7-check");
        enabled.dataset.ppcTitle = "Tắt = tạm không chấm / không xuất cột này, prompt vẫn giữ nguyên.";
        enabledLabel.append(enabled, document.createTextNode(" Bật cột này (AI chấm và xuất ra Excel)"));
        const error = el("p", "t7-form-error");
        const sync = () => {
          const [help, label, sample] = KIND_HELP[kind.value] || KIND_HELP.danh_gia;
          info.textContent = help;
          promptLabel.textContent = label;
          example.textContent = sample;
          valuesLabel.hidden = kind.value !== "phan_loai";
          scoreRow.hidden = kind.value !== "danh_gia";
        };
        kind.addEventListener("change", sync);
        sync();
        form.append(nameLabel, kindLabel, info, promptWrap, valuesLabel, scoreRow, enabledLabel, error);
        dialogBody.append(form);
        const actions = el("div", "t7-dialog-actions");
        const cancel = button("Hủy", "button-secondary", "Đóng, không đổi gì.", () => dialog.close());
        const ok = button(isAdd ? "Thêm cột" : "Cập nhật cột", "button-primary", "Ghi thay đổi vào cấu hình đang sửa (nhớ bấm Lưu cấu hình).", () => {
          const ten = name.value.trim();
          if (!ten) { error.textContent = "Nhập tên cột."; name.focus(); return; }
          if (profile.cot.some((item) => item !== existing && String(item.ten || "").toLowerCase() === ten.toLowerCase())) {
            error.textContent = `Đã có cột "${ten}".`; name.focus(); return;
          }
          const pts = points.value.trim();
          if (kind.value === "danh_gia" && pts && !(Number.isInteger(Number(pts)) && Number(pts) >= 0 && Number(pts) <= 100)) {
            error.textContent = "Điểm trừ là số từ 0 đến 100 (để trống = không tính điểm)."; points.focus(); return;
          }
          const list = kind.value === "phan_loai" ? values.value.split(";").map((item) => item.trim()).filter(Boolean) : [];
          if (list.length === 1) { error.textContent = "Danh sách giá trị cần ít nhất 2 giá trị (hoặc để trống)."; values.focus(); return; }
          const updated = {
            ...col, ten, kieu: kind.value, dieu_kien: prompt.value.trim(), gia_tri: list,
            diem_tru: kind.value === "danh_gia" ? Number(pts || 0) : 0,
            nghiem_trong: kind.value === "danh_gia" && serious.checked, bat: enabled.checked,
          };
          delete updated.task7;
          delete updated.task71;
          if (isAdd) {
            updated.id = nextColId(profile);
            profile.cot.push(updated);
          } else {
            Object.assign(existing, updated);
          }
          markDirty();
          dialog.close();
          onDone();
        });
        ok.disabled = !editable;
        actions.append(cancel, ok);
        dialogBody.append(actions);
        setTimeout(() => name.focus(), 50);
      }, {wide: true});
    };

    // ---------- Tab: Cột hệ thống & xếp loại ----------
    const renderSystem = (container, profile) => {
      profile.cot_he_thong = profile.cot_he_thong && typeof profile.cot_he_thong === "object" ? profile.cot_he_thong : {};
      profile.thang = Array.isArray(profile.thang) ? profile.thang : [];
      container.append(el("h3", "t7-section-title", "Cột hệ thống (tool tự điền, không cần prompt)"));
      const sysGrid = el("div", "t7-sys-grid");
      SYS_COLS.forEach(([key, label, tip]) => {
        const item = el("label", "t7-check t7-sys-item");
        const box = el("input");
        box.type = "checkbox";
        box.dataset.ppcTitle = tip;
        box.checked = profile.cot_he_thong[key] !== false;
        box.disabled = !canEdit();
        box.addEventListener("change", () => { profile.cot_he_thong[key] = box.checked; markDirty(); });
        item.append(box, document.createTextNode(` ${label}`));
        sysGrid.append(item);
      });
      container.append(sysGrid);

      container.append(el("h3", "t7-section-title", "Thang xếp loại"));
      container.append(el("p", "muted", "Điểm = 100 trừ điểm các cột Đánh giá KHÔNG ĐẠT. Mốc giảm dần, không trùng, mốc cuối là 0. " +
        "Dính lỗi nghiêm trọng → xếp loại KHÔNG ĐẠT dù còn bao nhiêu điểm."));
      const wrap = el("div", "table-wrap t7-grid-wrap t7-scale-wrap");
      const table = el("table", "t7-grid");
      table.innerHTML = "<thead><tr><th>Từ điểm</th><th>Xếp loại</th><th></th></tr></thead>";
      const tbody = el("tbody");
      table.append(tbody);
      wrap.append(table);
      container.append(wrap);
      const problem = el("p", "t7-form-error");
      const check = () => {
        const mins = profile.thang.map((row) => Number(row[0]));
        const ok = mins.length && mins.every((value, index) => index === 0 || value < mins[index - 1]) && mins[mins.length - 1] === 0;
        problem.textContent = ok ? "" : "Các mốc điểm phải giảm dần, không trùng và mốc cuối cùng là 0.";
      };
      const draw = () => {
        tbody.replaceChildren();
        profile.thang.forEach((row, index) => {
          const tr = el("tr");
          const minCell = el("td");
          const min = el("input");
          min.type = "number";
          min.min = "0";
          min.max = "100";
          min.value = row[0];
          min.disabled = !canEdit();
          min.dataset.ppcTitle = "Điểm tối thiểu để đạt xếp loại này.";
          min.addEventListener("input", () => { row[0] = Number(min.value); markDirty(); check(); });
          minCell.append(min);
          const nameCell = el("td");
          const name = el("input");
          name.value = row[1];
          name.disabled = !canEdit();
          name.placeholder = "vd XUẤT SẮC";
          name.addEventListener("input", () => { row[1] = name.value; markDirty(); });
          nameCell.append(name);
          const actions = el("td", "t7-center");
          const remove = button("✖", "icon-button t7-danger-icon", "Xóa mốc này.", () => {
            profile.thang.splice(index, 1);
            markDirty(); draw();
          });
          remove.disabled = !canEdit() || profile.thang.length <= 1;
          actions.append(remove);
          tr.append(minCell, nameCell, actions);
          tbody.append(tr);
        });
        check();
      };
      draw();
      const add = button("＋ Thêm mốc", "button-secondary small-button", "Thêm 1 mốc xếp loại.", () => {
        profile.thang.push(["", ""]);
        markDirty(); draw();
      });
      const sort = button("Sắp xếp giảm dần", "button-secondary small-button", "Sắp lại các mốc theo điểm giảm dần.", () => {
        profile.thang.sort((a, b) => Number(b[0]) - Number(a[0]));
        markDirty(); draw();
      });
      add.disabled = sort.disabled = !canEdit();
      const actionRow = el("div", "t7-inline-row");
      actionRow.append(add, sort);
      container.append(actionRow, problem);
    };

    // ---------- Tab: Xem prompt ----------
    const renderPrompt = (container, profile) => {
      container.append(el("p", "muted", "Prompt đầy đủ gửi AI, sinh từ cấu hình ĐANG SỬA (kể cả phần chưa lưu). Phần khung (quy tắc chống suy đoán, " +
        "cấu trúc JSON, cách tính điểm) do tool giữ cố định."));
      const bar = el("div", "t7-inline-row");
      const refresh = button("Làm mới", "button-secondary small-button", "Sinh lại prompt từ cấu hình hiện tại.", () => load());
      const copy = button("Sao chép", "button-secondary small-button", "Sao chép prompt vào clipboard.", async () => {
        try { await navigator.clipboard.writeText(pre.textContent); toast("Đã sao chép prompt."); }
        catch { toast("Trình duyệt không cho sao chép – bôi đen và Ctrl+C.", true); }
      });
      const test = button("🧪 Chấm thử 1 file", "button-primary small-button",
        "AI chấm 1 file ghi âm theo cấu hình ĐANG SỬA (chưa cần Lưu). Không tra CCS, không ghi lịch sử; có tính phí AI như 1 log.",
        () => openTestDialog(profile));
      bar.append(refresh, copy, test);
      container.append(bar);
      const pre = el("pre", "t7-prompt", "Đang tạo prompt…");
      container.append(pre);
      const load = async () => {
        pre.textContent = "Đang tạo prompt…";
        try {
          const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles/${encodeURIComponent(profile.id)}/preview`,
            {method: "POST", body: {profile}});
          pre.textContent = data.prompt || "";
        } catch (error) {
          pre.textContent = `Không tạo được prompt: ${error.message}`;
        }
      };
      load();
    };

    // ---------- Chấm thử 1 file (giống cau_hinh_ui._open_test_dialog) ----------
    const openTestDialog = (profile) => {
      const snapshot = clone(profile);
      let runId = null;
      let timer = null;
      let shown = 0;
      openDialog(`🧪 Chấm thử 1 file – cấu hình “${snapshot.ten || ""}” (bản đang sửa)`, (dialogBody, dialog) => {
        dialogBody.append(el("p", "notice warning",
          "File ghi âm (và NKXL nếu dán) sẽ được gửi tới AI theo cấu hình hệ thống, có tính phí như 1 log bình thường. " +
          "Chấm thử không tra CCS, không ghi Excel / lịch sử; file bị xóa khỏi máy chủ ngay khi chấm xong."));
        const form = el("div", "t7-form-grid");
        const fileInput = el("input");
        fileInput.type = "file";
        fileInput.accept = ".wav,.mp3,.aac,.ogg,.flac,audio/*";
        fileInput.dataset.ppcTitle = ".wav, .mp3, .aac, .ogg, .flac – tối đa 100 MB (OpenAI chỉ đọc .wav / .mp3).";
        const fileLabel = el("label", "t7-field is-wide");
        fileLabel.append(el("span", "t7-field-label", "File ghi âm"), fileInput);
        const acc = el("input");
        acc.placeholder = "không bắt buộc";
        acc.dataset.ppcTitle = "Acc NV (tự điền theo máy lẻ trong tên file nếu khớp danh sách NV).";
        const phone = el("input");
        phone.placeholder = "không bắt buộc";
        phone.dataset.ppcTitle = "Chỉ để ghi vào prompt; chấm thử không tra CCS.";
        const when = el("input");
        when.placeholder = "dd/mm/yyyy hh:mm";
        when.dataset.ppcTitle = "Ngày giờ gọi (không bắt buộc).";
        const field = (labelText, input) => {
          const label = el("label", "t7-field");
          label.append(el("span", "t7-field-label", labelText), input);
          return label;
        };
        const nkxl = el("textarea");
        nkxl.rows = 3;
        nkxl.placeholder = "Dán nội dung nhật ký xử lý nếu muốn chấm cả các cột về NKXL; để trống thì AI không tính thiếu NKXL là lỗi NV.";
        const nkxlLabel = el("label", "t7-field is-wide");
        nkxlLabel.append(el("span", "t7-field-label", "NKXL (không bắt buộc)"), nkxl);
        form.append(fileLabel, field("NV", acc), field("SĐT KH", phone), field("Ngày giờ gọi", when), nkxlLabel);
        dialogBody.append(form);
        // Tự điền theo tên file kiểu "20260914_161957_%2B84938390941_7038.wav": ngày giờ, SĐT, máy lẻ -> acc
        fileInput.addEventListener("change", () => {
          const name = fileInput.files?.[0]?.name || "";
          const match = name.match(/(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})\d{2}_(.+?)_(\d{3,6})\./);
          if (!match) return;
          if (!when.value) when.value = `${match[3]}/${match[2]}/${match[1]} ${match[4]}:${match[5]}`;
          let decoded = match[6];
          try { decoded = decodeURIComponent(decodeURIComponent(match[6])); } catch { decoded = match[6]; }
          const rawPhone = decoded.replace(/^\+?84/, "0").replace(/\D/g, "");
          if (!phone.value && rawPhone) phone.value = rawPhone;
          const staff = (snapshot.nhan_vien || []).find((row) => String(row.ext || "") === match[7]);
          if (!acc.value && staff) acc.value = staff.acc;
        });
        const actions = el("div", "t7-inline-row");
        const run = button("▶ Chấm thử", "button-primary", "Bắt đầu chấm thử file đã chọn.", () => start());
        const stop = button("⏹ Hủy", "button-danger", "Dừng lượt chấm thử đang chạy.", async () => {
          if (!runId) return;
          try { await api(`/api/runs/${encodeURIComponent(runId)}/stop`, {method: "POST", body: {}}); }
          catch (error) { toast(error.message, true); }
        });
        stop.disabled = true;
        const status = el("span", "muted");
        actions.append(run, stop, status);
        dialogBody.append(actions);
        const output = el("pre", "t7-prompt", "Chọn file ghi âm rồi bấm ▶ Chấm thử. Kết quả từng cột sẽ hiện ở đây.");
        dialogBody.append(output);
        const finish = (message) => {
          clearInterval(timer);
          timer = null;
          run.disabled = false;
          stop.disabled = true;
          status.textContent = message;
        };
        let polling = false;      // CCS / máy chủ chậm > 1,5 s: không chồng nhiều lượt hỏi (mỗi lượt tải tới 5000 dòng log)
        const poll = async () => {
          if (polling) return;
          polling = true;
          try {
            const [log, info] = await Promise.all([
              api(`/api/runs/${encodeURIComponent(runId)}/log?tail=5000`),
              api(`/api/runs/${encodeURIComponent(runId)}`),
            ]);
            const lines = log.lines || [];
            if (lines.length !== shown) {
              output.textContent = lines.map((line) => line.text).join("\n");
              output.scrollTop = output.scrollHeight;
              shown = lines.length;
            }
            const current = info.run || {};
            status.textContent = `Lượt #${runId} · ${current.status_label || current.status || ""}`;
            if (["completed", "failed", "stopped"].includes(current.status)) {
              finish(current.status === "completed" ? `Xong · ${current.summary || ""}`
                : current.status === "failed" ? `Lỗi: ${current.error || "xem log phía trên"}` : "Đã hủy.");
            }
          } catch (error) {
            finish(error.message);
          } finally {
            polling = false;
          }
        };
        const start = async () => {
          const file = fileInput.files?.[0];
          if (!file) { toast("Chọn 1 file ghi âm trước.", true); return; }
          if (file.size > 100 * 1024 * 1024) { toast("File quá lớn (tối đa 100 MB).", true); return; }
          if (when.value.trim() && !/^\d{2}\/\d{2}\/\d{4}( \d{2}:\d{2})?$/.test(when.value.trim())) {
            toast("Ngày giờ gọi phải có dạng dd/mm/yyyy hh:mm (hoặc để trống).", true); return;
          }
          const data = new FormData();
          data.append("file", file);
          data.append("profile", JSON.stringify(snapshot));
          data.append("acc", acc.value.trim());
          data.append("phone", phone.value.trim());
          data.append("call_time", when.value.trim());
          data.append("nkxl", nkxl.value.trim());
          run.disabled = true;
          status.textContent = "Đang tải file lên…";
          output.textContent = "";
          shown = 0;
          try {
            const response = await fetch(withKind(`/api/task7/groups/${encodeURIComponent(state.groupId)}/test-run`), {
              method: "POST", headers: {"X-CSRF-Token": csrf}, body: data,
            });
            let result = {};
            try { result = await response.json(); } catch { result = {}; }
            if (!response.ok) throw new Error(errorText(result.detail, "Không tạo được lượt chấm thử."));
            runId = result.run?.id;
            stop.disabled = false;
            status.textContent = `Lượt #${runId} · đang chờ`;
            timer = setInterval(poll, 1500);
            poll();
          } catch (error) {
            finish("");
            output.textContent = error.message;
            toast(error.message, true);
          }
        };
        dialog.addEventListener("close", () => { if (timer) clearInterval(timer); });
      }, {wide: true});
    };

    // ---------- Tab: Phiên bản ----------
    const renderVersions = (container, profile) => {
      const base = `/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles/${encodeURIComponent(profile.id)}`;
      container.append(el("p", "muted", "Mỗi lần Lưu tạo 1 phiên bản. Khôi phục = tạo phiên bản MỚI giống bản cũ (lịch sử vẫn giữ); " +
        "danh sách NV và nguồn gọi hiện tại được giữ nguyên khi khôi phục."));
      if (state.dirty) container.append(el("p", "notice warning", "Bạn đang có thay đổi chưa lưu – hãy Lưu hoặc Hủy trước khi khôi phục."));
      const compareBar = el("div", "t7-inline-row");
      const first = el("select");
      const second = el("select");
      first.dataset.ppcTitle = "Bản cũ cần so sánh.";
      second.dataset.ppcTitle = "Bản mới cần so sánh.";
      const compare = button("So sánh", "button-secondary small-button", "Hiện các thay đổi giữa 2 phiên bản.", () => showCompare());
      compareBar.append(el("span", "", "So sánh"), first, el("span", "", "với"), second, compare);
      container.append(compareBar);
      const list = el("div", "table-wrap t7-grid-wrap");
      container.append(list);
      const diff = el("div", "t7-diff");
      container.append(diff);
      let versions = [];
      const showCompare = async () => {
        diff.replaceChildren(el("p", "muted", "Đang so sánh…"));
        try {
          const data = await api(`${base}/compare?first=${encodeURIComponent(first.value)}&second=${encodeURIComponent(second.value)}`);
          diff.replaceChildren();
          diff.append(el("h3", "t7-section-title", `v${first.value} → v${second.value}`));
          const summary = el("ul", "t7-diff-summary");
          (data.summary || []).forEach((line) => summary.append(el("li", "", line)));
          diff.append(summary);
          const table = el("table", "t7-grid");
          table.innerHTML = "<thead><tr><th>Cột</th><th>Trạng thái</th><th>Thay đổi</th></tr></thead>";
          const tbody = el("tbody");
          (data.columns || []).forEach((row) => {
            const labels = {same: "Giữ nguyên", changed: "Đã sửa", only_old: "Đã xóa", only_cur: "Thêm mới"};
            const tr = el("tr", `t7-diff-${row.status}`);
            tr.append(el("td", "", (row.cur || row.old || {}).ten || ""), el("td", "", labels[row.status] || row.status),
              el("td", "", (row.changes || []).join("; ")));
            tbody.append(tr);
          });
          table.append(tbody);
          diff.append(table);
        } catch (error) {
          diff.replaceChildren(el("p", "notice error", error.message));
        }
      };
      const viewVersion = async (version) => {
        try {
          const data = await api(`${base}/versions/${encodeURIComponent(version)}`);
          const snapshot = data.profile || {};
          openDialog(`Phiên bản ${version} – ${snapshot.ten || ""}`, (dialogBody) => {
            dialogBody.append(el("p", "muted", `Phòng ban: ${snapshot.phong_ban || "—"} · ${(snapshot.cot || []).length} cột · ${(snapshot.nhan_vien || []).length} NV`));
            if (snapshot.boi_canh) {
              dialogBody.append(el("h3", "t7-section-title", "Bối cảnh chung"), el("pre", "t7-prompt is-short", snapshot.boi_canh));
            }
            const table = el("table", "t7-grid");
            table.innerHTML = "<thead><tr><th>#</th><th>Bật</th><th>Tên cột</th><th>Kiểu</th><th>Điểm trừ</th><th>Điều kiện / prompt</th></tr></thead>";
            const tbody = el("tbody");
            (snapshot.cot || []).forEach((col, index) => {
              const tr = el("tr", col.bat === false ? "is-off" : "");
              tr.append(el("td", "t7-num", String(index + 1)), el("td", "t7-center", col.bat === false ? "Tắt" : "Bật"),
                el("td", "", col.ten || ""), el("td", "", KIEU_LABEL[col.kieu] || col.kieu || ""),
                el("td", "t7-center", col.diem_tru ? `-${col.diem_tru}${col.nghiem_trong ? " ⚠" : ""}` : ""),
                el("td", "t7-cond", col.dieu_kien || ""));
              tbody.append(tr);
            });
            table.append(tbody);
            const wrap = el("div", "table-wrap");
            wrap.append(table);
            dialogBody.append(wrap);
          }, {wide: true});
        } catch (error) { toast(error.message, true); }
      };
      const restore = async (version) => {
        if (state.dirty) { toast("Hãy Lưu hoặc Hủy thay đổi đang sửa trước khi khôi phục.", true); return; }
        if (!confirmBox(`Khôi phục cấu hình về phiên bản ${version}? Sẽ tạo phiên bản mới, lịch sử cũ vẫn giữ.`)) return;
        try {
          const data = await api(`${base}/versions/${encodeURIComponent(version)}/restore`, {method: "POST", body: {}});
          toast(data.notice || "Đã khôi phục.");
          await load(String(profile.id));
        } catch (error) { toast(error.message, true); }
      };
      (async () => {
        list.replaceChildren(el("p", "muted", "Đang tải phiên bản…"));
        try {
          const data = await api(`${base}/versions`);
          versions = data.versions || [];
          list.replaceChildren();
          if (!versions.length) { list.append(el("p", "muted", "Chưa có phiên bản nào được ghi.")); return; }
          versions.forEach((item, index) => {
            first.add(new Option(`v${item.phien_ban}`, item.phien_ban, false, index === 1));
            second.add(new Option(`v${item.phien_ban}`, item.phien_ban, false, index === 0));
          });
          const table = el("table", "t7-grid");
          table.innerHTML = "<thead><tr><th>Phiên bản</th><th>Lúc lưu</th><th>Người sửa</th><th>Ghi chú thay đổi</th><th>Thao tác</th></tr></thead>";
          const tbody = el("tbody");
          versions.forEach((item, index) => {
            const tr = el("tr");
            tr.append(el("td", "t7-center", `v${item.phien_ban}${index === 0 ? " (đang dùng)" : ""}`),
              el("td", "", formatDate(item.luu_luc)), el("td", "", item.changed_by || ""), el("td", "t7-cond", item.ghi_chu || ""));
            const actions = el("td", "t7-actions");
            actions.append(button("Xem", "button-secondary small-button", "Xem nội dung phiên bản này (chỉ đọc).", () => viewVersion(item.phien_ban)));
            if (index > 0) {
              const restoreBtn = button("↩ Khôi phục", "button-secondary small-button", "Tạo phiên bản mới giống phiên bản này.", () => restore(item.phien_ban));
              restoreBtn.disabled = !canEdit();
              actions.append(restoreBtn);
            }
            tr.append(actions);
            tbody.append(tr);
          });
          table.append(tbody);
          list.append(table);
          compare.disabled = versions.length < 2;
        } catch (error) {
          list.replaceChildren(el("p", "notice error", error.message));
        }
      })();
    };

    // ---------- Thao tác ----------
    const selectProfile = (id) => {
      if (id === state.selectedId) return;
      if (state.dirty && !confirmBox("Cấu hình đang sửa chưa lưu. Bỏ thay đổi và mở cấu hình khác?")) return;
      state.selectedId = id;
      const profile = selected();
      state.saved = profile ? clone(profile) : null;
      state.draft = profile ? clone(profile) : null;
      state.dirty = false;
      state.errors = [];
      renderSide();
      renderMain();
    };
    const saveProfile = async () => {
      if (!state.draft || !state.dirty || !canEdit()) return;
      try {
        const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles/${encodeURIComponent(state.selectedId)}`,
          {method: "PUT", body: {profile: state.draft}});
        state.errors = [];
        toast(data.notice || "Đã lưu cấu hình.");
        await load(String(data.profile?.id || state.selectedId));
      } catch (error) {
        state.errors = error.errors?.length ? error.errors : [error.message];
        renderMain();
        toast("Chưa lưu được – xem danh sách lỗi phía trên.", true);
      }
    };
    const profileAction = async (payload) => {
      if (payload.action !== "create" && payload.action !== "import" && state.dirty
          && !confirmBox("Cấu hình đang sửa chưa lưu sẽ bị bỏ. Tiếp tục?")) return;
      try {
        const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles`, {method: "POST", body: payload});
        toast(data.notice || "Đã thực hiện.");
        state.dirty = false;
        await load(String(data.profile?.id || payload.profile_id || state.selectedId), true);
      } catch (error) { toast(error.message, true); }
    };
    const renameProfile = (id) => {
      const current = selected();
      const name = window.prompt("Tên mới của cấu hình:", current?.ten || "");
      if (name === null || !name.trim() || name.trim() === current?.ten) return;
      profileAction({action: "rename", profile_id: id, name: name.trim()});
    };
    const deleteProfile = (id) => {
      const current = selected();
      if (!confirmBox(`Xóa cấu hình "${current?.ten || id}" và toàn bộ phiên bản của nó? Không hoàn tác được.`)) return;
      state.dirty = false;
      profileAction({action: "delete", profile_id: id}).then(() => { state.selectedId = ""; });
    };
    const importJson = () => {
      const input = el("input");
      input.type = "file";
      input.accept = ".json,application/json";
      input.addEventListener("change", async () => {
        const file = input.files?.[0];
        if (!file) return;
        if (file.size > 2 * 1024 * 1024) { toast("File quá lớn (tối đa 2 MB).", true); return; }
        try {
          const profile = JSON.parse(await file.text());
          await profileAction({action: "import", profile});
        } catch (error) {
          toast(error instanceof SyntaxError ? "File không phải JSON hợp lệ." : error.message, true);
        }
      });
      input.click();
    };
    const openHelp = () => {
      openDialog("Cấu hình chấm Task 7 – hướng dẫn", (dialogBody) => {
        [
          "Mỗi nhóm có KHO cấu hình chấm riêng cho Task 7 (không ảnh hưởng Task 7.1 và tool desktop). Khi chạy Task 7, chọn 1 cấu hình; cấu hình 'Mặc định' được chọn sẵn.",
          "Thông tin / Nhân viên & nguồn gọi: tên, phòng ban, danh sách NV + số log cần chấm, ca, dung lượng file, chiều gọi.",
          "Bối cảnh chung: quy định dùng chung cho mọi cột (viết 1 lần).",
          "Cột chấm: mỗi cột 1 tiêu chí với kiểu Đánh giá (ĐẠT/KHÔNG ĐẠT, có điểm trừ), Phân loại (xếp nhóm) hoặc Nhận xét (đoạn văn).",
          "Cột hệ thống & xếp loại: bật/tắt cột tool tự điền và thang điểm → xếp loại.",
          "Xem prompt: prompt hoàn chỉnh gửi AI. Phiên bản: mỗi lần Lưu là 1 phiên bản; xem, so sánh, khôi phục.",
          "Sửa xong bấm 💾 Lưu cấu hình (hoặc Ctrl+S). Rời trang khi chưa lưu sẽ được hỏi lại.",
        ].forEach((line) => dialogBody.append(el("p", "", line)));
        const table = el("table", "t7-grid");
        table.innerHTML = "<thead><tr><th>Tình huống</th><th>Cách làm</th></tr></thead>";
        const tbody = el("tbody");
        [["Thêm tiêu chí 'Lời chào đầu', sai trừ 5 điểm", "Cột chấm → ＋ Thêm cột → Kiểu Đánh giá, Điểm trừ 5, viết điều kiện ĐẠT/KHÔNG ĐẠT"],
          ["Thống kê cuộc gọi theo dịch vụ", "Thêm cột kiểu Phân loại, danh sách giá trị: CKS; IVAN; Hóa đơn điện tử; Khác"],
          ["Tạm không chấm 1 tiêu chí", "Bỏ tick Bật ở cột đó (prompt vẫn giữ)"],
          ["Lỡ sửa sai", "Phiên bản → chọn bản cũ → ↩ Khôi phục"],
          ["Thử cấu hình mới mà không ảnh hưởng nhóm", "Nhân bản → sửa bản sao → chạy Task 7 chọn bản sao"]].forEach(([a, b]) => {
          const tr = el("tr");
          tr.append(el("td", "", a), el("td", "", b));
          tbody.append(tr);
        });
        table.append(tbody);
        dialogBody.append(table);
      }, {wide: true});
    };

    const loadModel = async () => {
      try {
        const data = await api(`/api/config/group/${encodeURIComponent(state.groupId)}/${CONFIG_TASK_ID}?group_id=${encodeURIComponent(state.groupId)}`);
        const field = (data.fields || []).find((item) => item.key === "ai_model") || null;
        state.model.field = field;
        state.model.options = field?.options || [];
        state.model.value = field ? (field.has_override ? field.value : (data.effective?.ai_model ?? field.default ?? "")) : "";
      } catch {
        state.model = {field: null, value: "", options: []};
      }
    };
    const load = async (selectId = "", forceSelect = false) => {
      main.replaceChildren(el("div", "empty-state", "Đang tải cấu hình chấm…"));
      try {
        const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/profiles`);
        state.profiles = data.profiles || [];
        state.activeId = String(data.active_id || "");
        state.canEdit = Boolean(data.can_edit);
        await loadModel();
        const wanted = [selectId, state.selectedId, state.activeId, String(state.profiles[0]?.id || "")]
          .find((id) => id && state.profiles.some((item) => String(item.id) === id)) || "";
        state.selectedId = "";
        state.dirty = false;
        if (wanted) selectProfile(wanted);
        else { renderSide(); renderMain(); }
        if (forceSelect && wanted) state.tab = state.tab || "info";
      } catch (error) {
        main.replaceChildren(el("div", "notice error", error.message));
        renderSide();
      }
    };

    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && state.dirty) {
        event.preventDefault();
        saveProfile();
      }
    });
    window.addEventListener("beforeunload", (event) => {
      if (state.dirty) { event.preventDefault(); event.returnValue = ""; }
    });
    load();
  };

  // ===================================== LỊCH SỬ CHẤM =====================================
  const initHistory = (root) => {
    const groups = parseGroups(root);
    root.replaceChildren();
    if (!groups.length) {
      root.append(el("div", "empty-state", "Bạn chưa thuộc nhóm nào có quyền dùng Task 7."));
      return;
    }
    const state = {groupId: groups[0].id, tab: "runs", page: 1, pageSize: 25, sort: "", order: "desc", selected: new Set(), data: null};
    const head = el("div", "section-heading");
    const title = el("div");
    title.append(el("h2", "", "Lịch sử chấm"), el("p", "", "Kết quả chấm đã lưu của nhóm (chỉ chữ, không lưu file ghi âm). Tự giữ 12 tháng."));
    head.append(title);
    root.append(head);

    const filters = el("div", "t7-history-filters");
    const today = new Date();
    const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    const monthAgo = new Date(today.getFullYear(), today.getMonth() - 1, today.getDate());
    const field = (labelText, input, tip) => {
      const label = el("label", "t7-field");
      label.append(el("span", "t7-field-label", labelText), input);
      if (tip) input.dataset.ppcTitle = tip;
      return label;
    };
    let groupSelect = null;
    if (groups.length > 1) {
      groupSelect = el("select");
      groups.forEach((group) => groupSelect.add(new Option(group.name, group.id)));
      filters.append(field("Nhóm", groupSelect, "Mỗi nhóm có lịch sử chấm riêng."));
    }
    const from = el("input"); from.type = "date"; from.value = iso(monthAgo);
    const to = el("input"); to.type = "date"; to.value = iso(today);
    const by = el("select");
    [["eval", "Ngày chấm"], ["call", "Ngày gọi"]].forEach(([value, text]) => by.add(new Option(text, value)));
    const acc = el("input"); acc.placeholder = "vd ThanhTTb";
    const phone = el("input"); phone.placeholder = "SĐT khách hàng";
    const search = button("Tìm", "button-primary", "Lọc theo các điều kiện đã chọn.", () => { state.page = 1; load(); });
    filters.append(field("Từ ngày", from), field("Đến ngày", to), field("Lọc theo", by, "Lọc theo ngày AI chấm hoặc ngày diễn ra cuộc gọi."),
      field("Acc NV", acc, "Chỉ hiện của nhân viên này."), field("SĐT KH", phone, "Chỉ hiện cuộc gọi có SĐT này."), search);
    root.append(filters);
    [acc, phone].forEach((input) => input.addEventListener("keydown", (event) => { if (event.key === "Enter") { state.page = 1; load(); } }));

    const subTabs = el("nav", "t7-tabs");
    const content = el("div", "t7-history-content");
    const pager = el("div", "t7-pager");
    const footer = el("div", "t7-history-footer");
    root.append(subTabs, content, pager, footer);

    const drawTabs = () => {
      subTabs.replaceChildren();
      [["runs", "Lần chạy", "Mỗi lần chạy Task 7: kỳ chấm, cấu hình, số log, chi phí; xuất lại Excel."],
        ["calls", "Cuộc gọi", "Từng cuộc đã chấm: điểm, xếp loại; xem chi tiết, chọn nhiều cuộc để xuất Excel."]].forEach(([key, label, tip]) => {
        subTabs.append(button(label, `t7-tab${state.tab === key ? " is-active" : ""}`, tip, () => {
          state.tab = key; state.page = 1; state.sort = ""; load();
        }));
      });
    };
    const sortHeader = (label, key) => {
      const th = el("th");
      const sortButton = button(`${label}${state.sort === key ? (state.order === "asc" ? " ▲" : " ▼") : ""}`, "t7-sort", `Sắp xếp theo ${label}.`, () => {
        if (state.sort === key) state.order = state.order === "asc" ? "desc" : "asc";
        else { state.sort = key; state.order = "desc"; }
        load();
      });
      th.append(sortButton);
      return th;
    };
    const drawRuns = (rows) => {
      const table = el("table", "t7-grid");
      const headRow = el("tr");
      [["Lúc chạy", "started_at"], ["Kỳ chấm", "period"], ["Cấu hình", "profile_name"], ["Model AI", "model"],
        ["Số log", "n_logs"], ["AI lỗi", "n_fail"], ["Chi phí (đ)", "cost_vnd"]].forEach(([label, key]) => headRow.append(sortHeader(label, key)));
      headRow.append(el("th", "", "Thao tác"));
      const thead = el("thead");
      thead.append(headRow);
      const tbody = el("tbody");
      rows.forEach((run) => {
        const tr = el("tr");
        tr.append(el("td", "", formatDate(run.started_at)), el("td", "", run.period || ""),
          el("td", "", `${run.profile_name || ""} (v${run.profile_version ?? ""})`), el("td", "", run.model || ""),
          el("td", "t7-center", String(run.n_logs ?? 0)), el("td", `t7-center${run.n_fail ? " t7-serious" : ""}`, String(run.n_fail ?? 0)),
          el("td", "t7-center", run.cost_vnd ? Math.round(run.cost_vnd).toLocaleString("vi-VN") : ""));
        const actions = el("td", "t7-actions");
        const exportLink = el("a", "button-secondary small-button", "📤 Xuất lại Excel");
        exportLink.href = withKind(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history/runs/${encodeURIComponent(run.id)}/export`);
        exportLink.dataset.ppcTitle = "Tạo file Excel MỚI từ dữ liệu đã lưu (đúng cấu hình lúc chạy). Dùng được cả khi file gốc đã mất.";
        actions.append(exportLink);
        if (isAdmin) {
          actions.append(button("🗑", "icon-button t7-danger-icon", "Xóa lần chạy này khỏi lịch sử (file Excel đã xuất không bị xóa).", async () => {
            if (!confirmBox(`Xóa lần chạy lúc ${formatDate(run.started_at)} khỏi lịch sử?`)) return;
            try {
              const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history/runs/${encodeURIComponent(run.id)}/delete`,
                {method: "POST", body: {}});
              toast(data.notice || "Đã xóa.");
              load();
            } catch (error) { toast(error.message, true); }
          }));
        }
        tr.append(actions);
        tbody.append(tr);
      });
      table.append(thead, tbody);
      return table;
    };
    const drawCalls = (rows) => {
      const table = el("table", "t7-grid");
      const headRow = el("tr");
      const allBox = el("input");
      allBox.type = "checkbox";
      allBox.dataset.ppcTitle = "Chọn / bỏ chọn các cuộc trong trang này.";
      allBox.checked = rows.length > 0 && rows.every((row) => state.selected.has(row.id));
      allBox.addEventListener("change", () => {
        rows.forEach((row) => (allBox.checked ? state.selected.add(row.id) : state.selected.delete(row.id)));
        load(false);
      });
      const allCell = el("th");
      allCell.append(allBox);
      headRow.append(allCell);
      [["Ngày chấm", "evaluated_at"], ["Ngày gọi", "call_time"], ["Acc NV", "acc"], ["SĐT", "phone"], ["Điểm", "score"],
        ["Xếp loại", "grade"]].forEach(([label, key]) => headRow.append(sortHeader(label, key)));
      headRow.append(el("th", "", "Cấu hình"), el("th", "", ""));
      const thead = el("thead");
      thead.append(headRow);
      const tbody = el("tbody");
      rows.forEach((call) => {
        const failed = call.status === "AI_FAIL";
        const tr = el("tr", failed ? "t7-row-error" : "");
        const boxCell = el("td", "t7-center");
        const box = el("input");
        box.type = "checkbox";
        box.checked = state.selected.has(call.id);
        box.addEventListener("change", () => {
          if (box.checked) state.selected.add(call.id); else state.selected.delete(call.id);
          drawFooter();
        });
        boxCell.append(box);
        tr.append(boxCell, el("td", "", formatDate(call.evaluated_at)), el("td", "", formatDate(call.call_time)),
          el("td", "", call.acc || ""), el("td", "", call.phone || ""),
          el("td", "t7-center", call.score === null || call.score === undefined ? "" : String(call.score)),
          el("td", "", call.grade || (failed ? "AI lỗi – chấm tay" : "")),
          el("td", "", call.profile_name ? `${call.profile_name} (v${call.profile_version ?? ""})` : ""));
        const view = el("td", "t7-actions");
        view.append(button("👁 Xem", "button-secondary small-button", "Xem chi tiết kết quả chấm của cuộc này.", () => viewCall(call.id)));
        tr.append(view);
        tbody.append(tr);
      });
      table.append(thead, tbody);
      return table;
    };
    const viewCall = async (id) => {
      try {
        const data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history/calls/${encodeURIComponent(id)}`);
        const call = data.call || {};
        openDialog(`Kết quả chấm – ${call.acc || ""} ${formatDate(call.call_time)}`, (dialogBody) => {
          const meta = el("div", "t7-call-meta");
          [["NV", call.acc], ["SĐT", call.phone], ["Ngày gọi", formatDate(call.call_time)], ["Chiều gọi", call.direction],
            ["Cấu hình", `${data.profile_name || ""} (v${data.profile_phien_ban ?? ""})`]].forEach(([label, value]) => {
            if (!value) return;
            const item = el("span");
            item.append(el("strong", "", `${label}: `), document.createTextNode(String(value)));
            meta.append(item);
          });
          dialogBody.append(meta);
          const links = el("div", "t7-inline-row");
          if (String(call.ccs_link || "").startsWith("http")) {
            const link = el("a", "button-secondary small-button", "Mở hồ sơ CCS");
            link.href = call.ccs_link; link.target = "_blank"; link.rel = "noopener";
            links.append(link);
          }
          if (String(call.url || "").startsWith("http")) {
            const link = el("a", "button-secondary small-button", "🔊 Mở file ghi âm");
            link.href = call.url; link.target = "_blank"; link.rel = "noopener";
            links.append(link);
          }
          if (links.children.length) dialogBody.append(links);
          (data.sections || []).forEach((section) => {
            const block = el("section", `t7-call-section is-${section.kind || "column"}`);
            block.append(el("h3", "", section.title), el("pre", "", section.text || ""));
            dialogBody.append(block);
          });
        }, {wide: true});
      } catch (error) { toast(error.message, true); }
    };
    const drawFooter = () => {
      footer.replaceChildren();
      const data = state.data || {};
      if (state.tab === "calls") {
        const exportSelected = button(`📤 Xuất Excel ${state.selected.size} cuộc đã chọn`, "button-primary small-button",
          "Xuất chung các cuộc cùng bộ cột chấm ra 1 file Excel.", () => exportCalls());
        exportSelected.disabled = !state.selected.size;
        const clear = button("Bỏ chọn hết", "button-secondary small-button", "Bỏ chọn mọi cuộc (kể cả ở trang khác).", () => {
          state.selected.clear(); load(false);
        });
        clear.disabled = !state.selected.size;
        footer.append(exportSelected, clear);
      }
      const size = el("span", "muted", `Dung lượng lịch sử: ${((data.db_size_bytes || 0) / 1024 / 1024).toFixed(1)} MB · tự giữ ${data.keep_months || 12} tháng`);
      footer.append(size);
      if (data.can_delete_old) {
        footer.append(button("Xóa lịch sử cũ…", "button-secondary small-button", "Chỉ quản trị: xóa các lần chạy cũ hơn N tháng.", async () => {
          const months = window.prompt("Xóa lịch sử cũ hơn bao nhiêu tháng? (1–120)", "12");
          if (months === null) return;
          try {
            const result = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history/prune`, {method: "POST", body: {months: Number(months)}});
            toast(result.notice || "Đã xóa.");
            load();
          } catch (error) { toast(error.message, true); }
        }));
      }
    };
    const exportCalls = async () => {
      try {
        const response = await fetch(withKind(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history/export-calls`), {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
          body: JSON.stringify({call_ids: Array.from(state.selected)}),
        });
        if (!response.ok) {
          let detail = "";
          try { detail = (await response.json()).detail; } catch { detail = ""; }
          throw new Error(errorText(detail, "Không xuất được Excel."));
        }
        const blob = await response.blob();
        const link = el("a");
        link.href = URL.createObjectURL(blob);
        link.download = "Task7_cuoc_da_chon.xlsx";
        document.body.append(link);
        link.click();
        setTimeout(() => { URL.revokeObjectURL(link.href); link.remove(); }, 1000);
      } catch (error) { toast(error.message, true); }
    };
    const load = async (refetch = true) => {
      if (groupSelect) state.groupId = groupSelect.value;
      drawTabs();
      if (refetch || !state.data) {
        content.replaceChildren(el("p", "muted", "Đang tải…"));
        const params = new URLSearchParams({
          tab: state.tab, date_from: from.value, date_to: to.value, by: by.value, acc: acc.value.trim(), phone: phone.value.trim(),
          page: String(state.page), page_size: String(state.pageSize), order: state.order,
        });
        if (state.sort) params.set("sort", state.sort);
        try {
          state.data = await api(`/api/task7/groups/${encodeURIComponent(state.groupId)}/history?${params}`);
        } catch (error) {
          content.replaceChildren(el("p", "notice error", error.message));
          pager.replaceChildren();
          footer.replaceChildren();
          return;
        }
      }
      const data = state.data;
      content.replaceChildren();
      const rows = data.rows || [];
      if (!rows.length) {
        content.append(el("p", "empty-state", state.tab === "runs" ? "Không có lần chạy nào trong khoảng ngày / bộ lọc này."
          : "Không có cuộc gọi nào trong khoảng ngày / bộ lọc này."));
      } else {
        const wrap = el("div", "table-wrap t7-grid-wrap");
        wrap.append(state.tab === "runs" ? drawRuns(rows) : drawCalls(rows));
        content.append(wrap);
      }
      pager.replaceChildren();
      const pages = Math.max(1, Math.ceil((data.total || 0) / state.pageSize));
      const prev = button("◀ Trang trước", "button-secondary small-button", "", () => { state.page -= 1; load(); });
      const next = button("Trang sau ▶", "button-secondary small-button", "", () => { state.page += 1; load(); });
      prev.disabled = state.page <= 1;
      next.disabled = state.page >= pages;
      const sizeSelect = el("select");
      [25, 50, 100].forEach((size) => sizeSelect.add(new Option(`${size} dòng/trang`, size, false, size === state.pageSize)));
      sizeSelect.addEventListener("change", () => { state.pageSize = Number(sizeSelect.value); state.page = 1; load(); });
      pager.append(prev, el("span", "muted", `Trang ${state.page}/${pages} · ${data.total || 0} ${state.tab === "runs" ? "lần chạy" : "cuộc gọi"}` +
        (state.tab === "calls" && state.selected.size ? ` · đã chọn ${state.selected.size}` : "")), next, sizeSelect);
      drawFooter();
    };
    groupSelect?.addEventListener("change", () => { state.page = 1; state.selected.clear(); load(); });
    load();
  };

  if (editorRoot) initEditor(editorRoot);
  if (historyRoot) initHistory(historyRoot);
})();
