# Ngày 30-11-2026 — Re-ID dài hạn: bộ sinh ứng viên + bộ nhớ danh tính tin cậy

> Phiên làm việc theo yêu cầu "Improve Long-Term Object Re-Identification" (Phase 1–3).
> Cập nhật cuối phiên: **Phase 4 ĐÃ làm** (tường minh hoá quyết định) và **Phase 5 ĐÃ có harness +
> số before/after** (kết quả âm tính) — xem 🐞. Cả hai đều đã qua **một vòng review độc lập** (§9.1),
> 3 P1 đã sửa trong phiên; phần còn nợ ghi ở "Next steps".

## 🎯 Mục tiêu

- Chốt một baseline Git an toàn mà **không** đụng 5 file đang bẩn của phiên cổng MẶT.
- Phase 2: sửa bộ sinh ứng viên tìm lại để phủ **toàn khung**, đủ **mọi tỉ lệ**, top-K **rải đều**,
  xếp hạng theo **điểm khớp thật**; thêm test cho 4 góc + giữa khung.
- Phase 3: tách **vị trí tin cậy** (`last_trusted_center`) khỏi `_last_center`; chỉ cập nhật sau khi
  danh tính đã được xác nhận; chặn nhiễm bộ nhớ trong LOST / REACQUIRING / cửa sổ kiểm chứng.

## 📥 Input

- Yêu cầu người dùng (5 phase + 6 deliverable, kèm 6 finding đã kiểm trước đó).
- `AGENTS.md` §6 (các kết luận đã đo) và §9 (review độc lập, plan 3 ý kiến).
- Code: `src/reid.py`, `src/appearance.py`, `src/track_identity.py`, `tests/test_reid.py`,
  `tests/test_appearance.py`, `tests/test_track_identity.py`.
- Môi trường: WSL + conda `samurai` (`torch 2.14.1+cpu`, `cv2 5.0.0`), checkpoint
  `samurai/sam2/checkpoints/sam2.1_hiera_tiny.pt`.

## 🔨 Công việc đã thực hiện

### Phase 1 — baseline Git + môi trường (chỉ ĐỌC, không sửa)

1. `git status`/`git log`/`git stash list`/`git worktree list`:
   - Nhánh `feat/nghi-tu-ve-do` @ `ee1fd0a`; `origin/main...HEAD` = **0 86** ⇒ nhánh đã chứa `main`,
     **không cần rebase**, không có conflict. HEAD **chưa** push lên remote nào.
   - 5 file bẩn (+243/−5) **toàn bộ** là instrumentation cổng MẶT (`src/live_pipeline.py`,
     `src/smooth_display.py`, `tools/run_live.py`, 2 file test) ⇒ **rời nhau hoàn toàn** với 4 file
     của việc này (đều sạch) ⇒ không cần stash/reset ⇒ **không có thao tác phá huỷ nào**.
   - 1 stash của nhánh khác (`fix/health-mode-raw-…`) + 3 worktree `prunable` ⇒ không đụng.
2. Gate trước khi sửa: `ruff check .` xanh; `pytest -m "not slow"` **RC=0**.

### Phase 2 — bộ sinh ứng viên (`src/appearance.py`, `src/reid.py`)

3. Thêm `appearance.spread_select(pairs, k, frame_shape, grid=3)` — hàm THUẦN: nhóm ứng viên theo
   (ô lưới 3×3, cỡ ô), bốc **luân phiên** mỗi nhóm một ô, nhóm xếp theo điểm tốt nhất; trong nhóm
   ưu tiên điểm cao rồi tới ô **gần tâm ô lưới** (hoà điểm vẫn tất định, không phụ thuộc thứ tự đầu
   vào). Trả `(ô, điểm)` để giữ điểm gốc cho cổng NCC/`_filter_by_radius`.
4. `reid._match_object`: bỏ hai chỗ cắt đầu danh sách (`sorted(...)[:top_k]` và `boxes[:top_k]`),
   thay bằng `spread_select(pairs, obj_top_k, frame.shape[:2])` **trước** `_filter_by_radius`.
   `_cand_sinh_n` vẫn đếm ở đúng chỗ cũ (sau cắt top-K, trước lọc bán kính).
5. **Lỗi P0 phát hiện thêm khi viết test**: `accept_candidate(cos, ncc=-1.0, cos_min, ncc_min)`
   luôn trả `False` vì `-1.0 >= ncc_min` sai với mọi `ncc_min > 0`, mà nhánh lưới gán `-1.0` cho
   MỌI ô ⇒ **nhánh dự phòng là code chết**. Nay `accept_candidate` coi `ncc < 0` là "bộ sinh không
   có điểm" ⇒ không áp cổng NCC (cosine vẫn là cổng chính); cổng inline trong `_match_object` đổi
   thành `0.0 <= ncc < obj_ncc_min` để không đếm sai `cand_ncc_loai`.
6. Test: `tests/test_appearance.py::TestSpreadSelect` (7 test, gồm test KHOÁ BẰNG CHỨNG của bug:
   `boxes[:20]` **không** có ô nào ở nửa dưới khung) và
   `tests/test_reid.py::TestPhase2LuoiPhuKhapKhung` (2 test: vật ở góc phải-dưới phải có ứng viên;
   đối chứng khôi phục cách cắt cũ ⇒ phải ĐỎ) + 1 test cho `accept_candidate` với `ncc = -1.0`.

