"""Thư mục dữ liệu của task Xử lý mail tự động trên web (thay cho thư mục Desktop\\Mail AI của bản desktop).

Web đặt MAILAI_DATA_DIR = thư mục dữ liệu lâu dài của nhóm TRƯỚC khi import các module trong gói này. Mọi file cấu hình
(categories.json, link_rules.json) và trạng thái (cache phân loại, đếm thử lại, người nhận kế tiếp, log ngày...) nằm ở đó,
tách hẳn khỏi bản desktop. Chưa có categories.json / link_rules.json -> chép bản mặc định (lấy từ desktop ngày 28/10/2026).
"""
import os
import shutil
from pathlib import Path

PKG_DIR = Path(__file__).parent
DATA_DIR = Path(os.environ.get("MAILAI_DATA_DIR") or PKG_DIR / "_data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

for _name in ("categories", "link_rules"):
    _target = DATA_DIR / f"{_name}.json"
    if not _target.exists():
        shutil.copyfile(PKG_DIR / f"{_name}.default.json", _target)
