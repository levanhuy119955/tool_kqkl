# ĐỀ XUẤT CẢI TIẾN CẤU HÌNH - PPC Tool (tool_kqkl)

> Rà soát ngày 09/10/2026 (bản 5.6). **Chưa làm gì** - lưu lại để khi cần cải tiến thì xem lại.
> Mục tiêu: bớt các giá trị ghi cứng trong code để tool linh hoạt (vd chạy cho Phòng 2 với hàng đợi 6805 / 6901,
> đổi máy chủ, đổi work, đổi mẫu báo cáo...) mà không phải sửa code.
> Số dòng (file:dòng) đúng tại thời điểm rà soát, sau này sửa code có thể lệch vài dòng.
> Mức ưu tiên: **Cao** = hay thay đổi / chặn việc dùng cho phòng khác · **TB** = nên làm · **Thấp** = để nguyên cũng được.

---

## 1. Tóm tắt - nên làm trước

| # | Việc | Ảnh hưởng tới | Ưu tiên |
|---|------|---------------|---------|
| 1 | **"Hồ sơ phòng" (cấu hình tổng đài theo phòng)**: tên phòng, đầu số + điều kiện clid, hàng đợi chính / tràn, lời chào tính Nháy, báo bận, hộp thư, hàng đợi Tết | Task 2, 2.1, 2.2, 2.3 (đề xuất, số liệu lễ), SQL | Cao |
| 2 | **Tên phòng dùng chung** (`dept_name`, đang ghi cứng "Phòng 1" ở nhiều chỗ) | Báo cáo ngày, KPI, Hậu kiểm, ảnh lịch, Excel, đọc file trực lễ | Cao |
| 3 | **Ngưỡng tỷ lệ đáp ứng 95% dùng chung 1 chỗ** (đang có 5 chỗ, chỉ 2.2 sửa được) | Task 2, 2.1, KPI, 2.3 | Cao |
| 4 | **Mật khẩu cert (.p12) chuyển vào keyring**, bỏ 2 chỗ ghi cứng | 1.1 Gia hạn cert, 1.2 Xuất cert VPN | Cao |
| 5 | **Địa chỉ máy chủ** vào Cài đặt chung: EJBCA, danh sách CCS (ccs3/ccs2/ccs), voiprecord, rps | 1, 1.1, mọi task CCS, Task 7, Task 2 | Cao |
| 6 | **Work CCS (59, 439) + phòng ban (AC1 = 80)** cấu hình được | Work 59, Báo cáo ngày, 2.1, Hậu kiểm, Xếp lịch | Cao |
| 7 | **Google Sheet** (ID + tab) vào cấu hình | Task 2 (NS nghỉ), 2.1, Thống kê lỗi | Cao |
| 8 | **Prompt AI + danh mục tình huống ra file riêng** (sửa không cần build) | Task 7, Hậu kiểm ICD | Cao |
| 9 | **Ca làm việc Task 7** định nghĩa 1 chỗ (tên + giờ) | Task 7 | Cao |
| 10 | Sửa mấy lỗi nhỏ phát hiện khi rà (mục 4) | - | TB |

---

## 2. Thiết kế chung đề xuất

### 2.1. "Hồ sơ phòng" (đề xuất chính)
Một màn hình cấu hình (Cài đặt chung > tab "Phòng / Tổng đài"), cho phép nhiều hồ sơ, mặc định có **Phòng 1** đúng như hiện nay
(không ảnh hưởng cách đang chạy). Khi chạy task số liệu thì chọn hồ sơ.

