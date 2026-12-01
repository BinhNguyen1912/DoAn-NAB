# Ticket — Provenance dataset `verifier`: artifact trỏ vào dataset không còn tồn tại

- **Nhãn:** `ready-for-agent`
- **Tạo:** 03-12-2026, phát hiện khi review độc lập vòng 12 kiểm ticket
  `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md`
- **Chặn:** không chặn số đã đăng ký (0,7596 / 0,5846 / 0,7391 — cả ba là kết quả chạy thật), nhưng chặn
  việc **tái lập** `verifier_baseline` bằng đúng lệnh ghi trong artifact.

## Triệu chứng (đo được, không phỏng đoán)

| # | Sự kiện | Bằng chứng |
|---|---|---|
| 1 | `data/verifier/manifest.jsonl` trên đĩa là bản chia **NGÀY** (val = 4 phiên / 2 ngày, **124 mẫu / 0 âm**) | đếm trực tiếp theo cột `split`; `('val',0) = 0` |
| 2 | Không artifact nào ghi lần build đã sinh manifest đó | `mtime` manifest = 26-11 **18:38**; 6 artifact có `do_luc` = 14:01:08 · 14:03:37 · 18:49:39 · 18:52:53 · 21:24:24 · 21:54:25 — **không có** 18:38; `grep -l "2026-11-26T18:3" data/*.json` = **rỗng** |
| 3 | `data/verifier_metrics.json` mô tả dataset **không còn ở đúng đường dẫn nó ghi** | artifact khai `manifest: data/verifier/manifest.jsonl`, `dau_van_tay: 65fdc00d`; vân tay của file tại đường đó **nay** = `f6a6839a17deb27f` |
| 4 | Cây ảnh trên đĩa thuộc lần build **chia-ngày ~15:00** | mọi `*.jpg` trong `data/verifier` có `mtime` 15:00–15:01 (`-newermt "2026-11-26 15:30"` = 0 file); `.dau_van_tay` = `f6a6839a17deb27f` = vân tay `chia=ngay` |
| 5 | `data/verifier_phien/` (dataset mà artifact `chiaphien` trỏ vào) **đã bị xoá** | không tồn tại trên đĩa |

## Vì sao đáng sửa

`verifier_baseline_metrics.json` có `lenh = scripts/train_verifier.py` **trần**; mặc định của
`train_verifier.py` đọc `data/verifier/manifest.jsonl` — mà file đó **nay** là bản chia NGÀY (val 0 mẫu âm) ⇒
`kiem_tra_so` sẽ **chặn** ("val không có mẫu ÂM") ⇒ **không tái lập được 0,7596 bằng chính lệnh ghi trong
artifact**. Số vẫn dùng được (đó là kết quả của một lần chạy thật, hai artifact khớp nhau tới từng bộ ba
`(n, âm, dương)` theo phiên), nhưng **provenance** thì không.

Đã kiểm là **tái lập được** (không cần làm lại):

- `chiaphien`: `dau_van_tay(0.15, 0.25, "phien")` = **`6aee56341fea22ea`** = đúng giá trị trong
  `data/verifier_phien_metrics.json`.
- `loao_ngay` / `loao_phien`: `khoa()` của `train_verifier.py` dùng `nhom_cua(phien, --nhom-theo)` nên **bỏ
  qua** cột `split`/`nhom` của manifest ⇒ chỉ cần đúng 3 230 dòng mẫu (artifact khớp `so_mau_tong 3230` và
  `nhom_bo_qua` khớp từng phiên).

## Việc phải làm

1. ✅ **XONG 03-12** — artifact cho dataset chia-ngày: `data/verifier_ngay_rebuild_metrics.json`
   (`--out data/verifier_ngay_rebuild --chia-theo ngay`, **không** ghi đè `data/verifier`). Số: `train 3106 /
   val 124`, `theo_split_va_nhan` **thiếu hẳn khoá `val/0`** ⇒ 0 mẫu âm (đúng là số, không phải suy luận).
   Con số này nay là **placeholder** trong dòng `REGISTRY` mới (`theo_split.val` = {{124}}, vân tay
   `f6a6839a17deb27f` lấy từ artifact).
2. ✅ **XONG 03-12** — `train_verifier.py` tự khai `dataset.manifest_sha256` + `so_dong_doc_duoc` +
   `split_nhom` + `dau_van_tay_tren_dia`, và `tham_so_hieu_luc` (tham số ĐÃ PHÂN GIẢI kể cả mặc định — đúng
   thứ `lenh` không có). Cả hai script dùng `src/provenance.la_code_ban` cho `git_dirty_code` và gọi
   `git status` **một lần**. 5/5 diễn tập đột biến ĐỎ.
3. ⬜ **CÒN** (tuỳ chọn) — commit file sha của manifest để clone sạch tự kiểm. Hiện artifact train đã mang
   sha nên việc này chỉ còn giá trị "kiểm được mà không cần chạy lại".
4. ✅ **XONG** — câu cảnh báo đã đổi sang placeholder sau khi (1) có artifact.
   **Tái lập `0,7596` đã kiểm bằng máy** (`git_rev 8ae46da`, `git_dirty_code=false`): build
   `--out data/verifier_phien_rebuild --chia-theo phien` → vân tay `6aee56341fea22ea` → train lại ra
   `val_auc [0,789, 0,6987, 0,7912]` **trùng khít**; artifact mới `data/verifier_chiaphien_rebuild_metrics.json`
   tự khai `manifest_sha256 = 9e9f1ee0…`.

**Triệu chứng #4 ĐÃ giải thích bằng SỐ:** vân tay của lần build chia-ngày hôm nay (`f6a6839a17deb27f`) trùng
đúng `.dau_van_tay` trong `data/verifier/` ⇒ cây ảnh trên đĩa chính là bản chia-ngày của lần build 26-11
18:38 không log. `dau_van_tay(0,15; 0,25; "phien")` = `6aee56341fea22ea` ⇒ hai cách chia phân biệt được
bằng vân tay.

## Không được làm

- Không sửa số trong `data/*.json` cho khớp.
- Không xoá `data/verifier` hiện tại để "dọn" — cây ảnh đó là bằng chứng của **hai** lần build không log.
- Không đăng ký con số của dataset chia-ngày khi chưa có artifact (đúng lý do ticket này tồn tại).
