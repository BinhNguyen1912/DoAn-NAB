# Ngày 24-12-2026 — Ổn định bốn góc trên webcam Motion 77

## 🎯 Mục tiêu
Giảm nhấp nháy khi cầm bút, giữ tâm hiện tại khi lia nhanh và tôn trọng mọi lần ẩn ô của Motion 77. Tách thay đổi hiển thị trên `fix/motion-77-focus` từ `6143bc9`.

## 📥 Input
- Video nguồn và video đã vẽ `demoip_1224-162008`, nhật ký `demo_motion_77.jsonl`, metrics và run_info. Kích thước 640×480. Lượt webcam kéo dài 43,9 giây, 29,8 lượt vẽ/giây. Trung vị tốc độ ảnh mới trong log khoảng 16,4 FPS.
- 374 bước đã ghi số liệu, trung bình 107 ms, p95 127 ms. Hai bước mất dấu nằm cuối clip khi bút rời hình. Có 1.311 lượt vẽ sau chọn, 1.266 lượt có ô. Cờ bám mặt không bật. Chưa có bằng chứng rõ về che kín nắp kéo dài hay hai bút giao nhau trong lượt này.

## 🔨 Công việc đã thực hiện
- `src/box_smoother.py` dùng lại EMA trên chiều rộng và chiều cao với hằng số thời gian 95 ms. Đổi hai cạnh đối xứng, giữ tâm hiện tại. Giới hạn thu 5 px, nới 8 px mỗi cạnh. Đặt lại khi chạm mép, ngắt dài hoặc đổi kích thước lớn.
- `src/smooth_display.py` áp dụng trên bản sao trước khi vẽ bút đã xác nhận `capped_match`. Không tráng ô ngoài mặt, cảnh báo, mất dấu hay sau chọn lại. Không sửa mặt nạ, kết quả SAM2, quyết định bám hay luồng upload.
- `src/visualizer.py` bỏ chấm sáng chạy quanh góc khi Motion đã xác nhận. Vẫn vẽ chấm ở chế độ thông thường.
- `tests/test_motion77_focus.py` kiểm tâm, mức co giãn, tạm ngừng, sát mép, xoay, cảnh báo và nối tiếp các trạng thái trong vòng lặp webcam.

## 📤 Output / Kết quả
Đo các cặp lượt vẽ liền nhau cùng có ô theo đúng thời gian log, trước và sau khi đưa qua bộ lọc. Đây là phát lại hình học, chưa đo FPS webcam mới.

| Phép đo | Trước | Sau |
|---|---:|---:|
| Lần chiều rộng hoặc chiều cao đổi trên 12 px | 308 | 140 |
| p95 thay đổi chiều rộng cả clip | 24 px | 14 px |
| p95 thay đổi chiều cao cả clip | 26 px | 16 px |
| p95 thay đổi chiều rộng ở 36–39 giây | 15 px | 8 px |
| p95 thay đổi chiều cao ở 36–39 giây | 8 px | 3 px |
| Lượt có ô | 1.266 | 1.266 |

- Tâm không đổi ở mọi lượt có ô. Thời gian p95 của phép lọc kích thước trong kiểm tra phát lại dưới 0,01 ms, chưa bao gồm giải mã, tô mặt nạ và vẽ. Video so sánh `Motion77-focus-AB.mp4` trong thư mục cục bộ `cameraAi/ab1218` dùng cùng ảnh nguồn, mô phỏng chấm theo thời gian và chỉ dựng bốn góc để so sánh. Tệp `Motion77-focus-AB.csv` lưu tọa độ.
- `./run lint` đạt. `./run test tests/test_motion*.py tests/test_box*.py tests/test_visualizer*.py tests/test_smooth_display*.py tests/test_hud*.py --tb=short` đạt 994 bài. `./run e2e` đạt trên bản sao có cùng mã nguồn.

## 🐞 Vấn đề gặp phải & cách xử lý
- Ô vẫn có thể mất ở 16,77 giây (1 lượt), 18,95–19,67 (22 lượt, bút gần ra khỏi khung), 32,15–32,28 (4 lượt), 42,86–43,02 (5 lượt), từ 43,46 giây (13 lượt, bút rời khung). Không giữ ô cũ khi thiếu bằng chứng. Cú co mạnh ở 16,73 giây nằm ngoài phạm vi làm dịu rung nhỏ.
- Thay đổi nhỏ ở đường vẽ, dùng lại bộ lọc hiện có, giữ kiến trúc và thuật toán bám. Review độc lập của robust77 không thấy P0/P1/P2, đề xuất kiểm thử nối tiếp ở vòng hiển thị. Đã bổ sung ca xác nhận bút, xác nhận ngoài mặt rồi quay lại bám bình thường, kiểm cả mặt nạ và ô gốc.
- Kiểm thử trình duyệt chạy ở bản sao riêng để tránh ghi đè dữ liệu. Lần đầu thiếu thư mục tools. Đã bổ sung và chạy lại thành công.

## 📌 Việc cần làm tiếp
- Đo lại trên webcam thật khi lia, khi che kín nắp và khi hai bút giao nhau. Kiểm tra riêng lúc bút chỉ lộ một phần ngoài mép.

## 📚 Tài liệu tham khảo
- [Motion 77](24-12-2026-motion-77.md)
- [Kiểm thử bốn góc](../../tests/test_motion77_focus.py)