### Phase 3 — bộ nhớ danh tính tin cậy (`src/track_identity.py`, `src/reid.py`)

7. `NeoDanhTinh`: thêm `_vi_tri` + `cap_nhat_vi_tri(center, cos)` + property `vi_tri_tin_cay`;
   `xoa()` xoá luôn vị trí. Ba luật ghi: (a) có neo rồi mà `cos is None` ⇒ **không** ghi ("chưa đo"
   ≠ "khớp"); (b) chưa đủ `min_anchors` ⇒ tin (đó là các frame người dùng chọn ô); (c)
   `cos < TRUST_COS` ⇒ không ghi. `TRUST_COS = 0.60` lấy theo `obj_threshold` — **chưa hiệu chuẩn
   riêng**, chỉ để chặn ghi bừa (ghi rõ trong docstring).
8. `ReIdSession`: thêm `_trusted_center` (tách khỏi `_last_center`), `trusted_center` property,
   `reset()` xoá; hai helper `_duoc_ghi_bo_nho()` (không ghi khi `_suspicious` hoặc `_verify_left > 0`)
   và `_tin_cay_duoc(sig)` (thêm điều kiện cosine ≥ `obj_threshold`, frame đầu được tin).
   `_collect_reference` cập nhật `_trusted_center` + `neo.cap_nhat_vi_tri` **trước** khi append mẫu
   (chấm trước khi nạp — đúng bài học 21-11).
9. `step()`: `neo.thu()` trước đây nạp ở **mọi** frame TRACKING (kể cả cửa sổ kiểm chứng sau nhận
   lại và frame đang bị nghi) ⇒ nay chỉ nạp khi `_duoc_ghi_bo_nho()`.
10. KHÔNG đổi `_filter_by_radius` sang mốc tin cậy: bán kính nở dần quanh "chỗ vừa thấy" là hành vi
    **đã đo** (29-10) để không nhảy sang vật khác ở góc phòng; đổi mốc là đổi hành vi đó khi chưa có
    số. `_trusted_center` để dành cho bước nhận lại (Phase 4) và cho bằng chứng/telemetry.
11. Test: `tests/test_track_identity.py::TestViTriTinCay` (7 test, gồm 1 parametrize) và
    `tests/test_reid.py::TestPhase3BoNhoTinCay` (6 test: frame đầu đặt mốc; frame **khác màu** chỉ
    nhích `_last_center` mà **không** nhích mốc tin cậy; cùng vật ở chỗ mới thì mốc **phải** đi theo;
    cửa sổ kiểm chứng không nạp neo + đối chứng frame bình thường có nạp; `reset()` xoá mốc).

## 📤 Output / Kết quả

- **Gate sau khi sửa review (cây sạch, `git worktree` riêng trên `afce3c2` + 9 file của phiên):**
  `ruff check .` → **All checks passed**; `pytest -q -m "not slow"` → **RC=0, 100 % dấu chấm**.
  4 file liên quan: **185 test pass** (trước phiên, subset tương ứng 129).
- **Gate vòng 2** (sau khi sửa 2 P1 + 3 P2 của review vòng 2): chạy lại trong `git worktree` riêng
  trên `9c40ca4` → `ruff` xanh, `pytest -m "not slow"` **RC=0**, 4 file liên quan **188 test pass**
  (`test_reid` 111 · `test_appearance` 34 · `test_track_identity` 23 · `test_benchmark_reid_longterm` 20).
- **Bẫy đã gặp (ghi vào AGENTS §6):** làn nhanh chạy trong **cây chính** báo **9 test đỏ** ở
  `test_smooth_display`/`test_live_pipeline` với traceback `inspect.getsource()` trả source của hàm
  KHÁC — vì **một phiên khác đang commit + sửa chính các file đó** trong lúc pytest chạy (git log
  nhảy `94f362d → afce3c2` giữa phiên). Cùng code chạy trong worktree riêng: **xanh 100 %**. ⇒ đừng
  kết luận đỏ/xanh từ cây dùng chung.

- `ruff check .` → **All checks passed**.
- `pytest -m "not slow"` (toàn làn nhanh, chạy nền, `~11 phút`) → **RC=0**, 100 % dấu chấm, không
  F/E (`/tmp` log của phiên; chạy bằng `~/miniconda3/envs/samurai/bin/python -m pytest -q -m "not slow"`).
- Riêng 4 file liên quan: `test_reid.py` + `test_track_identity.py` + `test_appearance.py` +
  `test_benchmark_reid_longterm.py` = **185 test pass** (trước phiên subset tương ứng là 129; con số
  171 của bản đầu đã tăng sau khi thêm 14 test cho các P1/P2 của review).
