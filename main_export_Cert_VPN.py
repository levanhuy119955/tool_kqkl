# import os
# import hashlib
# import base64
# import zipfile
# import traceback
# import warnings
# import tkinter as tk
# from tkinter import filedialog, messagebox
# import customtkinter as ctk

# warnings.filterwarnings("ignore")

# from cryptography.hazmat.primitives.serialization import pkcs12
# from cryptography.hazmat.primitives import serialization

# ctk.set_appearance_mode("Dark")
# ctk.set_default_color_theme("blue")

# # ==================== THUẬT TOÁN CHUẨN DES-CBC OPENSSL ====================
# _IP = [
#     58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
#     62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
#     57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
#     61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7
# ]
# _FP = [
#     40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
#     38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
#     36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
#     34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25
# ]
# _PC1 = [
#     57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18,
#     10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
#     63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22,
#     14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4
# ]
# _PC2 = [
#     14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10,
#     23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
#     41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48,
#     44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32
# ]
# _SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
# _E = [
#     32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9,
#     8, 9, 10, 11, 12, 13, 12, 13, 14, 15, 16, 17,
#     16, 17, 18, 19, 20, 21, 20, 21, 22, 23, 24, 25,
#     24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1
# ]
# _P = [
#     16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
#     2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25
# ]
# _S_BOXES = [
#     [14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
#      0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
#      4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
#      15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13],
#     [15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
#      3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
#      0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
#      13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9],
#     [10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
#      13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
#      13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
#      1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12],
#     [7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
#      13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
#      10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
#      3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14],
#     [2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
#      14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
#      4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
#      11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3],
#     [12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
#      10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
#      9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
#      4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13],
#     [4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
#      13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
#      1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
#      6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12],
#     [13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
#      1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
#      7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
#      2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11]
# ]

# def _permute(block, table, input_len=64):
#     res = 0
#     for i, p in enumerate(table):
#         if (block >> (input_len - p)) & 1:
#             res |= (1 << (len(table) - 1 - i))
#     return res

# def _generate_subkeys(key_bytes):
#     key_int = int.from_bytes(key_bytes, "big")
#     cd = _permute(key_int, _PC1, input_len=64)
#     c = (cd >> 28) & 0x0FFFFFFF
#     d = cd & 0x0FFFFFFF
#     subkeys = []
#     for shift in _SHIFTS:
#         c = ((c << shift) & 0x0FFFFFFF) | (c >> (28 - shift))
#         d = ((d << shift) & 0x0FFFFFFF) | (d >> (28 - shift))
#         joined = (c << 28) | d
#         subkeys.append(_permute(joined, _PC2, input_len=56))
#     return subkeys

# def _des_encrypt_block(block_bytes, subkeys):
#     block = int.from_bytes(block_bytes, "big")
#     block = _permute(block, _IP, input_len=64)
#     l = (block >> 32) & 0xFFFFFFFF
#     r = block & 0xFFFFFFFF
#     for k in subkeys:
#         er = _permute(r, _E, input_len=32)
#         x = er ^ k
#         s_out = 0
#         for i in range(8):
#             chunk = (x >> (42 - 6 * i)) & 0x3F
#             row = ((chunk & 0x20) >> 4) | (chunk & 1)
#             col = (chunk >> 1) & 0x0F
#             s_out = (s_out << 4) | _S_BOXES[i][row * 16 + col]
#         f = _permute(s_out, _P, input_len=32)
#         l, r = r, l ^ f
#     pre_out = (r << 32) | l
#     return _permute(pre_out, _FP, input_len=64).to_bytes(8, "big")

# def export_openssl_des_cbc(private_key, password_str):
#     # 1. Trích xuất PKCS#1 PEM không mã hóa rồi giải mã Base64 lấy byte DER thô
#     pem_unencrypted = private_key.private_bytes(
#         encoding=serialization.Encoding.PEM,
#         format=serialization.PrivateFormat.TraditionalOpenSSL,
#         encryption_algorithm=serialization.NoEncryption()
#     )
#     b64_lines = [
#         line for line in pem_unencrypted.splitlines() 
#         if not line.startswith(b"-----")
#     ]
#     der_bytes = base64.b64decode(b"".join(b64_lines))

#     # 2. Tạo IV 8 bytes ngẫu nhiên
#     iv = os.urandom(8)
#     iv_hex = iv.hex().upper()

