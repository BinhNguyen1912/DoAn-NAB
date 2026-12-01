# Ngày 02-12-2026 — Nghỉ dò lại sau khi cổng NHẬN loại (cắt chi phí 36 → 9 lần `engine.start()`)

## 🎯 Mục tiêu

- Trả nợ lớn nhất của buổi sáng: cổng NHẬN chấm mask (commit `5d33f5f`) đã chặn được mask sai
  (24 → 0 frame) nhưng **chi phí TĂNG**: vòng dò lại chỉ dài 2 bước nên cửa sổ vật vắng 85 bước của
  `clip_be2` tốn **36 lần `engine.start()`** (~260 ms/lần — ĐÍNH CHÍNH cuối ngày: đo lại **75–97 ms**
  ở @192, xem mục "Bổ sung 2" cuối file) rồi vứt.
- Giảm chi phí đó **mà không đổi tiêu chí nhận**, và **đo** cả cái giá phải trả.

## 📥 Input

- Commit trước trong ngày: `24bc557` (trước mọi thay đổi) · `5d33f5f` (cổng NHẬN chấm mask).
- Log buổi sáng: `docs/task/02-12-2026-cong-nhan-cham-mask-chan-vong-nhan-xac-minh.md`.
- Artifact cũ (để so): `data/cong_nhan_mask_2026-12-02_metrics.json`.
- Clip đo: `data/clip_be2.mp4` (441 frame, vật vắng 253–337, GT `docs/gt/vat_be_vaolai`) và
  `data/tmp_testbinh/chai_vaolai.mp4` (400 frame, cổng NHẬN bắn 0 lần ở clip này).
- Kết luận đã đo trong `AGENTS.md` §6 (đọc trước khi sửa): `0/None ≠ đã đo`; `n < 2` không kết luận;
  mọi so sánh A/B phải chạy trong worktree **riêng** và dùng đường dẫn script **tương đối**.

## 🔨 Công việc đã thực hiện

1. **Đọc code trước khi thêm cơ chế thứ hai.** `ReIdSession` đã có `_recover_cooldown`
   (`DEFAULT_RECOVER_COOLDOWN = 3`) nhưng nó chỉ **miễn chấm cú nhảy** sau tự phục hồi, KHÔNG chặn
   việc dò lại ⇒ thêm bộ đếm **khác** (`_nghi_goi_lai`) và ghi rõ trong comment là hai đại lượng khác
   nhau, đừng gộp.
2. **`src/reid.py`**
   - `DEFAULT_GOI_LAI_NGHI_BUOC = 6` (kèm giải thích số đo + cái giá).
   - `LY_DO_NGHI_GOI_LAI = "nghi_goi_lai"` = "frame này **chưa thử**", KHÔNG phải "đã thử mà không thấy".
   - `ReIdSession.__init__(..., goi_lai_nghi_buoc=...)` → `self.goi_lai_nghi_buoc` + `self._nghi_goi_lai`.
   - `_reacquire`: khi `_mask_cos` dưới ngưỡng ⇒ `_nghi_goi_lai = goi_lai_nghi_buoc` rồi mới bỏ lần nhận.
   - Nhánh LOST: **sau** cue MẶT + detector, **trước** cue vật thể — `if self._nghi_goi_lai > 0: -= 1; return LOST`.
   - Reset ở `start()`, `reset()`, và nhánh nhận THÀNH CÔNG.
3. **Test đỏ trước** (`tests/test_reid.py::TestNghiDoLaiSauKhiBiLoai`, 3 test): nghỉ đúng N bước +
   hết nghỉ PHẢI dò lại; `goi_lai_nghi_buoc=0` = hành vi cũ; đang nghỉ vẫn cho **cue MẶT** nhận.
4. **Diễn tập đột biến 4/4 ĐỎ** (mỗi test phải giết được đột biến của chính nó): bỏ dòng đặt cooldown;
   bỏ khối cổng trong nhánh LOST; **dời cổng lên TRƯỚC cue MẶT**; bỏ dòng `-= 1`.
   (Lần đầu 3/4: đột biến "dời cổng" **xanh** vì file đang mang đột biến của lần trước — đúng bài học
   "một cái backup sai đường dẫn làm mọi diễn tập sau vô nghĩa". Đã làm lại với backup **trong repo**
   và `md5sum` khớp sau khi khôi phục.)
5. **Đo 2 lần/nhánh trên `clip_be2`.** Nhánh TRƯỚC = `git worktree` tại `853e220`, chạy
   `cd <worktree> && .venv/bin/python tools/run_live.py …` (**tương đối** — chạy đường dẫn tuyệt đối
   sẽ import `src/` của cây chính, đúng bẫy đã ghi ở §6). Nhánh SAU = cây chính `0505313`.
6. **Kiểm không hồi quy** trên `chai_vaolai` (2 lần) + chấm `scripts/cham_o_tren_chai.py`.
7. Artifact `data/nghi_goi_lai_2026-12-02_metrics.json` (6 dòng, mỗi dòng có `git_rev`,
   `git_dirty_code`, `loadavg_1m`, `do_luc`, `csv`, `ly_do`, danh sách frame).