- File thay đổi:
  - `src/appearance.py` — thêm `spread_select()` (hàm thuần, có số đo trong docstring); **3 lượt bốc**
    + khử trùng ô (sau review P2-a/P3-a).
  - `src/reid.py` — dùng `spread_select` ở 2 nhánh; thêm `quyet_dinh_nhan_lai()` + `ncc_dat_cong()` +
    `NHAN_LAI`/`LOAI_BO` (Phase 4) và cho **cả hai cổng** đi qua nó; thêm `_trusted_center` +
    `_duoc_ghi_bo_nho` + `_tin_cay_duoc` + `trusted_center`; chặn `neo.thu` ở frame chưa xác nhận;
    `_tin_cay_duoc` chấm **với neo** thay vì bộ nhớ cuốn (review P1-a).
  - `src/track_identity.py` — `cap_nhat_vi_tri(..., cos_min=)` / `vi_tri_tin_cay` / `TRUST_COS` (chỉ
    còn là mặc định dự phòng); `xoa()` xoá vị trí.
  - `scripts/calibrate_reid.py` — bỏ dòng `reacquired=1, ncc < 0` khỏi phép quét ngưỡng (review P2-b).
  - `scripts/benchmark_reid_longterm.py` — harness mới (thuần CSV, không nạp model); sau review:
    trung bình chỉ trên dòng có số (+`*_n`), `--vang` theo `frame_idx`, `git_rev_csv`,
    `shlex.join`, validate `--vang`.
  - `tests/test_appearance.py` — `TestSpreadSelect` (10 test, có ca `k = 20` đúng ngân sách sản xuất).
  - `tests/test_reid.py` — `TestPhase2LuoiPhuKhapKhung` (2), `TestPhase3BoNhoTinCay` (7),
    `TestPhase4QuyetDinhNhanLai` (**8**: 6 cũ + 2 test tích hợp/đối chứng cho cổng `step`, thay cho
    1 test tự-xanh-giả), 1 test `accept_candidate` với `ncc = -1.0` (tổng 3 class = **17** test).
  - `tests/test_track_identity.py` — `TestViTriTinCay` (11, thêm ca `cos_min` từ nơi gọi).
  - `tests/test_benchmark_reid_longterm.py` — 17 test (cửa sổ vắng, nhận bừa, phục hồi, `None ≠ 0`,
    dòng trống ≠ 0, `--vang` theo frame, provenance theo CSV, CLI nhiều `--csv`, `lenh` từ Python).
  - Artifact: `data/reid_longterm_2026-11-30_metrics.json` (**chưa commit**: `git_dirty_code = true`
    cho tới khi chạy 3 lần/cấu hình trên cây sạch), CSV 2 lượt
    `data/tmp_testbinh/lt_{base,moi}_metrics.csv` (+ `_summary.json`, `_run_info.json`) — hai CSV
    nằm trong `data/` bị gitignore ⇒ **chỉ tái lập trên máy này**.

## 🐞 Vấn đề gặp phải & cách xử lý

- **Bug P0 "nhánh lưới là code chết"** (`accept_candidate` với `ncc = -1.0`): phát hiện khi test
  tích hợp trả `cand_sinh_n = 20` mà `cand_n = 0` dù ô đúng nằm trong danh sách và descriptor
  "oracle" khớp 1,0. Đã sửa + khoá bằng test.
  **ĐÍNH CHÍNH (review độc lập, P1):** câu cũ ở đây viết *"mọi ca mất dấu rồi không nhận lại khi
  không còn template NCC trước hôm nay là do nhánh dự phòng bị chặn"* — **không có bằng chứng**.
  Bug có thật trong code (đo bằng test: `cand_sinh_n = 20`, `cand_n = 0`), nhưng **không clip nào
  trong repo chứng minh nó từng chạy trên phiên thật**: hai CSV của phiên này cho thấy đường đang
  chạy là nhánh **prefilter/template**, không phải nhánh lưới — 274 dòng LOST của `lt_base` có
  `cand_n = 20` ở **260** dòng và `cand_ncc_loai = 0` ở **toàn bộ**; nếu là nhánh lưới với code CŨ
  thì phải ra `cand_n = 0` + `cand_ncc_loai = 20`.
- **Test tự xanh giả (đã sửa)**: `FakeEngineMasks` mặc định trả `bbox = (10,10,50,50)` chứ không phải
  ô của mask ⇒ `neo.thu()` bị cổng `signature_quality_ok` loại (fill 6 %) và test "nạp neo" đỏ vì lý
  do không liên quan. Nay khai `bboxes=` tường minh, có ghi chú tại chỗ.
- **Phase 4 ĐÃ làm — theo hướng (a): tường minh hoá quyết định, GIỮ verify-sau-start.**
  Yêu cầu ghi *"Never initialize SAM 2 using an unverified candidate"*; muốn xác minh TRƯỚC
  `start()` thì phải chấm đặc trưng trên **ô chữ nhật** — đúng thứ AGENTS §6 đã thử và **REVERT**
  ngày 23-11 (mẫu-ô gồm cả nền: `cos(tường, mẫu-ô) = 0,779` vs mẫu-mask 0,457 ⇒ nhận lại sai vào
  tường). Nên không tái lập cơ chế đã bị bác; thay vào đó gom **4 chỗ quyết định** về một hàm thuần
  `quyet_dinh_nhan_lai(cos, ncc, cos_min, ncc_min, hinh_hoc_ok, trung_mat) -> (NHAN_LAI|LOAI_BO, lý do)`
  với thứ tự kiểm đã đo (veto mặt → cosine → hình học → NCC), và cho **cả hai cổng** đi qua nó.
  Lý do thật khiến việc này đáng làm: hai cổng đó đã **lệch nhau** — `_match_object` bỏ qua sentinel
  `ncc = -1.0`, còn khối `if score >= obj_threshold and ncc_ok` trong `step` lại áp `-1.0 >= ncc_min`
  ⇒ nhánh lưới bị loại ở cổng sau dù cổng đầu cho qua. Xác nhận theo thời gian (`_confirm`, 2 frame)
  vẫn ở ngoài hàm vì nó có bộ đếm trạng thái. `ly_do` **chưa** vào CSV: thêm một cột bước-phải-đi-6-chỗ
  (AGENTS §6) là việc riêng, chưa làm khi chưa có người tiêu thụ.