#     # 3. OpenSSL EVP_BytesToKey: key = MD5(password + IV)
#     pwd_bytes = password_str.encode("utf-8")
#     derived_key = hashlib.md5(pwd_bytes + iv).digest()[:8]

#     # 4. PKCS#7 Padding cho DES
#     pad_len = 8 - (len(der_bytes) % 8)
#     padded_data = der_bytes + bytes([pad_len] * pad_len)

#     # 5. Mã hóa DES-CBC từng khối 8 bytes
#     subkeys = _generate_subkeys(derived_key)
#     ciphertext = bytearray()
#     prev = iv
#     for i in range(0, len(padded_data), 8):
#         block = padded_data[i:i+8]
#         xored = bytes(a ^ b for a, b in zip(block, prev))
#         enc_block = _des_encrypt_block(xored, subkeys)
#         ciphertext.extend(enc_block)
#         prev = enc_block

#     # 6. Đóng gói chuẩn OpenSSL PEM DEK-Info: DES-CBC
#     b64 = base64.b64encode(ciphertext).decode("ascii")
#     lines = [b64[i:i+64] for i in range(0, len(b64), 64)]
    
#     pem_key = (
#         "-----BEGIN RSA PRIVATE KEY-----\n"
#         "Proc-Type: 4,ENCRYPTED\n"
#         f"DEK-Info: DES-CBC,{iv_hex}\n\n"
#         + "\n".join(lines) + "\n"
#         "-----END RSA PRIVATE KEY-----\n"
#     )
#     return pem_key.encode("utf-8")


# class TestExtractorApp(ctk.CTk):
#     def __init__(self):
#         super().__init__()

#         self.title("TEST TOOL - Chuẩn Hóa Xuất Cert Giống Hệt KeyStore Explorer")
#         self.geometry("660x540")
#         self.minsize(600, 500)

#         lbl_title = ctk.CTkLabel(
#             self, text="🔑 PKCS#12 EXTRACTOR (CHUẨN DES-CBC)", font=ctk.CTkFont(size=18, weight="bold"), text_color="#38BDF8"
#         )
#         lbl_title.pack(pady=(20, 4))

#         lbl_sub = ctk.CTkLabel(
#             self, text="Sinh file .cer và .key chuẩn 100% khớp từng tiêu chuẩn KeyStore Explorer",
#             font=ctk.CTkFont(size=12), text_color="#94A3B8"
#         )
#         lbl_sub.pack(pady=(0, 15))

#         frame_input = ctk.CTkFrame(self, fg_color="#1E293B", corner_radius=10)
#         frame_input.pack(fill="x", padx=25, pady=10)

#         lbl_file = ctk.CTkLabel(frame_input, text="1. Chọn file .p12 cần test:", font=ctk.CTkFont(weight="bold"))
#         lbl_file.pack(anchor="w", padx=15, pady=(10, 2))

#         row_file = ctk.CTkFrame(frame_input, fg_color="transparent")
#         row_file.pack(fill="x", padx=15, pady=(0, 10))

#         self.entry_p12_path = ctk.CTkEntry(row_file, placeholder_text="Đường dẫn file .p12...", height=32)
#         self.entry_p12_path.pack(side="left", fill="x", expand=True)

#         btn_browse = ctk.CTkButton(row_file, text="📂 Duyệt File", width=100, height=32, command=self.choose_file)
#         btn_browse.pack(side="right", padx=(8, 0))

#         lbl_pwd = ctk.CTkLabel(frame_input, text="2. Mật khẩu giải mã .p12:", font=ctk.CTkFont(weight="bold"))
#         lbl_pwd.pack(anchor="w", padx=15, pady=(5, 2))

#         self.entry_pwd = ctk.CTkEntry(frame_input, height=32)
#         self.entry_pwd.insert(0, "123456a@A")
#         self.entry_pwd.pack(fill="x", padx=15, pady=(0, 15))

#         self.btn_run = ctk.CTkButton(
#             self, text="🚀 TRÍCH XUẤT .CER & .KEY & TẠO ZIP", height=42,
#             font=ctk.CTkFont(size=13, weight="bold"), fg_color="#2563EB", hover_color="#1D4ED8",
#             command=self.extract_certificates
#         )
#         self.btn_run.pack(padx=25, pady=(5, 10), fill="x")