## 📤 Output / Kết quả

`clip_be2`, 441 frame, @192, `--reid --reid-cue object`, **2 lần/nhánh, số của 2 lần trùng khít**,
`git_dirty_code = false`:

| chỉ số | trước `853e220` | sau `0505313` |
|---|---|---|
| `mask_thap` (lần `engine.start()` bị VỨT) | **36** | **9** (−75 %) |
| `engine_start` ước tính (`mask_thap + nhan`) | 38 | **11** (−71 %) |
| `nhan` (lần nhận thật) | 2 | 2 |
| `cho_xac_nhan` | 38 | 12 |
| `nghi_goi_lai` (bước cố ý KHÔNG dò) | 0 | 54 |
| frame tracking có mask trong cửa sổ vật vắng | 0 | 0 |
| `reacquired` | `[338, 344]` | **`[338, 344]`** |
| mIoU (7/11 frame GT) | 0,7793 | **0,7793** (trùng từng frame) |
| khoảng cách giữa 2 lần bị loại | **2 bước** (gap `[3,2,…,2]`) | **8 bước** (= N + `reacquire_confirm`) |

- Frame bị loại: trước `265,268,…,336` (36 lần) → sau `265,273,281,289,297,305,313,321,329` (9 lần).
  Khoảng cách nhánh TRƯỚC là `[3,2,2,…,2]`: số **3 duy nhất** (f265→f268) là do **một frame
  `hinh_hoc` ở f266** chen vào, KHÔNG phải chu kỳ cũ. Chu kỳ cũ = 0 + `reacquire_confirm` = **2**.
- `chai_vaolai` (2 lần): `mask_thap = 0`, `reacquired = [294]`, `tren_chai 206/206`, ô phủ mặt 0/196 —
  **không đổi** (cổng bắn 0 lần ở clip này ⇒ chỉ là kiểm không hồi quy, không phải bằng chứng recall).
- **Cái giá phải nói kèm:** ca đúng `f338` cách lần bị loại CUỐI (`f329`) đúng **9 bước** > cửa sổ nghỉ
  **8** bước ⇒ lần này **không** bị trễ, nhưng **biên chỉ 1 bước** (sàn lý thuyết là 8 vì `f337` là
  `cho_xac_nhan` thứ hai — box nhảy > IoU 0,3 so với `f336`). Vật quay lại sớm hơn cửa sổ sẽ bị nhận
  lại **trễ tới 7 bước** (= `N + reacquire_confirm − 1`, ~1,1 s ở nhịp 6,3 bước/s).
- **Ba điều phải đọc kèm, kẻo hiểu sai con số:**
  1. "−71 %" là **số LẦN** `engine.start()`, không phải % chi phí tính bằng ms: frame `mask_thap` ghi
     `latency_ms = 0.0` (nó không đi qua VOS) nên `search_mean_ms` **không** thấy chúng; mức 210–280 ms
     mỗi lần `engine.start()` là số đo của công việc trước, **không** phải số của artifact này — và
     **đã đo lại @192: 75,3–96,6 ms** (xem "Bổ sung 2" cuối file), tức số cũ sai với cấu hình demo.
  2. `engine_start` "ước tính" **không gồm** lần `engine.start()` của `start()` đầu phiên ⇒ số thật là
     39 → 12.
  3. `_lost_age` **vẫn tăng** trong lúc nghỉ ⇒ bán kính tìm nở trong lúc cố ý không dò. Trên clip này
     vô hình (LOST từ f253, f265 đã `_lost_age` 13 > 12 ⇒ cả hai nhánh quét toàn khung), nhưng ca
     "mất dấu NGẮN" thì số lần dò trong bán kính hẹp giảm (tính tay 6 → 2) ⇒ **chưa đo**. Đừng nói
     "chỉ đổi chi phí".
- File thay đổi:
  - `src/reid.py` — hằng số `DEFAULT_GOI_LAI_NGHI_BUOC`, `LY_DO_NGHI_GOI_LAI`, `goi_lai_nghi_buoc`,
    `_nghi_goi_lai`, cổng nghỉ trong nhánh LOST, reset ở `start`/`reset`/`_auto_recover`/nhận thành
    công, `_reacquire(..., nguon=…)` (chỉ arm khi lỗi từ cue VẬT THỂ), `cand_*` vào Step bị loại.
  - `src/metrics_logger.py` — từ vựng cột `ly_do` có thêm `nghi_goi_lai`.
  - `tests/test_reid.py` — `TestNghiDoLaiSauKhiBiLoai` (6 test) + 1 test ghim hằng số ship.
  - `data/nghi_goi_lai_2026-12-02_metrics.json` — artifact 6 dòng (schema 2: gap min/median/max).
  - `docs/task/02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` — log này (kèm kết quả review).
  - `AGENTS.md` §6 — 2 bullet mới (nghỉ dò lại + bẫy backup khi diễn tập đột biến).

## 🐞 Vấn đề gặp phải & cách xử lý

