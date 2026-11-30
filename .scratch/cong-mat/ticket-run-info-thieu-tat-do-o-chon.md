# `run_info` thiếu `cong_mat_tat_do_o_chon` ⇒ "cổng bật + model OK + 0 bước ẩn" đọc y như "chưa gặp mặt"

- Nhãn: `needs-triage`
- Nguồn: review độc lập 30-11 vòng 5 (P3#5) — có trước bản sửa `f625c2b`

## Triệu chứng

Người dùng chọn ô **phủ khuôn mặt** ⇒ `CongMat.chon()` đặt `cho_phep_bam_mat = True` và cổng **tắt cho cả
phiên**. Ba nguồn đang lệch nhau:

- `status.json` (web) có `cong_mat_tat_do_o_chon` (`src/live_tracking.py:970-972`);
- `run_info` (CLI) **không** có khoá này (`tools/run_live.py:847-874`);
- kết quả: `cong_mat: true` + `cong_mat_hieu_luc: true` + `bam_mat_n: 0` — đúng ba giá trị mà AGENTS §6 cấm
  đọc thành "cổng bật, chưa gặp mặt".

## Cách sửa đề nghị

`InteractiveSummary.cong_mat_tat_do_o_chon: Optional[bool]` ← `CongMat.cho_phep_bam_mat` sau `chon()`;
`run_info` thêm khoá cùng tên, đi qua `_co_cong_nghi` như 5 cờ cổng khác. Test: ô chọn phủ mặt ⇒
`tắt_do_o_chon: true`, `bam_mat_n: 0` và `hieu_luc: true` cùng tồn tại.

## Vì sao chưa sửa ngay (30-11)

P3, không chặn merge; cần đi đủ 6 tầng (summary → args → run_info → test) như AGENTS §6 dặn.

## Trạng thái: ĐÃ XỬ LÝ (30-11-2026, commit `94f362d`)

- `InferenceWorker._tat_do_o_chon` (gán `True` ngay sau `self._cong_mat.chon(...)` trả `True`) + accessor
  `tat_do_o_chon()` (`None` = không có cổng) → `InteractiveSummary.cong_mat_tat_do_o_chon` →
  `run_info.cong_mat_tat_do_o_chon`, đi qua **cùng** guard `_co_cong_nghi` như 5 cờ cổng khác.
- Nghĩa là **sticky** ("ít nhất một lần"), đúng bằng `LiveStatus.cong_mat_tat_do_o_chon` của đường web
  (`src/live_tracking.py` đặt `True` một lần, không xoá) — hai artifact cùng tên **không** được nói hai
  chuyện. Chọn lại ô **không** phải mặt thì cổng chạy lại nhưng cờ vẫn `True`: phiên đó **đã từng** mất
  cổng, đúng thứ cần để giải thích `bam_mat_n`.
- Vẫn **không** cộng được `bam_mat_n + nghi_doi_tuong_n + chua_xac_minh_n`: `bam_mat` ép
  `chua_xac_minh = False` và `nghi_doi_tuong` vẫn VẼ ô nét đứt (AGENTS §6).
- Test: `tests/test_smooth_display.py::TestCongMatTuKhai::test_tat_do_o_chon_sticky_nhu_duong_web`
  (3 trạng thái + chọn lại ô khác), `::test_o_chon_phu_mat_thi_cong_tat_va_khai_ro` (end-to-end:
  `bam_mat_n == 0` **và** `tat_do_o_chon is True`), `tests/test_run_live_helpers.py::
  test_run_info_khai_cham_n_va_tat_do_o_chon` (headless ⇒ `None`, không phải `False`).
  **Diễn tập ĐỎ**: bỏ dòng `self._tat_do_o_chon = True` ⇒ **2** test đỏ.
