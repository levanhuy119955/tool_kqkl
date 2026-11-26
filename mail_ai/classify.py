"""Phân loại mail bằng AI – bản web. Thay classify.py của desktop (Claude + key Gemini MIỄN PHÍ qua SDK):
dùng API key TRẢ PHÍ dùng chung của web (⚙ Cấu hình hệ thống → AI: Gemini / OpenAI), gọi REST trực tiếp.
Prompt + nhãn giữ nguyên (classify_prompt.py, categories.json) -> kết quả cùng dạng với desktop:
    {"requests": [{category, confidence, reasoning, incident_status_id, work_id, provider}], "extracted_info": {...},
     "provider": "gemini" | "openai"}
Không ghi token / chi phí (bản web bỏ phần thống kê chi phí AI)."""
import hashlib
import json
import re
import time

import requests

from ._paths import DATA_DIR
from . import subject_rules
from .classify_prompt import CLASSIFY_TOOL_SCHEMA, build_system_prompt

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"       # model bản desktop đang chạy ổn
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
TIMEOUT = (15, 90)                               # (kết nối, chờ trả lời) giây

# Cấu trúc trả về ép cho Gemini (tập con OpenAPI: không 'description' lồng sâu, không minItems)
GEMINI_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "requests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"category": {"type": "string"}, "confidence": {"type": "number"},
                               "reasoning": {"type": "string"}},
                "required": ["category", "confidence", "reasoning"],
            },
        },
        "extracted_info": {
            "type": "object",
            "properties": {"mst": {"type": "string"}, "sdt": {"type": "string"}, "ten_cong_ty": {"type": "string"},
                           "ghi_chu": {"type": "string"}},
        },
    },
    "required": ["requests"],
}

_cfg = {"gemini_keys": [], "openai_keys": [], "prefer": "gemini", "gemini_model": DEFAULT_GEMINI_MODEL,
        "openai_model": DEFAULT_OPENAI_MODEL, "proxy": ""}
_dead_keys = set()                               # key bị từ chối (sai / hết tiền) – bỏ qua tới hết lượt chạy
_system_prompt = None
_categories_by_code = None


def _keys(raw) -> list:
    if isinstance(raw, (list, tuple)):
        return [str(k).strip() for k in raw if str(k).strip()]
    return [k.strip() for k in re.split(r"[,\n\r]+", str(raw or "")) if k.strip()]


def configure(gemini_keys="", openai_keys="", prefer="gemini", gemini_model="", openai_model="", proxy=""):
    """Gọi 1 lần đầu lượt chạy (web adapter): key lấy từ cấu hình hệ thống, model / proxy từ tab Cấu hình của task"""
    _cfg.update({"gemini_keys": _keys(gemini_keys), "openai_keys": _keys(openai_keys),
                 "prefer": "openai" if str(prefer).lower().startswith("openai") else "gemini",
                 "gemini_model": str(gemini_model or "").strip() or DEFAULT_GEMINI_MODEL,
                 "openai_model": str(openai_model or "").strip() or DEFAULT_OPENAI_MODEL,
                 "proxy": str(proxy or "").strip()})


def describe() -> str:
    """'Gemini gemini-3.8-flash (2 key) -> dự phòng OpenAI gpt-4o-mini (1 key)' cho dòng đầu log"""
    parts = {"gemini": f"Gemini {_cfg['gemini_model']} ({len(_cfg['gemini_keys'])} key)",
             "openai": f"OpenAI {_cfg['openai_model']} ({len(_cfg['openai_keys'])} key)"}
    order = [p for p in _order() if _cfg[f"{p}_keys"]]
    if not order:
        return "CHƯA CÓ API KEY (⚙ Cấu hình hệ thống → AI)"
    return parts[order[0]] + (f" -> dự phòng {parts[order[1]]}" if len(order) > 1 else "")


def _order() -> list:
    return ["openai", "gemini"] if _cfg["prefer"] == "openai" else ["gemini", "openai"]


def get_categories_by_code() -> dict:
    global _categories_by_code
    if _categories_by_code is None:
        data = json.loads((DATA_DIR / "categories.json").read_text(encoding="utf-8"))
        _categories_by_code = {c["code"]: c for c in data["categories"]}
    return _categories_by_code