- **Phase 5 ĐÃ có harness + số before/after thật (và kết quả là ÂM TÍNH).**
  - Harness mới: `scripts/benchmark_reid_longterm.py` — thuần CSV, **không nạp model**, tự suy cửa sổ
    VẮNG (`mask_area == 0` liên tiếp ≥ 10 bước) hoặc nhận `--vang A:B`; xuất
    `nhan_lai_sai_trong_vang`, `phuc_hoi_thanh_cong`, `phuc_hoi_buoc_tb`, `phuc_hoi_ms_tb`,
    `so_lan_nhan_lai` (chỉ báo ID switch), kèm `git_rev`/`git_dirty_code`/`lenh`/`do_luc`.
  - Chạy 2 lượt **cùng clip / cùng cờ** (`data/tmp_testbinh/chai_vaolai.mp4`, ô `474,258,113,242`,
    `@192`, `--reid --reid-cue object --reid-obj-threshold 0.75 --reid-obj-ncc-min 0.40`), mỗi lượt
    **một lần** (n = 1) trên **cây sạch** ở hai worktree: `ee1fd0a` ("before") và `5c2cccf` ("after",
    commit tạm trong worktree chứa đúng patch `src/`). 1200 frame mỗi lượt.
  - Kết quả: **không phân biệt được** ở các chỉ số QUYẾT ĐỊNH — `so_buoc 1200`, `so_lan_nhan_lai 3`,
    `so_buoc_vang 273`, `nhan_lai_sai_trong_vang 0`, `phuc_hoi 2/2`, `phuc_hoi_buoc_tb 1,0`,
    `reid_score_tb_khi_nhan_lai 0,89`. **ĐÍNH CHÍNH (review P2):** câu cũ viết "giống hệt nhau ở MỌI
    chỉ số" là SAI so với chính artifact: `phuc_hoi_ms_tb 82,5 → 90,3` và `cand_n_tb` có khác
    (`4,4783 → 4,4375` trong artifact cũ). Đúng phải viết: các chỉ số quyết định bằng nhau, còn
    `ms`/`cand_n_tb` lệch (n = 1 nên **chưa kết luận** được gì từ chênh lệch đó).
  - Vì sao âm tính: 272 bước mất dấu được chấm đặc trưng có `cos` max **0,964**, p95 **0,606**, và
    chỉ **3 lần** ≥ 0,75 — đúng bằng **3 lần** `reacquired`. Nút thắt là **khả năng phân biệt của
    descriptor (cosine)**, không phải bộ sinh ứng viên.
    **ĐÍNH CHÍNH (review P1):** câu cũ suy "nhánh lưới LÀ đường chính" từ `ncc = -1` ở 1194/1200 dòng
    — **đọc sai cột**. `Step.ncc` là `best_ncc`, = −1 khi **không ứng viên nào qua cổng**, xảy ra ở
    CẢ HAI nhánh; bằng chứng ngược ở bullet P0 phía trên (`cand_n = 20`, `cand_ncc_loai = 0` ⇒
    prefilter). Kết luận "nút thắt là descriptor" vẫn giữ, nhưng bằng chứng phải là `cand_n` +
    `cand_ncc_loai`, **không** phải `ncc`.
  - Harness tự tìm cửa sổ vắng `[115,294]` và `[396,488]` — khớp mốc **115–291** đã biết từ log
    29-11 ⇒ mô hình cửa sổ đúng (kiểm chéo, không phải tự khẳng định).
  - Artifact: `data/reid_longterm_2026-11-30_metrics.json` (`git_dirty_code = true`). **Không** công
    bố như số chuẩn cho tới khi script được commit trên cây sạch và chạy **3 lần/cấu hình**.
    **ĐÍNH CHÍNH (review P2):** câu cũ ghi "số tái lập được từ `data/tmp_testbinh/lt_{base,moi}_metrics.csv`"
    — hai CSV đó nằm trong `data/` **bị `.gitignore`** ⇒ **ngoài máy này không tái lập được**. Muốn
    công bố thì phải commit CSV (ngoại lệ hẹp trong `.gitignore`) hoặc chấp nhận "chỉ tái lập trên
    máy này".
  - Artifact **cũ** còn tính sai một đại lượng (review P2): `cand_sinh_n_tb`/`cand_n_tb` lấy trung
    bình trên MỌI dòng nên dòng TRACKING (cột trống) bị tính là 0 ⇒ `4,57` trong khi trung bình trên
    dòng có đo là **20,00** (`cand_sinh_n_n = 274`). Đã sửa harness + có test; artifact cũ **không**
    dùng để trích số.
  - Ghi chú tái lập: `5c2cccf` là **commit tạm trong worktree `/tmp/new_reid`** (chứa đúng patch
    `src/` của phiên này, KHÔNG push) — worktree `/tmp/base_reid` ở `ee1fd0a` là baseline. Hai worktree
    trỏ `data/tmp_testbinh`, `samurai`, `models` bằng symlink; `data/` của worktree là bản checkout
    thật nên phải symlink **đường dẫn con** (`data/tmp_testbinh`), không symlink cả `data/`
    (`ln -sfn` vào thư mục có sẵn sẽ tạo `data/data` — đã gặp và sửa trong phiên).
