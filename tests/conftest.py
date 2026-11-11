"""Bật task thử bộ chạy (demo) cho bộ test – trên web task này bị ẩn. Lượt chạy con (spawn) kế thừa biến môi trường."""
import os

os.environ.setdefault("PPC_TEST_TASKS", "1")
