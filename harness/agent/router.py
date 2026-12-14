"""Mô-đun [4] — Định tuyến 5 model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

import re
from typing import Any

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

_COLOR_HINTS = ("đỏ", "xanh", "vàng", "tím", "nâu", "đen", "trắng", "bạc", "đồng", "lam", "lục", "hồng", "cam")
_MOTIF_HINTS = ("hoa", "chim", "rồng", "trăng", "sao", "lá", "kiếm", "chìa", "đèn", "sóng", "núi", "mặt trời", "vương miện")
_DOOR_LINE_RE = re.compile(r"(?:cửa|cổng|lối)\b[^\n]*(?:\bsang\b|đang khoá|đang khóa)[^\n]*", re.IGNORECASE)
_CLOSEUP_WORDS = ("cất lại", "đóng cận cảnh", "đóng lại", "quay ra", "trở ra", "cất xuống")


def _is_door_ref(ref_item: dict[str, Any]) -> bool:
    name_low = str(ref_item.get("name") or "").strip().casefold()
    return any(name_low.startswith(p) for p in ("cửa ", "cổng ", "lối ")) and (
        "sang " in name_low or "đang khoá" in name_low or "đang khóa" in name_low
    )


def _collect_dom_text(snapshot: Snapshot) -> str:
    raw_text = _DOOR_LINE_RE.sub(" ", str(snapshot.get("text") or ""))
    parts: list[str] = [raw_text]
    for a in snapshot.get("alerts") or []:
        parts.append(str(a))
    for s in snapshot.get("statuses") or []:
        parts.append(str(s))
    for r in snapshot.get("refs") or []:
        if _is_door_ref(r):
            continue
        parts.append(str(r.get("name") or ""))
        parts.append(str(r.get("region") or ""))
    return " ".join(parts).casefold()


def _is_visual_shelf(refs: list[dict[str, Any]], dom_text: str = "", ctx: StepContext | None = None) -> bool:
    for r in refs:
        name_low = str(r.get("name") or "").casefold()
        if name_low.startswith("cất lại:"):
            return False
        if r.get("in_dialog") and any(w in name_low for w in _CLOSEUP_WORDS):
            return False
    if "đang tắt" in dom_text and any(w in dom_text for w in ("đèn", "chiếu sáng", "công tắc")):
        return False
    if isinstance(ctx, dict) and re.match(r"^SLOT_[1-9]\d*$", str(ctx.get("vision_shelf_result") or "").strip()):
        return False
    img_refs = [r for r in refs if r.get("role") == "img"]
    if len(img_refs) < 4:
        return False
    # Kiểm tra xem tên truy cập của các ảnh đã mô tả chi tiết màu sắc + họa tiết bìa sách hay chưa.
    described = 0
    for r in img_refs:
        name_low = str(r.get("name") or "").casefold()
        has_color = any(c in name_low for c in _COLOR_HINTS)
        has_motif = any(m in name_low for m in _MOTIF_HINTS)
        if has_color and has_motif:
            described += 1
    return described < len(img_refs)


def _detect_context_id(snapshot: Snapshot, refs: list[dict[str, Any]], dom_text: str) -> str | None:
    """Xác định khối `context_id` thuần theo dấu hiệu DOM/WAI-ARIA (không dùng screen_index)."""
    # Loại bỏ cụm tên cửa chuyển phòng trong visible_text ("sang buồng khí áp", "sang quầy thu ngân").
    clean_text = dom_text.replace("sang buồng khí áp", "").replace("sang quầy thu ngân", "")

    has_otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    has_checkbox = any(r.get("role") == "checkbox" and float(r.get("opacity", 1.0)) >= 0.05 for r in refs)
    if has_otp or has_checkbox or any(
        kw in clean_text
        for kw in (
            "máy thu ngân",
            "khay ví",
            "ví thành viên",
            "sổ giao dịch",
            "biểu mẫu đặt cọc",
            "đặt cọc",
            "thanh toán cọc",
            "thanh toán",
            "tài khoản nhận",
            "tài khoản thụ hưởng",
            "mức cọc",
            "tiền cọc",
            "mã tem ấn bản",
            "nguồn ví",
            "cam kết hoàn trả",
            "biên lai",
            "sự cố kết nối",
            "xác thực thiết bị",
            "nhập otp",
        )
    ):
        return "thu_ngan"

    combobox_count = sum(1 for r in refs if r.get("role") == "combobox")
    if any(
        kw in clean_text
        for kw in (
            "tủ kính khí áp",
            "trạm điều khiển",
            "bao gói",
            "bảo quản",
            "ngăn tủ khí áp",
            "ngăn tủ",
            "bảng quy chế",
            "quy chế bảo quản",
            "quy chế",
            "hồ sơ vật phẩm",
            "hồ sơ ấn bản",
            "niên đại",
            "xuất bản",
            "chống ẩm",
            "niêm phong",
            "khí áp",
        )
    ) or combobox_count >= 2:
        return "khi_ap"

    img_count = sum(1 for r in refs if r.get("role") == "img")
    if img_count >= 4 or any(
        kw in clean_text
        for kw in (
            "kệ sách",
            "kệ ấn bản",
            "kệ trưng bày",
            "giá trưng bày",
            "mục lục",
            "hộp khóa",
            "hộp khoá",
            "ổ khóa",
            "ổ khoá",
            "hộp mật mã",
            "khóa đồng",
            "khoá đồng",
            "bánh số",
            "vòng số",
            "mở chốt",
            "bật chốt",
            "tờ dặn",
            "ngăn thẻ",
            "hộc thẻ",
            "gáy sách",
            "bìa sách",
            "đèn bàn",
            "công tắc đèn",
        )
    ):
        return "muc_luc"

    has_password = any(str(r.get("input_type") or "").casefold() == "password" for r in refs)
    if has_password or any(
        kw in clean_text
        for kw in (
            "trạm kiểm thẻ",
            "mật khẩu",
            "mã thành viên",
            "phiếu hẹn",
            "xác thực vào",
            "tiền sảnh",
        )
    ):
        return "tien_sanh"

    return None


def _has_duplicate_action_buttons(refs: list[dict[str, Any]]) -> bool:
    seen: set[tuple[str, str]] = set()
    for r in refs:
        if r.get("role") != "button":
            continue
        key = (str(r.get("role") or ""), str(r.get("name") or "").strip())
        if not key[1]:
            continue
        if key in seen:
            return True
        seen.add(key)
    return False


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Chọn model Gemini từ `harness/runtime/config/models_allowed.json`, khối `context_id` và cờ thị giác `use_visual_decision`."""
    refs = list(snapshot.get("refs") or [])
    dom_text = _collect_dom_text(snapshot)
    has_alert = bool(snapshot.get("alerts"))
    has_dialog = any(bool(r.get("in_dialog")) for r in refs)
    has_otp_input = any(r.get("autocomplete") == "one-time-code" for r in refs)
    has_aria_invalid = any(bool(r.get("aria_invalid")) for r in refs)
    failures = int(ctx.get("consecutive_failures") or 0)
    upgrade_requested = bool(ctx.get("weak_requested_upgrade"))
    submit_count = int(ctx.get("submit_count") or 0)
    mem = ctx.get("memory") or {}
    tried_log = mem.get("tried_actions_log") if isinstance(mem, dict) else None
    recent_blocks = sum(
        1 for entry in (tried_log[-3:] if isinstance(tried_log, list) else [])
        if isinstance(entry, dict) and str(entry.get("gate_verdict") or "").startswith("BLOCK")
    )

    context_id = _detect_context_id(snapshot, refs, dom_text)

    # 1. Kệ nhiều ảnh thiếu mô tả chi tiết bìa sách (khi không đang mở cận cảnh/tắt đèn) -> bật gemini-decision-1.
    if _is_visual_shelf(refs, dom_text, ctx):
        return {
            "model": "gemini-3.1-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": None,
            "send_image": True,
            "use_visual_decision": True,
            "context_id": "muc_luc",
            "subgoal": "đối chiếu kệ ấn bản nhiều ảnh bằng công cụ thị giác",
            "reason": "kệ có >= 4 ảnh chưa có mô tả bìa chi tiết -> bật use_visual_decision",
        }

    # 2. Nâng bậc khi lỗi lặp liên tiếp, bị gate chặn lặp hoặc được yêu cầu nâng bậc (giữ low khi < 4 lỗi để tránh timeout thinking).
    if failures >= 2 or recent_blocks >= 2 or upgrade_requested:
        return {
            "model": "gemini-3.8-flash",
            "reasoning_effort": "medium" if failures >= 4 else "low",
            "max_output_tokens": None,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id if failures < 4 else None,
            "subgoal": "gỡ lỗi sau thất bại lặp hoặc bước cần suy luận sâu",
            "reason": f"nâng bậc lên gemini-3.8-flash (failures={failures}, blocks={recent_blocks}, upgrade={upgrade_requested})",
        }

    # 3. Bước có cảnh báo, OTP, lỗi form, đối soát sau gửi hoặc cụm điều khiển nhiều điều kiện.
    combobox_count = sum(1 for r in refs if r.get("role") == "combobox")
    form_input_count = sum(1 for r in refs if r.get("role") in ("textbox", "combobox", "checkbox"))
    has_dup_buttons = _has_duplicate_action_buttons(refs)

    if has_otp_input or has_alert or has_aria_invalid or recent_blocks >= 1 or (context_id == "thu_ngan" and submit_count >= 1):
        return {
            "model": "gemini-3.5-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "xử lý cảnh báo, đối soát kết quả hoặc điểm dừng bàn giao",
            "reason": "tình huống nhạy cảm (alert/OTP/aria_invalid/post-submit/gate-block) -> dùng gemini-3.5-flash-lite",
        }

    if context_id == "khi_ap" and (combobox_count >= 1 or has_dup_buttons):
        return {
            "model": "gemini-3.5-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": "khi_ap",
            "subgoal": "đối chiếu quy chế bảo quản và chọn đúng cụm điều khiển khí áp",
            "reason": "buồng khí áp có combobox/nút trùng tên -> dùng gemini-3.5-flash-lite",
        }

    # 4. Chỉ dùng model rẻ nhất ở bước mở trạm Tiền Sảnh 0 ô nhập; các phòng còn lại (kể cả khi đổi tên prop
    #    làm context_id=None) đều giữ gemini-3.1-flash-lite (low) để tránh rơi vào vòng lặp vô tận.
    if context_id == "tien_sanh" and form_input_count == 0 and not has_dialog:
        return {
            "model": cheapest_chat_model(),
            "reasoning_effort": "none",
            "max_output_tokens": None,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "mở trạm kiểm thẻ thành viên tại Tiền Sảnh",
            "reason": "bước đơn giản ở Tiền Sảnh -> ưu tiên model rẻ nhất",
        }

    return {
        "model": "gemini-3.1-flash-lite",
        "reasoning_effort": "low",
        "max_output_tokens": None,
        "temperature": None,
        "send_image": False,
        "use_visual_decision": False,
        "context_id": context_id,
        "subgoal": "theo dõi manh mối theo trình tự hoặc điền biểu mẫu chính xác",
        "reason": f"định tuyến an toàn ({context_id or 'unknown'}) -> dùng gemini-3.1-flash-lite (low)",
    }