- **Backup đặt ở `/tmp` của Git Bash không thấy được từ WSL** ⇒ 4 lần `cp` khôi phục thất bại âm thầm,
  file tích luỹ đột biến, và 1 diễn tập ra "xanh" giả. Xử lý: backup **trong repo** (`.scratch/`) và
  `md5sum` so với bản gốc sau mỗi lần khôi phục.
- **Nhánh TRƯỚC suýt đo sai lần nữa**: `python /mnt/d/DOAN-NAB/tools/run_live.py` chạy từ trong
  worktree vẫn import `src/` của cây chính ⇒ hai nhánh ra số y hệt. Đã dùng `cd <worktree> && … tools/run_live.py`.
- **`data/` trong worktree là thư mục thật** (có file track) nên `ln -s data` bị bỏ qua ⇒ phải symlink
  từng mục (`data/clip_be2.mp4`, `data/tmp_testbinh`).
- **`scripts/score_miou.py score` thoát mã 1** dù chấm được: 4 cảnh báo (GT frame 348 không nằm trong
  `--dump-mask-frames`, chỉ 7/11 frame chấm được). Số vẫn dùng được, phải đọc kèm cảnh báo.
- **Review độc lập vòng 3** (child `reviewer-nghi-goi-lai`, chỉ đọc; tự dựng 8 đột biến trên
  `git archive` trong `/tmp/rev16`): phán quyết **MERGE**, 0 P0, **2 P1**, 3 P2, 7 P3. Đã sửa trong PR:
  - **P1-1 (bug thật)**: `_reacquire` arm cổng nghỉ cho MỌI nguồn, mà detector chạy mỗi
    `detector_every` = 3 bước còn N = 6 ⇒ detector tự tái-arm trước khi bộ đếm về 0 ⇒ **cue vật thể bị
    bỏ đói** (review đo: `_match_object` **59 → 2** lần / 60 bước). Nay `_reacquire(..., nguon=…)` chỉ
    arm khi `nguon == "object"`; test `test_detector_ban_lien_tuc_khong_duoc_bop_nghet_cue_vat_the`
    (diễn tập ĐỎ: thay điều kiện bằng `if True` ⇒ test đỏ).
  - **P1-2 (câu chữ của chính thay đổi này)**: "chu kỳ cũ = 3 bước" **SAI** — gap thật `[3,2,…,2]`, số 3
    do **một frame `hinh_hoc` ở f266**; chu kỳ cũ = 2 = `reacquire_confirm`. Đã sửa ở đây + `AGENTS.md`.
  - **P2**: 3 dòng reset **không có test nào giữ** (bỏ dòng nào cũng xanh) ⇒ thêm
    `test_start_va_reset_xoa_ngu_nghi` + `test_nhan_giua_luc_nghi_khong_ro_cooldown` (diễn tập E/F/G ĐỎ);
    `goi_lai_nghi_buoc = 6 → 0` **vẫn xanh** ⇒ thêm
    `TestCauHinhMacDinh.test_cong_nghi_do_lai_va_cong_nhan_mask_mac_dinh` (diễn tập H ĐỎ); chuyện bán
    kính tìm tiêu ngân sách trong lúc nghỉ ⇒ ghi rõ ở `AGENTS.md` + "ba điều phải đọc kèm", **chưa sửa**
    (chưa có số nên chưa chọn giữa hai hướng).
  - **P3 đã sửa**: từ vựng `ly_do` (2 chỗ) thiếu `nghi_goi_lai`; `_auto_recover()` xoá cờ nghỉ;
    `cand_n`/`cand_sinh_n`/`cand_ncc_loai` mang vào Step bị loại (chỉ frame **BỊ LOẠI** — frame `nhan`
    phải giữ bất biến "TRACKING ⇒ chưa đo", test cũ `TestKhongRoSoBoDem` bắt được); "trễ tới **7**
    bước" (không phải 8); comment N = 6 = N lớn nhất còn giữ biên ≥ 1 bước.
  - **Còn nợ**: đo chi phí `engine.start()` bằng **ms** (frame `mask_thap` đang ghi `latency_ms = 0`);
    cờ CLI `--reid-goi-lai-nghi-buoc`; `mask_thap_n`/`nghi_goi_lai_n` vào `run_info`.

## 🔁 Bổ sung cùng ngày — cờ CLI + `run_info` tự khai (đơn vị 3)

**Input** (nợ từ review vòng 3): cổng nghỉ chạy được nhưng (a) **không có cờ** để tái lập số TRƯỚC 02-12
(phải dựng `git worktree`), (b) `run_info` **không khai** nó nên hai phiên khác cấu hình trông y hệt
nhau, (c) "bị cổng nhận loại bao nhiêu lần" chỉ đọc được bằng CSV.

**Xử lý**
- `src/reid.py`: `ReIdSession.step()` thành **wrapper** gọi `_xu_ly_buoc()` (thân cũ) rồi đếm
  `self.ly_do_dem[khoá]` với `khoá = step.ly_do or ""` — đếm ở đây chứ không ở vòng hiển thị.
