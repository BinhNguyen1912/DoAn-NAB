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
1. **Kiểm cả repo** (`git grep -n "time\.time()" 43e0e4b -- src scripts tools`): **46 dòng**, nhưng chỉ
   **44 lời gọi** — 1 dòng là comment (`src/tracker_engine.py:349`), 1 dòng là chuỗi cảnh báo
   (`scripts/gop_chi_phi_bi_vu.py:162`). Phân loại:
   - **timestamp / deadline / so với `st_mtime`** — **6** ở `src/api/adapters/worker_source.py`
     (`:338` ts của `confirm.json`, `:361-362` + `:395-396` hai vòng deadline, `:406`
     `time.time() - st_mtime` **phải** wall-clock) **+ 11** deadline loop của script đo
     (`measure_live_relay.py` 6, `measure_watchdog.py` 4, `run_live.py:83` `updated_at`) — ĐÚNG, giữ.
   - **đo thời lượng ghi vào ARTIFACT**: chỉ **4 lời gọi / 2 file** —
     `scripts/build_verifier_dataset.py` (`t0` + `giay`), `scripts/train_verifier.py` (`t0` + `giay`).
     Đây là nợ thật ⇒ sửa.
   - **đo thời lượng nhưng chỉ `print` ra màn hình**: **23** lời gọi trong 7 file CLI
     (`benchmark_sam2_realtime.py` 9 — **có** track, `git grep -c 43e0e4b -- …` ra đúng `9`; lần đầu tôi
     bỏ sót vì **đọc danh sách grep bằng mắt mà không kiểm phép cộng**, xem mục 🐞;
     `probe_cam_fps.py` 3, `run_samurai_demo_cpu.py` 3, `make_pseudo_masks.py` 2, `sweep_motion_memory.py` 2,
     `check_video_source.py` 2, `demo_tracker_frames.py` 2) — không ghi artifact ⇒ **không sửa** (đổi 23
     chỗ mà không chạy kiểm chứng được trong phiên này là sửa mù), nhưng ghi vào AGENTS là "đừng trích số
     giây của các CLI đó như số đo đơn điệu". Phép cộng: **4 + 6 + 11 + 23 = 44**.
2. **Sửa 2 script**: `t0 = time.perf_counter()` và `giay = round(time.perf_counter() - t0, 1)` (build) /
   `"giay": round(time.perf_counter() - t0, 1)` (train), kèm comment nêu lý do (đồng hồ nhảy ⇒ số vào
   artifact sai). Hai chỉnh thêm từ review vòng 10: (a) mốc `t0` dời xuống **sát `dung_dataset()`** để
   `giay` không gồm ~17 s `git status`; (b) khoá `giay` đặt **SAU `**kq`** để nếu `dung_dataset()` sau này
   trả `giay` thì phép đo ở đây thắng, không bị ghi đè im lặng.