- **Chưa chạy review độc lập (AGENTS §9.1)** — chưa commit, chưa mở PR; reviewer phải chạy trước khi
  merge. Cũng chưa có artifact đo (`git_dirty_code` hiện là `true` do 5 file bẩn của phiên cổng MẶT),
  nên mọi số đo Phase 5 sau này phải chạy trên cây sạch (worktree) mới được công bố.

## Phase 5b — Đo trên clip CÓ GT: `clip_be2` / `docs/gt/vat_be_vaolai` (30-11)

`chai_tim` không có GT mask và (đo lại) không có chỗ cải thiện, nên chuyển sang bộ GT **đã có sẵn**:
`data/clip_be2.mp4` (444 frame) + `docs/gt/vat_be_vaolai` (11 frame tô tay, **3 frame GT rỗng**
258/270/300 = vật vắng thật). Ô chọn suy từ GT frame 0 = `197,136,135,255` (135×255).

Lệnh mỗi lượt (chạy trên **cây sạch**): `tools/run_live.py --source data/clip_be2.mp4
--bbox 197,136,135,255 --image-size 192 --reid --reid-cue object --reid-obj-threshold 0.75
--reid-obj-ncc-min 0.40 --dump-mask-frames 0,100,258,270,300,344,348,352,380,400,440
--dump-mask-dir data/tmp_be2/<tag>` rồi `scripts/score_miou.py score --gt docs/gt/vat_be_vaolai`.

| đại lượng | base `ee1fd0a` | moi `5c2cccf` |
|---|---|---|
| mIoU (8 frame chấm được) | **0,7252** | **0,7252** |
| mask bịa ở 3 frame GT rỗng | **0/3** | **0/3** |
| mask ngoài GT (tệ nhất) | 6,4 % (20,1 % @440) | 6,4 % (20,1 % @440) |
| `mất dấu` / `so_lan_nhan_lai` | 64/444 · **25** | 64/444 · **25** |
| `cos_truoc_cong` p95 khi mất dấu | 0,856 | 0,856 |

`mIoU` **y hệt tới 4 chữ số** ⇒ Phase 2–4 không đổi chất lượng trên clip này. Con số 0,7252 **không so
được** với 0,8577 của bảng 23-11: ô chọn khác (23-11 suy tay, đây suy từ GT frame 0).

**Mốc "trước" phải khai rõ:** base = `ee1fd0a` (HEAD lúc mở phiên); trong phiên HEAD đã nhảy sang
`94f362d` (commit `cong-mat: run_info …` của phiên khác — 5 file `live_pipeline`/`smooth_display`/
`run_live`/2 test, **không chạm** `reid.py`/`appearance.py`/`track_identity.py`) ⇒ so sánh vẫn chỉ đo
đúng phần Phase 2–4. Lượt `moi` = `5c2cccf` trong worktree `/tmp/new_reid` (commit tạm, **chưa push**);
lượt base trong `/tmp/base_reid`. Cả hai worktree đang `prunable`.

**Hai clip hỏng theo HAI HƯỚNG ngược nhau — đây là lý do "chỉ hạ ngưỡng" không cứu được:**

| clip | `cos` p95 khi mất dấu | số bước `cos ≥ 0,75` | hệ quả |
|---|---|---|---|
| `chai_tim` | **0,606** | 3 / 272 | không nhận lại dù vật có mặt ⇒ **thiếu recall** |
| `be2` | **0,856** | 26 / 39 | nhận bừa khi vật VẮNG ⇒ **thiếu precision** |

Hạ `--reid-obj-threshold` chữa clip thứ nhất và làm clip thứ hai tệ hơn; nâng thì ngược lại. Muốn chữa
cả hai phải đổi **chất** bằng chứng (mẫu đặc trưng mạnh hơn, hoặc xác minh bằng mask thật), không phải
đổi ngưỡng — việc > 4 h ⇒ lập plan 3 ý kiến (§9.2) trước khi code.

**Số quan trọng nhất — mIoU KHÔNG nhìn thấy lỗi này:** trong 93 bước GT-xác-nhận là vắng
(`--vang 253:345`), re-ID tuyên bố "nhận lại" **25 lần = 27 %**, `reid_score` trung bình **0,78** (vượt
ngưỡng 0,75) — mà mIoU vẫn 0/3 mask bịa, vì GT chỉ lấy mẫu **3** frame trong 93 bước đó và mask bịa
rơi vào frame không có GT. ⇒ **mIoU trên 11 frame GT không phải thước đo của lỗi nhận bừa**; phải đọc
cặp `so_lan_nhan_lai` + `nhan_lai_sai_trong_vang`.

