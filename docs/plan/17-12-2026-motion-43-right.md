# Plan 17-12-2026 — Motion 43 ngang sát mép phải

## 🎯 Câu hỏi cần quyết
Giữ ô khi LCD khuất nhưng bàn phím còn hiện rõ bằng cách nào?

## 🧭 Ba góc nhìn (vòng 1 — độc lập)
| Việc | Mục tiêu | File | Nghiệm thu | Giờ | Rủi ro |
|---|---|---|---|---|---|
| A Xác minh hai cột | Giảm chớp | panel_edge.py | 43 giảm 30%, 42 không tăng | 1 | phím thiếu |
| B Hình học | Không suy chiều dài theo phần còn lại | adaptive_panel.py | nhận lại ≤0,3 s | 2 | LCD khuất |
| C Dò cục bộ | Giới hạn tải | adaptive_panel.py | p95 thêm <2 ms | 2 | hụt khi lia |

## ⚔️ Tranh chấp (vòng 2 — phản biện chéo)
A lo giữ ô sẽ ôm nền, B lo mẫu bị cắt, C lo dò rộng gây chậm. Thống nhất bám theo góc, kiểm phím, cắt ô trong hình.

## ✅ Quyết định
So chi tiết hai cột đã xác nhận, không thay mẫu gốc, chỉ nối trong khoảng ngắn. Bác dự đoán thuần vì không kiểm chứng được danh tính. Yêu cầu giữ 401–407, không vẽ sau khi vật rời hình, số lần đổi trạng thái không tăng.

## 📌 Việc tách ra ticket
Thử thêm cảnh nhiều điều khiển và webcam thật.

## 📚 Tham chiếu
17-12-2026-motion-43-edge.md, video 42 và 43.
