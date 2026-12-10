# Ngày 10-12-2026 — Hạ cấp con số sai, đếm lại 200–400 px, thêm cột `ts_ms`

## 🎯 Mục tiêu
1. Sửa docs + event memory: bỏ con số tỉ lệ cũ, hạ cấp khẳng định "nghi không tô mask" →
   **không đo được bằng video ghi**;
   ghi rõ **`mask_area` ≠ pixel được vẽ**.
2. Thêm cột **`ts_ms` (monotonic)** vào CSV per-step, ghi **lúc bước VOS bắt đầu**, để ánh xạ bước→frame
   thành 1:1 (hiện phải đoán: ba phương pháp cho ba kết quả 0 / 16 / 12).

## 📥 Input
- Yêu cầu người dùng (nguyên văn 2 việc + 2 tiêu chí "Xong khi").
- `AGENTS.md` §6 (`mask_area` ≠ pixel), §9.1.
- Số liệu do tôi đo lại trên 127–128 file CSV trong `data/`.

## 🔨 Công việc đã thực hiện

### 1. Sửa tài liệu
- `docs/task/10-12-2026-chay-demoip-co-raw-va-kiem-mask-bang-pixel.md`: tiêu đề mục (a) đổi thành
  **"KHÔNG đo được trên bản ghi live; CODE thì không tô"**, thêm khối đính chính nêu rõ ánh xạ tỉ lệ bị
  DTW và phân loại nét ô bác, thêm dòng **`mask_area` ≠ pixel được vẽ**.
- `docs/task/10-12-2026-phien-152753-khong-raw-va-gioi-han-phep-do.md`: tiêu đề Việc 2 đổi thành số đo
  thật; thêm cảnh báo `mask_area ≠ pixel` ngay đầu Việc 1; cập nhật kết luận.
- Quét lại `docs/`: **không còn dạng tỉ lệ cũ** (chỉ còn trong `.venv`, không liên quan).
- `memory_write` ghi đè `@event.2026-12-10-nghi-mask-test-and-jump-recount`: claim đầu tiên là
  `mask_area` ≠ pixel, claim thứ hai là "không đo được trên bản ghi live".

### 2. Cột `ts_ms`
- `src/smooth_display.py`: thêm `_now_ms()` (dùng `time.perf_counter()*1000`, **không** `time.time()`);
  `StampedResult.started_at_ms`; đo mốc **ngay trước** `engine.start/process`.
- `src/metrics_logger.py`: `ts_ms` **đứng ngay sau `frame_idx`** trong `CSV_HEADER`; field
  `FrameRecord.ts_ms`; ô TRỐNG khi không khai (không ghi 0 — 0 là mốc hợp lệ).
- `src/live_pipeline.py`: `_record_from(..., ts_ms=None)`.
- `src/smooth_display.py` call-site: truyền `ts_ms=stamped.started_at_ms`.
- Test mới `tests/test_smooth_display.py::TestCotTsMs` (2 test): (a) cột tồn tại + tăng đơn điệu;
  (b) **đồng hồ giả nhảy 1 giờ mỗi lần đọc `time.time()`/`monotonic()` ⇒ `ts_ms` không đổi**
  (`perf_counter` tăng đều 10 ms).
- Cập nhật 4 test cũ khoá vị trí cột (`tests/test_metrics_logger.py`) — dịch chỉ số, **không** nới assert.

## 📤 Output / Kết quả

### Nghiệm thu việc 2 (đạt)
Chạy thật `./run demoip --max-frames 20` trên relay (`data/ts_probe_metrics.csv`):

```
cột ts_ms có trong header : True
20/20 dòng có ts_ms
tăng đơn điệu             : True   (kiểm bằng b > a cho mọi cặp)
khoảng cách (ms)          : min 96,9 · med 110,4 · max 311,1
ts trải dài               : 2 365 ms   >   Σ latency_ms = 2 102 ms
```

Dòng cuối là bằng chứng `ts_ms` là mốc **BẮT ĐẦU** bước (không phải thời gian model): phần dư 263 ms
chính là thời gian đọc frame + vẽ. 3 dòng đầu:

| frame_idx | ts_ms | latency_ms | mask_area | buoc_seq |
|---|---|---|---|---|
| 0 | 100955354,5 | 245,6 | 4 156 | 1 |
| 1 | 100955665,6 | 143,4 | 14 056 | 2 |
| 2 | 100955832,2 | 120,3 | 56 458 | 3 |

Ai đọc CSV giờ tra được frame: `frame = (ts_ms − ts_ms[0])/1000 × record_fps`.