3. **Khoá bằng test HÀNH VI** (không grep source — bài học 26-11: "test grep chuỗi trong source ⇒ luôn
   xanh"): `tests/test_verifier_dataset.py::TestGiayDoBangDongHoDonDieu`, đồng hồ giả `time()` **và**
   `monotonic()` cùng nhảy 1 h mỗi lần đọc, chỉ `perf_counter()` là thật, **và đếm số lần đọc từng đồng hồ**:
   - `test_dataset_giay_don_dieu`: dựng dataset bằng `fixture` sẵn có (2 phiên/6 mẫu, `build.git` được
     stub để không mất 9 s cho `git status` trên `/mnt/d`) rồi `build.main()` ⇒ đọc `giay` của artifact.
   - `test_train_giay_don_dieu`: `train.chay_mot_seed` với 4+2 mẫu tổng hợp (mẫu `_anh` không tồn tại
     ⇒ `nap_anh` trả ảnh 0, đúng như test sẵn có vẫn làm).
   - Assert **hai đầu**: `0 <= giay < 60` (một chiều `giay < 60` để lọt đột biến nửa vời — xem mục 🐞),
     `so_lan_perf >= 2`, `so_lan_time == 0`, `so_lan_monotonic == 0`.
   - Tốc độ: `test_train_giay_don_dieu` từng tốn **21,7 s** (cProfile: `torch.optim.Adam.__init__` kéo
     lazy import `torch._dynamo` = **10 s**, cộng bootstrap AUC) ⇒ stub `Adam` + `auc_theo_cum` +
     `auc_tung_phien`: còn **0,39 s**.
4. **Diễn tập đột biến** (`.scratch/dien_tap_dong_ho.sh`, backup trong repo `.scratch/bk/`, cuối script
   `diff -q` với backup):
   - D11 `build` `giay` → `time.time()` ⇒ `test_dataset_giay_don_dieu` **ĐỎ**.
   - D12 `train` `giay` → `time.time()` ⇒ `test_train_giay_don_dieu` **ĐỎ**.
   - D13 `build` `giay` → `monotonic()` ⇒ **ĐỎ** (đột biến mà test-grep không bắt được: `monotonic` cũng
     đơn điệu nhưng repo chốt `perf_counter`).
   - **D14/D15** (thêm sau review vòng 10, P1): CHỈ đổi `t0 = perf_counter()` → `time.time()`, giữ `giay`
     bằng `perf_counter` ⇒ **ĐỎ cả hai** (bản cũ **XANH** ở đúng hai ca này vì `giay` ÂM mà assert chỉ
     kiểm `giay < 60`).
   - Khôi phục xong: `diff -q` với bản backup **khớp**, chạy lại **XANH**.

## 📤 Output / Kết quả
- Hai artifact verifier sinh từ nay đo thời lượng bằng đồng hồ đơn điệu ⇒ `giay` không còn phụ thuộc
  đồng hồ hệ thống.
- Bảng phân loại 44 lời gọi `time.time()` đã vào AGENTS §6 (nợ **đóng**, kèm 6 artifact cũ 26-11 phải
  đọc kèm cảnh báo).
- Test: 2 test mới xanh; **5/5** diễn tập đột biến ĐỎ (D11–D15, gồm 2 ca "chỉ đổi `t0`" ⇒ `giay` ÂM) +
  ca hard-code `giay = 0.0` cũng ĐỎ; khôi phục `diff -q` khớp.
- **Cổng (03-12, WSL `.venv`)**: `ruff check .` = `All checks passed!`;
  `pytest tests/test_verifier_dataset.py` = **35 passed**, test chậm nhất cả file **2,16 s**
  (`TestArtifact`), riêng test mới **0,13–0,39 s**; làn nhanh **4/4 lô RC=0** trên `bdea915`.

File thay đổi:
- `scripts/build_verifier_dataset.py` — `t0`/`giay` dùng `perf_counter()` + comment lý do
- `scripts/train_verifier.py` — như trên
- `tests/test_verifier_dataset.py` — lớp `TestGiayDoBangDongHoDonDieu` (2 test hành vi, đồng hồ giả)
- `AGENTS.md` — §6: bỏ clause "nợ đã biết", thay bằng trạng thái đã đóng + phân loại **44 lời gọi**
  (phép cộng 4 + 6 + 11 + 23) + cảnh báo 4/6 artifact verifier có `giay` sinh trước bản sửa

## 🐞 Vấn đề gặp phải & cách xử lý
- **Test đầu tiên tôi viết ĐỎ vì lý do khác** (`assert build.main() == 0` → `1`): `main()` cố ý trả **1**
  khi dataset rỗng ("0 phiên" là lỗi của chính nó), trong khi `giay` đã ghi trước đó. Không phải bug:
  đổi sang dùng `fixture` sẵn có (2 phiên/6 mẫu) cho đúng đường thật. Bài học: "test đỏ" phải đọc
  **dòng assert nào** đỏ, đừng sửa mù.
- **`python` trong Git Bash là alias Microsoft Store** ⇒ mọi lệnh đo phải chạy qua
  `wsl -e bash -lc "cd /mnt/d/DOAN-NAB && .venv/bin/python …"`. Ghi ở đây vì đã mất một lượt.
- **`giay` của `build_verifier_dataset` từng GỒM cả 3 lệnh `git`** (2 `status` + 1 `rev-parse`): `t0` nằm
  trước chúng, mà mỗi `git status` trên `/mnt/d` đo được **8,7–9,7 s** (AGENTS §6) hôm đó — nên `giay`
  là "dựng dataset + git", không phải thời gian dựng dataset. Một lần chạy nhãn rỗng để lại `giay`
  trong artifact; **con số đó không tái lập được hôm nay** (đo lại cuối 03-12: `git status` **1,50 +
  1,54 s**, `rev-parse` 0,07 s ⇒ `giay` nhãn rỗng **1,7 s**), nên đừng trích nó như số đo cố định — chỉ
  nêu **cơ chế**. Đã sửa: `t0` dời xuống **sát `dung_dataset()`** ⇒ `giay` đúng là thời gian dựng
  dataset (đo lại: **0,0 s** với nhãn rỗng).
- **"46 chỗ gọi" của bản nháp là SAI đơn vị**: đó là số **DÒNG** khớp của `grep`, trong đó 1 dòng là
  comment và 1 dòng là chuỗi cảnh báo ⇒ thực chất **44 lời gọi** (sau bản sửa còn **40**). Cùng họ với
  bài học "0/None ≠ đã đo": **đại lượng phải được đếm đúng thứ nó là**. Khi đếm bằng grep, ghi kèm
  **lệnh + rev** để người sau đếm lại ra cùng số.
- **Bảng phân loại đầu tiên thiếu 11/44 lời gọi (25 %) — vì đọc danh sách grep BẰNG MẮT, không kiểm phép
  cộng.** Review vòng 10 kiểm bằng AST và bắt đúng: `measure_live_relay.py` 6, `measure_watchdog.py` 4,
  `run_live.py` 1 hoàn toàn không có trong bảng, dù cả 3 file **đều tracked** (bản nháp của tôi viết sai
  lý do "file chưa track" — review vòng 11 bắt tiếp). Bài học: đếm bằng script rồi **cộng lại cho bằng
  tổng** (`4 + 6 + 11 + 23 = 44`), đừng tin mắt.

## 🔍 Review độc lập (vòng 10)

Reviewer độc lập (chỉ đọc) tự chạy lại cổng + tự đếm bằng AST. Kết quả: **0 P0**, **2 P1**, **4 P2**,
**5 P3** — và **P1 đầu tiên là lỗ THẬT của test tôi vừa viết**:

- **P1 — assert MỘT CHIỀU để lọt đột biến nửa vời.** `giay < 60` chỉ bắt "đồng hồ nhảy LÊN". Đột biến chỉ
  đổi `t0 = time.time()` (giữ `giay` = `perf_counter - t0`) cho `giay` **ÂM** (≈ −988 748) ⇒ vẫn `< 60` ⇒
  **XANH**. Reviewer tự mô phỏng đúng phép đo để chứng minh, và chỉ ra `.scratch/dien_tap_dong_ho.sh` chỉ
  `sed` dòng `giay` nên **không lần nào** chạm dòng `t0` ⇒ diễn tập của tôi không phủ ca đó.
  **Đã sửa:** assert hai đầu (`0 <= giay < 60`) + **đếm lời gọi** trên đồng hồ giả
  (`so_lan_perf >= 2`, `so_lan_time == 0`, `so_lan_monotonic == 0`) + thêm **D14/D15** (`sed` đúng dòng
  `t0`) ⇒ cả 5 diễn tập **ĐỎ**, `diff -q` với backup sạch.
- **P1 — con số trong tài liệu đã commit sai đơn vị** ("46 chỗ gọi" = số DÒNG grep). Sửa thành "46 dòng /
  44 lời gọi / còn 40" — nhưng bản sửa **chưa commit** ở thời điểm review, nên reviewer nói đúng: tại
  commit `1fed1b6` câu sai vẫn là bản được ghi. Đã commit kèm đính chính này.
- **P2/P3 đã sửa:** bảng phân loại thiếu **11/44** lời gọi (`measure_live_relay.py` 6,
  `measure_watchdog.py` 4, `run_live.py` 1 — reviewer kiểm là deadline/timestamp ĐÚNG); "5 file khớp glob"
  vs 6 file và **chỉ 4 có `giay`**; "đổi 14 chỗ" → **23**; "17,6 s đo bằng probe" (probe **không** bấm giờ —
  đó là `giay` của artifact) và "3 lần `git status`" → **2 `git status` + 1 `rev-parse`**; cảnh báo CẤM-TRÍCH
  nằm ngoài bảng `docs/so-lieu-bao-cao.md` (nay: hạ xuống "số tham khảo" + ticket đăng ký REGISTRY);
  `giay` gồm cả ~17 s git (đã dời mốc); `giay` đặt trước `**kq` (đã đảo); test chậm nhất làn nhanh 21,7 s
  (đã còn 0,39 s); script diễn tập kiểm md5 "bằng mắt" (đã `diff -q`).
- **Phát hiện mới khi kiểm dòng "6 artifact verifier":** `verifier_baseline` (chia theo NGÀY) và
  `verifier_chiaphien` (chia theo PHIÊN) ra `val_auc` **y hệt** ⇒ ticket, chưa đăng ký số vào báo cáo.

## 🔍 Review độc lập (vòng 11 — kiểm bản sửa)

Reviewer thứ hai (chỉ đọc) kiểm chính bản sửa của vòng 10, tự chạy lại cổng + **tự đếm bằng AST** (không
tin `grep`) + tự thêm 2 đột biến ngoài script. Kết luận: **vòng 10 đã đóng** — **0 P0, 0 P1**; P1 vòng 10
(lỗ assert một chiều) đóng thật, 7/7 đột biến ĐỎ; mọi con số (`46/44/40`, `4+6+11+23`, 6 file/4 có
`giay`, 2 `status` + 1 `rev-parse`) **đếm lại ra đúng**. Còn **2 P2 tài liệu + 8 P3**, đã sửa hết:

- **P2 (sai sự thật)**: tôi viết "`benchmark_sam2_realtime.py` **chưa track** nên `git grep <rev>` không
  thấy". Reviewer đo: file **có** track (`git ls-files --error-unmatch` rc=0) và `git grep -c 43e0e4b` ra
  đúng `9`. Lý do thật là **đọc danh sách bằng mắt, không kiểm phép cộng** ⇒ đã sửa cả 2 chỗ.
- **P2 (số không tái lập)**: "`main()` nhãn rỗng tốn 17,6 s" — đo lại cuối 03-12 ra **1,7 s** (`git status`
  1,50 + 1,54 s, `rev-parse` 0,07 s) ⇒ đã **bỏ con số**, chỉ giữ cơ chế + môi trường đo.
- **P3 đã sửa:** "3/3 diễn tập + md5" còn sót 3 chỗ (nay **5/5** + `diff -q`); `worker_source.py:335` →
  **`:338`**; câu "không test nào khác trả chi phí 10 s" **sai** — `test_chay_mot_seed_raise_khi_khong_tat_dinh`
  vẫn **22,6 s** vì cùng lazy import ⇒ đã stub `Adam` cho nó (**0,15 s**, cả file còn **2,16 s** max);
  câu "repo chốt `perf_counter`" quá rộng (`src/` dùng `monotonic` ở ~20 chỗ, **không** cùng lỗi) ⇒ đã
  thu hẹp; `make_pseudo_masks.py` **có** ghi `giay_tong` vào artifact (đã dùng `perf_counter`) ⇒ ghi rõ
  thay vì gộp vào "CLI chỉ print"; và **khe còn lại của P1**: ca "2 lời gọi đúng + `giay` lấy từ nguồn
  khác" vẫn xanh ⇒ đổi đồng hồ giả sang **sentinel** (0,25 s/lần đọc) và assert `giay == 0,2` +
  `so_lan_perf == 2`; diễn tập M1 (`giay = 0.0`) giờ **ĐỎ**.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] 7 CLI còn đo thời lượng bằng `time.time()` (**23** lời gọi, chỉ `print`) — nếu sau này số của chúng
      được đưa vào báo cáo thì sửa; hiện đã ghi cảnh báo trong AGENTS §6.