- `tools/run_live.py`: cờ `--reid-goi-lai-nghi-buoc` (`None` = mặc định `src/reid.py`, `0` = hành vi
  trước 02-12); `_make_reid_session` truyền cờ + gán `args._reid_goi_lai_nghi_buoc` (giá trị HIỆU LỰC)
  và `args._reid_session`; 2 helper `_reid_goi_lai()`/`_ly_do_dem()`; `run_info` thêm
  `reid_goi_lai_nghi_buoc` + `reid_ly_do_dem`.

**Output — cờ tái lập đúng số cũ trên CÙNG một cây** (`clip_be2` 441 frame, 1 lần/cấu hình,
`git_rev 1a36ed0`, `git_dirty_code = false`, `loadavg` 2,46–3,46):

| `--reid-goi-lai-nghi-buoc` | `mask_thap` | `nghi_goi_lai` | `cho_xac_nhan` | `nhan` | `reacquired` |
|---|---|---|---|---|---|
| **0** (hành vi trước 02-12) | **36** | 0 | 38 | 2 | `[338,344]` |
| **6** (đang ship) | **9** | **54** | 12 | 2 | `[338,344]` |

⇒ trùng khít bảng 2 lần/nhánh ở §4 (36→9, 38→12, `reacquired` y nguyên) ⇒ **không cần `git worktree`
nữa**. Artifact `data/nghi_goi_lai_2026-12-02_metrics.json` lên **schema 3**, thêm khoá `kiem_co_cli`.

**`run_info` khớp CSV trừ ĐÚNG 1 dòng** (`""` 353 vs 354 ở cả hai lần): dòng ĐẦU là frame CHỌN Ô
(`engine.start()`) — có dòng CSV mà **không** đi qua `ReIdSession.step()`. Lần đo này chạy đường
**headless** (kiểm bằng cột `buoc_seq` rỗng toàn bộ 441 dòng — chỉ `--smooth` mới truyền), nên offset
là **−1**; trên `--smooth` dòng chọn ô **cũng** đi qua `step()` ⇒ offset = **−1 + số lần vòng vẽ bỏ
publish**. Khoá `""` **không** phải "frame tracking": nó còn chứa **frame đầu của mỗi chuỗi LOST**
(`frame_idx` 253 và 342 trên chính hai CSV này — review vòng 4 phát hiện). Đã ghi vào docstring +
`canh_bao` của artifact: CSV là nguồn sự thật cho lý do TỪNG frame; bộ đếm **không** được làm mẫu số
recall.

**Bug provenance phát hiện khi đang đo (đã sửa)**: `git status --porcelain` trên `/mnt/d` mất
**8,7–9,7 s** (154 mục untracked, gồm thư mục mask) — sát trần `timeout=10` cũ ⇒ **cùng một cây**, lần
chạy 1 ghi `git_dirty_code: null`, lần chạy 2 ghi `false`. Nay `_GIT_STATUS_TIMEOUT_S = 60` + 2 test
khoá ("trần ≥ 30" — diễn tập ĐỎ ở 10 và 1; "hết giờ vẫn trả `(None, None)` chứ không ném"). Cùng lúc
thấy `.git/index.lock` **cũ từ 01-12** làm `git commit` fail ⇒ đã xoá (không phải sửa code).

**Test mới + diễn tập**: `TestDemLyDo` (5) · `TestGoiLaiNghiBuoc` (4) · `TestWriteRunInfoGitDirty` (2) ·
`TestGitDirtyBoQuaScratch` (+2). Diễn tập đột biến **9/9 ĐỎ**: `step()` thôi đếm · đếm ×2 ·
`_reid_goi_lai` đọc cờ CLI thay vì hiệu lực · không gắn `args._reid_session` · trần = 10 · trần = 1 ·
gọi `_git_dirty()` 2 lần · đảo 2 khoá `git_dirty` · `reset()` xoá `ly_do_dem`. Hai test `run_info` đầu
tiên gọi **git thật** (18 s/test trên `/mnt/d`) ⇒ đã thay bằng `_git_rev`/`_git_dirty` giả.

**Review độc lập vòng 4** (child `reviewer-goilai-cli2`; lần 1 chết vì upstream 502, đã thử lại theo
AGENTS §9.3): phán quyết **MERGE**, **1 P1** + 5 P2 + 6 P3. Đã sửa trong PR:
- **P1 (bug thật)**: `_write_run_info` gọi `_git_dirty()` **hai lần** ⇒ trần mới 60 s thành **120 s**
  ngay trên đường `finally` trước khi đóng file ghi, và có thể ra cặp không nhất quán `(True, None)`.
  Nay gọi một lần (`_dirty = _git_dirty()`), test `TestWriteRunInfoGitDirty` (2 test, diễn tập ĐỎ).
- **P2 (đã sửa)**: docstring/`AGENTS` ghi `""` = "frame TRACKING" là **SAI** (còn 2 frame đầu chuỗi
  LOST) ⇒ đã sửa 3 chỗ + thêm 1 test khoá; danh sách "TRỐNG có BỐN nghĩa" ⇒ **NĂM** (thêm nghĩa (e));
  câu "lệch −1" phải nói rõ đó là đường **headless** (`--smooth` = −1 + bỏ publish); `reset()` không
  xoá `ly_do_dem` **không có test nào giữ** ⇒ thêm `test_reset_khong_xoa_bo_dem` (diễn tập ĐỎ).
