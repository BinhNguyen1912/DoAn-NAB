# Đo tỉ lệ ô bám phủ MẶT trên video HUD — mốc cho triệu chứng gốc

> Việc đêm 28-11 → rạng sáng 29-11. Tiếp ngay sau `28-11-2026-cong-mat.md` (đêm cùng ngày).

## 1. Mục tiêu

Người dùng báo: *"đưa vật ra khỏi khung thì nó tự focus vào mặt tôi"*. Cổng MẶT (`src/face_guard.CongMat`,
28-11) đã ẩn overlay khi ô phủ mặt, nhưng **chưa ai đo tần suất triệu chứng đó** trên phiên thật ⇒ không
biết nó chiếm 1 % hay 30 % thời gian, và không có mốc nào để nói cổng có ích hay chỉ che triệu chứng.

Mục tiêu: **con số baseline** (trước khi cổng MẶT chạy trên đa số phiên) + bằng chứng ảnh, để mọi tuyên
bố "cổng MẶT giúp" sau này có cái so.

## 2. Input

- 68 CSV `data/demoip_*_metrics.csv` (48 đã commit), 63 cặp có video HUD `_web.mp4` (640×480 @30 fps).
- Model mặt: `models/face/face_detection_yunet_2023mar.onnx` (YuNet, ngưỡng 0,6).
- Toạ độ ô trong CSV: **chỉ có** `center_x/center_y/bbox_w/bbox_h` (không có 4 mép) ⇒ phải dựng lại.
- Không nạp SAM: chỉ cv2 + YuNet ⇒ đo được **mọi** phiên đã quay, không phụ thuộc checkpoint.

## 3. Công việc đã thực hiện

1. `scripts/do_bam_sang_mat.py` (mới): dựng ô từ tâm + kích thước, dò mặt trên chính frame HUD tại thời
   điểm của bước VOS, chấm `ti_le_phu = diện tích(ô ∩ mặt) / diện tích(MẶT)`.
   - Ánh xạ bước→giây **cộng dồn `latency_ms`** rồi **nhân hệ số bù** `thời lượng video / tổng latency`
     (`ti_le_bu`, AGENTS §6). `ti_le_bu` ngoài [0,3 · 3,0] ⇒ **không cộng vào tổng** (CSV/video lệch phiên).
   - Tách **"chọn mặt"** (ô ĐẦU đã phủ mặt — hợp lệ) khỏi **"trôi sang mặt"**: số trích là `chon_vat`,
     đã bỏ mẫu đầu mỗi phiên.
2. `tests/test_do_bam_sang_mat.py` (mới, **40 test**): khoá 5 phép tính (hệ số bù, cộng dồn, tỉ lệ phủ
   chia theo diện tích MẶT, dựng ô từ tâm, chọn mẫu rải đều) + `_doc_buoc` (ô rỗng **vẫn giữ** chỗ trong
   chuỗi thời gian) + đọc cờ `nghi_doi_tuong`.
3. Chạy pool, lấy phiên tệ nhất, **kiểm bằng ẢNH** (`data/tmp_bam_mat/anh.py`, ảnh cục bộ — gitignored).

## 4. Output / Kết quả

Artifact: `data/do_bam_sang_mat_2026-11-28_metrics.json` — `git_rev 2747538`, `git_dirty_code false`,
`loadavg_1m 1.38`, `nguon_loc git-ls-files`, `so_csv_bi_loc 20`, `nguong_phu 0.5`, `mat_score 0.6`.

| pool | phiên đo được | mẫu | ô phủ mặt | trong đó mask vẫn vẽ |
|---|---|---|---|---|
| **chỉ CSV đã commit** (artifact công bố) | **27/48** | 820 | **32 = 3,90 %** | 19 = 2,32 % |
| toàn máy (thêm 20 CSV CHƯA commit) | 43/68 | 1 385 | **127 = 9,17 %** | 104 = 7,51 % |