| Mục | Phòng 1 (hiện tại, đang ghi cứng) | Đang nằm ở |
|-----|-----------------------------------|-----------|
| Tên phòng / nhãn trong file | "Phòng 1" | nhiều file (mục 3) |
| Nhánh 2: tên + đầu số + điều kiện clid | 19001854: `"19001854%`, `"AC%` | thu7:34-48, tldu:110-130, xep_lich:2449, 2486 |
| Nhánh 1 | 1900545414: `"1900545414%`, `"IN_Bkup_CA%`, `"CA%`, `"BkavCA_DaiLy%`, `"CADL%` | thu7:44-47, xep_lich:2486 |
| Hàng đợi chính / hàng đợi tràn (45 giây) | 6801 / 6803 | thu7, tldu:35-36, 765-772, 900-920, main_app 1542-1563, 1616, 1658, 1749, xep_lich 2535-2695 |
| Lời chào tính Nháy | app-announcement-387 (N2), 389 (N2), 397 (N1) | thu7:53 |
| CĐƯ khi chưa vào máy | app-announcement-321 (báo bận), ext-queues trống | thu7:54, tldu:765 |
| Hộp thư thoại | vms4809 | thu7:55, tldu |
| Hàng đợi Tết + Nháy Tết | 9201, 9202 (đã cấu hình được) · ivr-*, app-blackhole | xep_lich:2471, 2493 |
| Bảng dữ liệu | cdrlog.cdr | thu7, tldu:116-124, xep_lich |
| Work XL / tồn | 59 (XL), 59 + 439 (tồn) | thu7:65, ngay:25 |

- Tool **tự ghép câu SQL** từ hồ sơ; thêm nút **"Xem câu SQL"** để copy sang MySQL Query Browser đối chiếu.
- Bỏ đoạn tách chuỗi SQL dễ gãy `split("AND (dst IN (6801, 6803)")` ở xep_lich (đổi SQL 2.1 là hỏng).
- Task 2.2 phức tạp nhất (logic hàng đợi chính / tràn, đọc từng lượt đổ chuông) - làm sau cùng.

### 2.2. Thông số dùng chung
- `target_rate` 95% (một chỗ, các task đọc chung - hiện 2.2 có `tldu_params.threshold`, nên dùng luôn cái này).
- Địa chỉ máy chủ, endpoint AI, thư mục profile Chrome dùng chung (đang lặp ở ngay:437 và kpi:430).
- **Chuyển các cài đặt đang nằm trong cửa sổ 2.2 mà task khác cũng dùng sang ⚙ Cài đặt chung** (thêm tab "Dùng chung"), để người dùng không phải đoán phải vào 2.2 mới sửa được:
  | Cài đặt (đang ở 2.2) | Task dùng | Ghi chú |
  |---|---|---|
  | Ngưỡng tỷ lệ đạt `threshold` (Nâng cao) | Task 2, 2.1, 2.2, KPI, 2.3 (Đề xuất số người) | đã đọc chung qua `rate_threshold()` - chỉ cần dời ô nhập |
  | Ngày lễ (tab Ngày lễ) | Task 2 (khung giờ SQL), 2.2, 2.3 (bỏ ngày lễ khi xếp tuần) | |
  | Cao điểm hóa đơn `invoice_days` (Nâng cao) | 2.2, 2.3 (Đề xuất số người) | |
  | Giờ SQL theo loại ngày + giờ trực tối (Giờ ca & SQL) | 2.2, Task 2 (tỷ lệ đáp ứng) | có thể để lại 2.2, chỉ ghi chú |
  | Danh bạ SML | 2.2, Task 2 (nhận biết trực tối), 2.3 (Số liệu đợt lễ) | nên thành 1 phần của "Hồ sơ phòng" |
  Tạm thời (09/10/2026): mục "Cài đặt dùng chung giữa các task" trong nút ❓ Hướng dẫn (app_help.py) liệt kê bảng này.

### 2.3. File ngoài (sửa không cần build lại)
- `template/prompt_task7.txt` (prompt chấm log), `template/prompt_hau_kiem.txt`, `template/danh_muc_tinh_huong_439.xlsx` (STATUS_CATALOG).
- Mẫu Excel chọn bằng nút "Chọn file" hoặc glob (như Hậu kiểm đang làm) thay vì tên cố định.

---

## 3. Chi tiết theo task