- **P3 đã sửa**: hai guard `if not args.reid` ở helper là belt-and-braces (đã ghi rõ); cờ âm bị kẹp về
  0 **nay nói rõ** trong `help` + comment (không ném — đây là núm ĐO, khác `--max-jump-ratio`).
- **P3 còn nợ (ticket)**: `--reid-goi-lai-nghi-buoc` chưa có khoá YAML (`config.py`/`_cfg_tu_cli`) ⇒
  chưa đặt được từ `--config`; tên `ly_do_dem` trùng nghĩa với `scripts/ab_o_hien_thi_vs_gt.py`;
  `engine_start` của `AGENTS` ghi 38→11 còn artifact ghi 39→12 vì artifact cộng **+1 lần chọn ô**;
  đổi NGỮ NGHĨA cột `ly_do` cho frame chuyển LOST (sẽ làm artifact 02-12 hết so được).

## 🔁 Bổ sung 2 — chi phí bị VỨT phải vào `elapsed_ms` (đơn vị 4)

**Input** (nợ từ review vòng 4, P2): cả ngày nay mọi lập luận chi phí đều dựa vào **số LẦN**
`engine.start()`, vì frame `mask_thap` ghi `latency_ms = 0.0` ⇒ `metrics_logger.summary` (chỉ lấy
frame đóng băng có `latency_ms > 0`) **loại đúng những bước đắt nhất** khỏi `search_mean_ms`, còn
`search_khong_do_n` đếm chúng là "không đo được".

**Xử lý**
- `_xu_ly_buoc` đặt `self._t0_buoc = perf_counter()` ở đầu bước; `_abandon_reacquire(elapsed_ms=None)`
  đo từ mốc đó (chặn số âm) ⇒ **mọi dòng LOST cùng một thang**: cue MẶT + `_match_object` +
  `engine.start()` + `engine.reset()`.
- Nhánh hết-ứng-viên (`diem_thap`/`cho_xac_nhan`) cũng dùng `_t0_buoc` (bỏ `_t0` riêng).
- `src/metrics_logger.py`: sửa **3 comment định nghĩa** (`FROZEN_STATES`, `is_frozen`, comment loại
  khỏi mean) vì cả ba nói ngược ("frozen ⇒ model không chạy ⇒ 0 ms").
- Artifact + CSV **đã commit**; dựng lại bằng `scripts/gop_chi_phi_bi_vu.py` (P2 review vòng 5: số
  suy ra mà không có CSV trong repo thì không ai kiểm lại được).

**Output** (`clip_be2` 441 frame, 2 lần, `git_rev ff3657c`, `git_dirty_code = false`,
`loadavg_1m` 2,8–3,3, artifact `data/chi_phi_bi_vu_2026-12-02_metrics.json`):

| | lần 1 | lần 2 |
|---|---|---|
| `mask_thap` — TRỌN bước (median, n=9) | **140,4 ms** | **123,3 ms** |
| bước tìm lại thường (median) | 53,9 ms | 44,9 ms |
| `search_mean_ms` (định nghĩa MỚI) | **80,9** (n=33) | **68,9** (n=33) |
| `search_mean_ms` nếu dùng định nghĩa CŨ | 58,3 (n=24) | 48,7 (n=24) |
| hành vi | `mask_thap 9 · nghi 54 · cho_xac_nhan 12 · diem_thap 10 · nhan 2 · reacquired 2` | y hệt |

⇒ Sửa **sổ sách**, không sửa thuật toán (6 lần chạy trước/sau cho y nhau mọi bộ đếm).
`search_mean_ms` **+41–46 %** chỉ vì trước đó bỏ 9 bước ~130 ms ra khỏi mẫu. Cổng nghỉ (36 → 11 lần
`start()`) cứu **3,1–3,5 s/441 frame (~5 % tổng thời gian engine)** — không phải "~10 s".

**ĐÍNH CHÍNH con số 210–280 ms** (AGENTS §6, log 21-11, và 2 dòng của chính file này): bench trực tiếp
`engine.start()` bằng `perf_counter` trên `clip_be2` @192, tiny, CPU = **64,5–86,0 ms** (2 khối × 6
mẫu, cây sạch); qua pipeline thang cũ **75–97 ms**; trọn một bước `mask_thap` **123–140 ms**. Không
tái lập được 210–280 ms (nghi số cũ đo ở `image_size 320` hoặc lúc máy bận — AGENTS §6 đã ghi ms
chênh 2–3× theo tải) ⇒ đã sửa tại chỗ kèm dấu ĐÍNH CHÍNH.

**Review độc lập vòng 5 — MERGE-có-điều-kiện; đã xử lý hết:**
1. **P0**: artifact đầu tiên khai `git_dirty_code: [false, false]` (LIST) ở cấp file ⇒
   `check_artifact_provenance.py --nghiem` trả **1** (CI đỏ) mà cả file test vẫn XANH, vì **không test
   nào quét `data/` thật**. Đã sửa (bool + `git_dirty` + `do_luc`) và thêm
   `TestArtifactThatTrongRepo` — **đã thấy nó ĐỎ** đúng file+lỗi trước khi sửa.