**Giới hạn của harness (đã gặp, đã có cờ chữa):** cửa sổ vắng tự dò (`mask_area == 0` liên tiếp) chỉ
còn **18** bước trên `be2` vì chính mask bịa cắt vụn vùng vắng ⇒ `nhan_lai_sai` bị đếm thiếu (1 thay vì
25). Đã có `--vang A:B` để chỉ định theo GT; **có GT thì luôn dùng `--vang`**. Artifact:
`data/tmp_be2/reid_lt_be2_gt.json` (`--vang`) + `data/tmp_be2/reid_lt_be2.json` (tự dò, để đối chiếu) +
`data/tmp_be2/{base,moi}_miou.json`. Script tách `cos` theo vắng/mặt: `data/tmp_testbinh/phan_tich_cos.py`.

## 🔍 Review độc lập (AGENTS §9.1) — vòng 1, đã sửa P0/P1 trong phiên

**Ai review:** một agent **độc lập**, chỉ đọc (không phải phiên viết code). Đã tự chạy lại subset
test và tự tính lại các con số bằng chính code repo.
**Bối cảnh kỹ thuật:** backend `task agent_type=reviewer` **hỏng** (`Failed to create herdr execution
pane … no confirmed lifecycle transition`, 3 lần, cả `reviewer` và `general` — đúng §9.3) ⇒ review
được chạy qua kênh agent khác với prompt "chỉ đọc". **Phải thử lại `task reviewer` trước khi merge.**

**Kết luận của reviewer:** `CHUA MERGE` — 0 P0, **3 P1**, ~8 P2, ~10 P3. Gate lúc review: `ruff`
xanh, 4 file test liên quan **171 pass**.

### Đã sửa trong phiên (P1 + P2 sửa được ≤ 1 giờ)

| # | Nội dung | Sửa ở đâu |
|---|---|---|
| P1-a | `_tin_cay_duoc` chấm với `_obj_refs` (**cửa sổ 8 frame**) nhưng nhãn nói "khớp **neo**" ⇒ cổng chỉ là *liên tục giữa 2 frame*, không phải danh tính | `src/reid.py::_tin_cay_duoc(frame, mask)` chấm `cos_voi_neo(self.neo, …)` ≥ `obj_threshold`; fallback bộ nhớ cuốn CHỈ khi neo chưa đủ `MIN_ANCHORS`. Test mới: `test_cong_theo_NEO_chu_khong_theo_bo_nho_cuon` (dựng neo ĐỎ + bộ nhớ cuốn XANH; cửa sổ "khớp 1,0" mà cổng phải CHẶN) |
| P1-b | Log suy "nhánh lưới LÀ đường chính" từ `ncc = -1` — đọc sai cột | đã đính chính ở 🐞 (bằng chứng đúng: `cand_n` + `cand_ncc_loai` of 274 dòng LOST) |
| P1-c | Số đo trong docstring `spread_select` + docstring `TestPhase2LuoiPhuKhapKhung` **không tái lập được** | đo lại bằng `candidate_boxes`: vật 150×300 → 78 ô, `boxes[:20]` = **20/20 ô** tỉ lệ 112×225, `y2 ≤ 337`, **6/9 ô lưới**; vật 100×100 → **20/20 ô** 75×75, `y2 ≤ 113`, **3/9 ô lưới** |
| P2-a | `spread_select` với `k = obj_top_k = 20` < 27 nhóm ⇒ cỡ LỚN NHẤT chỉ 2/9 ô, mất nửa phải khung. **Vòng 2 bắt tiếp:** bản sửa vòng 1 luân phiên theo vùng ⇒ **18/1/1** (cỡ đúng chỉ ở 1/9 ô) | 3 lượt bốc: **phủ Ô LƯỚI → phủ CỠ Ô → luân phiên theo VÙNG + ưu tiên CỠ ÍT DÙNG của vùng**. Đo lại: `k=20` ⇒ **9/9 ô lưới, phân bố cỡ 10/9/1** (cỡ đúng ở 8/9 ô). Test `test_ngan_sach_san_xuat_k20_phu_du_9_o_luoi` (dùng đúng 20, assert cỡ đúng ở ≥ 8/9 ô) |
| P2-a′ | Hệ quả còn lại của ô lệch cỡ: cùng vật ở 4 góc, IoU ô gần nhất **0,54/0,29/0,34/0,25** (một tỉ lệ: 0,38–0,46) | **Không sửa** — đây là giới hạn hình học của `stride_frac 0,5` × 20 suất (muốn khít phải tăng `top_k`/giảm stride, đắt tuyến tính). Đã ghi vào docstring + AGENTS §6 để phiên sau không tưởng là bất biến |
| P2-b | Sentinel `ncc < 0` bị `calibrate_reid` đọc thành "đã có ncc" ⇒ vô hiệu hoá trục NCC của phép quét ngưỡng | `read_reacquire_events` BỎ dòng `ncc < 0` + in lý do |
| P2-c | Harness: `cand_sinh_n_tb`/`cand_n_tb` tính cả dòng trống là 0 (4,57 vs 20,00) | `_tb_do_duoc()` chỉ lấy dòng CÓ số + thêm `cand_sinh_n_n`/`cand_n_n` vào artifact và bảng |
| P2-d | Cửa sổ vắng tính theo **chỉ số dòng**, `--vang` người dùng viết bằng **số frame** | `cua_so_theo_frame()` dịch frame → dòng + tự khai `cua_so_theo`; `--vang` ngoài dữ liệu/sai định dạng ⇒ thoát mã 2 |
| P2-e | Artifact before/after ghi `git_rev` của **cây chạy harness** cho cả hai lượt | `provenance_cua_csv()` đọc `<stem>_run_info.json` cạnh CSV ⇒ `git_rev_csv`/`git_dirty_code_csv` |
| P2-f | Test `accept_candidate` ≡ `quyet_dinh_nhan_lai` là **tự xanh giả** (cùng một thân) | thay bằng test **tích hợp** `test_nhanh_luoi_qua_duoc_cong_step_khi_ncc_min_bat` (+ đối chứng `test_doi_cong_step_ve_cach_cu_thi_do` khôi phục cách cũ ⇒ ĐỎ) |
| P2-g/h | Log tự mâu thuẫn (Phase 4/5 "chưa làm" vs "đã làm"; "giống hệt MỌI chỉ số"; "tái lập được") | đã sửa 4 chỗ trong file này |
| P3-a | Docstring hứa "mỗi ô tối đa một lần" nhưng khử trùng theo *nhóm* | khử trùng theo **ô** trước khi nhóm + test `test_khu_trung_o_truoc_khi_boc` |
| P3-b | Hai nguồn sự thật cho ngưỡng: `TRUST_COS` (hằng) vs `obj_threshold` (cấu hình) | `cap_nhat_vi_tri(..., cos_min=)`; `ReIdSession` truyền `obj_threshold`; test `test_nguong_lay_tu_noi_goi_khong_dung_hang_so` |
| P3-c | Luật NCC bị chép 2 lần (`quyet_dinh_nhan_lai` + cổng đếm) | một hàm `ncc_dat_cong()` dùng cho cả hai; `NaN` cũng không lọt cổng |
| P3-d | `--vang 5:x` ⇒ traceback; `A > B` ⇒ số bước vang âm; `lenh` không quote | validate + `shlex.join`; test cho cả 3 ca |