def prompt_fingerprint() -> str:
    """Dấu vân tay prompt + categories.json (như desktop): đổi nhãn / quy tắc -> kết quả phân loại đã lưu không dùng nữa"""
    global _system_prompt
    if _system_prompt is None:
        _system_prompt = build_system_prompt()
    text = (DATA_DIR / "categories.json").read_text(encoding="utf-8") + subject_rules.rules_text()
    return hashlib.sha1((_system_prompt + text).encode("utf-8")).hexdigest()[:12]


def _post(url, headers, payload):
    proxies = {"http": _cfg["proxy"], "https": _cfg["proxy"]} if _cfg["proxy"] else None
    return requests.post(url, headers=headers, json=payload, timeout=TIMEOUT, proxies=proxies)


def _gemini(key, user_text, task=None) -> dict:
    system, schema = (task["system"], task["schema"]) if task else (_system_prompt, GEMINI_RESPONSE_SCHEMA)
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
    }
    resp = _post(GEMINI_URL.format(model=_cfg["gemini_model"]), {"Content-Type": "application/json",
                                                                 "X-goog-api-key": key}, payload)
    if resp.status_code != 200:
        raise _HttpError(resp.status_code, resp.text)
    data = resp.json()
    cands = data.get("candidates") or []
    parts = (cands[0].get("content") or {}).get("parts") if cands else None
    if not parts:
        reason = cands[0].get("finishReason") if cands else (data.get("promptFeedback") or {}).get("blockReason")
        raise RuntimeError(f"Gemini trả về rỗng ({reason or 'không rõ lý do'})")
    return json.loads("".join(p.get("text", "") for p in parts))


def _openai(key, user_text, task=None) -> dict:
    spec = ({"name": task["name"], "description": task["description"], "input_schema": task["schema"]}
            if task else CLASSIFY_TOOL_SCHEMA)
    tool = {"type": "function", "function": {"name": spec["name"], "description": spec["description"],
                                             "parameters": spec["input_schema"]}}
    payload = {"model": _cfg["openai_model"],
               "messages": [{"role": "system", "content": task["system"] if task else _system_prompt},
                            {"role": "user", "content": user_text}],
               "tools": [tool], "tool_choice": {"type": "function", "function": {"name": tool["function"]["name"]}}}
    resp = _post(OPENAI_URL, {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}, payload)
    if resp.status_code != 200:
        raise _HttpError(resp.status_code, resp.text)
    calls = (resp.json()["choices"][0]["message"].get("tool_calls") or [])
    if not calls:
        raise RuntimeError("OpenAI không trả kết quả phân loại")
    return json.loads(calls[0]["function"]["arguments"])


class _HttpError(RuntimeError):
    def __init__(self, status, text):
        self.status = status
        msg = re.sub(r"\s+", " ", str(text or ""))[:160]
        super().__init__(f"HTTP {status}: {msg}")


def _call(provider, user_text, task=None) -> dict:
    """thử lần lượt các key của 1 nhà cung cấp: 429 / lỗi mạng -> key kế tiếp; key sai / hết tiền -> bỏ key đó"""
    keys = [k for k in _cfg[f"{provider}_keys"] if k not in _dead_keys]
    if not keys:
        raise RuntimeError(f"{provider}: không còn API key dùng được")
    fn = _gemini if provider == "gemini" else _openai
    last = None
    for attempt in range(max(2, len(keys))):
        key = keys[attempt % len(keys)]
        try:
            return fn(key, user_text, task)
        except _HttpError as e:
            last = e
            if e.status in (401, 403) or (e.status == 400 and re.search(r"API.?key|API_KEY_INVALID", str(e), re.I)):
                _dead_keys.add(key)
                print(f"  [AI] Key {provider} số {_cfg[f'{provider}_keys'].index(key) + 1} bị từ chối ({e.status}) – bỏ key này.")
                keys = [k for k in keys if k != key] or keys
                if not [k for k in keys if k not in _dead_keys]:
                    break
            elif e.status == 429 or e.status >= 500:
                print(f"  [AI] {provider} báo {e.status} – thử lại sau 10 giây.")
                time.sleep(10)
            else:
                break
        except (requests.RequestException, ValueError, KeyError) as e:
            last = e
            print(f"  [AI] {provider} lỗi kết nối / đọc kết quả ({type(e).__name__}) – thử lại.")
            time.sleep(5)
    raise RuntimeError(f"{provider} lỗi: {last}")


