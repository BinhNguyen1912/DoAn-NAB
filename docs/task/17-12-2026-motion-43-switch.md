# Ngày 17-12-2026 — Motion 43 tự chuyển bộ bám

## 🎯 Mục tiêu
Giữ Motion 42 tại 0073870, cải thiện khởi tạo khi tối trên nhánh feat/motion-43. Giảm trôi sang tay, nền, vật khác và tránh đổi qua lại khi bị che.

## 📥 Input
- Video 43 `data/demoip_1216-161436_raw.mp4`, ROI xywh 170,147,90,259. Video 42 `data/demoip_1216-150914_raw.mp4`, ROI 91,152,81,235.
- Mẫu video 43 có độ sáng trung bình khoảng 74, dưới mức 78 của bộ nhận diện điều khiển. Luồng gốc chọn generic. Trace webcam có 160/442 lượt hiện ô khi đang bám. Phát lại theo từng khung dùng nhịp khác.

## 🔨 Công việc đã thực hiện
- Chọn phương án trong [kế hoạch](../plan/17-12-2026-motion-43-switch.md). Đối với ô chọn tối chưa được phân loại, xác minh một bàn phím duy nhất trên bản tăng sáng. Cần hai ảnh mới khớp bàn phím ban đầu trước khi chuyển. Hết đợt đầu, bắt đầu lượt dò cách nhau tối thiểu 200 ms, cho phép kiểm tra ảnh kế tiếp ngay khi có ứng viên.
- Dùng chung MotionOverlay cho webcam và upload. Chuyển một lần sang AdaptivePanel, không sửa mask đầu vào hay bộ nhớ SAM 2. Không tự chuyển cho mọi loại đồ vật.
- Review độc lập phát hiện nguy cơ nối khi có nhiều ứng viên (P1) và còn tư thế qua lần chặn muộn (P2). Xóa tư thế khi bị chặn. Nếu bộ gốc báo mơ hồ, hủy nối trừ khi ảnh vỏ vẫn khớp độc lập và hai điểm đỏ tương ứng một nút giữa, một điểm sát mép. Không gia hạn bằng ô nối. Đã thêm kiểm thử cho hai lỗi.

## 📤 Output / Kết quả
Chạy `python tools/run_live.py --source <video> --bbox <xywh> --image-size 192 --no-reid --device cpu --guard-upload` trong môi trường samurai. Ghi bbox sau UploadMotion.project, đếm ô khác rỗng và số lần đổi ẩn/hiện. Đối chiếu bản trước khi thêm tự chuyển trong cùng chế độ.

| Video | Trước | Sau | Đổi ẩn/hiện trước → sau |
|---|---:|---:|---:|
| 43 | 70/443 | 358/443 | 5 → 17 |
| 42 | 711/926 | 711/926 | 12 → 12 |

- 43 chuyển ở chỉ số 1. Không có ô từ 401 đến hết clip, kể cả khi vật đã ra ngoài. 42 kiểm lại toàn bộ với mask đã lưu sau chạy SAM 2, không đổi tọa độ nào. Đoạn 315–419 và 885–925 không có ô.
- Video so sánh cục bộ `Motion43-switch.mp4` trong cameraAi. Dữ liệu thử nghiệm để ngoài Git. Lint và 214 kiểm thử liên quan đạt. Chạy ./run test trong quá trình sửa đạt 3243, bỏ chọn 7, có 3 cảnh báo. Sau review đã chạy lại nhóm tests/test_motion*.py, tests/test_panel_backlit.py và tests/test_smooth_display.py, kiểm cả chuỗi hai khung mơ hồ liên tiếp. Phát lại 1369 khung với mask đã lưu sau bản sửa cuối khớp toàn bộ tọa độ đã xuất.

## 🐞 Vấn đề gặp phải & cách xử lý
- Chưa đạt mục tiêu giảm 50% số lần đổi trạng thái. Bản cũ tắt ô rất lâu nên số lần đổi thấp. Sau sửa còn 8 khoảng ngắt trước khi mất hẳn, dài nhất ở khung 326–346 sát mép trái. Vẫn có khung ô rộng hơn vật. Không suy diễn độ chính xác từ số ô hiện.
- Đo lại UploadMotion.project với cùng mask trên 43 khi có kiểm thử chạy đồng thời, p95 khoảng 33,5 → 38,3 ms. Chưa chứng minh đạt mục tiêu tăng dưới 2 ms, cần đo riêng khi máy rảnh.

## 📌 Việc cần làm tiếp (Next steps)
Kiểm tra trên webcam thật với hai điều khiển giống nhau, đặc biệt khi một chiếc chồng lên chiếc kia. Bổ sung nhãn theo khung để đo nhầm danh tính. Không hạ ngưỡng nhận diện chỉ để tăng số ô hiện.

## 📚 Tài liệu tham khảo
`src/motion_overlay.py`, `src/adaptive_panel.py`, `src/panel_backlit.py`, `tests/test_motion43.py`, `data/demo_motion_43.jsonl`.
