# 53: `loi_shape` dùng chung cổng "không công bố" với `loi_mask` — một mask lệch chiều chặn cả lô 1 251

**What to build:** Trong `scripts/make_pseudo_masks.py`, cổng "không công bố số" đang gộp 4 bộ đếm
(`loi_mask`, `loi_doc_frame`, `loi_ghi`, và từ 27-11 là `loi_shape`): chỉ cần **một** mục lạ trong
**1 251** mục là artifact không công bố gì. Cùng thiết kế với `loi_ghi`/`loi_doc_frame` (có từ trước)
nên PR `feat/mask-gia-tu-o-nguoi-ve` giữ nguyên, tách ticket này.

Vấn đề: ca `loi_shape` (mask không phải `(H,W)` — `ndim != 2` hoặc `size == 0`) **đã** bị bỏ qua và
đếm đúng (không ghi PNG, có test `test_shape_la_bi_BO_va_DEM_khong_ghi_PNG`), tức dữ liệu **không** hỏng;
nhưng con số công bố của cả lô thì mất. Với 1 251 mục, một ca lạ hiếm làm mất toàn bộ số của lần chạy.

**Cấm** "sửa" bằng cách bỏ `loi_shape` khỏi cổng rồi công bố như không có gì — đúng bẫy AGENTS §6
("0/None ≠ đã đo"): số `so_mask`/`rong/nho/tran/cham_bien` sẽ được đọc như số của lô sạch.

Hướng cần quyết (chính là nội dung ticket):
1. Ngưỡng "bao nhiêu mục lỗi thì vẫn công bố" — và in tỉ lệ kèm số (`so_loi_shape`, `ti_le_loi`).
2. Cách **đánh dấu** lô thiếu (tên thư mục phụ, hay `trang_thai = "mot_phan"` trong artifact) để lần đọc
   sau không nhầm lô 1 250/1 251 với lô đủ.
3. Ghi mục lỗi ra file riêng (`loi_shape.jsonl`) để chẩn đoán **sau** khi lô chạy xong.

**Blocked by:** None (can start immediately)

**Status:** needs-triage

- [ ] Quyết định ngưỡng + cách đánh dấu lô thiếu (ghi vào ticket trước khi code)
- [ ] `loi_shape` không còn chặn **toàn bộ** số, nhưng artifact luôn nêu `so_loi_shape` + `ti_le_loi` các bộ đếm khác (test bắt hồi quy: 1 ca lỗi ⇒ số vẫn ra, kèm cờ)
- [ ] Mục lỗi ghi ra `loi_shape.jsonl` (append, có `buoc`/`duong_dan`/`ly_do`)
- [ ] `./run lint` + `tests/test_make_pseudo_masks.py` xanh
