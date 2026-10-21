import os
import httpx
from openai import OpenAI

# 1. Tắt Proxy của công ty đối với các kết nối localhost / 127.0.0.1
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

# 2. Tạo client HTTP riêng bỏ qua hoàn toàn mọi Proxy
http_client = httpx.Client(
    trust_env=False  # Dòng này ép Python không dùng Proxy máy công ty
)

# 3. Kết nối thẳng vào AI trên máy bạn
client = OpenAI(
    base_url="http://127.0.0.1:1235/v1",  # Dùng 127.0.0.1 thay cho localhost
    api_key="lm-studio",
    http_client=http_client,
)

print("Đang gửi câu hỏi sang AI Local...")

try:
    response = client.chat.completions.create(
        model="qwen2.5-coder-1.5b-instruct",
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là trợ lý AI văn phòng. Trả lời thật ngắn gọn bằng"
                    " tiếng Việt."
                ),
            },
            {
                "role": "user",
                "content": "viết hàm sắp xếp trong mảng python? Trả lời thật ngắn gọn.",
            },
        ],
        temperature=0.3,
    )

    print("\n--- AI TRẢ LỜI THÀNH CÔNG ---")
    print(response.choices[0].message.content)

except Exception as e:
    print(f"\nLỗi: {e}")