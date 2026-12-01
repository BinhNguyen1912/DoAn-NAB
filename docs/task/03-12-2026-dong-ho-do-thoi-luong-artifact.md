# Ngày 03-12-2026 — Đóng nợ "đo thời lượng bằng `time.time()`" trong artifact verifier

## 🎯 Mục tiêu
- Đóng mục **"nợ đã biết"** mà chính log 02-12 phải ghi vào AGENTS §6: hai script verifier ghi
  `"giay": time.time() - t0` vào artifact ⇒ đồng hồ hệ thống nhảy (NTP sync, đổi giờ mùa, VM suspend)
  biến một lần chạy 1 phút thành hàng giờ, mà đó là số nằm trong `data/verifier_*_metrics.json`.
- Kiểm **toàn repo** xem còn chỗ nào cùng lỗi (đo thời lượng bằng đồng hồ KHÔNG đơn điệu), phân loại
  chỗ nào là nợ thật / chỗ nào hợp lệ, để luật trong AGENTS §6 không phải nói nửa vời.

## 📥 Input
- `AGENTS.md` §6, bullet "Ba mẫu số của FPS/độ trễ … (b) `src/tracker_engine.py` đo `elapsed_ms`/`pre_ms`
  bằng `time.time()`" — cuối bullet ghi rõ nợ: `scripts/build_verifier_dataset.py:350` +
  `scripts/train_verifier.py:241`.
- `src/tracker_engine.py` (bản đã sửa 02-12, dùng `perf_counter`) làm mẫu.
- `tests/test_tracker_engine.py::TestDongHoDoThoiGian` (đồng hồ giả nhảy 1 h/lần đọc) làm mẫu test.
- `scripts/bang_cau_hinh.py:61` — mẫu đã đúng: `began = time.perf_counter()` rồi `elapsed = ... - began`.

## 🔨 Công việc đã thực hiện
1. **Kiểm cả repo** (`grep -rn "time\.time()" --include=*.py src/ scripts/ tools/`): **46** chỗ gọi. Phân loại:
   - **timestamp / deadline / so với `st_mtime`** (`src/api/adapters/worker_source.py:338,361,362,395,396,406`)
     — `time.time()` ở đây là ĐÚNG (cần đồng hồ wall-clock), giữ nguyên.
   - **đo thời lượng ghi vào ARTIFACT**: chỉ **2** — `scripts/build_verifier_dataset.py:338+350`,
     `scripts/train_verifier.py:209+241` (`"giay"`). Đây là nợ thật ⇒ sửa.
   - **đo thời lượng nhưng chỉ `print` ra màn hình** (7 file CLI: `benchmark_sam2_realtime.py`,
     `probe_cam_fps.py`, `make_pseudo_masks.py`, `sweep_motion_memory.py`, `check_video_source.py`,
     `demo_tracker_frames.py`, `run_samurai_demo_cpu.py`) — không ghi artifact ⇒ **không sửa** (ngoài
     phạm vi, và đổi 14 chỗ không chạy được trong phiên này thì không kiểm chứng được), nhưng ghi vào
     AGENTS là "đừng trích số giây của các CLI đó như số đo đơn điệu".
2. **Sửa 2 script**: `t0 = time.perf_counter()` và `"giay": round(time.perf_counter() - t0, 1)`, kèm
   comment nêu lý do (đồng hồ nhảy ⇒ số vào artifact sai).
