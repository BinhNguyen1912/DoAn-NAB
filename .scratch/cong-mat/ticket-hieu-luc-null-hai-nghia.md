# `cong_mat_hieu_luc = None` vẫn có HAI nghĩa

- Nhãn: `needs-triage`
- Nguồn: review độc lập 30-11 vòng 4 (P3#6)

## Triệu chứng

`CongMat.hieu_luc` = `None` **trước** lần `detect()` đầu tiên (`src/face_guard.py:189-191`), còn
`InferenceWorker.hieu_luc()` trả `None` khi **cổng không bật** (`_cong_mat is None`). Hai chuyện khác nhau,
một giá trị:

- `run_info: cong_mat = false` + `cong_mat_hieu_luc = null` ⇒ cổng không bật (đúng);
- `run_info: cong_mat = true`  + `cong_mat_hieu_luc = null` ⇒ cổng BẬT nhưng **chưa dò lần nào**
  (thoát trước khi chọn ô) — đọc y như "cổng không bật".

Đo (review): `CongMat().hieu_luc is None` trước `detect()`.

## Cách sửa đề nghị

Thêm `cong_mat_cham_n` = số bước cổng đã chấm (`StampedResult.cham_cong`), ghi vào `InteractiveSummary` +
`run_info`. `null` + `cham_n = 0` ⇒ chưa dò; `null` + `cham_n > 0` ⇒ không thể (đã dò thì `hieu_luc` khác
`None`). Cần đi đủ 6 tầng như AGENTS §6 dặn (summary → args → run_info → test).

## Vì sao chưa sửa ngay (30-11)

P3, không chặn merge; đã ghi vào `Next steps` của log `docs/task/30-11-2026-chot-so-cong-mat-theo-dung-buoc.md`.

## Trạng thái: ĐÃ XỬ LÝ (30-11-2026, commit `94f362d`)

- `StampedResult.cham_cong` (chốt lúc publish, cùng khoá với `bam_mat`/`gan_day`/`reid`) →
  `InteractiveSummary.cong_mat_cham_n` → `run_info.cong_mat_cham_n`. Đếm trong **vòng hiển thị** (nơi
  phát số), không đếm trong worker.
- **ĐÍNH CHÍNH câu "`null` + `cham_n > 0` ⇒ không thể" ở trên: SAI.** `CongMat.kiem()` trả sớm **trước**
  khi gọi `BoDoMat.detect()` khi `cho_phep_bam_mat`/`bbox is None`, khi ô suy biến, hoặc khi mask rỗng —
  nên `hieu_luc` vẫn `None` **dù cổng đã được hỏi**. Thành ra **ba** trạng thái, không phải hai:

| `cong_mat` | `cham_n` | `hieu_luc` | nghĩa |
|---|---|---|---|
| `null`/`false` | `null` | `null` | cổng **không bật** (headless, hoặc `--no-cong-mat`) |
| `true` | **0** | `null` | bật nhưng phiên thoát **trước khi chọn ô** ⇒ chưa hỏi lần nào |
| `true` | **> 0** | `null` | cổng **sống**, nhưng chưa bước nào dò tới YuNet (mask rỗng / ô suy biến) |
| `true` | `> 0` | `true`/`false` | đã dò; `false` = thiếu/hỏng `models/face/*.onnx` ⇒ cổng **CÂM** |

> ⚠ Dòng 3 (`cham_n > 0` + `hieu_luc = null`) **chỉ xảy ra** khi `_can_chon_cong = False`, tức
> `reanchor` là hành động ĐẦU (không có `chon()`), hoặc khi bước đầu không có mask / ô suy biến. Trong
> phiên bình thường người dùng kéo ô ⇒ `start` ⇒ `chon()` — mà `chon()` **gọi** `detect()` — nên
> `hieu_luc` khác `None` ngay bước đầu (review vòng 12, P3#6, chạy thật `CongMat` với detector giả).
> Đừng trích dòng đó như "ca đã gặp"; giá trị thực dụng của `cham_n` là **`0` vs `> 0`**.

- `cham_n` = **số bước ĐÃ PHÁT mà cổng được HỎI** (cận dưới của số lần `kiem()`), KHÔNG phải "số bước
dò được mặt" ⇒ **cấm** dùng nó làm mẫu số
  recall hay "tỉ lệ cổng hoạt động".
- Test: `tests/test_smooth_display.py::TestCongMatTuKhai::test_cong_duoc_hoi_thi_cham_n_bang_so_buoc`,
  `TestCongMatChotTheoBuoc::test_cham_cong_theo_buoc` (kèm invariant `cham_cong == bool(gan_day)`),
  `tests/test_run_live_helpers.py::test_run_info_khai_cham_n_va_tat_do_o_chon`. **Diễn tập ĐỎ**:
  `cham_cong=False` lúc publish ⇒ **2** test đỏ; bỏ guard `_co_cong_nghi` ⇒ **1** test đỏ.
- Log: `docs/task/30-11-2026-chot-so-cong-mat-theo-dung-buoc.md` (mục bổ sung cuối phiên).