### Review vòng 2 (cùng reviewer, sau khi đã sửa vòng 1) — 2 P1 + 3 P2, đã sửa hết

Reviewer tự khôi phục hành vi cũ trong `/tmp` rồi chạy lại để kiểm "test đối chứng có thật sự ĐỎ
không" (không suy đoán). Kết quả vòng 2:

| # | Nội dung | Sửa |
|---|---|---|
| P1-1 | Số **"13/4/3"** trong AGENTS §6 + log **không tái lập**: chạy helper của test ra **18/1/1** (cỡ đúng chỉ ở 1/9 ô) — vì vòng 3 chỉ luân phiên theo *vùng*, các ô đều hoà điểm nên mỗi vùng luôn nhả cỡ nhỏ nhất | Đổi thuật toán: vòng 3 ưu tiên **cỡ ít dùng của từng vùng** ⇒ đo lại **10/9/1**, cỡ đúng ở **8/9** ô. Số trong docstring/AGENTS/log đã thay; docstring ghi thêm dãy IoU 4 góc (0,54/0,29/0,34/0,25) như **giới hạn hình học**, không phải "đã khớp" |
| P1-2 | Test đối chứng `test_cong_theo_NEO_chu_khong_theo_bo_nho_cuon` là **XANH GIẢ**: khung XANH vẽ đúng `self.VAT` nên `_trusted_center` ra cùng giá trị dù cổng cho qua hay không | Vẽ khung XANH ở **chỗ khác** `(200,60,280,160)`, assert `_last_center == (240,110)` và mốc **không** nhích. **Đã tự diễn tập ĐỎ:** khôi phục "chấm bằng `_obj_refs`" ⇒ `assert (240,110) == (80,90)` FAILED |
| P2-1 | Mỗi frame TRACKING gọi `cos_voi_neo` **3 lần** (đo: 2,01 ms/lần ⇒ **+4 ms/frame ≈ +2,8 %** của 142 ms) | `_collect_reference` tính `cos` **một lần** rồi truyền cho `_tin_cay_duoc` + `cap_nhat_vi_tri` ⇒ còn **2 lần/frame** (một lần trong `step` cho `track_cos`) |
| P2-2 | Hệ quả lệch cỡ: 4 góc IoU 0,21–0,25 | Cùng sửa với P1-1 (cỡ đúng ở 8/9 ô) — phần còn lại là giới hạn stride, ghi rõ |
| P2-3 | Harness có **3 ca ra số sai mà im lặng**: cửa sổ chồng nhau (19 vs 12 bước), `--vang 0:9999` phủ cả file + exit 0, `so_buoc_vang` đếm DÒNG trong khi cửa sổ là FRAME | `_gop_cua_so()` gộp cửa sổ chồng; cửa sổ phủ **toàn bộ** file ⇒ **mã 2**, phủ ≥ 90 % ⇒ CẢNH BÁO; thêm `so_frame_vang` + `don_vi_buoc = "DONG_CSV"`. 4 test mới |

