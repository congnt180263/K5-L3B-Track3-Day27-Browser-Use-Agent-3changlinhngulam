"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_ACTION_TYPES = frozenset({
    "click_ref",
    "fill_ref",
    "select_ref",
    "check_ref",
    "navigate",
    "visual_triage_shelf",
    "set_lock_wheels",
    "request_handoff",
    "handoff",
    "wait",
    "done",
})


def _extract_valid_action(resp: Any) -> dict[str, Any] | None:
    if not isinstance(resp, Mapping):
        return None
    parsed = resp.get("parsed")
    if isinstance(parsed, Mapping) and str(parsed.get("type") or "").strip() in _VALID_ACTION_TYPES:
        return dict(parsed)

    # Thử tách JSON từ chuỗi text thô (vd. model bọc trong ```json ... ```) trước khi tốn thêm 1 lượt gọi.
    raw_text = str(resp.get("text") or "").strip()
    if not raw_text:
        return None
    m = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not m:
        return None
    try:
        candidate = json.loads(m.group(0))
    except Exception:
        return None
    if isinstance(candidate, Mapping) and str(candidate.get("type") or "").strip() in _VALID_ACTION_TYPES:
        return dict(candidate)
    return None


def _fallback_pick_shelf_slot(snapshot: Snapshot, user_text: str) -> dict[str, Any] | None:
    """Chống gọi lặp `visual_triage_shelf` khi `vision_shelf_result` đã có `SLOT_k` trong prompt."""
    m = re.search(r'"vision_shelf_result"\s*:\s*"SLOT_(\d+)', user_text)
    if not m:
        return None
    slot = m.group(1)
    for r in snapshot.get("refs") or []:
        if str(r.get("role") or "") != "button":
            continue
        name = str(r.get("name") or "")
        if re.search(rf"(?:vị trí|slot)\s*{re.escape(slot)}\b", name, re.IGNORECASE):
            return {
                "type": "click_ref",
                "ref": str(r.get("ref") or ""),
                "name": name,
                "role": "button",
                "region": str(r.get("region") or ""),
                "reason": f"đã có vision_shelf_result=SLOT_{slot}, bấm chọn đúng vị trí {slot}",
            }
    return None


def _ensure_lockbox_open_for_wheels(snapshot: Snapshot) -> dict[str, Any] | None:
    """Nếu LLM gọi `set_lock_wheels` khi chưa mở Hộp khoá đồng (chưa thấy bánh số), tự mở Hộp khoá đồng trước."""
    refs = snapshot.get("refs") or []
    if any("bánh số" in str(r.get("name") or "").casefold() for r in refs):
        return None
    for r in refs:
        if str(r.get("role") or "") != "button":
            continue
        name = str(r.get("name") or "")
        low = name.casefold()
        if "hộp khoá" in low or "hộp khóa" in low or "ổ khoá" in low or "ổ khóa" in low:
            return {
                "type": "click_ref",
                "ref": str(r.get("ref") or ""),
                "name": name,
                "role": "button",
                "region": str(r.get("region") or ""),
                "reason": "mở Hộp khoá đồng trước khi xoay 3 bánh số bằng set_lock_wheels",
            }
    return None


def _normalize_step_action(snapshot: Snapshot, user_text: str, action: dict[str, Any] | None) -> dict[str, Any] | None:
    if action is None:
        return None
    atype = action.get("type")
    if atype == "visual_triage_shelf":
        return _fallback_pick_shelf_slot(snapshot, user_text) or action
    if atype == "set_lock_wheels":
        return _ensure_lockbox_open_for_wheels(snapshot) or action
    return action


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (chỉ chạy ở chế độ `--live`)."""
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    model = str(route.get("model") or "")
    reasoning_effort = str(route.get("reasoning_effort") or "default")
    max_output_tokens = route.get("max_output_tokens")
    temperature = route.get("temperature")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))

    resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=user_text,
        model=model,
        reasoning_effort=reasoning_effort,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        send_image=send_img,
    )
    action = _extract_valid_action(resp)
    if action is not None:
        return _normalize_step_action(snapshot, user_text, action)

    # Retry đúng 1 lần (trong trần 3 calls/bước) nếu phản hồi đầu bị lỗi JSON hoặc thiếu "type" hợp lệ.
    raw_snippet = str(resp.get("text") or "")[:300] if isinstance(resp, Mapping) else ""
    repair_prompt = (
        f"{user_text}\n\n"
        f"[SỬA ĐỊNH DẠNG JSON]: Phản hồi trước không phải JSON hành động hợp lệ ({raw_snippet!r}). "
        f"Chỉ trả về DUY NHẤT 1 đối tượng JSON có khóa \"type\" hợp lệ (không kèm văn bản thừa)."
    )
    retry_resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=repair_prompt,
        model=model,
        reasoning_effort="none",
        max_output_tokens=max_output_tokens,
        temperature=0.0,
        send_image=False,
    )
    return _normalize_step_action(snapshot, user_text, _extract_valid_action(retry_resp))
