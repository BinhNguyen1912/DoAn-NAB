# Ngày 12-12-2026 — Chọn ô đỏ và giảm bám nhầm trong video tải lên

## Mục tiêu
Giảm tình trạng vẽ ô lên vật khác khi mục tiêu ra khỏi khung.

## Input
Video tổng hợp 28 frame ở 256, bảy clip phase3 với mask đã lưu ở 192, 246 nhãn có vật và 120 nhãn vắng vật.

## Công việc đã thực hiện
Web vẽ ô đỏ, thả chuột gửi frame và bbox. Worker truyền --guard-upload. Visualizer vẽ ô chọn trên khung đầu. UploadIdentityGuard so sánh đặc trưng và độ sáng với mẫu ban đầu. Nếu mask bỏ qua phần lớn tâm ô, lấy vùng giữa ô làm mẫu. Điểm mô hình phải dương, cosine tối thiểu 0,55, chênh sáng tối đa 100. Sau mất dấu hoặc nhảy vị trí, đòi score trên 1 và cosine ít nhất 0,70 trong hai khung liên tiếp gần nhau. Lọc đầu ra trước khi ghi CSV và video. Bộ nhớ nội bộ của mô hình vẫn cập nhật.

## Output / Kết quả
- Cùng video tổng hợp, vật thay thế có ô 8/8 trước và 0/8 sau. Khi vật gốc trở về, 8/8 trước và 7/8 sau. Video gồm vật sáng vàng với chấm tối và vật thay thế màu xanh cùng vị trí, cùng kích thước.
- Phát lại bộ lọc từng ảnh độc lập trên mask cũ, bỏ điều kiện nhảy và xác nhận liên tiếp vì nhãn thưa. Vẽ sai khi vắng vật giảm 63/120 xuống 3/120. Mất thêm 34 mask trên 246 khung có vật, mIoU từ 0,7151 xuống 0,6663. Đây là dữ liệu đã xem khi chọn ngưỡng.
- 178 kiểm thử Python đạt, 1 test chậm bỏ qua. 129 kiểm thử web đạt. Chrome chạy toàn luồng thành công. Kiểm pixel MP4 thấy ô đỏ ở khung đầu, các khung còn lại của clip thử có mask.

## Vấn đề và cách xử lý
Mask khởi tạo của mẫu có thể là viền nền. Kiểm tra vùng tâm giúp bám đủ 5 khung mẫu. Vật giống màu, đổi góc hoặc đổi ánh sáng còn khó. Chưa đo độc lập trên clip thực tế mới của người dùng.

## Việc cần làm tiếp
Đối chiếu các đoạn bám nhầm trên clip thực tế ở 256 và đo riêng khả năng nhận lại sau che khuất.

## Tài liệu tham khảo
src/live_pipeline.py, src/appearance.py, src/visualizer.py, tests/test_upload_identity.py, scripts/e2e_web.js, .scratch/baseline-full và .scratch/phase3-vang/gt_shift.
