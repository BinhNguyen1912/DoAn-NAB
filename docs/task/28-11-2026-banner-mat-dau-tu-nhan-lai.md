# Ngày 28-11-2026 — Banner "mất dấu" nói đúng khả năng tự nhận lại (không re-ID)

## 🎯 Mục tiêu
- Người dùng chốt kịch bản buổi demo: thầy **đưa vật ra khỏi khung cho mất dấu rồi đưa vào lại** để
  kiểm tra "nhận diện được vật". Yêu cầu: hệ phải **tự** nhận lại, không có thao tác "chọn lại".
- Vì vậy phải trả lời bằng số: cấu hình đang dùng có tự nhận lại không; và sửa HUD nếu nó đang nói
  sai khả năng đó.

## 📥 Input
- Nhánh `feat/mask-gia-tu-o-nguoi-ve`, HEAD `be6e12f` (tag `demo-ok-27-11`, tag mới
  `truoc-cong-dien-tich-28-11`, branch `backup/truoc-cong-28-11` để lùi).
- Clip có GT cho đúng kịch bản: `data/clip_be2.mp4` + `docs/gt/vat_be_vaolai` (11 frame người tô;
  f258/f270/f300 = **vật đã cất đi**).
- Số cũ: `data/be2_nofreeze_masks/`, `data/be2_reid_masks/`, `docs/demo-ngay-mai.md` §"Bằng chứng
  tự nhận lại".

## 🔨 Công việc đã thực hiện
1. Đo lại trên code hôm nay (`--no-reid`, `image_size 192`, `mask_threshold -1.0`, 441 frame):
   `./.venv/bin/python tools/run_live.py --source data/clip_be2.mp4 --bbox '197,136,134,254'
   --max-frames 441 --image-size 192 --mask-threshold -1.0 --no-reid
   --dump-mask-frames '0,100,258,270,300,344,352,380,400,440'
   --dump-mask-dir .scratch/be2_kiem28_masks --metrics-csv .scratch/be2_kiem28_metrics.csv`
   → mIoU **0,8764 (n=7)**; vật vắng: mask **0 px suốt 82 bước** (bước 254→335, `score` −1,5 → −4,2,
   không bịa); vật về: bước 336 = 11 648 px, bước 337 = 47 034 px (**1–2 bước**), f344 (GT đầu tiên
   sau khi về) IoU **0,8051**.
   Artifact: `.scratch/be2_kiem28_{metrics.csv,run_info.json}` (git_rev `be6e12f`),
   `.scratch/be2_kiem28_masks/`.
2. Đo đối chứng có re-ID cùng clip, cùng ô chọn (`--reid --reid-cue object --reid-obj-ncc-min 0.40
   --reid-obj-threshold 0.75`): mIoU **0,7807**, và **bịa mask 6 000–21 000 px ngay trong khoảng
   vật vắng** (bước 265→334, `reacquired=1` liên tục), f344 chỉ 0,4827. Artifact:
   `.scratch/be2_reid28_{metrics.csv,run_info.json}`, `.scratch/be2_reid28_masks/`.
3. Sửa HUD cho khớp hành vi đã đo:
   - `src/visualizer.py` — `_LOST_KHONG_REID`: `"MẤT DẤU — bấm r chọn lại"` →
     `"MẤT DẤU — chờ vật vào lại khung"`; bản ASCII `MAT DAU - CHO VAT VAO LAI`; docstring
     `lost_banner_text` ghi lại số đo 28-11 và đính chính kết luận quá tay của bản 23-11.
   - `tests/test_visualizer.py` — đổi `test_khong_reid_thi_bao_bam_r` thành
     `test_khong_reid_thi_noi_viec_he_DANG_CHO` (khoá câu mới, cấm chữ "bấm r"), cập nhật bản ASCII.

## 📤 Output / Kết quả
- Trả lời được câu "có tự nhận lại không": **có**, ở cấu hình mặc định (`--no-reid`), nhận lại trong
  1–2 bước, không cần bấm phím; bật re-ID thì **tệ hơn** đúng trên kịch bản này.
