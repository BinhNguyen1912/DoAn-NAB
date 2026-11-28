# 55: Cổng MẶT phía CLI — cột CSV `bam_mat` phải BA TRẠNG THÁI, và `run_info` phải có test

**What to build:** hai lỗ cùng lớp "0/None ≠ đã đo" ở **đường CLI** (đường web đã xong ở vòng 5,
xem `docs/task/28-11-2026-cong-mat.md` §"Vòng 5"):

1. `src/smooth_display.py:611` ghi `bam_mat = True if bam_buoc else None` ⇒ CSV **trống** cho cả
   "cổng TẮT/chưa đo" và "cổng bật nhưng bước này không ẩn". Sửa: khi `self._cong_mat is not None`
   ghi `0` (đo được 0), chỉ giữ `None` khi cổng tắt. `src/metrics_logger.py:314` là nơi đọc.
   Test: `FrameRecord(bam_mat=False)` ⇒ ô CSV là `"0"`, không phải rỗng.
2. `tools/run_live.py:765-772` (`cong_mat` ba trạng thái + `bam_mat_n = None` khi cổng tắt) **không
   có test nào** — đúng tầng đã chết 3 lần trong repo (`chua_xac_minh` ở `routes`, `bam_mat` ở
   `web/src`). Test: gọi `_write_run_info` với `--smooth` ± `--cong-mat` ⇒ `cong_mat` là
   `None`/`False`/`True`, `bam_mat_n` là `None` vs `0`.

**Vì sao không làm ngay trong vòng 5:** cả hai là P3 của review độc lập 28-11; sửa chúng kéo theo
`metrics_logger`/`run_live` (file nóng) và cần đọc lại artifact CSV cũ ⇒ tách ticket để PR không phình.
