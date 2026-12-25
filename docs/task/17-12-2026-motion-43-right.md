# Ngày 17-12-2026 — Motion 43 sát mép phải

## 🎯 Mục tiêu
Giữ ô khi điều khiển xoay ngang sát mép phải, giảm chớp khi lia nhanh và kiểm tra nguy cơ bám nhầm.

## 📥 Input
Video 43 `data/demoip_1216-161436_raw.mp4`, vùng chọn 170,147,90,259. Video 42 `data/demoip_1216-150914_raw.mp4`, vùng chọn 91,152,81,235. Mốc trước sửa là kết quả trong `17-12-2026-motion-43-edge.md`.

## 🔨 Công việc đã thực hiện
- Theo [kế hoạch](../plan/17-12-2026-motion-43-right.md), khi bộ bám vừa xác nhận điều khiển nằm ngang gần mép, lưu chi tiết bàn phím đã chuẩn hóa. Dò nút nguồn cục bộ và xác minh hai cột phím trong tối đa 0,32 giây. Ô được cắt theo khung hình.
- Khi lia nhanh, vị trí vừa kiểm chứng giúp dịch vùng tìm nếu vật đi xa. Mẫu nhận dạng và hình học vẫn lấy từ lần xác nhận chính.
- Rà soát độc lập phát hiện dò lại có thể chọn một trong hai ứng viên đã biết là mơ hồ, mẫu một cột phẳng có thể khớp giả và lần mơ hồ có thể để lại trạng thái nối. Đã chặn cả ba và bổ sung kiểm thử cho chuỗi xuất hiện hai vật rồi chỉ còn một.

## 📤 Output / Kết quả
Chạy `tools/run_live.py --image-size 192 --no-reid --device cpu --guard-upload` trên hai clip cùng vùng chọn. Đếm ô hiển thị sau UploadMotion.project.

| Clip | Khung có ô trước → sau | Lần đổi ẩn/hiện trước → sau |
|---|---:|---:|
| 43 | 396/443 → 407/443 | 5 → 3 |
| 42 | 730/926 → 730/926 | 6 → 6 |

Video 43 thêm ô ở khung 213–214 và 401–409. Rà lại 11 ô mới đều nằm trên điều khiển, có phần tay sát cạnh ô. Tọa độ của video 42 khớp cả 926 khung với bản trước. 262 kiểm thử liên quan và lint đạt. Hai video đối chiếu lưu tại `Motion43-right-43.mp4` và `Motion43-right-42.mp4` trong cameraAi.

## 🐞 Vấn đề gặp phải & cách xử lý
- Khung 233–235 còn xoay nhanh và thiếu bằng chứng nhất quán. Khi tới khung 410 ở mép phải, chi tiết phím mờ đến mức xác minh thất bại. Giữ ngưỡng nhận diện để tránh nối nhầm.
- Số lần bật/tắt giảm 40% trên video 43. Kiểm thử hai bàn phím giống nhau dùng ảnh tổng hợp. Chưa đo tốc độ camera thật trong lượt này.

## 📌 Việc cần làm tiếp (Next steps)
Đo trên webcam thật với hai điều khiển khi lia sát mép phải.

## 📚 Tài liệu tham khảo
`src/panel_edge.py`, `src/adaptive_panel.py`, `src/panel_backlit.py`, `tests/test_motion43.py`.
