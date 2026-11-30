# Ticket: số của cổng MẶT có BA định nghĩa, và dây `summary → run_info` không có test

- Nhãn: `ready-for-agent`
- Nguồn: review độc lập `task` vòng 12 (30-11), P3-4 + P3-5
- Liên quan: `ticket-hieu-luc-null-hai-nghia`, `ticket-run-info-thieu-tat-do-o-chon`

## Triệu chứng

1. **Ba định nghĩa cho `tat_do_o_chon`** sau khi đã thống nhất một nghĩa:
   - `status.json` (web, `live_tracking`) — **sticky**, đặt `True` một lần.
   - `run_info` (CLI, `InferenceWorker.tat_do_o_chon()`) — **sticky**, đọc `self._tat_do_o_chon`.
   - `scripts/do_hieu_qua_cong_mat.py:287,321` — `bool(cong.cho_phep_bam_mat)` = giá trị **HIỆN TẠI**,
     bị `CongMat.reset()` xoá khi người dùng chọn lại ⇒ cùng tên, khác nghĩa, và artifact của script
     không ghi `cong_mat_cham_n` nên không đối chiếu được.
2. **Không có test khoá dây `summary → args._cong_mat_*`** (`tools/run_live.py`, chỗ gán
   `args._cong_mat_hieu_luc` / `_cham_n` / `_tat_do_o_chon` sau `run_smooth_display`). Diễn tập ĐỎ hiện
   tại chỉ phủ `_write_run_info`, tức **nửa sau** của đường. Đây đúng lớp lỗi 28-11: `bam_mat` sống đủ
   7 tầng rồi **chết ở `routes._live_status`** mà e2e (mock route) vẫn xanh.

## Cách sửa đề nghị

1. Script: đọc từ `InteractiveSummary` khi có (`summary.cong_mat_tat_do_o_chon`,
   `summary.cong_mat_cham_n`) và ghi cả hai vào artifact; chỉ fallback `bool(cong.cho_phep_bam_mat)` khi
   không có summary, kèm khoá tự khai `nguon_tat_do_o_chon = "summary" | "cho_phep_bam_mat"` để người
   đọc biết artifact thuộc định nghĩa nào. Đừng đổi số đã công bố mà không nêu khoá này.
2. Tách hàm thuần `_chep_cong_mat_tu_summary(args, summary)` (mẫu `_co_cho_run_interactive`, ticket #58)
   rồi test 3 khoá + ca `summary = None`; `_run_display` giữ phần I/O.
3. Nhân đây: `StampedResult.cham_cong` hiện **chưa vào CSV** (P3-8) ⇒ muốn tái lập
   `run_info.cong_mat_cham_n` offline thì thêm cột `cham_cong` vào `metrics_logger` (đổi `CSV_HEADER` thì
   nhớ test header + allowlist).

## Nghiệm thu

- `grep -rn "cho_phep_bam_mat" scripts/do_hieu_qua_cong_mat.py` chỉ còn trong nhánh fallback có khoá
  `nguon_tat_do_o_chon`; artifact mới có đủ `tat_do_o_chon` + `cham_n`.
- Có test gọi `_chep_cong_mat_tu_summary` với `InteractiveSummary` đủ 3 giá trị và với `summary = None`;
  **diễn tập ĐỎ**: xoá một dòng gán ⇒ 1 test đỏ.
- Không đổi số của artifact cũ; nếu buộc phải đổi thì ghi `ti_le_bu`/`nguon_*` như quy ước.