### Nghiệm thu việc 1 (đạt phần docs)
Đã `grep` toàn bộ `docs/` tìm hai dạng tỉ lệ cũ → **rỗng** (kiểm bằng lệnh, không bằng mắt).

### ⚠️ Chỗ số liệu KHÔNG khớp yêu cầu — phải nói rõ
Yêu cầu đưa ra ba số: **5/5 liên tiếp ở `102725` · 86/104 toàn repo · 18 lọt**. Tôi **đo lại và
không ra được 86/104/18** bằng bất kỳ định nghĩa nào đã thử:

| Cách đếm | Tổng | Bắt | Lọt |
|---|---|---|---|
| 2 dòng liền nhau đều có mask, 200 ≤ d ≤ 400 (**127 file**) | **109** | **83** | **26** |
| như trên, chỉ file **đã commit** | 40 | 26 | 14 |
| đếm theo **chuỗi** (mỗi lần vượt 200 px = 1 lần) | 99 | 78 | 21 |
| nới trần: d ≥ 200 (không chặn trên) | 116 | 88 | 28 |
| `102725` | **5** | **4** | **1** (luật round-trip xoá, đúng thiết kế) |

⇒ Phần **khớp ý bạn**: `102725` = **5/5 cặp liên tiếp, 5/5 tình huống có lời giải** (4 bắt + 1 round-trip).
Phần **chưa khớp**: "86/104 · 18 lọt". Nếu 104/86/18 lấy từ một nguồn khác (artifact cũ, định nghĩa
khác, hoặc bản ghi chưa có trong `data/`), cần nói rõ nguồn — tôi **không chép số mình không tái lập được**
(ADR-0002). Số trong docs hiện là **109/83/26**, kèm bảng trên.

### Kiểm chứng
- `./run lint`: **0 lỗi ngoài `.scratch/`** (459 lỗi đều ở script nháp `.scratch/`).
- `pytest -m "not slow"`: **2 734 passed, 2 skipped, 7 deselected** (438,65 s) — 0 failed.
- 2 test mới của `ts_ms`: **xanh**; đã kiểm chúng **ĐỎ trước khi implement** (`_now_ms` chưa tồn tại;
  `ts_ms` không có trong header).

## 🐞 Vấn đề gặp phải & cách xử lý
- **4 test cũ đỏ** khi thêm cột ở đầu bảng (`rows[1][:4]`, `rows[2][:6]`…). Đây là **hợp đồng thật** của
  CSV nên sửa test cho khớp vị trí mới, **không** nới lỏng thành so tập con.
- **Không tái lập được 104/86/18** — đã thử 5 định nghĩa (bảng trên). Không chép số.
- `ts_ms` đặt **sau `frame_idx`** (không phải cuối bảng như các cột chẩn đoán trước): nó là khoá ánh xạ
  bước↔frame, phải nằm cùng nhóm định danh để script chấm không phải quét 30 cột. Đánh đổi: CSV cũ đọc
  bằng `DictReader` vẫn được, nhưng code nào đọc **theo chỉ số cột cứng** phải sửa (đã sửa 4 test).

## 📌 Việc cần làm tiếp (Next steps)
- [ ] Xác nhận nguồn của "86/104 · 18 lọt" — nếu có artifact, đưa đường dẫn để tôi dò lại đúng định nghĩa.
- [ ] Dùng `ts_ms` để **chấm lại dứt điểm** "mask có tô khi nghi": cần một phiên **có `_raw`**; lúc đó
      `frame = (ts_ms−ts0)/1000×fps` cho ánh xạ 1:1, không phải đoán.
- [ ] Trả lời câu cũ bằng `ts_ms`: mẫu hình "ô trôi ra mép khung" (đo 28/204 bước) có trùng với các bước
      `nghi` không.
- [ ] Ticket: `ts_ms` cho đường **web/headless** (hiện chỉ worker `--smooth` khai; web ghi `status.json`).

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (`mask_area` ≠ pixel; đồng hồ đơn điệu cho số đi vào artifact), §9.1, §9.4.
- `docs/task/10-12-2026-chay-demoip-co-raw-va-kiem-mask-bang-pixel.md`,
  `docs/task/10-12-2026-phien-152753-khong-raw-va-gioi-han-phep-do.md`.
- `src/metrics_logger.py` (`CSV_HEADER` — luật "cột mới ở cuối" có ghi ngoại lệ cho `ts_ms`).
- `tests/test_smooth_display.py::TestCotTsMs`.
