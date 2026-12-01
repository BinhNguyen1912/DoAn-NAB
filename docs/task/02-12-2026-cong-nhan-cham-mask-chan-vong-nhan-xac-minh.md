# Ngày 02-12-2026 — Cổng NHẬN chấm mask (chặn vòng `nhan → xac_minh_truot`)

## 🎯 Mục tiêu

1. Người dùng chỉ ra: chuỗi `nhan → xac_minh_truot` lặp nhiều lần nghĩa là **false positive sinh ở
   cổng NHẬN** (`_match_object`/`_confirm`), nên sửa `_verify_ok`/`cos_voi_neo` là xử lý **hậu quả**.
   Yêu cầu: **kiểm chứng 4 nghi vấn** (điều kiện OR, fallback `ncc = -1`, nhiễm bộ nhớ, xác nhận thời
   gian) trên **source thật**, **chưa** đổi thuật toán.
2. Sau khi kiểm chứng: đặt cổng ở **cổng NHẬN**, đo lại bằng số, review độc lập, ghi log.

## 📥 Input

- Nhánh `feat/nghi-tu-ve-do`, HEAD `dbd3047` → `24bc557` (commit trước phiên này).
- Clip: `data/clip_be2.mp4` (441 frame) + GT `docs/gt/vat_be_vaolai` (11 frame, `gt_rong = 258/270/300`,
  vật vắng **253–337**, quay lại ~338/344); `data/tmp_testbinh/chai_vaolai.mp4` (clip "vật rời khung
  rồi vào lại", GT proxy HSV nhãn tím).
- CSV của lần đo 02-12 (bản **trước**): `/tmp/final1.csv`, `final2`, `final3` (441 dòng).
- Cấu hình đo: `--image-size 192 --mask-threshold -1.0 --reid --reid-cue object
  --reid-obj-ncc-min 0.40 --reid-obj-threshold 0.75`.

## 🔨 Công việc đã thực hiện

### 1. Kiểm chứng 4 nghi vấn (đọc code + đếm trên CSV, không sửa gì)

| Nghi vấn của người dùng | Kết luận | Bằng chứng |
|---|---|---|
| OR: chỉ cần cosine là nhận, bất kể NCC/anchor | **Một nửa**: không có OR — `quyet_dinh_nhan_lai` là **AND** 4 vế; nhưng vế NCC có thể bị **sentinel `-1`** vô hiệu, và **anchor không được dùng ở cổng nhận** | `src/reid.py:263-292`, `:247-258`, `:1200-1201` |
| Fallback `ncc = -1` bỏ qua quá nhiều điều kiện | **Đúng về code, không phải nguyên nhân lần đo này**: 37 dòng prefilter, **0 dòng** nhánh lưới | `/tmp/final1.csv` |
| Nhiễm bộ nhớ (mẫu từ frame chưa xác minh) | **Đúng, phạm vi = DRIFT**: `_collect_reference` chỉ chặn bởi `_verify_left == 0`; `_suspicious` đã được chặn trước `engine.process()` | `src/reid.py:713-714`, `:672` |
| 1 frame tốt là đủ để nhận | **Sai**: `_confirm` đòi 2 frame, IoU ô ≥ 0,3; lỗ thật là **IoU 0,3 giữa hai ô** chứ không phải "1 frame" | `src/reid.py:1035-1047` |

Phát hiện **thứ năm** (không có trong bảng của người dùng) — đây mới là nguyên nhân cơ học:

- Vòng lặp **đúng 3 bước** (`cho_xac_nhan → nhan → xac_minh_truot`), lặp **24 lần** ở f265…334.
- Cổng NHẬN chấm descriptor **ô chữ nhật đặc**, cổng XÁC MINH chấm descriptor **mask SAM**, **cùng**
  ngưỡng 0,75 ⇒ vùng nền: `box_cos` **0,752–0,784** (qua), mask-cos **0,630–0,737** (trượt); ca ĐÚNG:
  **0,908–0,939**.
- 24 frame `nhan` có `state=tracking` + `mask_area` 5 644–21 453 px ⇒ mask SAI **được VẼ** 24 lần.
- Hệ **không có bộ nhớ âm** ⇒ mỗi 3 bước lại nhận lại đúng vùng nền đó.

Đo IoU để chọn thiết kế: 24 ô bị loại rất ổn định (IoU giữa chúng med **0,785**, tâm lệch med 8 px)
nhưng ô vật thật **f344** có IoU **0,5006** với một ô bị loại ⇒ **bác** phương án "chặn theo vùng",
chọn **chấm mask ngay frame `engine.start()`**.

### 2. Cài đặt

`src/reid.py`:

- `_mask_cos(frame, result)` — cos giữa mask của `result` và `_obj_refs`; `None` khi cue mặt / không mẫu
  / mask rỗng / `object_signature` None / **cos không hữu hạn (NaN)**.
- `_verify_ok` dùng lại `_mask_cos` (ngữ nghĩa cũ giữ nguyên).
- `_reacquire(..., kiem_mask=True)`: đo được cos < `obj_threshold` ⇒ `_abandon_reacquire(LY_DO_MASK_THAP)`
  ⇒ Step LOST, **không** trả mask của vùng sai. Cue MẶT gọi `kiem_mask=False`.
- `_abandon_reacquire(ly_do=..., reid_score=...)`; nhánh ứng viên gán thêm `step.cos_truoc_cong`.
- Hằng mới: `LY_DO_MASK_THAP = "mask_thap"`, `DEFAULT_ACCEPT_MASK_CHECK = True` (tắt được bằng tham số
  `accept_mask_check`, không thêm cờ CLI).

`tests/test_reid.py` + `tests/test_reid_ly_do.py`: 7 test mới (5 + 2 bổ sung), `FakeEngineMasks` có
`start_masks` (ném khi cạn hàng đợi — chống "lần 2 tự thành đúng"), `mask_thap` vào parametrize CSV.

### 3. Đo lại (2 lần/nhánh, chèn kẽ, `git_dirty_code = false`)

Nhánh **OFF** = `git worktree --detach /tmp/wt-24bc557` @ `24bc557` (symlink `models/`, `data/tmp_testbinh`,
`data/clip_be2.mp4`, `samurai/`); nhánh **ON** = cây chính @ `5d33f5f`. Artifact:
`data/cong_nhan_mask_2026-12-02_metrics.json` (8 dòng, mỗi dòng có `lenh`/`git_rev`/`git_dirty_code`/
`loadavg_1m`/`do_luc`).

| clip_be2 (441 frame) | OFF | ON |
|---|---|---|
| `nhan` | 26 | **2** |
| `xac_minh_truot` | 24 | **0** |
| `mask_thap` | 0 | 36 |
| `cho_xac_nhan` | 27 | 38 |
| frame TRACKING có mask trong cửa sổ vắng 253–337 | **24** | **0** |
| `reacquired` (frame) | 265,268,…,334,**338**,**344** | **338, 344** |
| mIoU (7/11 frame GT) | 0,7793 | **0,7793** (y nguyên từng frame) |

`chai_vaolai` (400 frame, kiểm không hồi quy): cổng bắn **0 lần** ở cả 2 nhánh, `reacquired=[294]` cả
4 lần, `tren_chai` 206/217, `phu_mat_max` 0,209 ⇒ **không** phải bằng chứng recall.

## 📤 Output / Kết quả

- Triệu chứng chính: **24 → 0** frame vẽ mask trên vùng sai; **không** mất ca đúng (338/344) và **không**
  đổi mIoU.
- Cái giá phải nói kèm: `cho_xac_nhan` 27 → 38 và **36 lần `engine.start()` bị vứt** (~210–280 ms/lần
  — ĐÍNH CHÍNH 02-12: đo lại @192 chỉ **75–97 ms**, xem `data/chi_phi_bi_vu_2026-12-02_metrics.json`)
  ⇒ cổng chặn VẼ, không chặn chi phí; `verify_frames` mất phần lớn sức phân biệt.
- File thay đổi:
  - `src/reid.py` — `_mask_cos`, `_reacquire(kiem_mask)`, `_abandon_reacquire(reid_score)`, hằng mới.
  - `tests/test_reid.py` — `TestCongNhanChamCaMask` (8 test) + `FakeEngineMasks.start_masks`.
  - `tests/test_reid_ly_do.py` — `mask_thap` vào parametrize.
  - `AGENTS.md` §6 — 5 bullet kinh nghiệm mới.
  - `data/cong_nhan_mask_2026-12-02_metrics.json` — artifact 8 dòng.
- Commit: `30c4ee2` (cổng + test) · `5d33f5f` (3 P1 + 2 P2 của review vòng 1) · `404dcb3` (log +
  AGENTS §6 + artifact) · `597c034` (vá 2 test theo review vòng 2 + 3 P2/P3).

## 🐞 Vấn đề gặp phải & cách xử lý

1. **Nhánh OFF ban đầu chạy nhầm code mới**: gọi `python /mnt/d/DOAN-NAB/tools/run_live.py` từ trong
   worktree ⇒ script thêm REPO_ROOT **của nó** vào `sys.path` ⇒ import `src/` của cây chính ⇒ hai nhánh
   ra số **y hệt** (36 `mask_thap` ở cả hai). Phát hiện nhờ đọc `mask_thap` thay vì tin nhãn thư mục;
   sửa bằng `cd <worktree> && <venv>/bin/python tools/run_live.py` (đường dẫn tương đối).
2. **`data/` trong worktree là thư mục thật** (có file track) nên `ln -s` cả `data` bị bỏ qua ⇒ phải
   symlink từng mục; lần đầu `run_live` báo "Không mở được video file".
3. **Review độc lập vòng 1** (agent `reviewer-cong-mask`, đọc-only, `git diff` thật): 0 P0, **3 P1**
   + 5 P2/P3. Đã sửa: (a) `kiem_mask=False` cho cue MẶT (`cue=both` từng bị chấm mask **vật thể** —
   probe của reviewer: `reacquired=False`, `mask_thap`, `verify_cos 0,1996`); (b) `mask_thap` giữ
   `reid_score`/`cos_truoc_cong` (bản đầu trả cứng `-1.0` ⇒ mất chính con số chứng minh "hai thang");
   (c) NaN lọt cổng (`nan < ngưỡng` = False ⇒ nhận bừa).
4. **Review vòng 2** (cùng agent): verdict **MERGE**, 0 P0, nhưng bắt được lỗi **test của chính tôi**:
   hai test mới (cue=both, NaN) **không giết được đột biến** của chúng — test cue=both dùng mask VẬT
   cho cả lần `start()` nhận lại nên cổng pass dù có bị chấm; test NaN chỉ kiểm qua đường nhận (NaN và
   `None` cùng dẫn tới "nhận"). Đã vá: `start_masks[1]` = **vùng nền** + `assert ly_do == LY_DO_NHAN`;
   assert thêm `_mask_cos(...) is None`, `_verify_ok(...) is False`, `_last_verify_cos is None`.
   **Tự diễn tập lại 2 đột biến sau khi vá (đều ĐỎ, rồi phục hồi, `md5` khớp):**
   bỏ `kiem_mask=False` ⇒ `test_cue_both_ung_vien_mat_khong_bi_cham_bang_mau_vat` FAILED;
   bỏ `math.isfinite` ⇒ `test_mask_1px_nan_la_chua_do_duoc` FAILED.
   Reviewer cũng sửa lời tôi viết sai: **chi phí TĂNG** (`engine.start` **26 → 38, +46 %**) chứ không
   phải "không chặn chi phí", và `verify_frames` là **tuyến 2 cho drift** (đừng bỏ vì `xac_minh_truot=0`
   trên 1 clip). Còn nợ: `mask_thap_n` trong `run_info`, `_verify_ok` vẫn chấm chéo mask MẶT khi
   `cue="both"`.
4. `pytest -m "not slow"` toàn repo mất **~15–19 phút** trên `/mnt/d` ⇒ phải chia 4 lô
   (`.scratch/lan_nhanh_chunk.sh`) và chạy nền; chạy trực tiếp trong một lệnh bị cắt ở 300 s.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Cổng chặn **chi phí**: sau `mask_thap` nên có cooldown ngắn (hoặc hạ `reacquire_confirm` cho lần
      thử lại) để 36 `engine.start()` không bị vứt — phải đo cả `reacquired` của ca đúng.
- [ ] `mask_thap_n` trong `run_info` (hiện chỉ đếm được bằng cách đọc CSV) — theo đúng luật "cờ mới đi
      hết đường" nếu cần hiển thị trên web.
- [ ] Đo lại trên **một clip nữa có GT** (ví dụ `binh1`) trước khi tin "không mất recall" là tổng quát.
- [ ] Push nhánh + mở PR (cổng CI `git_rev` sẽ báo `chet` cho `30c4ee2`/`5d33f5f` nếu chưa push).

## 📚 Tài liệu tham khảo

- `AGENTS.md` §6 (5 bullet mới), §9.1 (review độc lập).
- Artifact: `data/cong_nhan_mask_2026-12-02_metrics.json`.
- Log cùng ngày (việc trước): `docs/task/02-12-2026-cot-ly-do-va-bac-cong-xac-minh-bang-neo.md`.
- `docs/gt/vat_be_vaolai` (GT người tô), `scripts/score_miou.py`, `scripts/cham_o_tren_chai.py`.
