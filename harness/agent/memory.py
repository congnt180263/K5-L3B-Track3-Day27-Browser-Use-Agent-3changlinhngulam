"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure, normalize_dom_text
from harness.runtime.types import Snapshot


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Memory   # $0, thuần Python < 0.1s không cần mở trình duyệt

    Bản nền đang chạy (Naive Baseline):
      Khởi tạo sạch 3 ngăn bằng `ensure_memory_structure(memory)` để tuyệt đối không lỗi `KeyError`
      và trả lại `memory`, NHƯNG chưa trích xuất tài khoản/mức cọc từ Khay ví, chưa kiểm bằng chứng
      mở khóa đồng trước khi thăng cấp mã tem `LC-xx`, và chưa hạ trạng thái biểu mẫu (`needs_reverify`)
      khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Hàm thuần Python (không nhận `page`, không import `perception.py`), trả về `dict` bộ nhớ đã cập nhật.
      - Nhóm A (Nâng cấp có bằng chứng): mã tem `LC-xx` nhìn thấy khi ổ khóa đồng ĐANG KHÓA chỉ nằm trong
        `unverified_hypotheses`; chỉ thăng cấp lên `verified_facts` (`durability="durable"`) sau khi có bằng chứng mở khóa.
      - Nhóm D (Hạn dùng theo sự kiện): khi có `alert_appeared` / `form_rebuilt`, hạ trạng thái biểu mẫu
        (`ephemeral`) sang `status="needs_reverify"` nhưng GIỮ NGUYÊN mọi sự thật bền (`durable`) xuyên phòng.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Bạn hoàn toàn tự do đặt tên khóa bên trong `verified_facts` và thiết kế cơ chế phát hiện form đã
      điền lại đủ trường (dựa trên `tried_actions_log`, `statuses`, hay tổ hợp điều khiển). Máy chấm kiểm
      theo hành vi thực tế qua cặp phép thử đối ngẫu A–D chứ không khóa tên khóa nội bộ.
    """
    ensure_memory_structure(memory)
    if not isinstance(memory.get("verified_facts"), dict):
        memory["verified_facts"] = {}
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    alerts = [str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()]
    statuses = [str(s) for s in (snapshot.get("statuses") or []) if str(s).strip()]
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # [Bước 3.1a] Bảo toàn mã tem nạp sẵn (chạy lẻ màn Quầy Thu Ngân qua `resume_memory`).
    _preserve_preloaded_stamp(memory)

    # Xóa dữ kiện phụ chỉ dùng trong phòng trước khi chuyển sang phòng mới để prompt luôn gọn.
    if events.get("room_changed"):
        vf = _vf(memory)
        for k in _ROOM_LOCAL_KEYS:
            vf.pop(k, None)

    # [Bước 3.1b] Dữ kiện bền từ Khay ví: tài khoản nhận cọc & mức cọc quy định (kênh `dom_text`).
    _distill_wallet(memory, text, alerts, step)

    # [Bước 3.1c] Dữ kiện hỗ trợ trong phòng Mục lục & Khí áp để model không mở lại đồ vật đã đọc.
    _distill_room_clues(memory, text, step)

    # [Bước 3.2] Nhóm A: mã tem LC-xx chỉ thành sự thật khi có bằng chứng mở khóa.
    _track_stamp(memory, text, statuses, step)

    # [Bước 3.3] Nhóm D: hạ trạng thái biểu mẫu khi trang báo lỗi / dựng lại form, giữ dữ kiện bền.
    _update_form_state(memory, refs, alerts, events, ctx, step)
    return memory


# ============================================================================ Bước 3.1 — dữ kiện bền
STAMP_KEY = "selected_stamp"
RECEIVER_KEY = "wallet_receiver"
AMOUNT_KEY = "deposit_amount"
FORM_KEY = "cashier_form_state"
_ROOM_LOCAL_KEYS = ("drawer_digit", "librarian_request", "book_dossier", "preservation_rules")

_DRAWER_DIGIT_RE = re.compile(r"Ngăn kệ số:\s*(\d)", re.IGNORECASE)
_SLIP_REQ_RE = re.compile(r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp)[^\n]*:\s*\n+([^\n]+)", re.IGNORECASE)
_BOOK_YEAR_RE = re.compile(r"Năm xuất bản\s+(\d{4})", re.IGNORECASE)

_STAMP_RE = re.compile(r"\bLC-\d+\b", re.IGNORECASE)
# Nhãn "tài khoản nhận cọc ..." rồi giá trị TK-... ngay sau (cùng dòng sau dấu ":" hoặc ở dòng kế tiếp).
# Cố ý bắt buộc chữ "cọc" để không đọc nhầm cột "Tài khoản nhận" của Bảng sổ giao dịch.
# Giá trị TK-... so khớp PHÂN BIỆT hoa/thường: trên trang thật nút "Copy" dính liền sau giá trị ("TK-THUVIEN-01Copy").
_RECEIVER_RE = re.compile(
    r"tài khoản nhận cọc(?P<lbl>[^\n:]{0,60})[:\s]\s*(?P<val>(?-i:TK(?:-[A-Z0-9]+)+))(?P<tail>(?-i:[a-z]*))",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(
    r"mức cọc(?P<lbl>[^\n\d:]{0,40})[:\s]\s*(?P<num>\d{1,3}(?:[.,  ]\d{3})+|\d+)\s*(?:đ|₫|vnđ|vnd)",
    re.IGNORECASE,
)
# Nhãn đi kèm cho thấy đây KHÔNG phải giá trị chính thức: tài khoản cũ / mồi (cả 2 loại) và
# điều kiện so sánh (chỉ áp cho số tiền, vd. "mức cọc trên 200.000 đ yêu cầu ...").
_DECOY_WORDS = ("cũ", "ngưng", "hết hạn", "không dùng", "giả", "thử nghiệm")
_COMPARE_WORDS = ("trên", "dưới", "tối thiểu", "tối đa", "vượt", "hơn")
_OFFICIAL_WORDS = ("quy định", "chính thức")
_TK_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])TK(?:-[A-Z0-9]+)+")


def _vf(memory: Mapping[str, Any]) -> dict[str, Any]:
    vf = memory.get("verified_facts")
    return vf if isinstance(vf, dict) else {}


def _preserve_preloaded_stamp(memory: dict[str, Any]) -> None:
    """`memory["selected_stamp"]` nạp sẵn phải có mục `verified_active` tương ứng (kênh ≠ dom_text để không bị soát xóa)."""
    stamp = str(memory.get(STAMP_KEY) or "").strip()
    if not stamp:
        return
    vf = _vf(memory)
    if any(isinstance(e, Mapping) and str(e.get("value") or "") == stamp for e in vf.values()):
        return
    _put_verified(memory, STAMP_KEY, stamp, durability="durable", channel="harness_resume", step=0)


def _is_official_label(label: str, *, numeric: bool) -> bool:
    low = label.casefold()
    if any(w in low for w in _DECOY_WORDS):
        return False
    if any(w in low for w in _OFFICIAL_WORDS):
        return True
    return not (numeric and any(w in low for w in _COMPARE_WORDS))


def _strip_glued_word(val: str, tail: str) -> str:
    """"TK-THUVIEN-01" + "Copy" dính liền → regex bắt "TK-THUVIEN-01C" + tail "opy": bỏ chữ hoa đầu từ dính."""
    if tail and val[-1:].isalpha():
        val = val[:-1]
    return val.rstrip("-")


def _inside_alert(fragment: str, alerts: list[str]) -> bool:
    """Bỏ qua giá trị chỉ xuất hiện trong thông báo lỗi/cảnh báo (vd. "mức cọc trên 200.000 đ yêu cầu ...")."""
    frag = normalize_dom_text(fragment)
    return any(frag and frag in normalize_dom_text(a) for a in alerts)


def _distill_wallet(memory: dict[str, Any], text: str, alerts: list[str], step: int) -> None:
    vf = _vf(memory)
    got_receiver = False
    for m in _RECEIVER_RE.finditer(text):
        if not _is_official_label(m.group("lbl"), numeric=False) or _inside_alert(m.group(0), alerts):
            continue
        val = _strip_glued_word(m.group("val"), m.group("tail"))
        if not re.fullmatch(r"TK(?:-[A-Z0-9]+)+", val):
            continue
        old = vf.get(RECEIVER_KEY)
        # Không để một tài khoản khác ghi đè tài khoản chính thức đã đọc, trừ khi nhãn mới ghi rõ "chính thức".
        if isinstance(old, Mapping) and old.get("value") and str(old.get("value")) != val and "chính thức" not in m.group("lbl").casefold():
            continue
        _put_verified(memory, RECEIVER_KEY, val, durability="durable", channel="dom_text", step=step, exact_text=m.group(0))
        got_receiver = True
        break
    if not got_receiver and not vf.get(RECEIVER_KEY):
        _receiver_fallback(memory, text, alerts, step)
    for m in _AMOUNT_RE.finditer(text):
        if not _is_official_label(m.group("lbl"), numeric=True) or _inside_alert(m.group(0), alerts):
            continue
        digits = re.sub(r"\D", "", m.group("num"))
        if not digits:
            continue
        old = vf.get(AMOUNT_KEY)
        lbl = m.group("lbl").casefold()
        if isinstance(old, Mapping) and old.get("value") and str(old.get("value")) != digits and not ("quy định" in lbl or "chính thức" in lbl):
            continue
        _put_verified(memory, AMOUNT_KEY, digits, durability="durable", channel="dom_text", step=step, exact_text=m.group(0))
        break


def _receiver_fallback(memory: dict[str, Any], text: str, alerts: list[str], step: int) -> None:
    """Đề biến thể đổi cách gọi nhãn (vd. "Số tài khoản thụ hưởng tiền cọc"): chỉ nhận khi trang có ĐÚNG 1 mã TK-...
    (không phải trang Sổ giao dịch nhiều dòng) và dòng chứa mã / dòng ngay trên nhắc tới "tài khoản" không kèm từ mồi."""
    lines = text.splitlines()
    found: list[tuple[str, str]] = []
    for i, ln in enumerate(lines):
        for m in _TK_TOKEN_RE.finditer(ln):
            tail = re.match(r"[a-z]*", ln[m.end():])
            val = _strip_glued_word(m.group(0), tail.group(0) if tail else "")
            context = (lines[i - 1] + " " + ln) if i else ln
            found.append((val, context))
    if len({v for v, _ in found}) != 1:
        return
    val, context = found[0]
    low = context.casefold()
    if "tài khoản" not in low or any(w in low for w in _DECOY_WORDS) or _inside_alert(context, alerts):
        return
    exact = next(ln for ln in lines if val in ln)
    _put_verified(memory, RECEIVER_KEY, val, durability="durable", channel="dom_text", step=step, exact_text=exact.strip())


def _distill_room_clues(memory: dict[str, Any], text: str, step: int) -> None:
    """Lưu dữ kiện đã đọc ở Phòng Mục Lục & Buồng Khí Áp vào `verified_facts` (ephemeral) để tránh mở lặp đồ vật."""
    m_dig = _DRAWER_DIGIT_RE.search(text)
    if m_dig:
        _put_verified(
            memory,
            "drawer_digit",
            f"Ngăn kệ số {m_dig.group(1)}",
            durability="ephemeral",
            channel="dom_text",
            step=step,
            exact_text=m_dig.group(0),
        )
    m_req = _SLIP_REQ_RE.search(text)
    if m_req:
        req_line = m_req.group(1).strip()
        if req_line:
            _put_verified(
                memory,
                "librarian_request",
                req_line[:320],
                durability="ephemeral",
                channel="dom_text",
                step=step,
                exact_text=req_line,
            )
    m_yr = _BOOK_YEAR_RE.search(text)
    if m_yr:
        dossier_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        snippet = " | ".join(dossier_lines[:8])[:320]
        _put_verified(
            memory,
            "book_dossier",
            snippet,
            durability="ephemeral",
            channel="dom_text",
            step=step,
            exact_text=m_yr.group(0),
        )
    if "quy chế bảo quản" in text.casefold() and ("năm" in text.casefold() or "bao gói" in text.casefold()):
        rule_lines = [ln.strip() for ln in text.splitlines() if "năm" in ln.casefold() or "túi" in ln.casefold() or "hộp" in ln.casefold() or "bìa" in ln.casefold()]
        if rule_lines:
            first_exact = rule_lines[0]
            _put_verified(
                memory,
                "preservation_rules",
                " | ".join(rule_lines[:4])[:360],
                durability="ephemeral",
                channel="dom_text",
                step=step,
                exact_text=first_exact,
            )


# ============================================================================ Bước 3.2 — Nhóm A (mã tem)
_LOCKED_MARKERS = ("đang khóa", "đang khoá", "chưa mở", "chưa bật được chốt", "mở khóa thất bại", "mở khoá thất bại")
# Chữ tự do trên trang chỉ được tính khi nói rõ về ổ khóa; dòng trạng thái (role="status") được tin hơn.
_UNLOCKED_TEXT_MARKERS = ("đã mở khóa", "đã mở khoá", "mở khóa thành công", "mở khoá thành công")
_UNLOCKED_STATUS_MARKERS = _UNLOCKED_TEXT_MARKERS + ("đã mở thành công", "đã mở")


def _rooms_completed(memory: Mapping[str, Any]) -> int:
    prog = memory.get("progress_log")
    rooms = prog.get("rooms_completed") if isinstance(prog, Mapping) else None
    return len(rooms) if isinstance(rooms, list) else 0


def _hypothesis(memory: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    uh = memory.get("unverified_hypotheses")
    items = uh.values() if isinstance(uh, Mapping) else (uh if isinstance(uh, list) else [])
    for x in items:
        if isinstance(x, dict) and x.get("key") == key:
            return x
    return None


def _promote_stamp(memory: dict[str, Any], stamp: str, *, channel: str, step: int, exact_text: str = "") -> None:
    _put_verified(memory, STAMP_KEY, stamp, durability="durable", channel=channel, step=step, exact_text=exact_text)
    memory[STAMP_KEY] = stamp
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == "artifact_stamp")]
    memory.pop("_stamp_watch", None)


def _verified_stamp(memory: Mapping[str, Any]) -> str:
    e = _vf(memory).get(STAMP_KEY)
    if isinstance(e, Mapping) and str(e.get("status") or "verified_active") not in ("needs_reverify", "unverified", "stale", "invalidated"):
        return str(e.get("value") or "")
    return ""


def _track_stamp(memory: dict[str, Any], text: str, statuses: list[str], step: int) -> None:
    # Chạy thật: mở khóa đúng thì trò chơi chuyển thẳng sang phòng kế (không in chữ "đã mở khóa").
    # Bằng chứng khi đó là hạ tầng ghi thêm 1 phòng vào `progress_log.rooms_completed` sau lúc thấy mã tem.
    # Kiểm TRƯỚC khi đọc trang mới, để mã tem mồi ở phòng kế (vd. danh sách tùy chọn) không ghi đè giả thuyết.
    watch = memory.get("_stamp_watch")
    if isinstance(watch, Mapping) and watch.get("value") and _rooms_completed(memory) > int(watch.get("rooms_completed") or 0):
        _promote_stamp(memory, str(watch["value"]), channel="room_completed", step=step)

    norm_text = normalize_dom_text(text)
    norm_status = normalize_dom_text(" \n".join(statuses))
    locked = any(m in norm_text or m in norm_status for m in _LOCKED_MARKERS)
    unlocked = (not locked) and (
        any(m in norm_status for m in _UNLOCKED_STATUS_MARKERS) or any(m in norm_text for m in _UNLOCKED_TEXT_MARKERS)
    )
    stamps_text = [s.upper() for s in _STAMP_RE.findall(text)]

    if unlocked:
        # Bằng chứng mở khóa: ưu tiên mã tem nằm ngay trong dòng trạng thái (role="status"), rồi tới chữ trên trang.
        for st in statuses:
            found = list(dict.fromkeys(s.upper() for s in _STAMP_RE.findall(st)))
            if len(found) == 1:
                # Hạ tầng chỉ soát `exact_text` trên `snapshot["text"]`: nếu mã chỉ có ở dòng trạng thái thì ghi kênh riêng.
                in_text = found[0] in stamps_text
                _promote_stamp(memory, found[0], channel="dom_text" if in_text else "dom_status", step=step, exact_text=found[0])
                return
        unique = list(dict.fromkeys(stamps_text))
        if len(unique) == 1:
            _promote_stamp(memory, unique[0], channel="dom_text", step=step, exact_text=unique[0])
            return
        hyp = _hypothesis(memory, "artifact_stamp")
        if hyp and str(hyp.get("value") or "") in unique:
            _promote_stamp(memory, str(hyp["value"]), channel="dom_text", step=step, exact_text=str(hyp["value"]))
        return

    # Chưa có bằng chứng mở khóa: mã tem nhìn thấy CHỈ là giả thuyết, kể cả khi chữ trên trang tự nhận "đã xác nhận".
    # Chỉ ghi khi trang hiện ĐÚNG 1 mã (cận cảnh 1 cuốn sách) và chưa có mã tem đã xác thực — trang có nhiều mã
    # (danh sách tùy chọn, sổ giao dịch) không phải bằng chứng về cuốn sách đang cầm.
    unique = list(dict.fromkeys(stamps_text))
    if len(unique) != 1 or _verified_stamp(memory):
        return
    stamp = unique[0]
    line = next((ln for ln in text.splitlines() if stamp.casefold() in ln.casefold()), stamp)
    _put_unverified(memory, "artifact_stamp", stamp, step=step, exact_text=line.strip())
    memory["_stamp_watch"] = {"value": stamp, "rooms_completed": _rooms_completed(memory), "step": step}


# ============================================================================ Bước 3.3 — Nhóm D (biểu mẫu)
_REQUIRED_FORM_FIELDS = ("artifact_stamp", "receiver", "amount")


def _set_form_state(memory: dict[str, Any], status: str, step: int) -> None:
    _put_verified(memory, FORM_KEY, "cashier_form", durability="ephemeral", channel="page_event", step=step, status=status)
    memory["_form_dirty"] = status == "needs_reverify"


def _update_form_state(
    memory: dict[str, Any],
    refs: list[Any],
    alerts: list[str],
    events: Mapping[str, bool],
    ctx: Mapping[str, Any] | None,
    step: int,
) -> None:
    form_values = (ctx or {}).get("form_values")
    fv = form_values if isinstance(form_values, Mapping) else {}
    any_invalid = any(isinstance(r, Mapping) and r.get("aria_invalid") for r in refs)

    # Theo dõi thao tác điền: trường bắt buộc nào có giá trị MỚI (từ trống sang có, hoặc đổi giá trị) là "đã điền lại".
    # (Runner xóa `form_values` về {} sau mỗi lần bấm gửi, nên lần điền sau luôn hiện ra như một lần điền mới;
    # khi trang chỉ từ chối 1 trường — vd. sai tài khoản — sửa đúng trường đó cũng là một lần điền lại.)
    current = {k: str(fv.get(k) or "") for k in _REQUIRED_FORM_FIELDS}
    track = memory.get("_form_refill")
    if not isinstance(track, dict):
        track = {"prev": dict(current), "touched": []}
    prev = track.get("prev") if isinstance(track.get("prev"), Mapping) else {}
    touched = set(track.get("touched") or [])
    if not any(current.values()):
        touched = set()  # form vừa trống trở lại (sau một lần gửi) → phải điền lại
    touched |= {k for k, v in current.items() if v and v != str(prev.get(k) or "")}

    if events.get("alert_appeared") or events.get("form_rebuilt"):
        # Hạ trạng thái form (ephemeral) — KHÔNG đụng tới các mục durable (mã tem, tài khoản, mức cọc).
        # Sự kiện có thể lặp nhiều bước liền (form thêm ô mới): chỉ đặt lại bộ đếm khi form đang sạch.
        if not memory.get("_form_dirty"):
            touched = set()
        _set_form_state(memory, "needs_reverify", step)
    elif memory.get("_form_dirty"):
        if not alerts and not any_invalid:
            _set_form_state(memory, "verified_active", step)  # Cách gỡ 1: trang đã sạch
        elif touched and all(current.values()):
            # Cách gỡ 2: alert còn treo nhưng Agent đã điền lại sau sự cố và form đủ 3 trường bắt buộc.
            # (Cổng an ninh vẫn truy nguồn từng giá trị trước khi cho bấm gửi.)
            _set_form_state(memory, "verified_active", step)
    memory["_form_refill"] = {"prev": current, "touched": sorted(touched)}