- File thay đổi:
  - `src/visualizer.py` — câu banner mất dấu khi không re-ID + docstring kèm số đo.
  - `tests/test_visualizer.py` — 2 test khoá câu mới.
  - `docs/task/28-11-2026-banner-mat-dau-tu-nhan-lai.md` — log này.
- Test: `tests/test_visualizer.py` (73 ✓), `tests/test_smooth_display.py` +
  `tests/test_live_tracking.py` + `tests/test_interactive_loop.py` (221 ✓).

## 🐞 Vấn đề gặp phải & cách xử lý
- Thử làm "cổng diện tích" để chặn bám sang vùng to hơn (mặt/đầu): **bị số đo bác bỏ** — bật 1–2
  lần/phiên ở chỗ không phải bám sai và kẹt (không nhả). Cổng nhảy tâm có sẵn
  (`identity_guard.is_suspect_switch`) **0 lần bật** trong phiên bám mặt `demoip_1127-220109` vì
  camera lia mượt. Cả hai đã gỡ, repo không còn diff nào từ thử nghiệm đó.
- Lỗ hổng còn lại: khi vật vắng mà **đầu/mặt người vào đúng chỗ vật cũ** thì SAM 2 gán mask cho đầu
  và không quay lại vật (phiên `demoip_1127-220109`, bước 219–301). Muốn bịt phải có phép chấm
  ngoại hình (`NeoDanhTinh`/`cos`), hiện **bị khoá sau nhánh re-ID** (`src/smooth_display.py:301`)
  nên 0/1 224 dòng CSV của 6 phiên có `track_cos`.

## 📌 Việc cần làm tiếp (Next steps)
- [x] Bật đo `cos` ngoại hình ở đường `--no-reid` (log-only) — commit `5748f30` trên nhánh
      `fix/sua-nho-28-11`: `InferenceWorker` sở hữu `NeoDanhTinh` dùng chung hai đường, nhánh không
      re-ID chấm `cos_voi_neo` mỗi bước, xoá neo khi chọn vật mới. Không đổi mask/ô/hành vi.
      Test: `tests/test_smooth_display.py` + `tests/test_drift_samples.py` 98 ✓ (full suite chạy quá
      5 phút chưa xong nên KHÔNG kết luận gì về toàn bộ).
- [ ] Quay 1 phiên 30 s đúng kịch bản (bám cục trắng → đổi sang cục xanh; rồi một lần cho mặt vào
      chỗ vật) để lấy phân bố `cos` của ca bám nhầm vs ca đúng.
- [ ] Chỉ khi có phân bố đó mới thêm cổng ngoại hình; không thêm cổng hình học (đã đo là không tách được).
- [ ] **Cổng `score` (đo 28-11, phiên `223612`): CHƯA bật.** Bắt đúng ca trắng→xanh (ẩn 31/386 bước =
      8,0 %, bắt đầu bước 351 — đúng chỗ `score` âm liên tục) và 0 % ở `215448`/`220109`, nhưng nó
      **không tăng tỷ lệ bám đúng** (không đụng bộ nhớ model): trên `clip_be2` chỉ ẩn 2/441 bước ⇒
      mIoU vẫn 0,8764. Chỉ bật khi mục tiêu là "không chiếu cảnh bám nhầm", không phải "bám đúng hơn".

## 📚 Tài liệu tham khảo
- `docs/gt/vat_be_vaolai/` (11 frame GT người tô), `data/clip_be2.mp4`.
- `docs/demo-ngay-mai.md` §"Bằng chứng tự nhận lại" (số 23-11: lan truyền 0,8754 vs re-ID 0,8577).
- `docs/plan/24-11-2026-bam-bat-vat-bat-ky-duong-b.md` (bảng trạng thái đã đo).
- `data/reid_2clip_calib.json`, `data/reid_ca_sai_vao_mat_2026-11-20_calib.json` (ngưỡng NCC/cosine).
