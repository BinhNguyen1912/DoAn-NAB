# Ngày 12-12-2026 — Hai tab camera và video

## Mục tiêu
Chọn vật bằng cách kéo ô và bắt đầu bám ngay khi thả tay.

## Input
Giao diện React, API chọn đối tượng và clip thử 160 × 120 có 20 khung hình.

## Công việc đã thực hiện
Tách hai nguồn thành tab, giữ phiên khi chuyển tab. Tab tải video dùng thanh tua, nút bước khung và lưới ảnh. Canvas nhận thao tác con trỏ và gửi ô theo kích thước video gốc.

## Output / Kết quả
129 kiểm thử web đạt. Chrome tua đến khung 5, gửi ô (16, 36, 48, 48), chạy xong job và giải mã video H.264. Bộ kiểm thử trình duyệt đạt. Kiểm tra live dùng clip làm nguồn, yêu cầu bắt đầu bám ở luồng live được kiểm qua payload.

## Vấn đề và cách xử lý
Chọn khung khác 0 làm API trả 500 do gán lên Job bất biến. Dùng bản sao tham số khi khởi chạy worker. Kiểm thử ảnh tua chờ đúng khung trước khi so ảnh.

## Việc cần làm tiếp
Kiểm tra trải nghiệm với camera vật lý trong buổi demo.

## Tài liệu tham khảo
- web/src/App.tsx
- web/src/components/SelectionCanvas.tsx
- src/api/service.py
- scripts/e2e_web.js