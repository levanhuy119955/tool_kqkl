# tool_kqkl – PPC Tool / PPC Web (Phòng 1 – HTKH, Bkav)

Người dùng: HuyLV (admin). **Luôn trả lời bằng tiếng Việt**, ngắn gọn, đi thẳng kết luận.

## Quy tắc làm việc (bắt buộc)
- **Không tự chạy test dài / không tự test trên hệ thống thật.** Chỉ kiểm tra cú pháp (`python -m py_compile`, `pyflakes`,
  `node --check`). Cần test thì viết pytest ngắn trong `tests/` để anh tự chạy (`python -m pytest tests/<file>.py -q`).
- **Không commit khi chưa được bảo**; git push do anh tự làm. Không commit `mail_ai/_data/`.
- **Không đụng tổng đài (voipca/voipcg), CCS, MySQL thật** để thử. Đọc log + DB thật **chỉ đọc** thì được.
- Không lặp lại / lưu mật khẩu, OTP, khóa bí mật; không đăng nhập hộ. Dữ liệu nội bộ / khách hàng không gửi AI bên ngoài, che dữ liệu KH khi trích.
- Không đổi cài đặt hệ thống, diệt virus, ACL; không xóa file của anh. Sửa file lớn thì sao lưu bản cũ vào scratchpad trước.
- Sửa xong: nói rõ đã làm gì, file nào, cái gì **chưa** kiểm tra; nhắc **khởi động lại server web** nếu sửa Python, **Ctrl+F5** nếu sửa JS/CSS.

## Cấu trúc
- **Web (đang dùng chính)**: `web/` – FastAPI (`web/server.py`), task ở `web/tasks/<task>.py`, giao diện `web/templates/`,
  `web/static/` (app.js, style.css, spider.js = linh vật nhện). Nhóm anh hùng (heroes.js, stickmen.js) đang **tạm ẩn**.
- Desktop (ít dùng): `main_app_v2.py` (main_app.py không dùng). Nhiều module dùng chung: `duty_auto.py`, `pbx.py`,
  `task_xep_lich.py`, `task_kiem_tra_tldu.py`, `task_bao_cao_ngay.py`, `mail_ai/`.
- Tài liệu thiết kế: `THIET_KE_*.md` (vd `THIET_KE_TU_DONG_TRUC_CUOI_TUAN.md` = quy tắc trực / tổng đài / Work 59),
  `DE_XUAT_CAU_HINH.md` (ý tưởng đang hoãn).
- Công cụ: `tools/sprite_atlas.py` (dựng sprite nhân vật từ sheet game).

## Dữ liệu máy chủ web (chỉ đọc khi phân tích)
- Gốc: `C:\ProgramData\PPC_Web`. CSDL `ppc_web.db` (SQLite – mở `mode=ro`).
- **Log lượt chạy số N**: `runs/<N>/log.txt` (mỗi dòng 1 JSON: at, level, text). Anh thường chỉ gửi số lượt.
  Đọc: `PYTHONIOENCODING=utf-8 python -c "import json;[print(json.loads(l)['at'][11:19], json.loads(l)['text']) for l in open(r'C:\ProgramData\PPC_Web\runs\N\log.txt',encoding='utf-8')]"`
- Trạng thái Tự động cấu hình trực: `groups/1/cau_hinh_truc/state.json` (plan, pending_restore, w59_opened, watch, alerts,
  outlook, tool_done = sổ việc tool đã làm trong ngày).
- Cấu hình lưu trong DB bảng `config_entries` (scope group/user, task_id); Lịch đã chốt = khóa `roster_done` của task `xep_lich`.

## Lưu ý kỹ thuật
- Windows, Python 3.14; in tiếng Việt ra console cần `PYTHONIOENCODING=utf-8` hoặc `sys.stdout.reconfigure(encoding="utf-8")`.
- Lượt chạy web chạy trong tiến trình con với cấu hình nạp vào bộ nhớ (`app_config.set_runtime_overrides`): ghi bằng
  `update_config` chỉ có hiệu lực trong lượt; muốn lưu lâu phải khai `persist_keys` của task (xem `web/runner/manager.py`).
- Task "Tự động cấu hình trực" (`web/tasks/cau_hinh_truc.py`): mốc theo kế hoạch ngày + lượt Rà soát định kỳ
  (đồng bộ Lịch đã chốt ↔ CCS, so tổng đài với lịch, tự sửa nếu ô 'tự sửa' Bật). Test: `tests/test_fix_0311.py`.
