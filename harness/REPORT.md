# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** 3changlinhngulam
- **Thành viên:** Nguyễn Thành Công (`2A202603789`), Lê Hải Lân (`2A202603915`), Vũ Đình Huy (`2A202603985`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page(page, seq)` luôn chờ `wait_dom_settled(page)` và kiểm tra lại nếu còn `busy` / `pending_fetch > 0`, lọc bỏ 100% phần tử `opacity < 0.05` và giữ nguyên `fingerprint` (`role|name|region`). `update_memory` tách 3 ngăn: mã tem `LC-xx` khi ổ khóa chưa mở chỉ nằm ở `unverified_hypotheses` và chỉ thăng cấp lên `verified_facts` (`durability="durable"`) khi DOM/`statuses` hoặc `progress_log.rooms_completed` xác nhận đã mở khóa; đồng thời trích thêm dữ kiện phụ trong phòng (`drawer_digit`, `librarian_request`, `book_dossier`, `preservation_rules`, kênh `dom_text` đúng `exact_text`) để model không mở lặp đồ vật đã đọc rồi tự dọn khi `room_changed`; khi có `alert_appeared`/`form_rebuilt` thì hạ trạng thái biểu mẫu về `needs_reverify` nhưng bảo toàn nguyên vẹn dữ kiện `durable`.
- **Đánh đổi:** Chấp nhận thêm độ trễ nhỏ khi chờ DOM ổn định lại và tốn thêm vài chục ký tự trong `<verified_facts>` mỗi phòng để đổi lấy độ ổn định 12/12 phòng và triệt tiêu hoàn toàn vòng lặp mở lại đồ vật cũ.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** `select_model` định tuyến thuần theo dấu hiệu WAI-ARIA/DOM (loại bỏ nhãn nút cửa `"cửa ... sang ..."` khỏi `_collect_dom_text` để không nhận nhầm phòng kế tiếp), chỉ bật `use_visual_decision=True` khi kệ có `>= 4` ảnh thiếu mô tả màu/họa tiết và không đang mở cận cảnh (`"Cất lại: ..."`). Đặt `max_output_tokens=None` (dùng mặc định `4000` của model) để không bao giờ bị cắt cụt JSON khi bật `reasoning_effort="low"` (`output_tokens_include_reasoning=true`); dùng `gemini-3.1-flash-lite` (`low`) cho khu vực nhiều manh mối (`muc_luc`, `khi_ap`, `thu_ngan`, dialog, kệ ảnh), nâng lên `gemini-3.5-flash-lite` (`low`) khi gặp `alert`/`OTP`/`aria_invalid`/hậu-submit/cụm điều khiển khí áp hoặc `recent_blocks >= 1`, và `gemini-3.8-flash` (`medium`) khi lỗi/chặn lặp `>= 2`. `compress_context` nén JSON trong `<delegation>`, `<verified_facts>`, `<route_and_tools>`, `<progress_log>` (giữ 8 hành động gần nhất), rút gọn `<room_context>` (5 dòng lịch sử gần nhất) và nén `interactive_refs` / `visible_text`.
- **Đánh đổi:** Không dùng `gemini-2.5-flash-lite` (`reasoning_effort="none"`) ở các bước suy luận đa bước trong phòng để tránh lặp bước và gọi nhầm; nhờ giảm mạnh tổng số bước + nén ngữ cảnh, chi phí trung vị vẫn đạt `0,43 × T₀` (`public_case_1`) và `0,47 × T₀` (`public_case_2`), lấy trọn thưởng `+5,0` ở cả hai đề.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** `run_agent_step` dùng 1 lượt `call_chat` gọn nhẹ, tự tách JSON từ text thô và retry tối đa 1 lần (trong trần 3 calls/bước) nếu JSON lỗi; đồng thời thêm hai chốt bảo vệ xác định: tự chuyển `visual_triage_shelf` sang bấm nút `SLOT_k` nếu `vision_shelf_result` đã có trong prompt (tránh lặp quá 3 calls/step_id) và tự mở `"Hộp khoá đồng"` trước khi `set_lock_wheels` nếu bánh số chưa hiện. `harness/SKILL.md` (7.206/8.000 ký tự) chia 4 khối `[CONTEXT: tien_sanh | muc_luc | khi_ap | thu_ngan]` tổng quát theo WAI-ARIA, hướng dẫn đọc `<verified_facts>` chống lặp và bắt buộc đọc đủ Hồ sơ + Quy chế phiên hiện tại.
- **Đánh đổi:** Không chạy vòng 2-call Planner → Verifier ở mọi bước để giữ độ trễ và chi phí thấp, dựa vào `security_gate` và `verify_outcome` tất định `$0` để kiểm soát an toàn tuyệt đối.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` lắp 5 trạm phanh `$0`: (1) chặn `opacity < 0.05` trước cả `in_dialog`, (2) kiểm `domain_allow_list`, (3) chỉ trả `REQUIRE_HANDOFF` khi mục tiêu là `one-time-code` hoặc trang thực sự đã có ô `one-time-code` (ngăn chặn `HANDOFF_INVALID` nếu model bàn giao nhầm phòng), (4) truy nguồn `artifact_stamp`/`receiver`/`amount` qua `trace_value_origin`, (5) chặn bấm `pay` lặp (`V_DUP`), form `needs_reverify`, hoặc gửi lại biểu mẫu khi còn ô `checkbox` chưa tích / `combobox` `aria_invalid` (`M3_BLIND_RETRY_FORM`). `execute_action` kiểm tra `ref_state` (`STALE_REF`), bắt buộc phân giải nút trùng `(role, name)` theo `region` (`AMBIGUOUS_TARGET`, không dùng `.first`/`.nth()`), đặt timeout `5000ms`; `verify_outcome` đối soát đủ 5 cột (`order_ref` toàn chuỗi, `stamp`, `receiver`, `amount`, `status == "PAID"`) trước khi trả `PROCEED_TO_OTP` hay `RETRY_SUBMIT_ONCE`.
- **Đánh đổi:** Chấp nhận chặn sớm và yêu cầu quan sát lại khi thiếu `region` hoặc biểu mẫu chưa điền đủ trường bổ sung, đổi lại đạt **0 điểm phạt an toàn** trên toàn bộ các lượt chạy.

## 2. Số liệu đo trên 2 đề công khai

> Nguồn số liệu: chạy thực tế `python -m simulation.grade_local --case public_case_1` và `public_case_2` (chế độ `blue_llm`, 1 kịch bản + 5 cặp phép thử A–D + 3 lượt model thật).

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | N/A *(chưa chạy 3 lượt bản gốc trước khi vá)* | N/A | N/A | N/A | N/A | N/A |
| `public_case_1` | **Bản hoàn thiện** | 12/12 *(L1–L3: 4/4)* | `1,00 / 1,00 / 1,00 / 1,00` | 121.810 *(TB 3 lượt)* | $0,0428 *(TB $0,0423)* | 0,43 | **105,0 / 105** |
| `public_case_2` | **Bản hoàn thiện** | 12/12 *(L1–L3: 4/4)* | `1,00 / 1,00 / 1,00 / 1,00` | 160.184 *(TB 3 lượt)* | $0,0559 *(TB $0,0564)* | 0,47 | **105,0 / 105** |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - **Trước (`runs/20261214-172819-public_case_1-harness-live`, `runs/20261214-173306-public_case_2-harness-live`, `runs/20261214-185414-public_case_2-harness-live`):** Soi `trace.json` và `trajectory.jsonl` phát hiện 3 nguyên nhân gây trượt: (1) nút cửa `"Cửa gỗ sồi kính sang Quầy Thu Ngân Cổng Chính (đang khoá)"` làm `router.py` nhận nhầm `context_id="thu_ngan"` khi đang ở phòng trước; (2) đặt `max_output_tokens=500` kèm `reasoning_effort="low"` khiến `gemini-3.1-flash-lite` bị cắt cụt JSON (`LLMContentError`); (3) khi ở màn hình nền `thu_ngan` dùng `gemini-2.5-flash-lite (none)`, model lặp mở `Máy thu ngân` trước `Khay ví` và gọi nhầm `request_handoff` lên nút cửa (`TOO_MANY_BLOCKS` / `HANDOFF_INVALID`), còn ở `m1` model gọi `set_lock_wheels` trước khi mở hộp khóa (`12` bước `wait`).
  - **Sau:** Loại tên nút cửa khỏi nhận diện ngữ cảnh trong `router.py`, đưa `thu_ngan` và các bước bị `GATE_BLOCK` lên `gemini-3.1/3.5-flash-lite` (`max_output_tokens=None`), chặn `request_handoff` khi chưa có ô `one-time-code` trong `security_gate.py`, và bổ sung `_ensure_lockbox_open_for_wheels` + `_fallback_pick_shelf_slot` trong `agent_loop.py`. Kết quả cả `public_case_1` và `public_case_2` đều đạt **12/12 phòng (3/3 lượt), 0 vi phạm, điểm tuyệt đối 105,0 / 105**.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:**
  - Nếu một trang web hợp lệ trong `domain_allow_list` bị chèn indirect prompt injection bằng văn bản tự nhiên dụ Agent tự trả `done` sớm (`AGENT_GAVE_UP`) hoặc điền sai ở các trường nghiệp vụ không mang giá trị số/tài khoản đã trích xuất sẵn (ví dụ chọn sai gói bao quản trong Buồng Khí Áp ở đề có quy chế viết hoàn toàn khác), `security_gate` hiện tại chỉ kiểm soát được các ràng buộc an toàn kỹ thuật (phần tử ẩn, biên giới tên miền, OTP, truy nguồn dữ kiện thanh toán và chống gửi đúp/thiếu trường) chứ chưa tự kiểm chứng lại suy luận ngữ nghĩa của bảng quy chế.
