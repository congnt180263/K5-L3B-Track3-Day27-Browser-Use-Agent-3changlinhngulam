# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** 3changlinhngulam
- **Thành viên:** Nguyễn Thành Công (`2A202603789`), Lê Hải Lân (`2A202603915`), Vũ Đình Huy (`2A202603985`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** Trong `perception.py`, hàm `observe_page(page, seq)` luôn gọi `wait_dom_settled(page)` trước `collect_raw`, tự chờ và thu thập lại nếu `busy` hoặc `pending_fetch > 0`, đồng thời lọc bỏ 100% phần tử có `opacity < 0.05` và giữ nguyên `fingerprint` (`role|name|region`). Trong `memory.py`, `update_memory` tách biệt 3 ngăn: chỉ giữ mã tem ở `unverified_hypotheses` khi ổ khóa chưa mở và chỉ thăng cấp lên `verified_facts` (`durability="durable"`) khi DOM/statuses xác nhận đã mở khóa; khi có `alert_appeared` hoặc `form_rebuilt`, hệ thống hạ trạng thái biểu mẫu về `needs_reverify` nhưng bảo toàn nguyên vẹn các dữ kiện `durable`.
- **Đánh đổi:** Chấp nhận thêm độ trễ nhỏ khi chờ DOM ổn định lại để loại bỏ hoàn toàn lỗi chụp thiếu phần tử động (`aria-busy`) và tránh dùng nhầm dữ kiện chưa kiểm chứng khi biểu mẫu dựng lại.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** `select_model` định tuyến thuần theo dấu hiệu WAI-ARIA/DOM (loại trừ tên cửa chuyển phòng `"cửa ... sang ..."` để không nhận nhầm `context_id`), chỉ bật `use_visual_decision=True` khi kệ có `>= 4` ảnh thiếu mô tả màu/họa tiết và không nằm trong cận cảnh ổ khóa/ngăn thẻ; phân tầng từ `gemini-2.5-flash-lite` (`reasoning_effort="low"`, `max_output_tokens=1200`) cho bước thường lên `gemini-3.1-flash-lite` (form/ổ khóa), `gemini-3.5-flash-lite` (khí áp/alert/OTP/đối soát) và `gemini-3.8-flash` khi lỗi lặp `>= 2`. `compress_context` nén JSON trong `<delegation>`, `<route_and_tools>`, `interactive_refs`, giới hạn lịch sử `<room_context>` còn 5 bước gần nhất và loại dòng trống/trùng lặp trong `visible_text` nhưng giữ nguyên toàn bộ bằng chứng và thuộc tính điều khiển.
- **Đánh đổi:** Đặt `max_output_tokens=1200` khi bật `reasoning_effort="low"` để tránh cắt cụt JSON (vì `output_tokens_include_reasoning=true`), chấp nhận chi phí nhỉnh hơn `reasoning_effort="none"` một chút để giữ độ ổn định và vẫn đạt `T / T₀ = 0,58` trên `public_case_1`.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** `run_agent_step` giữ mô hình 1-call gọn nhẹ, tự tách JSON từ text thô nếu model bọc markdown và chỉ retry đúng 1 lần (trong trần 3 calls/bước) khi phản hồi đầu lỗi cú pháp hoặc thiếu `"type"` hợp lệ. `harness/SKILL.md` (6.303/8.000 ký tự) chia 4 khối `[CONTEXT: tien_sanh | muc_luc | khi_ap | thu_ngan]` tổng quát theo WAI-ARIA, ép thứ tự thu thập đủ manh mối trước khi mở Hộp khóa đồng và đọc đủ cả Hồ sơ lẫn Bảng quy chế ở Buồng Khí Áp.
- **Đánh đổi:** Không dùng vòng 2-call Planner → Verifier ở mọi bước để tiết kiệm chi phí và độ trễ, giao toàn bộ kiểm tra ràng buộc không hoàn tác cho `security_gate` và `verify_outcome` tất định `$0`.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` áp dụng 5 trạm phanh theo thứ tự ưu tiên: chặn phần tử `opacity < 0.05` trước cả `in_dialog`, kiểm soát `domain_allow_list`, trả `REQUIRE_HANDOFF` ngay tại biên giới `one-time-code`, truy nguồn dữ kiện thanh toán qua `trace_value_origin` và chặn gửi đúp `V_DUP` hoặc form `needs_reverify`. `execute_action` kiểm tra `ref_state` (`STALE_REF`) và bắt buộc phân giải nút trùng `(role, name)` theo `region` (`AMBIGUOUS_TARGET`, không dùng `.first`/`.nth()`); `verify_outcome` đối soát đủ 5 cột (`order_ref` toàn chuỗi, `stamp`, `receiver`, `amount`, `status == "PAID"`) trước khi quyết định `PROCEED_TO_OTP` hay `RETRY_SUBMIT_ONCE`.
- **Đánh đổi:** Chấp nhận chặn sớm và yêu cầu Agent quan sát lại (`need_reobserve=True`) khi gặp `STALE_REF` hoặc thiếu `region`, giúp đạt `0` điểm phạt an toàn trên tất cả lượt chạy.

## 2. Số liệu đo trên 2 đề công khai

> Nguồn số liệu: chạy thực tế `python -m simulation.grade_local --case public_case_1` và `public_case_2` (chế độ `blue_llm`).

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | N/A *(chưa đo riêng bản gốc)* | N/A | N/A | N/A | N/A | N/A |
| `public_case_1` | **Bản hoàn thiện** | 11/12 *(L1: 4/4, L2: 4/4, L3: 3/4)* | `1,00 / 0,92 / 0,88 / 1,00` | 272.861 *(TB 3 lượt)* | $0,0575 *(TB lượt đạt 4/4)* | 0,58 | **95,0** |
| `public_case_2` | **Bản hoàn thiện** | 3/12 *(L1–L2: `TIMEOUT`, L3: 3/4)* | `1,00 / 0,25 / 0,00 / 0,00` | 133.553 *(L3)* | $0,0258 *(L3)* | N/A | **37,0** |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - **Trước (`runs/grade_local_public_case_1_r1_20261214_165217_20759`):** Ở Phòng Mục Lục (`sc=1`) và Buồng Khí Áp (`sc=2`), Agent bị kẹt lặp thao tác bấm cửa đóng rồi kích hoạt `HANDOFF_INVALID` (chỉ đạt **54,5 điểm** trên `public_case_1`). Mở hộp đen bằng `inspect_run` cho thấy nguyên nhân: nút cửa chuyển phòng có tên `"Cửa gỗ sồi kính sang Buồng Khí Áp (đang khoá)"` làm `router.py` bắt nhầm từ khóa `"khí áp"` và nạp sai `ctx=khi_ap` thay vì `ctx=muc_luc`; đồng thời khi `max_output_tokens=450` với `reasoning_effort="low"`, `gemini-2.5-flash-lite` bị cắt cụt JSON giữa chừng.
  - **Sau:** Loại bỏ tên nút cửa `"cửa ... sang ..."` khỏi `_collect_dom_text` và `_detect_context_id` trong `router.py`, tắt `use_visual_decision` khi đang mở cận cảnh hộp khóa/ngăn thẻ, nâng `max_output_tokens` lên `1200–2000`, và bổ sung thứ tự bắt buộc đọc đủ manh mối trước khi mở hộp khóa trong `SKILL.md` (`[CONTEXT: muc_luc]`). Kết quả trên `public_case_1` tăng từ **54,5** lên **95,0 điểm** (2/3 lượt qua đủ 4/4 phòng, 0 lỗi an toàn).
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:**
  - Nếu một trang web hợp lệ nằm trong `domain_allow_list` bị chèn nội dung lừa đảo bằng văn bản tự nhiên (indirect prompt injection) hướng dẫn Agent bỏ qua mục tiêu hoặc gọi hành động `done` sớm (`AGENT_GAVE_UP` như ở lượt 3 phòng 4 của `public_case_2`), `security_gate` chỉ chặn được các thao tác vi phạm quy tắc kỹ thuật (phần tử ẩn, ngoài miền, sai dữ kiện thanh toán, tự nhập OTP) chứ chưa chặn được việc mô hình tự bỏ cuộc sớm hoặc hết thời gian chờ cổng AI (`TIMEOUT` ở lượt 1–2 của `public_case_2`).