### 3.1. Cert EJBCA (1, 1.1, 1.2) - ejbca_common, task_check_cert, task_gia_han_cert, task_export_cert_vpn
| file:dòng | Giá trị ghi cứng | Đề xuất | Ưu tiên |
|-----------|------------------|---------|---------|
| gia_han:19, export_vpn:16/63/67, **main_app_v2:1269** | Mật khẩu cert chung (bản sao thứ 2 dán thẳng ở main_app) | keyring `cert_password`, 1 chỗ dùng chung; ô mật khẩu ở card 1.2 để trống | **Cao** |
| ejbca_common:6 | Địa chỉ EJBCA (IP nội bộ :8443) | `ejbca_base_url` ở Cài đặt chung | Cao |
| ejbca_common:7 | Báo trước 30 ngày (cũng in vào tên file, nhãn card main_app:480) | `cert_expire_days` | Cao |
| gia_han:212/214 | Hạn cert mới = 3 năm | `cert_validity_years` | Cao |
| gia_han:219-249 | Không chọn End Entity Profile / Cert Profile / CA (dùng mặc định của EJBCA) | cấu hình profile / CA và chọn trên form | Cao |
| gia_han:201-206 | Đặt tên user mới: x → x.1 → x.2 | ghi chú lại / cấu hình mẫu | TB |
| gia_han:210/215 | Múi giờ +07:00 | lấy từ máy / cấu hình | TB |
| gia_han:291 vs export_vpn:46/59 | File mật khẩu trong zip: `Pass.txt` (1.1) khác `{tên}.txt` (1.2) | thống nhất 1 tên, cấu hình được | TB |
| gia_han:149-187 | Định dạng .key DES-CBC | tùy chọn nếu bên VPN cần AES / PKCS#8 | Thấp |

### 3.2. CCS dùng chung - ccs_common, app_config
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| ccs_common:6-10 | ccs3 / ccs2 / ccs .bkav.com (thứ tự thử) | `ccs_hosts` (mỗi dòng 1 host) ở Cài đặt chung | Cao |
| app_config:27 | SECRET_KEYS | thêm `cert_password` nếu làm mục 3.1 | TB |

### 3.3. Work 59 (task_chuyen_viec_59)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :7, :151, :22 | Tên work "Gọi HTKT CKS (59)", chữ lọc "59", radio "Gọi HTKT CKS :" | cấu hình work (id + nhãn) | Cao |
| :8 | Phòng ban AC1 = "80" | `work59_dept_value` | Cao |
| :159 | Loại sản phẩm `#ddlProductType` = "2" | cấu hình | TB |
| :88, 146, 424, 465 | Menu "Hỗ trợ kỹ thuật AC thường" | cấu hình nếu phòng khác dùng trang khác | TB |
| :140 | Mức nhận việc 100% | cấu hình | TB |
| :438 + main_app_v2:2586 | Chu kỳ 60 giây: **không có ô sửa, và mỗi lần Lưu bị ghi đè về 60** | thêm ô trong popup Work 59, giữ giá trị đã lưu | TB |

### 3.4. Hậu kiểm ICD (task_hau_kiem_icd)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :31 | Work 439 (lặp với xep_lich:22) | cấu hình work | Cao |
| :29 + :917-921 | Chọn 6 NV, 3 nhóm × 2 người (VĐM cao / TB / thấp) - **2 chỗ phải sửa cùng lúc** | cấu hình danh sách nhóm + số người/nhóm | Cao |
| :30 | 5 ICD / NV | cấu hình | Cao |
| :46-99 | Danh mục ~55 mã tình huống work 439 | file Excel / JSON cạnh template | Cao |
| :709-736 | Prompt AI chấm hậu kiểm | file prompt ngoài | Cao |
| :946, 1020-1024, 1034 | "HTKH Phòng 1", tên file "...Phong1..." | `dept_name` | Cao |
| :39-40 | Cửa sổ NKXL -24h / +36h | cấu hình | TB |
| :42 | Mẫu "HK trang thai cuoi*.xlsx" | chọn file | TB |

### 3.5. Báo cáo ngày - Task 2 (task_bao_cao_ngay)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :25-27 | Work tồn 59 + 439, mốc 21h30, giờ 08:00-23:00 | cấu hình | Cao |
| :34 | Mục rps "Tổng cuộc gọi nhánh 2" | cấu hình theo hồ sơ phòng | Cao |
| :37 | Sheet NS nghỉ "TH NS PHONG 1" (ID) | URL sheet trong cấu hình | Cao |
| :39 | Tiêu đề "Số liệu HTKH Phòng 1 ngày..." (KPI đọc ngược tiêu đề này - kpi:144) | ghép từ `dept_name` (sửa 2 nơi cùng lúc) | Cao |
| :42 | Ngưỡng 95 | ngưỡng chung | Cao |
| :476 / :743 | **Người nhận Vala: luôn là acc CCS** - tham số `vala_recipient` có nhưng giao diện không truyền | thêm ô "Người nhận Vala" | Cao |
| :229 | Bỏ acc bắt đầu "kho" khi đếm tồn | `exclude_acc_prefixes` | TB |
| :396-411 | Tên cột sheet NS nghỉ | ánh xạ cột nếu sheet Phòng 2 khác | TB |
| :616 | Sai lệch rps vs SQL 0,01% | thêm vào tldu_params | Thấp |

