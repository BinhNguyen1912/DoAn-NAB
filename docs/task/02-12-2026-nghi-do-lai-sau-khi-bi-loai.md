# Ngày 02-12-2026 — Nghỉ dò lại sau khi cổng NHẬN loại (cắt chi phí 36 → 9 lần `engine.start()`)

## 🎯 Mục tiêu

- Trả nợ lớn nhất của buổi sáng: cổng NHẬN chấm mask (commit `5d33f5f`) đã chặn được mask sai
  (24 → 0 frame) nhưng **chi phí TĂNG**: vòng dò lại chỉ dài 2 bước nên cửa sổ vật vắng 85 bước của
  `clip_be2` tốn **36 lần `engine.start()`** (~260 ms/lần) rồi vứt.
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
| khoảng cách giữa 2 lần bị loại | 3 bước | **8 bước** (= N + `reacquire_confirm`) |

- Frame bị loại: trước `265,268,…,336` (36 lần) → sau `265,273,281,289,297,305,313,321,329` (9 lần).
- `chai_vaolai` (2 lần): `mask_thap = 0`, `reacquired = [294]`, `tren_chai 206/206`, ô phủ mặt 0/196 —
  **không đổi** (cổng bắn 0 lần ở clip này ⇒ chỉ là kiểm không hồi quy, không phải bằng chứng recall).
- **Cái giá phải nói kèm:** ca đúng `f338` cách lần bị loại CUỐI (`f329`) đúng **9 bước** > cửa sổ nghỉ
  **8** bước ⇒ lần này **không** bị trễ, nhưng **biên chỉ 1 bước**. Vật quay lại ≤ 8 bước sau một lần
  bị loại sẽ bị nhận lại **trễ tới 8 bước** (~1,3 s ở nhịp 6,3 bước/s).
- File thay đổi:
  - `src/reid.py` — hằng số `DEFAULT_GOI_LAI_NGHI_BUOC`, `LY_DO_NGHI_GOI_LAI`, `goi_lai_nghi_buoc`,
    `_nghi_goi_lai`, cổng nghỉ trong nhánh LOST, reset ở `start`/`reset`/nhận thành công.
  - `tests/test_reid.py` — `TestNghiDoLaiSauKhiBiLoai` (3 test).
  - `data/nghi_goi_lai_2026-12-02_metrics.json` — artifact 6 dòng.
  - `docs/task/02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` — log này (kèm kết quả review).
  - `AGENTS.md` §6 — 1 bullet mới.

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
- **Review độc lập vòng 3**: xem mục dưới (điền sau khi có kết quả).

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Đo ca "vật quay lại ≤ 8 bước sau lần bị loại" — hiện CHỈ suy ra từ chu kỳ, chưa có ca thật.
- [ ] `mask_thap_n` / `nghi_goi_lai_n` vào `run_info` (hiện phải đếm từ CSV).
- [ ] `_verify_ok` vẫn chấm chéo mask MẶT khi `cue="both"` (cùng lớp lỗi đã sửa ở cổng NHẬN).
- [ ] Cân nhắc `N = k × reacquire_confirm` thay vì hằng số tuyệt đối (chu kỳ thật = N + confirm).
- [ ] Nhánh `feat/nghi-tu-ve-do` **chưa push**, chưa mở PR.

## 📚 Tài liệu tham khảo

- `AGENTS.md` §6 (các bullet 02-12 về cổng NHẬN chấm mask + 2 bẫy `git worktree`).
- `docs/task/02-12-2026-cong-nhan-cham-mask-chan-vong-nhan-xac-minh.md`
- `data/nghi_goi_lai_2026-12-02_metrics.json`, `data/cong_nhan_mask_2026-12-02_metrics.json`
- `src/reid.py` (`_reacquire`, `_abandon_reacquire`, `_mask_cos`, nhánh LOST của `step`).