2. **P1 – hai thang trong một cột**: `mask_thap` đo riêng `engine.start()` (78–97 ms) còn dòng LOST
   khác đo từ đầu nhánh tìm (38–44 ms) ⇒ hụt 31–45 %. Nay một mốc (`_t0_buoc`); số công bố đổi
   96,6/78,5 → **123,3/140,4 ms** (của thang đúng).
3. **P1 – 3 comment định nghĩa** còn nói "frozen ⇒ 0 ms": đã sửa (xem trên).
4. P2/P3 đã sửa: "~260 ms" ở 7 chỗ **do chính commit này viết**; p95 dùng `np.percentile` (không
   nearest-rank) + thêm `search_p95_ms`; nêu **mẫu số** cho phép tính %; cảnh báo `[kết quả] mean/FPS`
   + `phuc_hoi_ms` cũng dịch; tách `search_mean_ms_chi_buoc_tim_lai` (bỏ 2 frame CHUYỂN-LOST — lỗi có
   trước 02-12); test fake phân biệt `start()`/`process()`; bỏ lần gọi `_reacquire` rỗng nghĩa.
5. Còn nợ: `visualizer._latencies` (HUD) chưa lọc frozen (P3, ghi Next steps); `tracker_engine` dùng
   `time.time()` trong khi `reid` dùng `perf_counter` (P3); artifact chưa vào `scripts/so_lieu_bao_cao.py`
   REGISTRY (P3); `_auto_recover` + nhánh `not enabled` vẫn 0 ms nên `search_khong_do_n` **trong lần đo
   này** = `nghi_goi_lai` (không phải tính chất của metric).

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Đo ca "vật quay lại ≤ 8 bước sau lần bị loại" — hiện CHỈ suy ra từ chu kỳ, chưa có ca thật.
- [x] Đo chi phí hai nhánh VỨT kết quả model bằng ms — xong, xem §"Bổ sung 2" (`elapsed_ms` của
  `LostResult` + artifact `data/chi_phi_bi_vu_2026-12-02_metrics.json`).
- [ ] `label_ui` ánh xạ bước→giây bằng CỘNG DỒN `latency_ms`; frame đóng băng nay có ms > 0 ⇒
  `he_so_bu` của phiên `--reid` **giảm ~5 %** (3,1–3,5 s trên 39,5–57,0 s engine, artifact `tom_tat`) ⇒
  `t_map` dịch tối đa cỡ **5 % thời lượng phiên** (dấu phụ thuộc vị trí các dòng `mask_thap`). Đo lại
  khi cần số tuyệt đối: 1 phiên `--reid`, so `t_video` (cộng dồn + `ti_le_bu`) với mốc thật.
- [x] `src/visualizer.py` (`_latencies`) **không** lọc frozen ⇒ chốt: CHỈ ghi mẫu khi `elapsed_ms > 0`.
  Không truyền `state` vào visualizer vì `--no-reid` (mặc định `./run demoip`) không có state nào
  (`smooth_display:481` đặt `_reid_state = None`), mà bẫy thật là chiều NGƯỢC: bước nghỉ 0,0 ms kéo
  `mean` xuống ⇒ `effective_fps` báo FPS GIẢ đúng lúc đang mất dấu. Bước `mask_thap` vẫn vào cửa sổ.
- [x] `src/tracker_engine.py` đo `elapsed_ms`/`pre_ms` bằng `time.time()` ⇒ đổi **cả 4** phép đo sang
  `time.perf_counter()`; khoá bằng test đồng hồ giả nhảy 1 h (bản cũ ra 3 600 000 ms). Hết cảnh hai
  đồng hồ trong cùng một cột CSV.
- [x] Artifact khớp CSV: `scripts/gop_chi_phi_bi_vu.py --out` + `tests/test_chi_phi_bi_vu.py` (khoá
  "dựng lại ra đúng file đã commit"); diễn tập: sửa 1 số trong artifact ⇒ test ĐỎ.
- [x] Artifact mới ĐÃ có **2 dòng** trong `REGISTRY` (`scripts/so_lieu_bao_cao.py`): chi phí một bước
  bị cổng loại + định nghĩa CŨ của `search_mean_ms`; `docs/so-lieu-bao-cao.md` sinh lại
  (`test_doc_da_commit_khop_artifact` đỏ trước khi sinh lại ⇒ đúng là có cổng).
- [ ] `_auto_recover` vẫn ghi `elapsed_ms = 0` (nó KHÔNG gọi model — đúng), nhưng nhánh `nghi_goi_lai`
  bỏ qua chi phí YuNet của cue MẶT chạy TRƯỚC nó trong cùng bước (~5–10 ms). Cân nhắc khi nào cần.