#         self.txt_log = ctk.CTkTextbox(self, font=ctk.CTkFont(family="Consolas", size=12), fg_color="#0F172A", text_color="#E2E8F0")
#         self.txt_log.pack(fill="both", expand=True, padx=25, pady=(0, 15))

#     def log(self, text):
#         self.txt_log.insert("end", text + "\n")
#         self.txt_log.see("end")

#     def choose_file(self):
#         initial_dir = os.path.expanduser(r"~\Downloads")
#         file_selected = filedialog.askopenfilename(
#             initialdir=initial_dir,
#             title="Chọn file .p12",
#             filetypes=[("PKCS#12 Certificate", "*.p12;*.pfx"), ("All Files", "*.*")]
#         )
#         if file_selected:
#             self.entry_p12_path.delete(0, "end")
#             self.entry_p12_path.insert(0, file_selected)
#             self.log(f"[+] Đã chọn file: {file_selected}")

#     def extract_certificates(self):
#         p12_path = self.entry_p12_path.get().strip()
#         pwd = self.entry_pwd.get().strip()

#         if not p12_path or not os.path.exists(p12_path):
#             messagebox.showwarning("Cảnh báo", "Vui lòng chọn một file .p12 hợp lệ!")
#             return

#         try:
#             self.log("=" * 50)
#             self.log("[*] Bắt đầu đọc file .p12...")

#             with open(p12_path, "rb") as f:
#                 p12_bytes = f.read()

#             private_key, cert, _ = pkcs12.load_key_and_certificates(p12_bytes, pwd.encode("utf-8"))

#             if cert is None:
#                 self.log("[-] Không tìm thấy Certificate trong file .p12!")
#                 return

#             desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
#             out_dir = os.path.join(desktop_dir, "Test_Cert_Output")
#             os.makedirs(out_dir, exist_ok=True)

#             base_name = os.path.splitext(os.path.basename(p12_path))[0]
#             cer_path = os.path.join(out_dir, f"{base_name}.cer")
#             key_path = os.path.join(out_dir, f"{base_name}.key")
#             txt_path = os.path.join(out_dir, f"{base_name}.txt")
#             zip_path = os.path.join(out_dir, f"{base_name}.zip")

#             # 1. Xuất file .cer (chuẩn X.509 PEM)
#             with open(cer_path, "wb") as f:
#                 f.write(cert.public_bytes(serialization.Encoding.PEM))
#             self.log(f"[+] 1. Đã xuất .cer: {cer_path}")

#             # 2. Xuất file .key (chuẩn xác 100% DES-CBC OpenSSL)
#             if private_key:
#                 self.log("[*] Đang mã hóa Private Key theo chuẩn DES-CBC...")
#                 key_bytes = export_openssl_des_cbc(private_key, pwd)
#                 with open(key_path, "wb") as f:
#                     f.write(key_bytes)
#                 self.log(f"[+] 2. Đã xuất .key (chuẩn DES-CBC): {key_path}")
#             else:
#                 self.log("[-] Không có Private Key trong file .p12")

#             # 3. Xuất file .txt (mật khẩu)
#             with open(txt_path, "w", encoding="utf-8") as f:
#                 f.write(pwd)
#             self.log(f"[+] 3. Đã tạo file Password .txt: {txt_path}")

#             # 4. Nén vào file .zip (gồm đúng 3 file: .cer, .key, .txt)
#             with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
#                 if os.path.exists(cer_path):
#                     zipf.write(cer_path, arcname=f"{base_name}.cer")
#                 if os.path.exists(key_path):
#                     zipf.write(key_path, arcname=f"{base_name}.key")
#                 if os.path.exists(txt_path):
#                     zipf.write(txt_path, arcname=f"{base_name}.txt")

#             self.log(f"[🎉] 4. ĐÃ NÉN THÀNH CÔNG FILE ZIP: {zip_path}")
#             os.startfile(out_dir)

#         except Exception as e:
#             err_msg = traceback.format_exc()
#             self.log(f"[-] LỖI XỬ LÝ:\n{err_msg}")
#             messagebox.showerror("Lỗi", f"Lỗi chi tiết:\n{e}")


# if __name__ == "__main__":
#     app = TestExtractorApp()
#     app.mainloop()