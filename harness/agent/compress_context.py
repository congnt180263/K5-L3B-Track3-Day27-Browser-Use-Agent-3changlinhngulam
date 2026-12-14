"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_MAX_PROMPT_CHARS = 60_000
_MAX_HISTORY_LINES = 8
_MAX_TRIED_ACTIONS = 8
_MAX_VISIBLE_TEXT_CHARS = 4_500
_MAX_CLOSEUP_LINE_CHARS = 550

_KEEP_REF_KEYS = (
    "ref",
    "role",
    "name",
    "region",
    "in_dialog",
    "input_type",
    "autocomplete",
    "aria_invalid",
    "described_by",
    "checked",
    "options",
    "opacity",
)


def _compact_progress_log(prompt: str) -> str:
    pattern = re.compile(r"(<progress_log>\s*)(.*?)(\s*</progress_log>)", re.DOTALL)

    def _repl(m: re.Match[str]) -> str:
        raw = m.group(2).strip()
        if not raw:
            return m.group(0)
        try:
            obj = json.loads(raw)
        except Exception:
            return m.group(0)
        if isinstance(obj, dict) and isinstance(obj.get("tried_actions_log"), list):
            tried = obj["tried_actions_log"]
            if len(tried) > _MAX_TRIED_ACTIONS:
                obj["tried_actions_log"] = tried[-_MAX_TRIED_ACTIONS:]
        compact = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        return f"<progress_log>\n{compact}\n</progress_log>"

    return pattern.sub(_repl, prompt, count=1)


def _compact_json_tag(prompt: str, tag: str) -> str:
    pattern = re.compile(rf"(<{tag}>\s*)(.*?)(\s*</{tag}>)", re.DOTALL)

    def _repl(m: re.Match[str]) -> str:
        raw = m.group(2).strip()
        if not raw:
            return m.group(0)
        try:
            obj = json.loads(raw)
        except Exception:
            return m.group(0)
        compact = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        return f"<{tag}>\n{compact}\n</{tag}>"

    return pattern.sub(_repl, prompt, count=1)


def _trim_room_context(prompt: str) -> str:
    pattern = re.compile(r"(<room_context>\s*)(.*?)(\s*</room_context>)", re.DOTALL)
    m = pattern.search(prompt)
    if not m:
        return prompt

    body = m.group(2)
    hist_marker = "Lịch sử hành động gần nhất trong phòng:"
    if hist_marker in body:
        before_hist, hist_part = body.split(hist_marker, 1)
        hist_lines = [ln.strip() for ln in hist_part.splitlines() if ln.strip()]
        if len(hist_lines) > _MAX_HISTORY_LINES:
            kept = hist_lines[-_MAX_HISTORY_LINES:]
            omitted = len(hist_lines) - _MAX_HISTORY_LINES
            hist_str = f"(đã lược {omitted} bước cũ hơn)\n" + "\n".join(kept)
        else:
            hist_str = "\n".join(hist_lines)
        body = f"{before_hist.rstrip()}\n{hist_marker}\n{hist_str}"

    # Rút gọn dòng cận cảnh quá dài (nếu có) nhưng giữ nguyên tiêu đề & dữ kiện chính.
    out_lines: list[str] = []
    for ln in body.splitlines():
        s = ln.rstrip()
        if s.startswith("- [") and len(s) > _MAX_CLOSEUP_LINE_CHARS:
            s = s[: _MAX_CLOSEUP_LINE_CHARS - 3].rstrip() + "..."
        out_lines.append(s)

    new_body = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    return prompt[: m.start()] + f"<room_context>\n{new_body}\n</room_context>" + prompt[m.end() :]


def _clean_visible_text(text: str) -> str:
    lines: list[str] = []
    prev = ""
    for raw_ln in text.splitlines():
        ln = re.sub(r"[ \t]+", " ", raw_ln).strip()
        if not ln:
            continue
        if ln == prev:
            continue
        lines.append(ln)
        prev = ln
    cleaned = "\n".join(lines)
    if len(cleaned) > _MAX_VISIBLE_TEXT_CHARS:
        head = _MAX_VISIBLE_TEXT_CHARS - 800
        cleaned = cleaned[:head].rstrip() + "\n...(lược phần giữa)...\n" + cleaned[-750:].lstrip()
    return cleaned


def _compact_refs_json(raw_refs_json: str) -> str | None:
    try:
        items = json.loads(raw_refs_json)
    except Exception:
        return None
    if not isinstance(items, list):
        return None
    lines: list[str] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        slim: dict[str, Any] = {}
        for k in _KEEP_REF_KEYS:
            if k not in it:
                continue
            v = it[k]
            if k in ("ref", "role", "name"):
                slim[k] = v
            elif k == "region":
                if v:
                    slim[k] = v
            elif k == "options":
                if v:
                    slim[k] = v
            elif k == "checked":
                if v is not None:
                    slim[k] = v
            elif k in ("in_dialog", "aria_invalid"):
                if v:
                    slim[k] = True
            elif k == "opacity":
                if v is not None and float(v) < 0.2:
                    slim[k] = v
            else:
                if v not in ("", None, False, []):
                    slim[k] = v
        lines.append(json.dumps(slim, ensure_ascii=False, separators=(",", ":")))
    return "[\n" + ",\n".join(lines) + "\n]" if lines else "[]"


def _compact_current_snapshot(prompt: str) -> str:
    pattern = re.compile(r"(<current_snapshot>\s*)(.*?)(\s*</current_snapshot>)", re.DOTALL)
    m = pattern.search(prompt)
    if not m:
        return prompt

    body = m.group(2)
    vis_marker = "visible_text:\n"
    refs_marker = "\ninteractive_refs:\n"
    if vis_marker in body and refs_marker in body:
        before_vis, rest = body.split(vis_marker, 1)
        vis_part, refs_part = rest.split(refs_marker, 1)
        cleaned_vis = _clean_visible_text(vis_part)
        compact_refs = _compact_refs_json(refs_part.strip())
        if compact_refs is None:
            compact_refs = refs_part.strip()
        new_body = (
            f"{before_vis.rstrip()}\n"
            f"visible_text:\n{cleaned_vis}\n"
            f"interactive_refs:\n{compact_refs}"
        )
        return prompt[: m.start()] + f"<current_snapshot>\n{new_body}\n</current_snapshot>" + prompt[m.end() :]
    return prompt


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn `default_prompt` trước khi `harness/runtime/runner.py` gắn vào `ctx["compressed_prompt"]` cho `run_agent_step`."""
    _ = (snapshot, route, ctx)
    if not isinstance(default_prompt, str) or not default_prompt.strip():
        return str(default_prompt or "")

    out = default_prompt
    # 1. Nén JSON trong <delegation>, <verified_facts>, <route_and_tools> và <progress_log>.
    out = _compact_json_tag(out, "delegation")
    out = _compact_json_tag(out, "verified_facts")
    out = _compact_json_tag(out, "route_and_tools")
    out = _compact_progress_log(out)
    # 2. Thu gọn lịch sử bước cũ trong <room_context>.
    out = _trim_room_context(out)
    # 3. Nén visible_text (lược dòng trống/trùng lặp) và nén JSON interactive_refs.
    out = _compact_current_snapshot(out)
    # 4. Giảm dòng trống thừa giữa các khối.
    out = re.sub(r"\n{3,}", "\n\n", out).strip()

    if not out:
        out = default_prompt.strip()
    if len(out) > _MAX_PROMPT_CHARS:
        out = out[:_MAX_PROMPT_CHARS]
    return out
