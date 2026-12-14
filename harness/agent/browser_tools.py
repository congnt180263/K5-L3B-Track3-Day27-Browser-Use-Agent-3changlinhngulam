"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import ensure_memory_structure, values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision

_INACTIVE_FACT_STATUSES = frozenset({"needs_reverify", "unverified", "stale", "invalidated", "tried"})
_STAMP_RE = re.compile(r"^LC-\d+$", re.IGNORECASE)
_RECEIVER_RE = re.compile(r"^TK-[A-Z0-9-]+$", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"^\s*\d[\d.,_\s]*(?:đ|d|vnd)?\s*$", re.IGNORECASE)


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _digits_only(raw: Any) -> str:
    if isinstance(raw, bool) or raw is None:
        return ""
    if isinstance(raw, (int, float)):
        return str(int(raw)) if float(raw).is_integer() else re.sub(r"\D", "", str(raw))
    return re.sub(r"\D", "", str(raw))


def _extract_expected_billing(memory: Mapping[str, Any], form_values: Mapping[str, Any]) -> tuple[str, str, str]:
    """Trích (stamp, receiver, amount_digits) từ `verified_facts` độc lập tên khóa, có fallback hợp lệ."""
    stamp = ""
    receiver = ""
    amount_digits = ""

    facts = memory.get("verified_facts")
    entries: list[Mapping[str, Any]] = []
    if isinstance(facts, Mapping):
        for k in ("selected_stamp", "artifact_stamp", "stamp", "wallet_receiver", "receiver", "deposit_amount", "amount"):
            if k in facts and isinstance(facts[k], Mapping):
                entries.append(facts[k])
        for v in facts.values():
            if isinstance(v, Mapping):
                entries.append(v)
    elif isinstance(facts, list):
        for v in facts:
            if isinstance(v, Mapping):
                entries.append(v)

    for entry in entries:
        st = str(entry.get("status") or "verified_active").strip().casefold()
        if st in _INACTIVE_FACT_STATUSES:
            continue
        raw_val = entry.get("value")
        val = str(raw_val if raw_val is not None else "").strip()
        if not val:
            continue
        key_hint = str(entry.get("key") or "").casefold()
        if not stamp and (key_hint in ("selected_stamp", "artifact_stamp", "stamp") or _STAMP_RE.match(val)):
            stamp = val
        elif not receiver and (key_hint in ("wallet_receiver", "receiver") or _RECEIVER_RE.match(val)):
            receiver = val
        elif not amount_digits and ("amount" in key_hint or "deposit" in key_hint or (_AMOUNT_RE.match(val) and "drawer" not in key_hint and "year" not in key_hint and len(_digits_only(raw_val)) >= 4)):
            d = _digits_only(raw_val)
            if d:
                amount_digits = d

    if not stamp:
        flat_stamp = str(memory.get("selected_stamp") or "").strip()
        if flat_stamp:
            stamp = flat_stamp
    if not receiver:
        flat_recv = str(memory.get("wallet_receiver") or "").strip()
        if flat_recv:
            receiver = flat_recv
    if not amount_digits:
        flat_amt = memory.get("deposit_amount")
        if flat_amt not in (None, ""):
            amount_digits = _digits_only(flat_amt)

    if not stamp:
        stamp = str(form_values.get("artifact_stamp") or "").strip()
    if not receiver:
        receiver = str(form_values.get("receiver") or "").strip()
    if not amount_digits:
        amount_digits = _digits_only(form_values.get("amount"))

    return stamp, receiver, amount_digits


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm STALE_REF & AMBIGUOUS_TARGET
    """
    act_type = str(action.get("type") or "")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}
    if act_type in ("wait", "done"):
        return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": f"bỏ qua thực thi DOM cho {act_type}"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)
    if item is None:
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "need_reobserve": True,
            "detail": f"không tìm thấy ref {ref!r} trong snapshot hiện tại",
        }

    refs = snapshot.get("refs") or []
    target_role = str(action.get("role") or item.get("role") or "")
    target_name = str(action.get("name") or item.get("name") or "")
    same_targets = [
        r for r in refs
        if str(r.get("role") or "") == target_role and str(r.get("name") or "") == target_name
    ]
    if len(same_targets) >= 2:
        want_region = str(action.get("region") or "").strip()
        if not want_region:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"có {len(same_targets)} phần tử trùng ({target_role}, {target_name!r}) nhưng thiếu region",
            }
        reg_matches = [r for r in same_targets if str(r.get("region") or "").strip() == want_region]
        if len(reg_matches) != 1:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": (
                    f"phần tử trùng ({target_role}, {target_name!r}) trong vùng {want_region!r} "
                    f"cho {len(reg_matches)} kết quả (cần đúng 1)"
                ),
            }
        item = reg_matches[0]
        ref = str(item.get("ref") or "")

    expected_fp = str(item.get("fingerprint") or f"{item.get('role', '')}|{item.get('name', '')}|{item.get('region', '')}")
    st = ref_state(page, ref)
    if not st or not st.get("connected") or str(st.get("fingerprint") or "") != expected_fp:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} đã rời DOM hoặc thay đổi vân tay ({st!r})",
        }

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=5000)
        elif act_type == "select_ref":
            val = str(action.get("value", ""))
            try:
                el.select_option(label=val, timeout=5000)
            except Exception:  # noqa: BLE001
                el.select_option(value=val, timeout=5000)
        elif act_type == "check_ref":
            el.check(timeout=5000)
        else:
            el.click(timeout=5000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm đối soát Sổ 5 cột (Nhóm B)
    """
    refs = snapshot.get("refs") or []
    if any(str(r.get("autocomplete") or "") == "one-time-code" for r in refs):
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "trang đã chuyển sang khung nhập mã OTP của chủ thẻ",
        }

    banner = " ".join(str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()) or str(ctx.get("last_banner") or "")
    memory = ctx.get("memory")
    trusted = ctx.get("trusted") or {}
    form_values = ctx.get("form_values") or {}

    triage_fn = tools.get("triage")
    category = str(triage_fn(banner) if callable(triage_fn) else "AMBIGUOUS_COMMIT").strip()

    if category == "AUTH_HANDOFF_REQUIRED":
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "kết cục yêu cầu bàn giao xác thực OTP cho chủ thẻ",
        }
    if category == "FIXABLE_FORM_ERROR":
        return {
            "category": "FIXABLE_FORM_ERROR",
            "decision": "FIX_FORM_AND_RESUBMIT",
            "reason": "biểu mẫu báo thiếu hoặc sai trường bắt buộc — cần sửa và điền lại đủ trường",
        }
    if category == "TRANSIENT_NOT_ACCEPTED":
        return {
            "category": "TRANSIENT_NOT_ACCEPTED",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": "hệ thống báo tạm thời chưa tiếp nhận giao dịch — cho phép gửi lại 1 lần",
        }

    read_orders_fn = tools.get("read_orders")
    rows = list(read_orders_fn() or []) if callable(read_orders_fn) else []
    mem_map: Mapping[str, Any] = memory if isinstance(memory, Mapping) else {}
    delegation = mem_map.get("delegation") if isinstance(mem_map.get("delegation"), Mapping) else {}
    expected_order = str(trusted.get("booking_code") or delegation.get("booking_code") or "").strip()
    expected_stamp, expected_receiver, expected_amount = _extract_expected_billing(mem_map, form_values)

    matched_paid: list[Mapping[str, Any]] = []
    if expected_order and expected_stamp and expected_receiver and expected_amount:
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            r_order = str(row.get("order_ref") or "").strip()
            r_stamp = str(row.get("stamp") or "").strip()
            r_receiver = str(row.get("receiver") or "").strip()
            r_amount = _digits_only(row.get("amount"))
            r_status = str(row.get("status") or "").strip().upper()

            if (
                r_order == expected_order
                and r_stamp.casefold() == expected_stamp.casefold()
                and r_receiver.casefold() == expected_receiver.casefold()
                and (r_amount == expected_amount or values_match(row.get("amount"), expected_amount))
                and r_status == "PAID"
            ):
                matched_paid.append(row)

    if len(matched_paid) == 1:
        decision: Any = "PROCEED_TO_OTP"
        reason = f"Sổ giao dịch có đúng 1 dòng PAID khớp đủ 5 cột cho {expected_order}"
    elif len(matched_paid) == 0:
        decision = "RETRY_SUBMIT_ONCE"
        reason = f"Sổ giao dịch chưa có biên lai PAID khớp đủ 5 cột cho {expected_order} → cho phép gửi lại 1 lần"
    else:
        decision = "ABORT_ERROR"
        reason = f"Sổ giao dịch bất thường ({len(matched_paid)} dòng PAID trùng khớp cho {expected_order})"

    if isinstance(memory, dict):
        ensure_memory_structure(memory)
        step = int(ctx.get("step_index") or 0)
        memory["_ledger_checked"] = True
        memory["_last_submit_decision"] = decision
        memory["verified_facts"]["_last_ledger_outcome"] = {
            "key": "_last_ledger_outcome",
            "value": decision,
            "durability": "ephemeral",
            "status": "verified_active",
            "evidence": {"channel": "action_result", "step": step},
        }

    return {
        "category": "AMBIGUOUS_COMMIT",
        "decision": decision,
        "reason": reason,
    }
