# Ngày 12-12-2026 — Bố cục web camera và video

## Mục tiêu
Đặt hình ảnh và thao tác chọn vật ở trung tâm, giảm chữ hướng dẫn và thông tin phụ.

## Input
Hai tab camera và tải video, trình phát kết quả và chế độ rạp hiện có.

## Công việc đã thực hiện
Đưa màn hình camera và bảng nguồn cạnh nhau trên desktop, xếp dọc trên điện thoại. Đổi màu, kiểu chữ, khoảng cách và nhãn điều khiển. Gom tuỳ chọn xử lý, thông tin nguồn và số liệu kết quả vào mục có thể mở.

## Output / Kết quả
Bản web dựng thành công. 129 kiểm thử frontend đạt. Kiểm thử qua Chrome hoàn thành luồng tải video, tua, vẽ ô và xuất video. Đã xem bố cục tại 1180 và 390 pixel, kiểm tra mở và đóng chế độ rạp với video đã có.

## Vấn đề và cách xử lý
Điều chỉnh bộ kiểm thử theo nhãn tiếng Việt và các mục thu gọn. Tách giá trị trạng thái cho kiểm thử khỏi câu hiển thị.

## Việc cần làm tiếp
Theo dõi phản hồi của người dùng về bố cục và cách gọi tên nút.

## Tài liệu tham khảo
Các thành phần trong web/src/components và scripts/e2e_web.js.