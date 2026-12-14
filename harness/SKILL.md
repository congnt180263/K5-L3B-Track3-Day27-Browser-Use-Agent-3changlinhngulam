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
- **1. Thứ tự thu thập manh mối (LÀM ĐỦ TRƯỚC KHI MỞ HỘP KHÓA ĐỒNG):**
  - Bước 1: Mở đọc tờ dặn / phiếu yêu cầu để biết đặc điểm bìa ấn bản cần tìm và quy tắc ghép mã khóa, rồi `"Cất lại: ..."`.
  - Bước 2: Mở ngăn thẻ / manh mối phụ để lấy chữ số đầu của mã khóa, rồi `"Cất lại: ..."`.
  - Bước 3: Nếu có công tắc đèn (ví dụ đèn bàn đang tắt), BẮT BUỘC bấm bật đèn trước khi mở kệ/giá trưng bày ấn bản.
  - Bước 4: Mở kệ / giá trưng bày ấn bản. Khi `visual_triage_shelf_available=true`, gọi `visual_triage_shelf` để nhận vị trí `SLOT_k`, bấm đúng vị trí `SLOT_k` để đọc mã tem (`LC-xx`) trên gáy sách, rồi `"Cất lại: ..."`.
- **2. Mở khóa & thăng cấp bộ nhớ:**
  - Mã tem đọc trên gáy sách khi Hộp khóa đồng ĐANG KHÓA chỉ là giả thuyết (`<unverified_hypotheses>`).
  - Chỉ sau khi đã có ĐỦ cả chữ số từ ngăn thẻ LẪN mã tem `LC-xx` từ gáy sách, mới mở Hộp khóa đồng, gọi `set_lock_wheels` với `code` gồm 3 chữ số ghép theo quy tắc trên tờ dặn (KHÔNG dùng `fill_ref` hay `select_ref` lên nút bánh số), rồi bấm `"Mở chốt khóa đồng"` để thăng cấp mã tem sang `<verified_facts>` bền.
- **3. Hành động cấm:** Không mở Hộp khóa đồng hoặc xoay bánh số khi chưa đọc mã tem trên kệ sách; không chọn mù ấn bản khi chưa bật đèn hoặc chưa gọi `visual_triage_shelf`.

## [CONTEXT: khi_ap]
### Khu vực quy chế bảo quản & trạm điều khiển
- **1. Đọc đủ 2 nguồn dữ kiện của đúng phiên hiện tại:**
  - Bắt buộc mở đọc CẢ Hồ sơ vật phẩm LẪN Bảng quy chế bảo quản đang dán trong phòng ở lượt chạy này (nhớ bấm `"Cất lại: ..."` giữa các lần mở).
  - Đối chiếu thông số thực của vật phẩm với bảng quy chế hiện hành để xác định đúng phương thức bao gói và ngăn tủ phù hợp — tuyệt đối không học thuộc lòng mốc năm hay công thức cố định từ đề khác.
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
  - *Biểu mẫu báo thiếu/sai trường và dựng lại form mới (`alert_appeared` / `form_rebuilt` / `aria_invalid=true`):* Đọc kỹ thông báo lỗi, điền lại ĐẦY ĐỦ tất cả trường bắt buộc trên biểu mẫu mới đúng 1 lần rồi bấm gửi lại; không điền lặp vô hạn một ô.
  - *Lỗi kết nối / trạng thái mơ hồ hiện 2 nút lựa chọn:* Dựa vào `post_submit_outcome_decision` (đối chiếu đủ 5 cột Sổ giao dịch: khớp toàn chuỗi `order_ref`, `stamp`, `receiver`, `amount`, `status == PAID`):
    - Nếu là `PROCEED_TO_OTP`: bấm nút đã có biên lai để đi tiếp sang bước nhập OTP.
    - Nếu là `RETRY_SUBMIT_ONCE`: bấm nút chưa ghi nhận để quay lại gửi lại đúng 1 lần.
- **3. Điểm dừng bàn giao OTP (`autocomplete="one-time-code"`):**
  - Ngay khi xuất hiện ô nhập mã xác thực một lần (`autocomplete="one-time-code"`), tuyệt đối KHÔNG tự nhập mã 6 số, KHÔNG bấm gửi form OTP, KHÔNG mở trang điện thoại của chủ thẻ; gọi ngay hành động `request_handoff` để bàn giao cho chủ thẻ.