def sender_domain(sender) -> str:
    """'Tên [abc@x.com]' / 'abc@x.com' -> '@x.com' (chỉ gửi tên miền cho AI, không gửi địa chỉ email khách)"""
    m = re.search(r"@([\w-]+(?:\.[\w-]+)+)", str(sender or ""))
    return f"@{m.group(1).lower()}" if m else ""


# ---- Dấu hiệu lừa đảo TOOL tự phát hiện (26/11) – gửi kèm cho AI cân nhắc, AI quyết định nhãn ----
# tệp đính kèm CCS dạng "tên.gz [20.08 KB]" (chỉ xét dòng tệp đính kèm, không xét link trong nội dung)
_RISKY_ATTACH_RE = re.compile(
    r"(\S+\.(?:gz|zip|rar|7z|tar|iso|img|exe|scr|com|bat|cmd|vbs|js|jar|lnk|htm|html|shtml|svg))\s*\[\d", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_GENERIC_GREETING_RE = re.compile(
    r"^\s*(dear|good\s*day|hello|hi|greetings)[\s,]+(bkav\w*|sir/madam|sir|madam|customer|user|team|all)\b",
    re.IGNORECASE | re.MULTILINE)


def _same_org(a: str, b: str) -> bool:
    """'mail.jollibee.com.vn' ~ 'jollibee.com.vn' (một bên là tên miền con của bên kia)"""
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def scam_signals(sender, body) -> list:
    """Dấu hiệu đo được (KHÔNG kết luận lừa đảo – AI xét cùng nội dung). Chỉ nêu tên miền / tên tệp, không nêu email khách."""
    out, text = [], str(body or "")
    risky = sorted({m.group(1) for m in _RISKY_ATTACH_RE.finditer(text)})
    if risky:
        out.append(f"Tệp đính kèm dạng nén / chạy được / trang web: {', '.join(risky)[:200]}")
    dom = sender_domain(sender)[1:]
    # tên miền trong nội dung (chữ ký); bỏ Bkav (phần trích thư của Bkav)
    others = sorted({d.lower() for d in _EMAIL_RE.findall(text) if "bkav" not in d.lower()})
    if dom and others and not any(_same_org(dom, d) for d in others):
        out.append(f"Tên miền người gửi @{dom} KHÔNG khớp email trong nội dung / chữ ký ({', '.join('@' + d for d in others[:3])})"
                   " – có thể giả mạo, cũng có thể khách dùng email cá nhân")
    g = _GENERIC_GREETING_RE.search(text)
    if g:
        out.append(f"Lời chào chung chung, không nêu tên người nhận: \"{g.group(0).strip()[:40]}\"")
    return out


def classify_email(subject: str, body: str, context: str = "", sender: str = "") -> dict:
    """Như desktop: requests (thường 1, nhiều khi mail có nhiều yêu cầu độc lập) + extracted_info + provider.
    Nhà cung cấp ưu tiên lỗi hết -> dùng nhà cung cấp còn lại (nếu có key). Cả 2 lỗi -> ném lỗi (lượt quét sau thử lại)."""
    global _system_prompt
    if _system_prompt is None:
        _system_prompt = build_system_prompt()
    # context: ngữ cảnh mẫu tiêu đề thư Bkav (subject_rules.hint) – báo AI đây là thư trả lời bộ phận nào
    # tên miền người gửi: để AI so với chữ ký (mail lừa đảo giả báo thanh toán – 26/11)
    dom = sender_domain(sender)
    signals = scam_signals(sender, body)
    user_text = (f"Tiêu đề: {subject}\n" + (f"Tên miền email người gửi: {dom}\n" if dom else "")
                 + (f"{context}\n" if context else "")
                 + ("DẤU HIỆU NGHI LỪA ĐẢO DO TOOL PHÁT HIỆN (tham khảo – tự đánh giá cùng nội dung):\n"
                    + "".join(f"- {x}\n" for x in signals) if signals else "")
                 + f"\nNội dung:\n{body}")
    errors, result, provider = [], None, ""
    for provider in [p for p in _order() if _cfg[f"{p}_keys"]]:
        try:
            result = _call(provider, user_text)
            break
        except Exception as e:  # noqa: BLE001 – chuyển sang nhà cung cấp dự phòng
            errors.append(str(e)[:200])
    if result is None:
        raise RuntimeError("Không gọi được AI: " + (" | ".join(errors) or "chưa có API key (⚙ Cấu hình hệ thống → AI)"))
    reqs = [r for r in (result.get("requests") or []) if isinstance(r, dict) and r.get("category")]
    if not reqs:
        raise RuntimeError(f"{provider}: kết quả phân loại không có yêu cầu nào")
    cats = get_categories_by_code()
    for req in reqs:
        try:
            req["confidence"] = float(req.get("confidence") or 0)
        except (TypeError, ValueError):
            req["confidence"] = 0.0
        cat = cats.get(req["category"])
        req["incident_status_id"] = cat["incident_status_id"] if cat else None
        req["work_id"] = cat["work_id"] if cat else None
        req["create_icd"] = bool(cat and cat.get("create_icd_then_close"))
        req["provider"] = provider
    return {"requests": reqs, "extracted_info": result.get("extracted_info") or {}, "provider": provider,
            "scam_signals": signals}


# ---------- Chọn ICD liên kết khi nhiều NV cùng có ICD phù hợp (luật anh HuyLV 19/11) ----------
PICK_ICD_TASK = {
    "name": "chon_icd",
    "description": "Chọn ICD cũ đúng với việc khách đang hỏi trong thư.",
    "system": (
        "Bạn hỗ trợ tổng đài Bkav. Khách gửi 1 thư; trên hồ sơ khách có NHIỀU ICD (việc) đang mở do các nhân viên khác "
        "nhau giữ. Đọc thư và nhật ký xử lý (NKXL) từng ICD, chọn ICD đang xử lý ĐÚNG việc khách nói trong thư (cùng "
        "sản phẩm, cùng giao dịch / số serial / hóa đơn / vấn đề). Chỉ đặt chac_chan=true khi có căn cứ rõ trong NKXL; "
        "các ICD đều có thể đúng hoặc không ICD nào khớp -> chon=0, chac_chan=false. Trả JSON đúng schema."),
    "schema": {"type": "object",
               "properties": {"chon": {"type": "integer"}, "chac_chan": {"type": "boolean"},
                              "ly_do": {"type": "string"}},
               "required": ["chon", "chac_chan", "ly_do"]},
}


def pick_icd(mail_text: str, candidates: list) -> dict:
    """candidates = [chữ mô tả 1 ICD (đã che dữ liệu nhạy cảm)] -> {"index": vị trí 0.. | None (không chắc), "reason"}.
    Gemini lỗi -> OpenAI như classify_email; cả 2 lỗi -> ném lỗi (người gọi coi như không phân định được)."""
    user_text = (f"THƯ CỦA KHÁCH:\n{mail_text[:4000]}\n\nCÁC ICD ĐANG MỞ:\n"
                 + "\n\n".join(f"[{i + 1}] {c[:1500]}" for i, c in enumerate(candidates))
                 + f"\n\nchon = số thứ tự ICD đúng (1..{len(candidates)}), 0 nếu không chắc.")
    errors = []
    for provider in [p for p in _order() if _cfg[f"{p}_keys"]]:
        try:
            r = _call(provider, user_text, PICK_ICD_TASK)
            n = int(r.get("chon") or 0)
            ok = bool(r.get("chac_chan")) and 1 <= n <= len(candidates)
            return {"index": n - 1 if ok else None, "reason": str(r.get("ly_do") or "")[:300], "provider": provider}
        except Exception as e:  # noqa: BLE001 – thử nhà cung cấp dự phòng
            errors.append(str(e)[:200])
    raise RuntimeError("Không gọi được AI chọn ICD: " + (" | ".join(errors) or "chưa có API key"))