### 3.6. Số liệu Thứ 7 - Task 2.1 (task_thong_ke_thu7)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :34-55 | SQL 2 nhánh, phân loại Nháy / CĐƯ / ĐƯ, vms4809 | **hồ sơ phòng** (mục 2.1) | Cao |
| :30-31 | Ca Sáng 07:30-12:00, Chiều 12:00-20:00 | `thu7_shifts` | Cao |
| :58-61 | Google Sheet "SL HTKH" (ID, gid, tab) | cấu hình URL + tab | Cao |
| :65-66 | Work XL 59, mốc 12h / 21h30 | cấu hình | Cao / TB |
| :664 | Ngưỡng 95 (số trần) | ngưỡng chung | Cao |
| :62-64 | Tiêu đề khối, câu nhận xét | cấu hình chữ | TB / Thấp |
| :653 | Tỷ lệ cả ngày = TB 2 ca (không gộp) | ghi chú / tùy chọn | TB |
| main_app_v2:3269 | Chỉ cho chạy sau 20:30 thứ 7 | lấy theo giờ hết ca chiều | TB |
| :26-28 + main_app_v2:2118 | Mặc định MySQL lặp 2 nơi | main_app import hằng số | Thấp |

### 3.7. Kiểm tra tỷ lệ đáp ứng - Task 2.2 (task_kiem_tra_tldu)
Đã cấu hình được nhiều (danh bạ SML, giờ ca, ngày lễ, giải lao, các tham số ở popup ⚙). Còn ghi cứng:

| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :35-36, 765-772, 900-920 | Hàng đợi 6801 (chính) / 6803 (tràn), nhãn "queue chính / chặn" | hồ sơ phòng; cột queue trong popup sinh theo cấu hình | Cao |
| :110-130 | SQL CĐƯ nhánh 2, SQL trôi (`%19001854%` / `%AC%` rộng hơn SQL 2.1) | ghép từ hồ sơ phòng | Cao |
| :68 | "Trực tối" = ca kết thúc sau 21:00 (Task 2 dùng chung) | tham số `evening_after` | Cao |
| :66, :48 | KH cúp khi vừa đổ chuông 5 giây; chiều thứ 7 từ 13:00 | thêm vào tham số | TB |
| :972-973 | Tải tăng: +3 cuộc / +10% | thêm vào tham số | TB |
| :71-85 | Danh sách 25 NV Phòng 2 (tên + SML) nằm trong code | file seed JSON | TB |
| :1401 / :1309 | Tên file / tiêu đề không có tên phòng | thêm `dept_name` | TB / Thấp |

### 3.8. Thống kê lỗi (task_thong_ke_loi)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :15 | URL Google Sheet theo dõi lỗi | cấu hình | Cao |
| :16 | Sản phẩm CKS / IVAN / TVAN (tên file :251 không theo danh sách này) | cấu hình danh sách | TB |

### 3.9. KPI tháng (task_bao_cao_kpi)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :21 | Link nhóm Vala đọc báo cáo | cấu hình | Cao |
| :24-25 | Mẫu "KPI thang 7_2026.xlsx" / "KPI thang 8_2026.xlsx" (4 / 5 tuần) | chọn file / glob | Cao |
| :27 | Ngưỡng 95 | ngưỡng chung | Cao |
| :144, :411, :259 | Nhận diện tin nhắn / ảnh theo "Phòng 1" | `dept_name` | Cao |
| :109-139 | Tuần KPI: Thứ 6 → Thứ 5, bỏ CN | cấu hình nếu quy định đổi | TB |
| :672-675 | Dòng 7-10 bị ghi đè = 0 | cấu hình "dòng không đụng tới" | TB |
| :28 | Tổng NS dự phòng 20 | cấu hình | TB |

