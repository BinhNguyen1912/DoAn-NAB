# Ngày 12-12-2026 — Trình phát kết quả vừa màn hình

## Mục tiêu
Xem được cả khung video dọc và ngang mà không phải cuộn trang.

## Input
Video kết quả H.264 đã xuất, kích thước cửa sổ trình duyệt.

## Công việc đã thực hiện
Giới hạn chiều cao trình phát. Thêm hộp thoại chế độ rạp, chuyển vị trí và trạng thái phát giữa hai trình phát. Đưa kết quả lên đầu tab khi xử lý xong và cho mở lại qua liên kết theo mã phiên.

## Output / Kết quả
Build thành công, 129 kiểm thử web đạt. Chrome đã kiểm tra cửa sổ 1366×768, 390×844 và 844×390 với clip dọc và ngang. Nút Đóng và phím Esc đều đưa người xem về trang kết quả.

## Vấn đề và cách xử lý
Clip kiểm thử ngang rất ngắn và phát hết trong lúc thử. Kiểm tra riêng trạng thái đã phát hết khi đóng hộp thoại.

## Việc cần làm tiếp
Đã kiểm tra các kích thước màn hình bằng Chrome. Chưa thử trên thiết bị iOS thật.

## Tài liệu tham khảo
web/src/components/ResultVideo.tsx, web/src/components/ResultPanel.tsx, web/src/App.tsx và web/src/styles.css.
