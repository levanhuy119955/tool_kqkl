/* Task "Xử lý mail tự động (AI)" – tab Cấu hình: sửa Nhãn phân loại (kèm ICD liên kết của từng nhãn) bằng bảng thay cho ô JSON.
   app.js gọi window.ppcConfigEditors[key](giá trị, onChange, {disabled}) cho ô cấu hình kiểu json có key tương ứng;
   onChange nhận lại đúng cấu trúc JSON cũ (giữ nguyên các khóa khác) nên phía máy chủ / task không đổi gì. */
(() => {
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const button = (text, className, tip, onClick) => {
    const node = el("button", className || "button-secondary small-button", text);
    node.type = "button";
    if (tip) node.title = tip;
    node.addEventListener("click", onClick);
    return node;
  };
  const clone = (value) => JSON.parse(JSON.stringify(value ?? null));
  const field = (labelText, control, tip) => {
    const wrap = el("label", "mai-field");
    wrap.append(el("span", "mai-field-label", labelText), control);
    if (tip) wrap.title = tip;
    return wrap;
  };
  const textInput = (value, onInput, options = {}) => {
    const input = el("input");
    input.type = options.type || "text";
    input.value = value ?? "";
    if (options.placeholder) input.placeholder = options.placeholder;
    input.addEventListener("input", () => onInput(input.value));
    return input;
  };
  // Ô nhập nhiều giá trị dạng thẻ: gõ rồi Enter (hoặc dấu phẩy) để thêm, bấm × để bỏ
  const chips = (items, onChange, options = {}) => {
    const box = el("div", "mai-chips");
    const list = [...(items || [])];
    const input = el("input");
    input.placeholder = options.placeholder || "Gõ rồi Enter";
    if (options.datalist) input.setAttribute("list", options.datalist);
    const render = () => {
      box.querySelectorAll(".mai-chip").forEach((chip) => chip.remove());
      list.forEach((item, index) => {
        const chip = el("span", `mai-chip${options.known && !options.known().includes(item) ? " is-unknown" : ""}`, item);
        if (options.known && !options.known().includes(item)) chip.title = "Không có nhãn này trong danh sách Nhãn phân loại";
        chip.append(button("×", "mai-chip-remove", `Bỏ "${item}"`, () => { list.splice(index, 1); render(); onChange([...list]); }));
        box.insertBefore(chip, input);
      });
    };
    const commit = () => {
      const parts = input.value.split(",").map((part) => part.trim()).filter(Boolean);
      let added = false;
      parts.forEach((part) => {
        if (options.digits && !/^\d+$/.test(part)) return;
        if (!list.some((item) => item.toLowerCase() === part.toLowerCase())) { list.push(part); added = true; }
      });
      input.value = "";
      if (added) { render(); onChange([...list]); }
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === ",") { event.preventDefault(); commit(); }
      if (event.key === "Backspace" && !input.value && list.length) { list.pop(); render(); onChange([...list]); }
    });
    input.addEventListener("blur", commit);
    box.addEventListener("click", (event) => { if (event.target === box) input.focus(); });
    box.append(input);
    render();
    return box;
  };

  // danh sách nhãn hiện tại (kể cả đang sửa dở) cho ô chọn trạng thái đóng
  let currentCategories = [];
  // trạng thái đóng hồ sơ khác trên CCS (không phải nhãn AI), vd DXLMua – lấy từ khóa phụ của danh sách nhãn
  let extraStatuses = {};
  // Quy tắc ICD liên kết (ô cấu hình riêng mai_link_rules) nhưng sửa ngay trong từng nhãn: bộ sửa ô đó gắn vào đây
  const shared = {link: null, rerender: null};
  // ô nhãn / ICD liên kết dùng hết chiều ngang (bỏ cột tiêu đề bên trái) – gọi sau khi app.js gắn vào trang
  const widen = (root, tries = 60) => requestAnimationFrame(() => {
    const wrapper = root.closest(".config-field");
    if (wrapper) wrapper.classList.add("mai-wide");
    else if (tries > 0) widen(root, tries - 1);
  });
  const announce = () => document.dispatchEvent(new CustomEvent("mai-categories-changed"));
  const statusOptions = (select, selected) => {
    select.replaceChildren();
    const codes = [...currentCategories.map((item) => item.code), ...Object.keys(extraStatuses)].filter(Boolean);
    if (selected && !codes.includes(selected)) select.add(new Option(`${selected} (chưa có trong danh sách)`, selected));
    const labels = el("optgroup");
    labels.label = "Nhãn phân loại";
    currentCategories.forEach((item) => { if (item.code) labels.append(new Option(`${item.code} – ${item.name || ""}`, item.code)); });
    const others = el("optgroup");
    others.label = "Trạng thái xử lý khác";
    Object.entries(extraStatuses).forEach(([code, id]) => others.append(new Option(`${code} (mã ${id})`, code)));
    select.append(labels);
    if (others.children.length) select.append(others);
    select.value = selected || "";
  };
  const example = (text) => el("small", "mai-example", text);
  // Bảng Thư mẫu & nhãn đang sửa (ô mai_thu_mau) – để gợi ý Work cho ICD liên kết của từng nhãn
  let currentThuMau = null;
  // nhãn chung (có trong gần như mọi nhóm) -> Work thư mẫu không nói lên gì, không gợi ý
  const NO_WORK_HINT = new Set(["CongNoCA", "KXL", "HOPDONG"]);
  const thuMauWorks = (code) => {
    if (NO_WORK_HINT.has(code)) return [];
    const count = {};
    (currentThuMau?.rows || []).filter((r) => r.status !== "moi" && (r.labels || []).includes(code))
      .forEach((r) => (r.templates || []).forEach((t) => (t.works || []).forEach((w) => { count[w] = (count[w] || 0) + 1; })));
    return Object.entries(count).filter(([, n]) => n >= 2).sort((a, b) => b[1] - a[1]);
  };
  document.addEventListener("mai-thu-mau-changed", () => document.querySelectorAll(".mai-work-suggest").forEach((n) => n._fill?.()));

  // Phần "Nối vào ICD cũ" trong chi tiết 1 nhãn
  const linkSection = (item, onToggle) => {
    const box = el("div", "mai-link");
    const link = shared.link;
    if (!link) {
      box.append(el("p", "mai-note", "ICD liên kết: chưa tải được quy tắc."));
      return box;
    }
    const rule = link.data.labels[item.code];
    const on = el("input");
    on.type = "checkbox";
    on.checked = Boolean(rule?.enabled);
    on.disabled = !item.code;
    const head = el("label", "mai-check mai-link-head");
    head.append(on, el("strong", "", " 🔗 Nối vào ICD cũ đang mở của khách (ICD liên kết)"));
    head.title = "Khách đã có ICD đang mở về cùng việc → không tạo hồ sơ mới mà tạo ICD liên kết giao cho đúng NV đang giữ ICD cũ, "
      + "rồi đóng hồ sơ của mail.";
    box.classList.toggle("is-on", Boolean(rule?.enabled));
    box.append(head);
    on.addEventListener("change", () => {
      if (!item.code) return;
      if (link.data.labels[item.code]) link.data.labels[item.code].enabled = on.checked;
      else link.data.labels[item.code] = {enabled: on.checked, keywords: [], work_ids: [], link_work_id: "136", close_status: "DXLMua"};
      link.emit();
      onToggle();
    });
    if (!rule?.enabled) return box;
    const close = el("select");
    statusOptions(close, rule.close_status);
    close.addEventListener("change", () => { rule.close_status = close.value; link.emit(); });
    const grid = el("div", "mai-grid");
    grid.append(
      field("Tìm ICD đang mở của khách ở các Work", chips(rule.work_ids || [], (list) => { rule.work_ids = list; link.emit(); checkKeywords(); },
        {placeholder: "số Work, Enter", digits: true}),
        "Work mà ICD của NV đang theo khách nằm ở đó (KHÔNG phải Work nhãn chuyển tới). Để trống = mọi Work."),
      field("Work giao cho NV đang giữ ICD cũ", textInput(rule.link_work_id ?? "", (val) => { rule.link_work_id = val.trim(); link.emit(); },
        {placeholder: "vd 136"}), "Tool tạo ICD mới thuộc Work này (chứa nội dung mail) và giao cho đúng NV đang giữ ICD cũ."),
      field("Đóng hồ sơ của mail bằng", close),
    );
    const noKeyword = el("p", "mai-warn");
    const kwField = field("Mô tả ICD cũ có 1 trong các chữ (chỉ khi để trống ô Work)",
      chips(rule.keywords || [], (list) => { rule.keywords = list; link.emit(); checkKeywords(); },
        {placeholder: "vd chữ ký số, Enter"}),
      "Để trống ô Work = tìm ở mọi Work, khi đó ICD cũ phải có 1 trong các chữ này mới nối.");
    // ICD liên kết bản 2: đã có Work thì tool không xét từ khóa -> ẩn ô (dữ liệu vẫn giữ); để trống Work thì bắt buộc có từ khóa
    const checkKeywords = () => {
      const hasWork = (rule.work_ids || []).length > 0;
      kwField.hidden = hasWork;
      noKeyword.textContent = hasWork || (rule.keywords || []).length ? ""
        : "⚠ Chưa có Work và chưa có từ khóa → quy tắc chưa có tác dụng.";
    };
    checkKeywords();
    // Gợi ý Work từ bảng Thư mẫu: thư mẫu có nhãn này nằm ở Work nào -> NV Work đó hay gửi thư này, khách trả lời
    // thường đang có ICD mở ở đó. Chỉ gợi ý, anh bấm mới thêm.
    const suggest = el("p", "mai-note mai-work-suggest");
    suggest._fill = () => {
      const have = new Set((rule.work_ids || []).map(String));
      const list = thuMauWorks(item.code).filter(([w]) => !have.has(String(w)));
      suggest.replaceChildren();
      if (!list.length) return;
      const tip = `Bảng Thư mẫu & nhãn có các thư mẫu CCS mà nhóm nhãn chứa ${item.code}. Nút '+Work · N mẫu' = Work đó đang `
        + `chứa N thư mẫu như vậy (vd '+171 · 18 mẫu': Work 171 có 18 thư mẫu thuộc nhóm nhãn ${item.code}). N càng lớn -> NV `
        + "Work đó càng hay gửi các thư này, khách trả lời thường đang có ICD mở ở đó. Bấm để thêm Work vào ô trên.\n"
        + "Chỉ thêm Work đúng nghiệp vụ của nhãn: thêm thừa Work thì tool có thể nối ICD sang NV không liên quan.";
      const lead = el("span", "", "💡 Gợi ý từ Thư mẫu (Work · số thư mẫu): ");
      lead.title = tip;
      suggest.append(lead, tipIcon(tip), " ");
      const add = (works) => {
        rule.work_ids = [...(rule.work_ids || []), ...works.filter((w) => !have.has(String(w)))];
        link.emit();
        onToggle();
      };
      list.slice(0, 10).forEach(([w, n]) => suggest.append(
        button(`+${w} · ${n} mẫu`, "button-secondary small-button",
          `Thêm Work ${w} vào ô 'Tìm ICD đang mở'. Work ${w} đang chứa ${n} thư mẫu thuộc nhóm nhãn ${item.code}.`, () => add([w]))));
    };
    suggest._fill();
    box.append(
      kwField,
      noKeyword,
      grid,
      suggest,
      example(`Vd: khách đang có ICD Work ${(rule.work_ids || [])[0] || "64"} đang mở do NV Lan (NV của Work đó) giữ, `
        + `gửi thêm mail nhãn ${item.code} → tạo ICD mới Work ${rule.link_work_id || "136"} giao NV Lan, đóng hồ sơ mail bằng `
        + `${rule.close_status || "DXLMua"}.`),
    );
    return box;
  };

  // ---------------- Nhãn phân loại: mỗi nhãn 1 thẻ, kèm ICD liên kết của nhãn đó ----------------
  const categoriesEditor = (value, onChange, options = {}) => {
    const data = clone(value && typeof value === "object" ? value : {}) || {};
    const items = Array.isArray(data.categories) ? data.categories : [];
    data.categories = items;
    currentCategories = items;
    const extra = data._unmapped_incident_status_ids_found_in_ccs;
    extraStatuses = Object.fromEntries(Object.entries(extra && typeof extra === "object" ? extra : {}).filter(([code]) => !code.startsWith("_")));
    const emit = () => { currentCategories = items; announce(); onChange(clone(data)); };
    const linkOn = (code) => Boolean(shared.link?.data.labels[code]?.enabled);

    const root = el("fieldset", "mai-editor");
    root.disabled = Boolean(options.disabled);
    const bar = el("div", "mai-toolbar");
    const search = el("input");
    search.type = "search";
    search.placeholder = "Tìm theo mã, tên, mô tả…";
    const filter = el("select");
    [["all", "Tất cả nhãn"], ["link", "Đang bật ICD liên kết"], ["problem", "Có cảnh báo ⚠"]]
      .forEach(([val, text]) => filter.add(new Option(text, val)));
    const count = el("span", "mai-count");
    bar.append(search, filter, count, button("＋ Thêm nhãn", "button-secondary small-button", "Thêm 1 nhãn phân loại mới", () => {
      items.unshift({code: "", name: "", definition: "", action: "", work_id: "", incident_status_id: null, closes_ticket: false});
      search.value = "";
      filter.value = "all";
      render();
      emit();
      cards.querySelector(".mai-card input")?.focus();
    }));
    const cards = el("div", "mai-cards");
    root.append(bar, cards);

    const problems = (item) => {
      const out = [];
      if (!String(item.code || "").trim()) out.push("thiếu mã nhãn");
      else if (items.filter((other) => other.code === item.code).length > 1) out.push("trùng mã nhãn");
      if (!item.special && !Number.isInteger(item.incident_status_id)) out.push("thiếu mã trạng thái xử lý");
      return out;
    };

    const card = (item) => {
      const box = el("section", "mai-card");
      const head = el("div", "mai-card-head");
      const title = el("strong", "", item.code || "(chưa đặt mã)");
      const sub = el("span", "mai-muted", item.name || "");
      const badges = el("span", "mai-badges");
      const warn = el("p", "mai-warn");
      const refreshHead = () => {
        title.textContent = item.code || "(chưa đặt mã)";
        sub.textContent = item.name || "";
        badges.replaceChildren();
        if (item.closes_ticket) badges.append(el("span", "mai-badge is-close", "Đóng HS"));
        if (linkOn(item.code)) badges.append(el("span", "mai-badge is-link", "🔗 ICD liên kết"));
        if (item.special) badges.append(el("span", "mai-badge", "tra cứu"));
        const issue = problems(item);
        warn.textContent = issue.length ? `⚠ ${issue.join(", ")}` : "";
        box.classList.toggle("has-problem", issue.length > 0);
      };
      const update = (key, val) => { item[key] = val; emit(); refreshHead(); };
      head.append(title, sub, badges, button("Xóa", "button-secondary small-button danger-button", "Xóa nhãn này", () => {
        if (!window.confirm(`Xóa nhãn ${item.code || "(chưa đặt mã)"}? AI sẽ không còn phân loại vào nhãn này.`)) return;
        if (shared.link && item.code && shared.link.data.labels[item.code]) { delete shared.link.data.labels[item.code]; shared.link.emit(); }
        items.splice(items.indexOf(item), 1);
        render();
        emit();
      }));

      const grid = el("div", "mai-grid mai-grid-4");
      grid.append(
        field("Mã nhãn", textInput(item.code, (val) => {
          // đổi mã nhãn thì quy tắc ICD liên kết đi theo
          const old = item.code, labels = shared.link?.data.labels, next = val.trim();
          if (labels && old && labels[old] && next && !labels[next]) { labels[next] = labels[old]; delete labels[old]; shared.link.emit(); }
          update("code", next);
        }, {placeholder: "vd GHPS"}), "Mã AI trả về, phải trùng nhãn ô Trạng thái xử lý trên CCS."),
        field("Tên hiển thị", textInput(item.name, (val) => update("name", val))),
        field("Mã trạng thái xử lý", textInput(item.incident_status_id ?? "", (val) => {
          update("incident_status_id", /^\d+$/.test(val.trim()) ? Number(val.trim()) : null);
        }, {placeholder: "vd 346"}), "Số value của ô Trạng thái xử lý trên trang xử lý hồ sơ CCS (chuột phải ô đó → Kiểm tra → value=\"…\")."),
        field("Work tạo ICD", textInput(item.work_id ?? "", (val) => update("work_id", val.trim()), {placeholder: "vd 119"}),
          "Work của ICD được tạo cho nhãn này. Để trống nếu nhãn không tạo ICD (vd KXL)."),
      );
      const definition = el("textarea");
      definition.rows = 2;
      definition.value = item.definition || "";
      definition.addEventListener("input", () => update("definition", definition.value));

      // phần ít sửa: gom vào "Thêm"
      const more = el("details", "mai-more");
      more.append(el("summary", "", "Hướng xử lý, đóng hồ sơ, ghi chú"));
      const action = el("textarea");
      action.rows = 2;
      action.value = item.action || "";
      action.addEventListener("input", () => update("action", action.value));
      const closes = el("input");
      closes.type = "checkbox";
      closes.checked = Boolean(item.closes_ticket);
      closes.addEventListener("change", () => update("closes_ticket", closes.checked));
      const closesLabel = el("label", "mai-check");
      closesLabel.append(closes, document.createTextNode(" Nhãn này đóng luôn hồ sơ (không tạo ICD chuyển đi)"));
      const mk = el("input");
      mk.type = "checkbox";
      mk.checked = Boolean(item.create_icd_then_close);
      mk.addEventListener("change", () => update("create_icd_then_close", mk.checked));
      const mkLabel = el("label", "mai-check");
      mkLabel.append(mk, document.createTextNode(" Tạo ICD ở 'Work tạo ICD' rồi đóng hồ sơ mail bằng 'Mã trạng thái xử lý' (vd Bkav Pro → Work 1 + DXLAC)"));
      const note = el("textarea");
      note.rows = 1;
      note.value = item._note || "";
      note.addEventListener("input", () => update("_note", note.value));
      more.append(field("Hướng xử lý", action), closesLabel, mkLabel, field("Ghi chú (không gửi cho AI)", note));
      if (item.special) more.append(el("p", "mai-note", "Nhãn đặc biệt: là bước tra cứu trên CCS, AI không chọn nhãn này."));

      let link = null;
      const relink = () => { const next = linkSection(item, relink); link.replaceWith(next); link = next; refreshHead(); };
      link = linkSection(item, relink);
      box.append(head, warn, grid, field("Mô tả cho AI (khi nào chọn nhãn này)", definition,
        "AI dựa vào mô tả này để phân loại. Viết rõ dấu hiệu nhận biết."), link, more);
      refreshHead();
      return box;
    };

    const render = () => {
      cards.replaceChildren();
      const term = search.value.trim().toLowerCase();
      let shown = 0;
      items.forEach((item) => {
        if (term && !`${item.code} ${item.name} ${item.definition}`.toLowerCase().includes(term)) return;
        if (filter.value === "link" && !linkOn(item.code)) return;
        if (filter.value === "problem" && !problems(item).length) return;
        shown += 1;
        cards.append(card(item));
      });
      if (!shown) cards.append(el("p", "mai-note", "Không có nhãn nào khớp."));
      count.textContent = shown === items.length ? `${items.length} nhãn` : `${shown}/${items.length} nhãn`;
    };
    search.addEventListener("input", render);
    filter.addEventListener("change", render);
    // bộ sửa ICD liên kết dựng sau thẻ nhãn -> nó gọi lại hàm này để hiện phần ICD liên kết trong từng thẻ
    shared.rerender = render;
    render();
    widen(root);
    return root;
  };

  // ---------------- ICD liên kết: chỉ còn điều kiện chung (quy tắc từng nhãn sửa trong thẻ nhãn) ----------------
  const linkRulesEditor = (value, onChange, options = {}) => {
    const data = clone(value && typeof value === "object" ? value : {}) || {};
    data.labels = data.labels && typeof data.labels === "object" ? data.labels : {};
    const emit = () => onChange(clone(data));
    shared.link = {data, emit};
    const root = el("fieldset", "mai-editor");
    root.disabled = Boolean(options.disabled);

    const common = el("div", "mai-common");
    common.append(el("h4", "", "Không nối vào ICD cũ khi…"),
      el("p", "mai-note", "Áp dụng cho mọi nhãn đang bật 🔗 ICD liên kết (bật / tắt và từ khóa: trong thẻ của từng nhãn ở mục "
        + "Nhãn phân loại). ICD cũ bị loại thì tool tìm ICD khác; không còn ICD nào thì xử lý mail như bình thường."));
    const mst = el("input");
    mst.type = "checkbox";
    mst.checked = data.mst_guard !== false;
    mst.addEventListener("change", () => { data.mst_guard = mst.checked; emit(); });
    const mstLabel = el("label", "mai-check");
    mstLabel.append(mst, document.createTextNode(" MST trong ICD cũ khác MST trong mail"));
    common.append(
      field("Mô tả ICD cũ có chữ", chips(data.exclude_keywords || [], (list) => { data.exclude_keywords = list; emit(); },
        {placeholder: "vd thu hồi, Enter"})),
      example("Vd: ICD cũ “Thu hồi CKS do nghỉ hoạt động”, mail mới hỏi mua CKS → việc khác, không nối."),
      field("ICD cũ đang ở tài khoản bắt đầu bằng", textInput(data.pool_prefix ?? "", (val) => { data.pool_prefix = val.trim(); emit(); },
        {placeholder: "vd kho_"})),
      example("Vd: ICD cũ đang ở Kho_HTKH (kho chung, chưa ai nhận) → không có NV để giao, bỏ qua."),
      mstLabel,
      example("Vd: ICD cũ ghi MST 0101234567, mail ghi MST 0109876543 → công ty khác, không nối. Một bên không ghi MST thì không chặn."),
    );
    root.append(common);

    // quy tắc của nhãn không còn trong danh sách nhãn (vd nhãn đã đổi mã ở chỗ khác) -> cho xóa
    const orphans = el("div", "mai-note");
    root.append(orphans);
    const renderOrphans = () => {
      orphans.replaceChildren();
      const codes = new Set(currentCategories.map((item) => item.code));
      Object.keys(data.labels).filter((code) => !codes.has(code)).forEach((code) => {
        const line = el("div", "mai-orphan", `⚠ Có quy tắc ICD liên kết cho nhãn ${code} nhưng không có nhãn này trong danh sách. `);
        line.append(button("Xóa quy tắc", "button-secondary small-button", "", () => { delete data.labels[code]; emit(); renderOrphans(); }));
        orphans.append(line);
      });
    };
    document.addEventListener("mai-categories-changed", () => { if (root.isConnected) renderOrphans(); });
    renderOrphans();
    shared.rerender?.();
    widen(root);
    return root;
  };

  // ---------------- Mẫu tiêu đề thư Bkav (khớp như mail_ai/subject_rules.py) ----------------
  const fold = (text) => String(text || "").normalize("NFD").replace(/đ/g, "d").replace(/Đ/g, "D")
    .replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
  const subjectRulesEditor = (value, onChange, options = {}) => {
    const rules = (Array.isArray(value) ? clone(value) : []).map((r) => ({pattern: r.pattern || "", dept: r.dept || "",
      labels: Array.isArray(r.labels) ? r.labels : []}));
    const emit = () => onChange(clone(rules));
    const root = el("fieldset", "mai-editor");
    root.disabled = Boolean(options.disabled);
    const listId = `mai-label-codes-${Math.random().toString(36).slice(2, 8)}`;
    const datalist = el("datalist");
    datalist.id = listId;
    const fillCodes = () => {
      datalist.replaceChildren(...currentCategories.filter((c) => c.code).map((c) => new Option(c.name || "", c.code)));
    };
    fillCodes();
    const known = () => currentCategories.map((c) => c.code);

    // thử 1 tiêu đề xem khớp mẫu nào
    const tryBox = el("div", "mai-try");
    const tryInput = el("input");
    tryInput.type = "search";
    tryInput.placeholder = "Dán 1 tiêu đề thư để thử, vd: Re: Thư hỗ trợ kỹ thuật từ Trung tâm Khách hàng Bkav";
    const tryOut = el("p", "mai-note");
    const runTry = () => {
      const subject = fold(tryInput.value);
      if (!subject) { tryOut.textContent = ""; return; }
      const hits = rules.filter((r) => fold(r.pattern) && subject.includes(fold(r.pattern)));
      const best = hits.sort((a, b) => fold(b.pattern).length - fold(a.pattern).length)[0];
      tryOut.textContent = best
        ? `→ Khớp mẫu "${best.pattern}" · bộ phận ${best.dept || "?"} · nhãn được chọn: ${best.labels.join(", ") || "chưa xác định (AI tự chọn theo nội dung)"}`
        : "→ Không khớp mẫu nào: coi là thư khách tự gửi, AI xét cả tiêu đề và nội dung.";
    };
    tryInput.addEventListener("input", runTry);
    tryBox.append(field("Thử tiêu đề", tryInput), tryOut);

    const table = el("div", "mai-rules");
    const bar = el("div", "mai-toolbar");
    const count = el("span", "mai-count");
    bar.append(count, button("＋ Thêm mẫu", "button-secondary small-button", "Thêm 1 mẫu tiêu đề", () => {
      rules.unshift({pattern: "", dept: "", labels: []});
      render();
      emit();
      table.querySelector("input")?.focus();
    }));
    root.append(datalist, el("p", "mai-note", "Khách trả lời thư Bkav → tiêu đề có mẫu của bộ phận gửi. Khớp mẫu: AI chỉ chọn trong "
      + "nhóm nhãn của mẫu, dựa vào nội dung để chọn sản phẩm; AI chọn nhãn ngoài nhóm → chuyển NV. Nhóm nhãn để trống = "
      + "chưa xác định (chỉ báo bộ phận cho AI). Nhiều mẫu cùng khớp → lấy mẫu dài nhất. Không phân biệt dấu / hoa thường."),
    tryBox, bar, table);

    const render = () => {
      table.replaceChildren();
      const head = el("div", "mai-rule mai-rule-head");
      ["Tiêu đề chứa", "Bộ phận gửi", "Nhãn được chọn", ""].forEach((text) => head.append(el("span", "", text)));
      table.append(head);
      rules.forEach((rule) => {
        const row = el("div", "mai-rule");
        const state = el("span", "mai-badge", "chưa xác định");
        const refresh = () => { state.hidden = rule.labels.length > 0; };
        row.append(
          textInput(rule.pattern, (val) => { rule.pattern = val; emit(); runTry(); }, {placeholder: "vd thư hỗ trợ kỹ thuật"}),
          textInput(rule.dept, (val) => { rule.dept = val; emit(); runTry(); }, {placeholder: "vd Kỹ thuật"}),
          chips(rule.labels, (list) => { rule.labels = list; refresh(); emit(); runTry(); },
            {placeholder: "mã nhãn, Enter", datalist: listId, known}),
          button("Xóa", "button-secondary small-button danger-button", "Xóa mẫu này", () => {
            rules.splice(rules.indexOf(rule), 1);
            render();
            emit();
            runTry();
          }),
        );
        row.querySelector(".mai-chips").append(state);
        refresh();
        table.append(row);
      });
      const unknown = rules.filter((r) => !r.labels.length).length;
      count.textContent = `${rules.length} mẫu` + (unknown ? ` · ${unknown} chưa xác định nhãn` : "");
    };
    document.addEventListener("mai-categories-changed", () => { if (root.isConnected) { fillCodes(); render(); } });
    render();
    widen(root);
    return root;
  };

  // ---------------- Thư mẫu & nhãn (cách nhận diện Mới – khớp như mail_ai/thu_mau.py) ----------------
  const normSubject = (text) => fold(text)
    .replace(/^\s*((re|fw|fwd|tl|tr|aw|sv|tra loi|chuyen tiep)\s*(\[\d+\])?\s*:\s*)+/, "").replace(/^[\s.:-]+|[\s.:-]+$/g, "");
  const tipIcon = (text) => { const node = el("span", "mai-tip", "ⓘ"); node.title = text; return node; };
  const THU_MAU_TIPS = {
    works: "Các Work trên CCS (Quản lý thư → Thư mẫu) mà tool đọc để lấy tiêu đề thư Bkav gửi khách.\n"
      + "Thêm Work: gõ số rồi Enter, sau đó bấm 'Lấy thư mẫu từ CCS'.\nVí dụ: 64, 131, 59, 418, 337",
    fetch: "Đọc lại thư mẫu trên CCS bằng tài khoản CCS của anh (CHỈ ĐỌC, không sửa gì), khoảng 1–2 phút.\n"
      + "• Mẫu mới thuộc tiêu đề đã có → tự thêm vào bảng.\n• Tiêu đề mới → hiện bên dưới kèm nhãn gợi ý để anh bấm Cập nhật.\n"
      + "Xong nhớ bấm Lưu cấu hình.",
    subject: "Tiêu đề thư Bkav gửi khách. Khách trả lời → thư có 'Re: <tiêu đề>' → tool biết khách đang trả lời thư nào.\n"
      + "Tool so NGUYÊN tiêu đề (bỏ Re:/Fwd:, không phân biệt dấu, hoa thường).\n"
      + "Ví dụ: 'Re: Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ chứng thực chữ ký số từ xa Bkav RemoteSigning'",
    labels: "Các nhãn AI được chọn cho YÊU CẦU CHÍNH khi khách trả lời thư này. Chọn đủ các khả năng khách hay trả lời.\n"
      + "Ví dụ thư báo giá mua CKS: MuaCKS (khách đồng ý mua), CongNoCA (hỏi chuyển khoản), KXL (cảm ơn).\n"
      + "AI chọn nhãn ngoài nhóm → chuyển NV. Yêu cầu phụ khác (vd hỏi thêm gia hạn) vẫn được tạo ICD phụ.",
    status: "Đã duyệt: AI chỉ chọn trong nhóm nhãn.\nMới: tiêu đề vừa lấy từ CCS, chưa duyệt → AI tự chọn nhãn theo nội dung "
      + "(chỉ được báo tình huống / sản phẩm), không khóa nhóm.",
    templates: "Trên CCS nhiều thư mẫu (khác tên, khác nội dung) có thể dùng CHUNG 1 tiêu đề. Bấm để xem các thư mẫu đó: "
      + "tên mẫu, Id trên CCS (Quản lý thư → Thư mẫu) và Work chứa mẫu.\n"
      + "Dùng để hiểu tiêu đề này được NV gửi trong tình huống nào -> chọn nhóm nhãn cho đúng. Chỉ để xem, tool không dùng "
      + "tên mẫu để xử lý mail (khách trả lời chỉ còn tiêu đề).\n"
      + "Ví dụ tiêu đề 'Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ chứng thực chữ ký số công cộng Bkav CA' "
      + "có 16 mẫu: 01_USB_Báo giá MM CKS DN, 02_USB_Báo giá MM CKS CNDN, HSM_Báo giá MM HSM ký HĐĐT… -> đều là mua mới CKS.",
  };

  const thuMauEditor = (value, onChange, options = {}) => {
    const data = clone(value && typeof value === "object" && !Array.isArray(value) ? value : {});
    data.works = Array.isArray(data.works) ? data.works.map(String) : [];
    data.rows = Array.isArray(data.rows) ? data.rows : [];
    currentThuMau = data;
    const emit = () => { onChange(clone(data)); document.dispatchEvent(new Event("mai-thu-mau-changed")); };
    setTimeout(() => document.dispatchEvent(new Event("mai-thu-mau-changed")));   // ô Nhãn có thể đã vẽ trước ô này
    const root = el("fieldset", "mai-editor");
    root.disabled = Boolean(options.disabled);
    const listId = `mai-label-codes-${Math.random().toString(36).slice(2, 8)}`;
    const datalist = el("datalist");
    datalist.id = listId;
    const fillCodes = () => datalist.replaceChildren(...currentCategories.filter((c) => c.code).map((c) => new Option(c.name || "", c.code)));
    fillCodes();
    const known = () => currentCategories.map((c) => c.code);
    const groupId = () => document.querySelector("[data-config-group]")?.value || "";
    const findRow = (subject) => data.rows.find((r) => normSubject(r.subject) === normSubject(subject));

    const intro = el("ul", "mai-note");
    [
      "Bảng này chỉ có tác dụng khi ô 'Cách nhận diện tiêu đề thư Bkav' ở trên chọn Mới.",
      "Mỗi dòng = 1 tiêu đề thư Bkav gửi khách + các nhãn được phép chọn khi khách trả lời thư đó.",
      "Ví dụ: khách trả lời thư 'Báo giá … chữ ký số từ xa Bkav RemoteSigning' → AI chỉ được chọn MuaCKS, CongNoCA hoặc KXL. "
        + "AI chọn nhãn khác → chuyển NV.",
      "Thư không có tiêu đề trong bảng (khách tự gửi) → AI tự chọn nhãn như bình thường.",
      "Di chuột vào ⓘ để xem giải thích từng phần.",
    ].forEach((text) => intro.append(el("li", "", text)));
    root.append(datalist, intro);

    // 1) Work lấy thư mẫu + nút Lấy
    const fetchBar = el("div", "mai-toolbar");
    const fetchBtn = button("📥 Lấy thư mẫu từ CCS", "button-secondary small-button", THU_MAU_TIPS.fetch, () => startFetch());
    const fetchState = el("span", "mai-count");
    const worksWrap = el("details", "mai-field");     // 70 Work chiếm chỗ -> gập, bấm mới mở
    const worksLabel = el("summary", "mai-field-label", `Work lấy thư mẫu (${data.works.length} Work) – bấm để xem / thêm `);
    worksLabel.append(tipIcon(THU_MAU_TIPS.works));
    worksWrap.append(worksLabel, chips(data.works, (list) => {
      data.works = list;
      worksLabel.firstChild.textContent = `Work lấy thư mẫu (${list.length} Work) – bấm để xem / thêm `;
      emit();
    }, {digits: true, placeholder: "số Work, Enter"}));
    fetchBar.append(fetchBtn, tipIcon(THU_MAU_TIPS.fetch), fetchState);
    const report = el("div", "mai-report");
    root.append(worksWrap, fetchBar, report);

    // 2) Thử 1 tiêu đề
    const tryInput = el("input");
    tryInput.type = "search";
    tryInput.placeholder = "Dán 1 tiêu đề thư để thử, vd: Re: Thư hỗ trợ kỹ thuật từ Trung tâm Khách hàng Bkav";
    const tryOut = el("p", "mai-note");
    const runTry = () => {
      if (!tryInput.value.trim()) { tryOut.textContent = ""; return; }
      const row = findRow(tryInput.value);
      tryOut.textContent = !row ? "→ Không có trong bảng: AI tự chọn nhãn như thư khách tự gửi."
        : row.status === "moi" ? `→ Khớp tiêu đề MỚI (chưa duyệt): ${row.situation || "?"} · ${row.product || "?"} – AI tự chọn nhãn.`
          : `→ Khớp: ${row.situation || "?"} · ${row.product || "?"} – AI chỉ chọn trong: ${(row.labels || []).join(", ") || "(trống)"}`;
    };
    tryInput.addEventListener("input", runTry);
    root.append(field("Thử tiêu đề", tryInput), tryOut);

    // 3) Bảng tiêu đề
    const bar = el("div", "mai-toolbar");
    const search = el("input");
    search.type = "search";
    search.placeholder = "Tìm tiêu đề / nhãn / tên mẫu…";
    const onlyNew = el("input");
    onlyNew.type = "checkbox";
    const onlyNewLabel = el("label", "mai-muted");
    onlyNewLabel.append(onlyNew, " chỉ hiện tiêu đề Mới");
    const count = el("span", "mai-count");
    bar.append(search, onlyNewLabel, count);
    const table = el("div", "mai-rules mai-thu-mau");
    root.append(bar, table);

    const head = () => {
      const row = el("div", "mai-rule mai-rule-head");
      [["Tiêu đề thư mẫu", THU_MAU_TIPS.subject], ["Nhóm nhãn", THU_MAU_TIPS.labels], ["Trạng thái", THU_MAU_TIPS.status],
        ["", ""]].forEach(([text, tip]) => { const cell = el("span", "", text); if (tip) cell.append(" ", tipIcon(tip)); row.append(cell); });
      return row;
    };
    const render = () => {
      const q = fold(search.value);
      table.replaceChildren(head());
      let shown = 0;
      data.rows.forEach((r) => {
        if (onlyNew.checked && r.status !== "moi") return;
        const hay = fold([r.subject, (r.labels || []).join(" "), r.situation, r.product,
          ...(r.templates || []).map((t) => t.name)].join(" "));
        if (q && !hay.includes(q)) return;
        shown += 1;
        const row = el("div", `mai-rule${r.status === "moi" ? " is-new" : ""}`);
        const subj = el("div", "mai-subject");
        subj.append(el("span", "", r.subject), el("span", "mai-muted", ` ${r.situation || ""}${r.product ? " · " + r.product : ""}`));
        const det = el("details", "mai-templates");
        const sum = el("summary", "mai-muted", `Xem ${(r.templates || []).length} thư mẫu CCS dùng tiêu đề này `);
        sum.title = THU_MAU_TIPS.templates;
        sum.append(tipIcon(THU_MAU_TIPS.templates));
        det.append(sum, ...(r.templates || []).map((t) => el("div", "mai-muted", `${t.name} (Id ${t.id}) – Work ${(t.works || []).join(", ")}`)));
        subj.append(det);
        const status = el("select");
        [["duyet", "Đã duyệt"], ["moi", "Mới – chưa duyệt"]].forEach(([v, t]) => status.append(new Option(t, v, false, r.status === v)));
        status.title = THU_MAU_TIPS.status;
        status.addEventListener("change", () => { r.status = status.value; emit(); render(); runTry(); });
        row.append(subj,
          chips(r.labels || [], (list) => { r.labels = list; emit(); runTry(); }, {placeholder: "mã nhãn, Enter", datalist: listId, known}),
          status,
          button("Xóa", "button-secondary small-button danger-button", "Xóa tiêu đề này khỏi bảng", () => {
            data.rows.splice(data.rows.indexOf(r), 1); emit(); render(); runTry();
          }));
        table.append(row);
      });
      const fresh = data.rows.filter((r) => r.status === "moi").length;
      count.textContent = `${data.rows.length} tiêu đề` + (fresh ? ` · ${fresh} Mới chưa duyệt` : "") + (shown !== data.rows.length ? ` · đang hiện ${shown}` : "");
    };
    search.addEventListener("input", render);
    onlyNew.addEventListener("change", render);

    // 4) Kết quả lần lấy thư mẫu
    const addRow = (n, approve) => {
      if (findRow(n.subject)) return;
      data.rows.unshift({subject: n.subject, labels: approve ? [...n.labels] : [], status: approve ? "duyet" : "moi",
        situation: n.situation, product: n.product, templates: n.templates.map((t) => ({id: t.id, name: t.name, works: t.works}))});
    };
    const showReport = (rep) => {
      report.replaceChildren();
      if (!rep || !rep.at) return;
      const fresh = rep.at > (data.fetched_at || "");
      if (fresh) {
        rep._auto = 0;
        rep._changed = true;
        (rep.added || []).forEach((a) => {
          const row = findRow(a.subject);
          if (!row) return;
          row.templates = row.templates || [];
          a.templates.forEach((t) => { if (!row.templates.some((x) => String(x.id) === String(t.id))) { row.templates.push({id: t.id, name: t.name, works: t.works}); rep._auto += 1; } });
        });
        (rep.new || []).forEach((n) => addRow(n, false));        // tiêu đề mới vào bảng ở trạng thái Mới (AI không bị khóa nhóm)
        data.fetched_at = rep.at;
        emit();
        render();
      }
      const box = el("div", "mai-card");
      const when = rep.at.replace("T", " ").slice(0, 16);
      const news = rep.new || [];
      const nothing = !(rep.added || []).length && !news.length && !(rep.removed || []).length;
      box.append(el("strong", "", `Lấy thư mẫu lúc ${when} (${rep.by || "?"}) · ${rep.templates} mẫu · ${rep.subjects} tiêu đề`));
      if (nothing) box.append(el("p", "mai-note", "✅ Không có thư mẫu mới – bảng đang đủ."));
      if (rep._auto) box.append(el("p", "mai-note", `✅ Đã tự thêm ${rep._auto} mẫu mới vào tiêu đề có sẵn (nhãn giữ nguyên).`));
      if (news.length) {
        box.append(el("p", "mai-note", `🆕 ${news.length} tiêu đề mới – đã thêm vào bảng ở trạng thái Mới (AI chưa bị khóa nhóm). `
          + "Bấm Cập nhật để dùng nhãn gợi ý và chuyển sang Đã duyệt; gợi ý tin cậy thấp thì sửa nhãn trong bảng rồi chọn Đã duyệt."));
        const high = news.filter((n) => n.confidence === "cao");
        if (high.length > 1) {
          box.append(button(`Cập nhật tất cả ${high.length} gợi ý tin cậy cao`, "button-secondary small-button", "", () => {
            high.forEach((n) => { const r = findRow(n.subject); if (r) { r.labels = [...n.labels]; r.status = "duyet"; } });
            emit(); render(); showReport(rep);
          }));
        }
        news.forEach((n) => {
          const line = el("div", "mai-rule");
          const r = findRow(n.subject);
          const done = r && r.status === "duyet";
          if (!done && r) rep._changed = true;
          line.append(el("span", "", `${n.subject} – ${n.templates.map((t) => t.name).join("; ")} (Work ${[...new Set(n.templates.flatMap((t) => t.works))].join(", ")})`),
            el("span", "mai-muted", `Tool hiểu là: ${n.situation} · ${n.product || "?"} → gợi ý ${n.labels.join(", ")}`
              + (n.confidence === "cao" ? "" : " (tin cậy thấp – nên tự chọn nhãn)")),
            done ? el("span", "mai-badge is-close", "đã duyệt")
              : button("Cập nhật", "button-secondary small-button", "Dùng nhãn gợi ý + chuyển sang Đã duyệt", () => {
                const row = findRow(n.subject);
                if (row) { row.labels = [...n.labels]; row.status = "duyet"; } else addRow(n, true);
                emit(); render(); showReport(rep);
              }));
          box.append(line);
        });
      }
      if ((rep.removed || []).length) {
        box.append(el("p", "mai-warn", `${rep.removed.length} mẫu không còn trên CCS (không tự xóa khỏi bảng): `
          + rep.removed.map((x) => `${x.name} (Id ${x.id})`).join("; ")));
      }
      (rep.problems || []).forEach((p) => box.append(el("p", "mai-warn",
        `⚠ Work ${p.work}: ${p.detail}. 💡 Gợi ý: kiểm tra lại số Work, hoặc bỏ Work này khỏi danh sách.`)));
      if (rep._changed) box.append(el("p", "mai-warn", "Bảng đã thay đổi – nhớ bấm Lưu cấu hình."));
      report.append(box);
    };
    const loadReport = async () => {
      if (!groupId()) return null;
      try {
        const response = await fetch(`/api/mail-ai/groups/${encodeURIComponent(groupId())}/thu-mau/report`);
        return response.ok ? await response.json() : null;
      } catch { return null; }
    };
    const startFetch = async () => {
      if (!groupId()) { fetchState.textContent = "Chọn nhóm trước."; return; }
      fetchBtn.disabled = true;
      fetchState.textContent = "Đang tạo lượt lấy thư mẫu…";
      try {
        const response = await fetch(`/api/mail-ai/groups/${encodeURIComponent(groupId())}/thu-mau/fetch`,
          {method: "POST", headers: {"X-CSRF-Token": document.body.dataset.csrf || ""}});
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || `Lỗi ${response.status}`);
        const runId = body.run?.id;
        fetchState.textContent = `Đang đọc CCS (lượt #${runId}, ~1–2 phút) – xem tiến độ ở tab Lượt chạy…`;
        for (let i = 0; i < 60; i += 1) {
          await new Promise((resolve) => setTimeout(resolve, 5000));
          const rep = await loadReport();
          if (rep && String(rep.run) === String(runId)) { fetchState.textContent = ""; showReport(rep); return; }
        }
        fetchState.textContent = `Chưa thấy kết quả lượt #${runId} – mở log lượt đó xem lỗi.`;
      } catch (error) {
        fetchState.textContent = `Không lấy được: ${error.message}`;
      } finally {
        fetchBtn.disabled = false;
      }
    };

    document.addEventListener("mai-categories-changed", () => { if (root.isConnected) { fillCodes(); render(); } });
    render();
    loadReport().then((rep) => { if (rep) showReport(rep); });
    widen(root);
    return root;
  };

  window.ppcConfigEditors = Object.assign(window.ppcConfigEditors || {}, {
    mai_categories: categoriesEditor,
    mai_link_rules: linkRulesEditor,
    mai_subject_rules: subjectRulesEditor,
    mai_thu_mau: thuMauEditor,
  });
})();