P3 vòng 2 đã xử lý: p95 ghi rõ là **nearest-rank** (`#⌈0,95n⌉`, be2 = 0,856; nội suy tuyến tính cho
0,803); dãy 5/10/20/40 px hạ xuống **"~0,95/~0,85/~0,67/~0,50"** (không có probe trong repo);
docstring `test_doi_cong_step_ve_cach_cu_thi_do` nói rõ patch tác động **cả hai** cổng; `n_cham` tăng
theo số lần chấm (không xuất ra CSV — thành nợ telemetry).

### Còn nợ (đã ghi thành việc, KHÔNG bỏ im lặng)

- `trusted_center`/`vi_tri_tin_cay` **chưa có người tiêu thụ** trong `src/` (chỉ test đọc) và
  `_reacquire` không đặt lại mốc ⇒ ticket "nối `trusted_center` vào `_filter_by_radius`/telemetry
  (6 chỗ `status.json`) + set lại trong `_reacquire`". Đây là **code chết có chủ đích** (Phase 3 để
  dành cho Phase 4/telemetry), không phải giấu.
- `ncc = -1` trên dòng `reacquired=1` vẫn mang **nghĩa thứ ba** trong CSV ("được nhận mà không có
  bằng chứng NCC"). Chưa đổi cột (đổi là đổi hợp đồng CSV, phải đi nhiều tầng) — đã chặn đúng chỗ
  gây hại (`calibrate_reid`), phần còn lại thành ticket.
- `_trusted_center` trong cửa sổ kiểm chứng: **đã kiểm, không phải lỗi** — `_collect_reference` chỉ
  chạy lại khi `_verify_left == 0` nên mốc chỉ nhích sau khi xác minh xong.
- `_duoc_ghi_bo_nho()` nhánh `_suspicious` là **belt-and-braces** (đường đó đã `return` sớm từ 23-11)
  — **đã kiểm, không phải lỗi**, nhưng đừng viết là "đã chặn được đường nhiễm qua cờ nghi".

## 📌 Việc cần làm tiếp (Next steps)

- [ ] **Nút thắt KHÔNG phải bộ sinh, và cũng không phải "ngưỡng quá cao/thấp" — là chất lượng bằng
      chứng.** `chai_tim`: `cos` p95 **0,606** (3/272 ≥ 0,75) ⇒ thiếu recall; `be2`: p95 **0,856**
      (26/39 ≥ 0,75) ⇒ thiếu precision, 25 lần nhận bừa trong vùng vắng. Hai hướng ngược nhau ⇒ phải
      làm mẫu đặc trưng mạnh hơn (DINO/CLIP/ViT) **hoặc** xác minh bằng mask thật (verified
      re-anchor/Cutie). Đây là việc > 4 h ⇒ **plan 3 ý kiến trước khi code**.
      *Cách tính p95 (review vòng 2, P3):* **nearest-rank** `#⌈0,95·n⌉` trên các bước mất dấu được
      chấm. Với `be2` (n = 39) nội suy tuyến tính cho **0,803** — chênh đủ lớn nên phải nêu phương
      pháp khi trích số.
- [ ] Cả hai clip chỉ `n = 1` mỗi lượt ⇒ câu "nút thắt là descriptor" đang là **giả thuyết mạnh
      nhất**, chưa phải kết luận: cần **3 lần/cấu hình** mới được tuyên bố.
- [ ] Commit `scripts/benchmark_reid_longterm.py` rồi **chạy lại 3 lần/cấu hình** để artifact đạt
      `git_dirty_code = false` và có `±` (hiện `n = 1` mỗi lượt ⇒ chưa được tuyên bố gì).
- [ ] Quay clip "vắng ≥ 60 s" (clip hiện tại chỉ ~22–28 s vắng) + tô GT mask cho các frame mốc; TC
      "60 s" của đề bài chưa đo được.
- [ ] Đưa `ly_do` của `quyet_dinh_nhan_lai` vào CSV/`status.json` (bước phải-đi-6-chỗ) — người tiêu
      thụ đầu tiên sẽ là chẩn đoán "vì sao không nhận lại".
- [ ] Thử lại `task` agent `reviewer` khi backend hết lỗi (vòng 1 phải chạy qua kênh khác); nếu vẫn
      hỏng thì ghi vào log lần nữa — §9.3 **không** cho phép bỏ bước review.
- [ ] Ticket: nối `trusted_center`/`vi_tri_tin_cay` vào `_filter_by_radius`/telemetry (+6 chỗ
      `status.json`) và đặt lại mốc trong `_reacquire`; đổi `ncc = -1` thành "chưa đo" ở tầng CSV.
- [ ] Ticket: 5 file bẩn của phiên cổng MẶT nên được commit/PR riêng để baseline sạch.

## 📚 Tài liệu tham khảo

- `AGENTS.md` §6 (các kết luận đã đo: 23-11 mẫu-ô bị revert, 29-10 bán kính nở dần, 21-11 chấm
  trước khi nạp neo, 29-11 clip chai tím).
- `docs/task/23-11-2026-*` (plan chọn cơ chế tự tìm lại), `docs/task/29-11-2026-do-o-bam-phu-mat.md`.
- `docs/plan/23-11-2026-chon-co-che-tu-tim-lai.md`.