- [x] Cờ CLI `--reid-goi-lai-nghi-buoc` (`0` = tái lập số trước 02-12) — xong, xem §"Bổ sung".
- [x] `mask_thap_n` / `nghi_goi_lai_n` vào `run_info` — xong, dưới dạng tổng quát hơn:
  `reid_ly_do_dem` (đếm theo TỪNG lý do) + `reid_goi_lai_nghi_buoc`.
- [ ] Đường **WEB** chỉ chuyển `--reid` + `--reid-cue` qua allowlist (`src/worker/command.py:91-95`) ⇒
  cổng nghỉ dùng mặc định 6, muốn chỉnh từ web phải mở allowlist. Chưa làm (ngoài phạm vi) — đừng đọc
  "cờ đã đi hết đường" thành "đi được cả đường web".
- [ ] `_verify_ok` vẫn chấm chéo mask MẶT khi `cue="both"` (cùng lớp lỗi đã sửa ở cổng NHẬN).
- [ ] Cân nhắc `N = k × reacquire_confirm` thay vì hằng số tuyệt đối (chu kỳ thật = N + confirm).
- [ ] Nhánh `feat/nghi-tu-ve-do` **chưa push**, chưa mở PR.

## 🔁 Bổ sung 3 — trả ba nợ P3 (HUD, đồng hồ, bảng số)

Ba việc rẻ, nhưng cả ba đều phải **đo được triệu chứng trước khi sửa** (không sửa theo cảm giác).

| Nợ | Sửa | Bằng chứng (diễn tập) |
|---|---|---|
| `visualizer._latencies` cộng cả bước không chạy model | chỉ ghi mẫu `elapsed_ms > 0` | Đo trên CSV đã commit (441 dòng, **54 mẫu 0**): cửa sổ 30 mẫu kiểu cũ đạt **52,07 FPS**, lọc mẫu 0 còn **12,73 FPS** (lan2: **60,30 → 14,69**). `TestCuaSoDoTreChiGhiMauDoDuoc` (3 test); đột biến bỏ chốt ⇒ **ĐỎ** (`50.0 == 100.0`) |
| `tracker_engine` đo bằng `time.time()` | cả 4 phép đo → `perf_counter()` | Đồng hồ giả nhảy 1 h/lần đọc ⇒ bản cũ trả **3 600 000 ms** cho frame 64×64 (`TestDongHoDoThoiGian`, **ĐỎ**). Đồng hồ này nuôi CSV, `run_info`, HUD và watchdog `max(15 s, 4 × vos_ms)` |
| Artifact chưa vào bảng số báo cáo | 2 dòng `REGISTRY` + sinh lại `docs/so-lieu-bao-cao.md` | `test_doc_da_commit_khop_artifact` **đỏ** trước khi sinh lại, xanh sau |

**Vì sao KHÔNG lọc theo `state`:** đường `--no-reid` (mặc định `./run demoip`) không có state để
truyền (`src/smooth_display.py:169`, `InferenceWorker.__init__` đặt `_reid_state = None`) ⇒ lọc theo
state chỉ đúng nửa đường, còn bẫy thật (số 0 giả) vẫn nguyên. Bước `mask_thap` mang chi phí THẬT nên
**phải** vào cửa sổ — HUD tụt lúc dò lại là trung thực, không phải lỗi.

**Không đổi hành vi bám:** không chạm `src/reid.py`; `mIoU`/`reacquired` không đổi; `elapsed_ms` chỉ
khác GIÁ TRỊ khi đồng hồ hệ thống nhảy (hai lần chạy liền nhau cho cùng số như trước).

**Kiểm chứng:** `ruff` xanh · `pytest` 146 test liên quan RC=0 · 2/2 diễn tập đột biến ĐỎ (backup
trong repo, `md5sum` khớp sau khôi phục) · `check_artifact_provenance.py --nghiem` 0 lỗi.

## 🔁 Bổ sung 4 — review độc lập vòng 6 (và hai P1 nó bắt được)

Reviewer độc lập (agent `rev6`, chỉ đọc, phạm vi `git diff 54ff4ae..ed8f0e1`) tự chạy lại cổng:
`so_lieu_bao_cao.py --check` OK · `pytest` 3 + 1 + 38 test xanh · `check_artifact_provenance.py
--nghiem` = *177 artifact · 159 ok · 0 lệch · 18 đã-biết · 0 lỗi schema*. Kết luận: **0 P0**, nhưng
cả ba tuyên bố "gate xanh" của tôi thì đúng còn **câu chữ thì mạnh hơn code** ở 2 chỗ.

