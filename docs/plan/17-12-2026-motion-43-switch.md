# Plan 17-12-2026 — Motion 43 tự chuyển bộ bám

## 🎯 Câu hỏi cần quyết
Giữ Motion 42 làm nền, khi nào nên chuyển từ SAM 2 sang bộ đọc bàn phím nếu ô chọn quá tối?

## 🧭 Ba góc nhìn (vòng 1 — độc lập)
| Việc | Mục tiêu đo được | File | Nghiệm thu số | Giờ ước tính | Rủi ro |
|---|---|---|---|---|---|
| A Kiểm định danh tính | Giảm chớp trên 43 | motion_overlay.py | Hai ảnh mới, giảm ít nhất 50% lần bật/tắt | 3 | Nhận nhầm vật thay thế |
| B Giữ đường bám đang ổn | Bảo toàn 42 | adaptive_panel.py | ≤1 lần chuyển, ≤12 lần bật/tắt trên 42 | 3 | Chuyển quá trễ |
| C Hạn chế dò | Giảm chi phí CPU | adaptive_panel.py | Sau khởi động ≤5 lần dò/s, mục tiêu tăng p95 <2 ms | 2 | Bỏ lỡ lia nhanh |

## ⚔️ Tranh chấp (vòng 2 — phản biện chéo)
A và B lưu ý dò thưa ngay từ đầu dễ bỏ lỡ vật lúc lia. C cảnh báo khóa nhầm nếu chỉ kiểm một lần. Phải giữ mẫu gốc và kiểm lại trước khi chuyển.

## ✅ Quyết định
Chỉ dò thêm khi chưa có bộ chuyên biệt và ô chọn tối có đúng một bàn phím. Dò nhanh lúc đầu rồi giảm nhịp, cần hai ảnh mới khớp mẫu. Không đổi qua lại khi mất dấu, không sửa bộ nhớ SAM 2.

## 📌 Việc tách ra ticket
Kiểm tra thêm vật giống hệt nhau và đo tải khi mở webcam thật.

## 📚 Tham chiếu
Motion 42 tại 0073870, docs/plan/16-12-2026-motion-43.md, data/demo_motion_43.jsonl.