### 3.10. Rà soát Log & NKXL - Task 7 (task_ra_soat_log_nkxl + main_app_v2)
| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| ra_soat:208-234 + main_app:193-198 | Ca: tên ở main_app, giờ ở ra_soat (khớp theo chữ "sáng / chiều / ngoài giờ") | `task7_shifts` [{tên, từ, đến}] dùng chung | Cao |
| ra_soat:406, 421 | Máy chủ ghi âm voiprecord.bkav.com | `voip_base_url` | Cao |
| ra_soat:811-866 | Prompt chấm điểm (câu chào chuẩn, 6 mục, 5 dịch vụ) | file prompt ngoài (giữ nguyên tên mục vì bộ đọc kết quả dựa vào) | Cao |
| ra_soat:25-26 | Thang điểm 90 / 75 / 60 | cấu hình | TB |
| ra_soat:22 | Tối đa 2 cuộc / NV / ngày khi lấy cả tháng | cấu hình | TB |
| ra_soat:532-539 | Mẫu dòng NKXL hệ thống | danh sách cấu hình | TB |
| ra_soat:628-629 | Cửa sổ ghép NKXL 30 phút / 36 giờ | cấu hình | TB |
| ra_soat:1013, 1043 + main_app:927, 1015, 1054 | Endpoint Gemini / OpenAI | `gemini_base_url` / `openai_base_url` (proxy) | TB |
| ra_soat:1067-1074 | Bảng giá AI + tỷ giá 26.000 (tỷ giá chỉ sửa được trong config.json) | bảng giá + ô tỷ giá ở Cài đặt chung | TB |
| ra_soat:1516-1538 | Mẫu Excel + tiêu đề cột ghi đè lên mẫu | chọn file mẫu, đọc tiêu đề từ mẫu | TB |

### 3.11. Xếp lịch trực - Task 2.3 (task_xep_lich + main_roster_demo)
Phần lớn đã cấu hình được (NV, ca, phụ trách, mốc, đổi lịch, nghỉ, hàng đợi Tết...). Còn ghi cứng:

| file:dòng | Giá trị | Đề xuất | Ưu tiên |
|-----------|---------|---------|---------|
| :22 | Work 439 | `roster_cfg.work_id` (chọn từ CCS) | Cao |
| :1941-1972, 2420-2442, 2733-2924, cảnh báo :611... | "Phòng 1" trong ảnh / Excel / thông báo | `dept_name` | Cao |
| :2073-2087 | Đọc file trực lễ chỉ lấy dòng "Phòng 1" | nhãn phòng trong cấu hình | Cao |
| :639 (+ chữ "95%" ở :870...) | Mục tiêu tỷ lệ 0,95 | ngưỡng chung | Cao |
| :2449, 2486-2490, 2535-2695 | Đầu số, clid, hàng đợi 6801/6803 (tách chuỗi SQL) | hồ sơ phòng | Cao |
| :640-643 | Nền 3 tuần, năng lực 3 tuần, nhìn lại 52 tuần, sát hạn 4 ngày | khối "Đề xuất" trong cấu hình | TB |
| :663-672 | Hạn kê khai (20 hằng tháng, quý, 31/03) - cũng ở tldu:368 | danh sách hạn dùng chung | TB |
| :899-905, 2879-2880 | Luật NV Gọi (1-2, tải cao 3; lễ tối đa 2, Ca 4 = 1) | cấu hình | TB |
| :2448 | Giờ SQL ngày lễ 08:00-21:00 | cấu hình / dùng tham số 2.2 | TB |
| :2227, 2134-2147 | Đọc ô giờ (≤8h → Ca 3, ≥21h → Ca 4), nhãn Ca 1-4 / Dự phòng | lấy từ giờ của 2 ca lễ | TB |
| :158-162 | Ca t7_hc_sang, le_ca3, le_ca4 luôn tự thêm lại (không xóa được) | cho ẩn | TB |
| :2493 | Nháy Tết: ivr-*, app-blackhole | hồ sơ phòng | TB |

---

## 4. Lỗi / chỗ chưa nhất quán phát hiện khi rà (nên sửa dù chưa làm cấu hình)
> ✅ = ĐÃ SỬA ngày 09/10/2026.