Tách theo bước đầu: **0 phiên "chọn mặt"**, 27 phiên "chọn vật" ⇒ **32/793 = 4,04 %** mẫu trôi sang mặt
(toàn máy: 119/1 306 = 9,11 %). Phiên tệ nhất: `demoip_1127-220002` **21/40 = 52,5 %** (45 % khi mask vẫn
vẽ), `1128-081201` 33,3 %, `1127-220109` 28,9 %.

**Bằng chứng ảnh (tự kiểm, không tin số suông)** — `demoip_1127-220002`, vật người dùng chọn là **điện
thoại**:
- bước 25 (`f87`): ô xanh **đã phình sang mặt** (mặt 0,91 nằm trong ô) trong khi quỹ đạo + mask vẫn ở
  điện thoại ⇒ trôi bắt đầu rất sớm;
- bước 144 (`f457`): ô **nằm trọn trên mặt người**, điện thoại ở tay kia, HUD ghi "CHUA XAC MINH".

Số phiên bị loại (nêu đủ, không giấu): 21 phiên "không bước nào có ô hợp lệ" (CSV cũ thiếu cột), 5
"không có video HUD cùng tên", 1 video hỏng (`moov atom not found`), 2 phiên `ti_le_bu` 5,58 / 4,25 ⇒
CSV và video lệch phiên.

## 5. Vấn đề & cách xử lý

- **Đo bằng "ô phủ mặt" KHÔNG phải "bám sai"**: người dùng có thể cố ý chọn mặt. Xử lý: dùng chính bước
  đầu làm mốc ⇒ tách `so_phien_chon_mat` khỏi `chon_vat`. Kết quả: 0 phiên chọn mặt trong pool này.
- **Chia theo diện tích ô là sai**: ô bám vật nhỏ nằm trên má sẽ được gọi là "bám vào mặt". Test khoá
  đúng điều này (`test_chia_theo_dien_tich_MAT_khong_theo_dien_tich_o`).
- **`co_mask` KHÔNG phải "cổng MẶT không chạy"**: `mask_area` trong CSV là diện tích **model trả**, không
  phải thứ được VẼ; và không CSV nào có cột `bam_mat` (0/93 file). Nên `phu_mat_co_mask` chỉ nghĩa
  *"ô phủ mặt trong khi model vẫn trả mask và không ở trạng thái nghi"* — **proxy**, không phải hiệu quả
  của cổng. Muốn đo hiệu quả cổng phải có cột `bam_mat` per-step (chưa có).
- **Artifact công bố chỉ dùng CSV đã commit**: 20 CSV phiên còn lại nằm trong `data/` (chưa commit) ⇒
  clone sạch không tái lập được; đã ghi `so_csv_bi_loc = 20` và nêu **cả hai** cột số.

## 6. Next steps

- [ ] Thêm cột `bam_mat` per-step vào CSV metrics ⇒ mới đo được **hiệu quả** của cổng MẶT (hiện chỉ đo
      được triệu chứng). Đây là điều kiện để trả lời "cổng có ích hay chỉ che".
- [ ] Đo lại trên các phiên **sau** 28-11 (có `--cong-mat`) để có cặp trước/sau — hiện chưa đủ phiên.
- [ ] Chữa GỐC (ô phình từ vật sang mặt khi hai thứ ở cạnh nhau): cần mô hình chuyển động (Kalman/LK)
      hoặc kiểm "ô phình > 2× ô ban đầu thì chặn" — việc > 4 h ⇒ **plan 3 ý kiến**, hiện **bị chặn**:
      `pi -p` trả `402 billing_api_budget_exhausted` (không chạy được agent con).
- [ ] Review độc lập cho script mới: **chưa chạy được** cùng lý do (402) ⇒ nhánh chưa merge-ready.

## 7. Tài liệu tham khảo

- `docs/task/28-11-2026-cong-mat.md` — cổng MẶT (`CongMat`) + chi phí `yunet_ms`.
- AGENTS §6: ánh xạ bước→giây phải cộng dồn + nhân `ti_le_bu`; "0/None ≠ đã đo".
- `docs/task/13-11-2026-colab-t4-lan-2-so-gpu-nhung-bbox-sai.md` — bài học "kiểm ô chọn bằng ẢNH".