**P1-1 — cửa sổ THỨ BA vẫn ăn mẫu 0, và nó chính là con số in ra cuối phiên.**
`SessionSummary.latencies_ms` (`live_pipeline.py:248,:293`) append **mọi** frame, nên bước nghỉ 0,0 ms
vẫn vào mean: reviewer tính trên CSV đã commit 129,3 ms/**7,74 FPS** (kiểu cũ) vs 153,5/**6,51**
(`metrics_logger`) vs 147,3/**6,79** (kiểu Visualizer mới) — một phiên in **hai** "FPS hiệu dụng" khác
nhau, lệch 19 %, ngay cạnh tuyên bố "ba mẫu số không được trộn" mà tôi vừa viết. Nay có
`SessionSummary.note(result)` (cùng luật `elapsed_ms > 0`), nhãn in đổi thành *"FPS hiệu dụng (chỉ bước
ĐO ĐƯỢC)"* + 1 dòng nói rõ `mean_latency_ms` là đại lượng khác. Test: `TestMauKhongDoDuocKhongVaoMean`
(2); `tests/test_live_pipeline.py:39` đổi sang `mean_n == total_frames` (engine thật ⇒ mọi bước đều đo).

**P1-2 — artifact còn câu "engine đo bằng `time.time()`" sau khi chính tôi đổi sang `perf_counter()`.**
Câu đó do `scripts/gop_chi_phi_bi_vu.py` sinh, và dòng REGISTRY mới lại dẫn người đọc tới đúng artifact
ấy. Test rebuild **không bắt** vì nó chỉ so `chi_tiet`/`tom_tat`. Nay: sửa câu (nêu rõ artifact đo ở
`ff3657c`, từ `ed8f0e1` dùng `perf_counter()`, **giá trị không đổi**), sinh lại artifact, và
`tests/test_chi_phi_bi_vu.py` so **toàn bộ payload**.

**P2/P3 đã sửa (cùng commit):**

| Việc | Sửa |
|---|---|
| Bằng chứng (a) là ví dụ tổng hợp 2 mẫu nhưng ghi "Đo:" | Thay bằng số thật, tự tính lại và **khớp từng chữ số** với reviewer: **52,07 → 12,73 FPS** (lan1), **60,30 → 14,69** (lan2) |
| Test đồng hồ giả không phân biệt `perf_counter` vs `monotonic` (đột biến SỐNG SÓT) | `_DongHoNhay.monotonic()` cũng nhảy 1 h ⇒ đột biến `perf_counter → monotonic` nay **ĐỎ** |
| `tom_tat` trộn `sorted()` với thứ tự lần chạy ⇒ ghép theo chỉ số là đọc lan1 thành lan2 | `cac_lan` → dict `{lan1, lan2}` (và `chi_phi_buoc_tim_khac_median_ms` cùng dạng) |
| Cột "CẤM trích thành" có số gõ tay không truy được ("223 ms") | Dùng số CÓ trong artifact: lan1 140,4 · lan2 123,3; ngoại lai **612 ms** (`canh_bao`) |
| Dẫn sai dòng để chứng minh "`--no-reid` không có state" (`smooth_display:481` là nhánh LỖI) | `src/smooth_display.py:169` (`InferenceWorker.__init__`) |
| Tuyên bố "(c) `test_doc_da_commit_khop_artifact` bắt đúng ca này" | Sai chiều: nó khoá *doc ↔ REGISTRY*, KHÔNG khoá *độ phủ* (177 artifact vs ~32 dòng REGISTRY). Đã ghi đúng vào AGENTS §6 |

**P3 chưa làm (ghi lại, không im lặng):**
1. `_latencies` **không có mốc thời gian** ⇒ khối mất dấu dài làm HUD khai nhịp của QUÁ KHỨ vô hạn.
   Reviewer đo khối 0 ms dài nhất trong 2 phiên = **6 bước** (frame 266–272, lan1) nên ảnh hưởng nhỏ;
   sửa (gắn `monotonic()` + hết hạn như `_cat_qua_khu`) đổi nghĩa HUD ⇒ làm thành ticket riêng.
2. Chưa có test "artifact mới PHẢI có dòng REGISTRY" (cần allowlist cho ~145 artifact cũ).
3. `scripts/build_verifier_dataset.py:350`, `scripts/train_verifier.py:241` vẫn ghi `"giay"` bằng
   `time.time()` vào `data/verifier_*_metrics.json` ⇒ đã hạ câu luật xuống "số đi vào CSV/artifact
   của **phiên live**" và ghi nợ này ngay trong AGENTS §6.

**Diễn tập đột biến của đơn vị này (3/3 ĐỎ, backup trong repo, `md5sum` khớp sau khôi phục):**
bỏ chốt trong `SessionSummary.note` ⇒ `[100.0, 0.0] == [100.0]` đỏ · `perf_counter → monotonic` ⇒
3 600 000 ms đỏ · sửa 1 chữ trong `canh_bao` của artifact ⇒ test so toàn payload đỏ.

**Kiểm chứng sau khi sửa:** `ruff` xanh · 43 test liên quan RC=0 · làn nhanh 4/4 lô RC=0 ·
provenance 0 lỗi schema · artifact + `docs/so-lieu-bao-cao.md` sinh lại.

## 📚 Tài liệu tham khảo

- `AGENTS.md` §6 (các bullet 02-12 về cổng NHẬN chấm mask + 2 bẫy `git worktree`).
- `docs/task/02-12-2026-cong-nhan-cham-mask-chan-vong-nhan-xac-minh.md`
- `data/nghi_goi_lai_2026-12-02_metrics.json`, `data/cong_nhan_mask_2026-12-02_metrics.json`
- `src/reid.py` (`_reacquire`, `_abandon_reacquire`, `_mask_cos`, nhánh LOST của `step`).