- [ ] Lệch **quy ước** (không phải bug): `src/visualizer.py:590` đo `wall_s` bằng `time.monotonic()`;
      `monotonic` cũng **đơn điệu** nên không cùng lỗi với `time.time()`, nhưng repo đã chốt
      `perf_counter` — đồng bộ khi có dịp đụng file đó.
- [ ] `data/verifier*_metrics.json`: **6** file (26-11) nhưng chỉ **4** có khoá `giay`, và cả 4 sinh trước
      bản sửa ⇒ muốn trích `giay` thì sinh lại.
- [ ] **6 artifact verifier chưa có dòng `REGISTRY`** trong `scripts/so_lieu_bao_cao.py` ⇒ số của bộ kiểm
      chưa được đăng ký vào `docs/so-lieu-bao-cao.md`. Trước khi đăng ký phải xử lý ticket mới:
      **`verifier: AUC trùng khít giữa 2 cách chia`** — `verifier_baseline` (chia theo NGÀY) và
      `verifier_chiaphien` (chia theo PHIÊN) ra `val_auc` **y hệt** `[0,789, 0,6987, 0,7912]` và cùng
      `so_mau {train 2599, val 631}`, dù `lenh` khác manifest ⇒ hoặc hai cách chia cho cùng một partition
      (đáng ngờ), hoặc một artifact được sinh lại từ dataset cũ. Chưa đăng ký số đáng ngờ.
- [ ] Nợ còn từ các phiên trước: `visualizer._latencies` không có mốc thời gian; chưa có test khoá
      **độ phủ** REGISTRY của `scripts/so_lieu_bao_cao.py`; nhánh `feat/nghi-tu-ve-do` **chưa push/PR**.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (bullet ba mẫu số FPS/độ trễ, mục (b) về `perf_counter`).
- Python docs — `time.perf_counter()` (đồng hồ đơn điệu, độ phân giải cao nhất) vs `time.time()`.
- Log `docs/task/02-12-2026-cot-ly-do-va-bac-cong-xac-minh-bang-neo.md` (nơi nợ này được ghi lại).