1. ✅ **Work 59: chu kỳ 60 giây bị ghi đè** mỗi lần bấm Lưu - đã thêm ô "Quét mỗi ... giây" (10-3600) trên card Work 59, Lưu acc không ghi đè nữa, nhãn card hiện đúng số giây.
2. ✅ **Báo cáo ngày luôn gửi Vala cho chính acc CCS** - đã thêm ô "tới:" trên card Task 2 (config `daily_vala_recipients`): trống = chính mình; acc hoặc tên nhóm chat; nhiều người cách nhau `;`, người nào lỗi thì ghi log và gửi tiếp người khác.
3. ✅ **Ngưỡng 95% ở 5 chỗ** - giờ tất cả đọc 1 chỗ: `task_kiem_tra_tldu.rate_threshold()` = ô "Ngưỡng tỷ lệ đạt (%)" ở card 2.2 > ⚙ Cài đặt > Nâng cao (Task 2, 2.1, 2.2, KPI, Đề xuất 2.3).
4. ✅ **Mật khẩu cert dán cứng 2 lần** - đã chuyển vào keyring (`cert_password`, ô "Mật khẩu chung chứng thư số" ở ⚙ CÀI ĐẶT CHUNG mục 1); task 1.1 / 1.2 đọc từ đó, chưa nhập thì báo lỗi; ô mật khẩu card 1.2 để trống = dùng mật khẩu chung. (Script cũ chạy riêng `main_export_Cert_VPN.py` - không dùng trong tool, không đóng gói - vẫn còn mật khẩu trong code.)
5. ✅ **File mật khẩu trong zip khác nhau** - cả 1.1 và 1.2 dùng chung `Pass.txt` (hằng số `PASS_FILE_NAME` trong task_gia_han_cert).
6. **Mặc định MySQL lặp 2 nơi** (thu7:26-28, main_app_v2:2118-2119).
7. **xep_lich tách chuỗi câu SQL của 2.1** để thay hàng đợi - đổi câu SQL 2.1 là phần số liệu lễ hỏng.
8. **task_clean_junk.py** không còn gắn vào giao diện (có thể là code thừa); nếu dùng lại thì nó dọn Thùng rác vĩnh viễn không hỏi.
9. Nhãn card "EJBCA (30 ngày)", chú thích "20:59 / 23:59 / ≥ 95%" là chữ cố định, không theo cấu hình thật.
10. Thư mục profile Chrome "User Data PPC" lặp ở ngay:437 và kpi:430.

---

## 5. Đã cấu hình được (không cần đề xuất lại)
- **Cài đặt chung:** thư mục lưu, Chrome ẩn, tài khoản CCS (mật khẩu keyring), khóa và model Gemini / OpenAI, model dự phòng.
- **MySQL:** host / port / user + mật khẩu (keyring) - nút ⚙ ở card 2.1.
- **Work 59:** acc nguồn / đích, danh sách acc dùng chung, acc trực đêm / ngày.
- **Task 2.2:** danh bạ SML (+ tick queue), giờ ca, ngày lễ, giải lao, ngưỡng, giờ SQL theo loại ngày, giây trôi, sai lệch giải lao, ngày hóa đơn...
- **Task 7:** danh sách NV - máy lẻ, dung lượng file, ca, chỉ tiêu từng NV.
- **Hậu kiểm:** danh sách NV.
- **Xếp lịch 2.3:** NV, nhóm Chẵn / Lẻ, việc làm được, phụ trách, mốc luân phiên, các ca (dòng CCS, ca bộ chia việc, số người, NV), đổi lịch, nghỉ phép, lịch đã chốt, kế hoạch / số liệu lễ, hàng đợi Tết.

---

## 6. Gợi ý thứ tự làm khi cần
1. **Đợt 1 (nhanh, ít rủi ro):** sửa các lỗi ở mục 4; ngưỡng 95% dùng chung; mật khẩu cert vào keyring; `dept_name`.
2. **Đợt 2:** Cài đặt chung thêm máy chủ (EJBCA, CCS hosts, voiprecord, rps, endpoint AI), Google Sheet, link Vala, mẫu Excel.
3. **Đợt 3:** Hồ sơ phòng cho Task 2.1 + Số liệu lễ + Đề xuất số người (ghép SQL từ cấu hình, nút xem SQL).
4. **Đợt 4:** Prompt / danh mục ra file ngoài (Task 7, Hậu kiểm); ca Task 7.
5. **Đợt 5:** Task 2.2 theo hồ sơ phòng (phức tạp nhất), Hậu kiểm theo nhóm cấu hình.
