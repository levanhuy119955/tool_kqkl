// Quản trị → Lượt chạy: "Chuẩn bị khởi động lại" – ngừng tạo / chạy lượt mới, chờ lượt đang chạy xong, báo lúc an toàn
(() => {
  const box = document.querySelector("[data-maintenance]");
  if (!box) return;
  const csrf = document.body.dataset.csrf || "";
  const text = box.querySelector("[data-maint-text]");
  const list = box.querySelector("[data-maint-list]");
  const on = box.querySelector("[data-maint-on]");
  const off = box.querySelector("[data-maint-off]");
  const render = (d) => {
    list.replaceChildren(...[
      ...d.active.map((r) => `Đang chạy: #${r.id} ${r.task} (${r.acc})`),
      ...d.upcoming.map((u) => `Sắp tới ${u.time}: ${u.task} – ${u.label}`),
    ].map((t) => Object.assign(document.createElement("li"), {textContent: t})));
    on.hidden = Boolean(d.since);
    off.hidden = !d.since;
    if (!d.since) {
      box.dataset.state = "";
      text.textContent = d.safe ? "Không có lượt đang chạy, 30 phút tới không có việc hẹn giờ – khởi động lại lúc này ổn."
        : "Bấm 'Chuẩn bị khởi động lại' trước khi tắt server: web ngừng nhận lượt mới, lượt đang chạy chạy nốt.";
      return;
    }
    box.dataset.state = d.active.length ? "waiting" : "safe";
    text.textContent = d.active.length
      ? `Đã bật từ ${d.since} (tự hết sau 30 phút nếu chưa khởi động lại) – chờ ${d.active.length} lượt chạy xong (Mail AI tự dừng sau khi xong hồ sơ đang làm, tối đa ~7 phút; bật lại server xong lịch tự chạy lại)…`
      : `✔ AN TOÀN – không còn lượt nào chạy. Khởi động lại server ngay được (bật lại xong tự hết chế độ này, mốc lỡ tự chạy bù).`;
  };
  const load = async (method = "GET", body) => {
    try {
      const res = await fetch("/api/admin/maintenance", {
        method, headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
        body: body ? JSON.stringify(body) : undefined,
      });
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail || "Lỗi");
      render(d);
    } catch (e) {
      text.textContent = `Không đọc được trạng thái: ${e.message}`;
    }
  };
  on.addEventListener("click", () => load("POST", {on: true}));
  off.addEventListener("click", () => load("POST", {on: false}));
  load();
  window.setInterval(load, 10000);
})();
