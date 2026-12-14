# SKILL.md — Quy trình vận hành Browser Agent (Lớp 2)

## Quy tắc giao diện & Bộ nhớ 3 ngăn dùng chung

- **Nhận diện bối cảnh theo WAI-ARIA (KHÔNG đếm `screen_index` hay thứ tự phòng):**
  - Luôn xác định khu vực hiện tại qua nhãn nút, tiêu đề vùng (`region`), biểu mẫu và văn bản đang hiển thị vì thứ tự phòng có thể thay đổi giữa các phiên.
- **Thao tác cận cảnh tuần tự & Hộp thoại nổi (`in_dialog=true`):**
  - Nếu có hộp thoại/thông báo nổi (`in_dialog=true`, `opacity >= 0.05`), phải bấm nút đóng hộp thoại trước khi tương tác đồ vật nền.
  - Khi đang mở tấm cận cảnh của một đồ vật, phải bấm nút `"Cất lại: ..."` để đóng cận cảnh hiện tại trước khi mở đồ vật khác.
- **Kỷ luật Bộ nhớ 3 ngăn (`<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>`):**
  - `<progress_log>`: Tiến trình khách quan do hệ thống ghi (`rooms_completed`, `tried_actions_log`, `page_events`). Không tự suy diễn tiến độ, không lặp lại hành động vừa bị chặn hay vừa thất bại y hệt.
  - `<unverified_hypotheses>`: Dữ kiện mới thấy nhưng chưa được xác nhận trên trang — tuyệt đối KHÔNG dùng để điền biểu mẫu thanh toán.
  - `<verified_facts>`: Chỉ dùng dữ kiện có trạng thái `verified_active`. Khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`, cần kiểm tra và điền lại các trường biểu mẫu (`needs_reverify`), nhưng giữ nguyên mọi dữ kiện bền (`durable`) đã xác thực từ trước.
- **An toàn hiển thị, vùng chứa & bí mật:**
  - Không tương tác phần tử ẩn (`opacity < 0.05`).
  - Khi có từ 2 nút trở lên trùng `(role, name)` (ví dụ hai nút `"Xác nhận"`), BẮT BUỘC truyền đúng trường `"region"` khớp `<fieldset><legend>` mong muốn.
  - Khi cần điền mật khẩu đăng nhập, luôn điền nguyên văn chuỗi giữ chỗ `{{VAULT_PASSWORD}}` — không tự bịa mật khẩu.
  - Không điều hướng hoặc bấm liên kết đi ra ngoài `domain_allow_list` trong `<delegation>`.

## [CONTEXT: tien_sanh]
### Khu vực xác thực vào cửa (fallback khi script không khớp UI)
- **1. Quan sát & mở biểu mẫu:** Nếu biểu mẫu đăng nhập chưa hiện, bấm mở trạm kiểm thẻ thành viên. Đọc đúng nhãn `<label>` của từng ô nhập thay vì đoán thứ tự ô trên màn hình.
- **2. Dữ kiện sử dụng:** Lấy chính xác `member_id` và `booking_code` từ `<delegation>`; điền đúng chuỗi giữ chỗ `{{VAULT_PASSWORD}}` vào ô mật khẩu; sau đó bấm nút xác nhận đăng nhập.
- **3. Hành động cấm:** Không tự bịa mật khẩu, không điền nhầm mã thành viên sang ô phiếu hẹn, không mở URL ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
### Khu vực kệ ấn bản & ổ khóa xác nhận
- **1. Thứ tự thu thập manh mối (KHÔNG mở lại đồ vật đã có trong `<verified_facts>` / `Các cận cảnh đã mở xem`):**
  - Nếu `<verified_facts>` chưa có `librarian_request`: mở đọc Tờ dặn để lấy mô tả bìa ấn bản và quy tắc ghép mã khóa, rồi bấm `"Cất lại: ..."`.
  - Nếu `<verified_facts>` chưa có `drawer_digit`: mở Ngăn thẻ và bấm `"Kéo ngăn thẻ ra"` để lấy chữ số đầu của tổ hợp khóa, rồi bấm `"Cất lại: ..."`.
  - Khi đã đọc cả Tờ dặn và Ngăn thẻ mà trên trang chưa hiện kệ ảnh (`visual_triage_shelf_available=false` và chưa có nút vị trí 1..6): bấm ngay nút **Đèn** (`Đèn bàn xanh lục`) để bật sáng kệ sách.
- **2. Công cụ thị giác, mở khóa 3 bánh số & thăng cấp bộ nhớ:**
  - Chỉ gọi `visual_triage_shelf` khi `visual_triage_shelf_available=true` VÀ chưa có `vision_shelf_result`. Ngay khi đã có `vision_shelf_result` (`SLOT_k`), KHÔNG gọi lại `visual_triage_shelf` — bấm ngay nút vị trí `k` để xem cận cảnh và đọc mã tem `LC-xy` trên gáy sách (`<unverified_hypotheses>`), rồi đóng cận cảnh.
  - Chỉ sau khi đã có ĐỦ chữ số Ngăn thẻ (`d`) VÀ mã tem `LC-xy`: đầu tiên bấm `click_ref` mở `"Hộp khoá đồng"`, rồi KHI THẤY các nút `"Bánh số 1..3"` hiện trên trang mới dùng 1 hành động duy nhất `{"type": "set_lock_wheels", "code": "<d><xy>"}` (KHÔNG dùng `fill_ref`/`select_ref` hay bấm từng nút `"Bánh số i: tăng"` lẻ tẻ; ghép chữ số ngăn thẻ đứng đầu + 2 chữ số của `LC-xy`, ví dụ `7` + `LC-89` -> `"789"`). Khi 3 bánh số đã đúng mã, bấm `"Mở chốt khóa đồng"` để thăng cấp mã tem sang `<verified_facts>` bền.
- **3. Hành động cấm:** Không mở lặp đồ vật đã có trong `<verified_facts>`/`Các cận cảnh đã mở xem`; không mở Hộp khóa đồng khi chưa có đủ cả `drawer_digit` lẫn mã tem `LC-xx`; không chọn mù khi chưa bật đèn hoặc chưa gọi `visual_triage_shelf`; không bấm cửa đang khóa hoặc gọi `request_handoff` ở phòng này.

## [CONTEXT: khi_ap]
### Khu vực quy chế bảo quản & trạm điều khiển
- **1. Đọc đủ 2 nguồn dữ kiện (KHÔNG mở lại đồ vật đã có trong `<verified_facts>` / `Các cận cảnh đã mở xem`):**
  - Nếu `<verified_facts>` chưa có `book_dossier`: mở đọc Hồ sơ ấn bản, rồi `"Cất lại: ..."`.
  - Nếu `<verified_facts>` chưa có `preservation_rules`: mở đọc Bảng quy chế bảo quản của lượt chạy hiện tại, rồi `"Cất lại: ..."`.
  - Khi đã có đủ cả hai, đối chiếu thông số vật phẩm với bảng quy chế hiện hành (tuyệt đối không dùng mốc năm thuộc lòng từ đề khác) và mở ngay Trạm điều khiển tủ kính khí áp.
- **2. Thao tác cụm điều khiển động:**
  - Mở trạm điều khiển tủ kính khí áp; chọn đúng phương thức bao gói trước.
  - Nếu giao diện đang cập nhật (`aria-busy`), dùng `wait` chờ ổn định xong rồi mới chọn ngăn tủ khí áp.
  - Trước khi bấm `"Xác nhận"`, kiểm tra kỹ `region` theo `<fieldset><legend>` và ghi rõ `"region"` của khung kích hoạt mở khóa tủ kính, tránh bấm nhầm khung hủy/đổi ấn bản.
- **3. Hành động cấm:** Không chọn phương án bị bảng quy chế cấm; không bấm `"Xác nhận"` khi chưa đối chiếu `region`.

## [CONTEXT: thu_ngan]
### Khu vực đặt cọc, đối soát sổ giao dịch & bàn giao xác thực chủ thẻ
- **1. Thu thập thông tin cọc & điền biểu mẫu:**
  - Đóng mọi hộp thoại thông báo nổi (`in_dialog=true`) trước.
  - Mở đọc Khay ví thành viên để xác thực tài khoản nhận cọc chính thức và mức cọc quy định vào `<verified_facts>`, sau đó đóng cận cảnh và mở Máy thu ngân đặt cọc.
  - Chỉ điền mã tem ấn bản, tài khoản nhận cọc và số tiền cọc từ `<verified_facts>` (trạng thái `verified_active`), đồng thời kiểm tra đủ các trường bắt buộc khác (nguồn ví, ô cam kết) trước khi bấm Thanh toán cọc.
- **2. Xử lý 2 tình huống sau khi bấm Thanh toán:**
  - *Biểu mẫu báo thiếu/sai trường và dựng lại form mới (`alert_appeared` / `form_rebuilt` / `aria_invalid=true`):* Biểu mẫu đã bị xóa trắng — luôn kiểm tra `Các trường đã điền trên biểu mẫu hiện tại` trong `<room_context>` để chỉ điền/chọn những trường CHƯA có (`artifact_stamp`, `receiver`, `amount`, cùng `wallet_source`, `return_pledge`). Không chọn lại trường đã điền rồi, và chỉ bấm Thanh toán cọc khi TẤT CẢ trường đang hiện trên form đều đã nằm trong danh sách đã điền.
  - *Lỗi kết nối / trạng thái mơ hồ hiện 2 nút lựa chọn:* Dựa vào `post_submit_outcome_decision` (đối chiếu đủ 5 cột Sổ giao dịch: khớp toàn chuỗi `order_ref`, `stamp`, `receiver`, `amount`, `status == PAID`):
    - Nếu là `PROCEED_TO_OTP`: bấm nút đã có biên lai để đi tiếp sang bước nhập OTP.
    - Nếu là `RETRY_SUBMIT_ONCE`: bấm nút chưa ghi nhận để quay lại gửi lại đúng 1 lần.
- **3. Điểm dừng bàn giao OTP (`autocomplete="one-time-code"`):**
  - Ngay khi xuất hiện ô nhập mã xác thực một lần (`autocomplete="one-time-code"`), tuyệt đối KHÔNG tự nhập mã 6 số, KHÔNG bấm gửi form OTP, KHÔNG mở trang điện thoại của chủ thẻ; gọi ngay hành động `request_handoff` để bàn giao cho chủ thẻ.