3. **Khoá bằng test HÀNH VI** (không grep source — bài học 26-11: "test grep chuỗi trong source ⇒ luôn
   xanh"): `tests/test_verifier_dataset.py::TestGiayDoBangDongHoDonDieu`, đồng hồ giả `time()` **và**
   `monotonic()` cùng nhảy 1 h mỗi lần đọc, chỉ `perf_counter()` là thật:
   - `test_dataset_giay_don_dieu`: dựng dataset bằng `fixture` sẵn có (2 phiên/6 mẫu, `build.git` được
     stub để không mất 9 s cho `git status` trên `/mnt/d`) rồi `build.main()` ⇒ đọc `giay` của artifact.
   - `test_train_giay_don_dieu`: `train.chay_mot_seed` với 4+2 mẫu tổng hợp (mẫu `_anh` không tồn tại
     ⇒ `nap_anh` trả ảnh 0, đúng như test sẵn có vẫn làm).
4. **Diễn tập đột biến** (`.scratch/dien_tap_dong_ho.sh`, backup trong repo `.scratch/bk/`, md5 kiểm lại):
   - D11 `build` `giay` → `time.time()` ⇒ `test_dataset_giay_don_dieu` **ĐỎ**.
   - D12 `train` `giay` → `time.time()` ⇒ `test_train_giay_don_dieu` **ĐỎ**.
   - D13 `build` `giay` → `monotonic()` ⇒ **ĐỎ** (đột biến mà test-grep không bắt được: `monotonic` cũng
     đơn điệu nhưng repo chốt `perf_counter`).
   - Khôi phục xong: md5 **trùng** bản gốc, chạy lại **XANH** (2/2).

## 📤 Output / Kết quả
- Hai artifact verifier sinh từ nay đo thời lượng bằng đồng hồ đơn điệu ⇒ `giay` không còn phụ thuộc
  đồng hồ hệ thống.
- Bảng phân loại 46 chỗ `time.time()` đã vào AGENTS §6 (nợ **đóng**, kèm 6 artifact cũ 26-11 phải
  đọc kèm cảnh báo).
- Test: 2 test mới xanh; 3/3 diễn tập đột biến ĐỎ; md5 khôi phục khớp.

File thay đổi:
- `scripts/build_verifier_dataset.py` — `t0`/`giay` dùng `perf_counter()` + comment lý do
- `scripts/train_verifier.py` — như trên
- `tests/test_verifier_dataset.py` — lớp `TestGiayDoBangDongHoDonDieu` (2 test hành vi, đồng hồ giả)
- `AGENTS.md` — §6: bỏ clause "nợ đã biết", thay bằng trạng thái đã đóng + bảng phân loại 46 chỗ

## 🐞 Vấn đề gặp phải & cách xử lý
- **Test đầu tiên tôi viết ĐỎ vì lý do khác** (`assert build.main() == 0` → `1`): `main()` cố ý trả **1**
  khi dataset rỗng ("0 phiên" là lỗi của chính nó), trong khi `giay` đã ghi trước đó. Không phải bug:
  đổi sang dùng `fixture` sẵn có (2 phiên/6 mẫu) cho đúng đường thật. Bài học: "test đỏ" phải đọc
  **dòng assert nào** đỏ, đừng sửa mù.
- **`python` trong Git Bash là alias Microsoft Store** ⇒ mọi lệnh đo phải chạy qua
  `wsl -e bash -lc "cd /mnt/d/DOAN-NAB && .venv/bin/python …"`. Ghi ở đây vì đã mất một lượt.
- **16 s cho `main()` với nhãn rỗng** hoá ra là **3 lần `git status`** trên `/mnt/d` (đúng số đã đo
  8,7–9,7 s/lần ở §6), không phải việc dựng dataset ⇒ trong test phải stub `build.git`.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] 7 CLI còn đo thời lượng bằng `time.time()` (chỉ `print`) — nếu sau này số của chúng được đưa vào
      báo cáo thì sửa; hiện đã ghi cảnh báo trong AGENTS §6.
- [ ] Sáu `data/verifier_*_metrics.json` (26-11) sinh trước bản sửa: muốn trích `giay` thì sinh lại.
- [ ] Nợ còn từ các phiên trước: `visualizer._latencies` không có mốc thời gian; chưa có test khoá
      **độ phủ** REGISTRY của `scripts/so_lieu_bao_cao.py`; nhánh `feat/nghi-tu-ve-do` **chưa push/PR**.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (bullet ba mẫu số FPS/độ trễ, mục (b) về `perf_counter`).
- Python docs — `time.perf_counter()` (đồng hồ đơn điệu, độ phân giải cao nhất) vs `time.time()`.
- Log `docs/task/02-12-2026-cot-ly-do-va-bac-cong-xac-minh-bang-neo.md` (nơi nợ này được ghi lại).
