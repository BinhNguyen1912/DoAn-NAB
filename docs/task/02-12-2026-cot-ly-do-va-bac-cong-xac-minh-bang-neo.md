# Ngày 02-12-2026 — Cột `ly_do` cho vòng tìm lại + thử (và bác) cổng xác minh bằng neo

## 🎯 Mục tiêu

1. Trả lời P1 của bản review ngoài 30-11: **"phân tích false positive / false negative theo từng điều
   kiện"** — muốn làm được thì artifact phải nói được **cổng NÀO đã giết ứng viên cuối cùng**, chứ
   không chỉ "bao nhiêu ứng viên bị loại".
2. Kiểm chứng đề xuất "cổng xác minh nên chấm bằng **neo bất biến** thay vì bộ nhớ cuốn 8 frame"
   (đề xuất này nhìn rất hợp lý: bộ nhớ cuốn tự so với chính nó). **Đo trước, hứa sau** (AGENTS §6).

## 📥 Input

- Nhánh `feat/nghi-tu-ve-do`, HEAD `dbd3047`.
- Clip + GT: `data/clip_be2.mp4` (441 frame) + `docs/gt/vat_be_vaolai` (11 frame GT người tô,
  `gt_rong = [258, 270, 300]`, vật vào lại ở **344**). Đây là clip duy nhất của repo có GT đánh dấu
  **vật vắng** ⇒ đúng chỗ để đo "mask vẽ trên vùng sai khi vật đã rời khung".
- Ô chọn `197,136,134,254`; `--image-size 192`; `--mask-threshold -1.0`; `--reid --reid-cue object
  --reid-obj-threshold 0.75 --reid-obj-ncc-min 0.40` (giữ nguyên bộ cờ của lần đo 28-11 để so được).
- Code hiện trạng: `src/reid.py` (`ReIdSession.step`, `_match_object`, `quyet_dinh_nhan_lai`,
  `_confirm`, `_verify_ok`, `_abandon_reacquire`), `src/metrics_logger.py` (`CSV_HEADER`).

## 🔨 Công việc đã thực hiện

### 1. Thử cổng xác minh bằng NEO — **ĐO ĐƯỢC LÀ TỆ HƠN, ĐÃ REVERT**

- Cài bản `_verify_ok` chấm `cos_voi_neo(self.neo, …)` khi neo đã đủ `MIN_ANCHORS`, giữ bộ nhớ cuốn
  làm nhánh dự phòng; thêm `Step.verify_nguon` để hai định nghĩa của cùng cột không bị trộn.
- Dựng **worktree sạch** `/tmp/wt-before` tại `dbd3047` (symlink `models/`, `data/`, `samurai/` vì
  chúng bị gitignore) để có nhánh "trước" ở đúng commit, chạy **chèn kẽ** 2 lần/nhánh:

```bash
# trước (worktree @ dbd3047) và sau (cây chính) — cùng lệnh:
.venv/bin/python tools/run_live.py --source data/clip_be2.mp4 --bbox 197,136,134,254 \
  --max-frames 441 --image-size 192 --mask-threshold -1.0 --reid --reid-cue object \
  --reid-obj-ncc-min 0.40 --reid-obj-threshold 0.75 \
  --dump-mask-frames 0,100,258,270,300,344,352,380,400,440 --dump-mask-dir /tmp/masks_<nhánh> \
  --metrics-csv /tmp/<nhánh>.csv
./run miou score --gt docs/gt/vat_be_vaolai --pred-dir /tmp/masks_<nhánh> --out /tmp/miou_<nhánh>.json
```

| nhánh (2 lần/nhánh, **trùng khít**) | frame có mask trong cửa sổ vắng 253–337 | chuỗi liên tiếp dài nhất | nhận lại đúng sau 344 | mIoU |
|---|---|---|---|---|
| **trước** (bộ nhớ cuốn 8 frame) | **25/85** | **1** frame | **f344** | 0,7793 |
| **sau** (neo bất biến) | **74/85** | **73** frame | f348 (**trễ 4**) | (không chấm) |

- Nguyên nhân đọc được từ CSV: `track_cos` (cos giữa mask đang bám và **neo**) của **vùng tường** ở
  f270 = **0,952**, f336 = **0,934** — vượt ngưỡng 0,75 rất xa, nên cổng neo **PASS** vùng sai và hệ
  bám nó 73 frame liền. Còn cos với **bộ nhớ cuốn** ở f266 = **0,636** < 0,75 ⇒ bộ nhớ cuốn mới là
  thứ đang cắt phantom (mỗi lần sống đúng 1 frame).
- ⇒ Trùng **kết luận ÂM TÍNH đã có ngày 21-11** (mask-cos vùng sai 0,752–0,989, không tồn tại θ tách
  được). Bản neo đã revert; `_verify_ok` giữ bộ nhớ cuốn.
- Artifact: `data/verify_neo_2026-12-02_metrics.json` (6 dòng, mỗi dòng có `lenh`/`git_rev`/`do_luc`/
  `loadavg_1m`, schema 1, kèm `canh_bao` về `git_dirty_code`).

### 2. Giữ lại phần có ích: cột `ly_do` (telemetry thuần)

- `src/reid.py`:
  - `Step.ly_do`; hằng `LY_DO_*` (`nhan`, `cho_xac_nhan`, `xac_minh_truot`, `bo_sinh_rong`, `ban_kinh`,
    + 4 giá trị **trùng tên** với `quyet_dinh_nhan_lai`: `trung_mat`, `diem_thap`, `hinh_hoc`, `ncc`).
  - Hàm THUẦN `ly_do_khong_nhan(...)`: trả **cổng SÂU NHẤT mà vẫn còn ứng viên sống rồi bị loại**
    (hình học → cosine → veto mặt → NCC), hoặc `bo_sinh_rong`/`ban_kinh`, hoặc `cho_xac_nhan` khi có
    ứng viên qua MỌI cổng nhưng `_confirm` chưa đủ frame; `None` khi không giải thích được (**không
    bịa lý do**).
  - Bộ đếm theo cổng: `_cand_sau_ban_kinh`, `_cand_trung_mat`, `_cand_diem_thap`, `_cand_hinh_hoc`,
    `_cand_qua_cong` (reset mỗi frame tìm lại). `_reacquire` → `ly_do="nhan"`;
    `_abandon_reacquire` → `ly_do="xac_minh_truot"` (giữ `verify_cos`).
- `src/metrics_logger.py`: `FrameRecord.ly_do` + cột CSV `ly_do` **ở CUỐI**.
- Nối 3 đường: `src/live_pipeline.py` (`_record_from` + 2 chỗ), `src/smooth_display.py` (chốt vào
  snapshot `StampedResult.reid`, cùng luật 30-11).
- Test: `tests/test_reid_ly_do.py` (mới) + cập nhật 4 test "cột cuối" trong `tests/test_metrics_logger.py`.

### 3. Kiểm "không đổi hành vi" (bắt buộc, vì đây là telemetry)

Chạy lại **2 lần** trên cùng clip/cờ sau khi chỉ thêm cột: **trùng khít** bản trước
(26 `reacquired`, cùng danh sách bước, 25/85 frame có mask trong cửa sổ vắng, chuỗi 1, nhận lại đúng
f344, **mIoU 0,7793** ở cả hai, "bịa mask ở frame GT rỗng" 0/3).

## 📤 Output / Kết quả

- `ly_do` chạy thật trên clip be2 (2 lần, trùng khít):

| giá trị | số bước | nghĩa |
|---|---|---|
| `nhan` | 26 | đã `engine.start()` trên ứng viên |
| `xac_minh_truot` | 24 | cổng xác minh loại ngay sau đó ⇒ **24 phantom trong cửa sổ vắng** |
| `cho_xac_nhan` | 27 | qua mọi cổng nhưng chưa đủ `reacquire_confirm` frame |
| `diem_thap` | 10 | cosine dưới ngưỡng |
| TRỐNG | 354 | frame TRACKING (không đi qua vòng tìm lại) |

⇒ Lần đầu tiên chuỗi FP **đọc được ngay trên CSV**: `nhan → xac_minh_truot` lặp 24 lần (cổng NHẬN
cho tường lọt, cổng XÁC MINH dọn 1 frame sau). Trước đây phải suy từ `verify_cos` + `mask_area`.

- File thay đổi:
  - `src/reid.py` — `Step.ly_do`, `LY_DO_*`, `ly_do_khong_nhan`, 5 bộ đếm theo cổng, gán lý do ở
    `_reacquire`/`_abandon_reacquire`/nhánh LOST.
  - `src/metrics_logger.py` — `FrameRecord.ly_do` + cột CSV cuối.
  - `src/live_pipeline.py` — nối `ly_do` qua `_record_from` (2 đường: headless + `run_live`).
  - `src/smooth_display.py` — `_ly_do` trong snapshot `StampedResult.reid` + reset khi chọn lại.
  - `tests/test_reid_ly_do.py` (mới, 25 ca) — `tests/test_metrics_logger.py` — cập nhật 4 test cột cuối
    — `tests/test_smooth_display.py::TestCsvLyDoTheoBuoc` (snapshot `ly_do` theo bước).
  - `data/verify_neo_2026-12-02_metrics.json` (mới) — số của cả ba nhánh, 7 dòng có provenance.
- Lint: `./run lint` → `All checks passed!`. Test: xem mục "Vấn đề" (làn nhanh chạy lại sau khi revert).

## 🐞 Vấn đề gặp phải & cách xử lý

### Review độc lập (AGENTS §9.1)

- **Ai review:** agent con chỉ-đọc `reviewer-ly-do` (spawn qua `tools.agents.spawn`), vì tool
  `task agent_type=reviewer` **chết 2 lần** với `Failed to create herdr execution pane … no confirmed
  lifecycle transition` (đúng lỗi đã ghi ở AGENTS §9.3). Nó tự chạy lại **tất cả** test liên quan
  (59 + 12 file), ruff, và **diễn tập mutation** trên 6 kiểu đảo thứ tự ưu tiên.
- **Kết luận: P0 = 0, P1 = 0, "MERGE ĐƯỢC"** với điều kiện sửa 2 P2 rẻ. Đã sửa hết trong phiên này:

| Mức | Vấn đề | Đã sửa |
|---|---|---|
| P2 | Comment "TRỐNG = frame không đi qua vòng tìm lại" **thiếu 3 nghĩa** (cue MẶT, detector chưa `_confirm`, "có ô mà không cổng nào đếm được") ⇒ lọc `ly_do == ""` sẽ bỏ im lặng đúng ca FN | Comment 4 nghĩa ở `Step.ly_do` + `CSV_HEADER`; **2 test** khoá ca cue MẶT và ca `object_signature = None` |
| P2 | Nhánh backstop veto mặt ở `step()` để `ly_do_khong_nhan` suy từ bộ đếm ⇒ ra `cho_xac_nhan` thay vì `trung_mat` | Ghi thẳng `ly_do_frame = LY_DO_TRUNG_MAT` + test (diễn tập ĐỎ khi bỏ dòng) |
| P2 | `ly_do` đi qua `StampedResult` nhưng **0 test** ⇒ xoá khoá khỏi snapshot không ai báo | `TestCsvLyDoTheoBuoc` (monkeypatch 8 accessor thành `raise`, assert `ly_do` khớp đúng bước); **diễn tập ĐỎ** khi bỏ khoá |
| P3 | `kwargs_qd.pop` làm biến dạng dict tham số hoá | Sao bản sao trước khi `pop` |
| P3 | Thiếu 2 ca thứ tự (`trung_mat` ↔ `diem_thap`, `qua_cong` vs `hinh_hoc`) — mutation M2 lọt | Thêm 2 test |
| P3 | Bộ đếm `cand_*` reset trong khối cue ⇒ frame TRACKING mang số của frame trước, và "chưa chấm" bị ghi thành `0` | Thêm cờ `_da_cham_ung_vien`; frame không chấm ⇒ `cand_n/cand_sinh_n/cand_ncc_loai/cos_truoc_cong = None` (**không** phải 0) + 2 test; **diễn tập ĐỎ** |
| P3 | `xac_minh_truot` có thể đi kèm `verify_cos` TRỐNG | Ghi rõ trong docstring hằng số |
| P3 | Tên `ly_do` có 3 nghĩa trong repo (`shown.csv` của LK, `status.json:suc_khoe.ly_do`, CSV re-ID) | 1 dòng trong `CSV_HEADER` + bullet `AGENTS.md` §6 |
| P3 | `ly_do` chưa vào `summary.json`/`run_info` | Để ở Next steps (không phải telemetry bắt buộc) |

- **Không đổi hành vi sau khi sửa P2/P3:** chạy lại lần 3 trên clip be2 ⇒ **trùng khít** (26
  `reacquired`, 25/85 frame, chuỗi 1, nhận lại đúng f344, cùng phân bố `ly_do`).

### Vấn đề môi trường

1. **Máy này không có `python` trên PATH của Git Bash** (Store alias), `.venv/bin/python` là symlink
   gãy (`/usr/bin/python3.14`). Mọi lệnh lint/test trong log này chạy qua WSL:
   `wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/DOAN-NAB && ./run lint'`.
2. **Làn nhanh pytest rất chậm khi repo nằm trên `/mnt/d`** (9p): ~19 phút thay vì ~30 s. Vì thế
   worktree đo được đặt ở `/tmp` (native fs) — nhanh hơn nhiều.
3. **Tool review độc lập (`task agent_type=reviewer`) chết 2 lần** (`herdr … no confirmed lifecycle
   transition`); sau đó chuyển sang `agents.spawn` (agent con chỉ-đọc) — xem mục review trên.
4. **Đo "trước" phải dựng `git worktree` ở `/tmp`**, không dùng `.scratch` trong cây chính: cây chính
   đang mang chính thay đổi cần đo. Symlink `models/`, `data/`, `samurai/` cho các thư mục gitignore;
   `git_dirty_code` trong `run_info` của worktree vẫn `true` (do symlink) ⇒ **đừng dùng nó để phân
   biệt nhánh**, phân biệt bằng cột `nhan` trong artifact (đã ghi vào `canh_bao`).
5. **Một file rác `./1` (0 byte) trong gốc repo** làm 2 test `open_video_source("1")` đỏ (luật "chuỗi số
   là index webcam **trừ khi** có file thật trùng tên"). Đã xoá; tái hiện được: tạo file tên `1` rồi chạy
   `tests/test_video_source.py`.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] **Đừng** đổi cổng xác minh sang neo (đã bác bằng số). Nếu muốn bắt FP **tại lúc nhận**, phải
      sửa cổng ở `_match_object`/`_confirm` (nơi tường lọt với cos ≥ 0,75 **của bộ nhớ cuốn**), không
      phải cổng xác minh — và phải đo lại theo đúng cách của log này.
- [ ] Dùng cột `ly_do` để chấm FP/FN theo từng điều kiện trên nhiều clip (đây là việc P1 mà cột này
      mở khoá: `Counter(ly_do)` + nhãn người).
- [ ] `cham_o_tren_chai.py` nên đọc thêm `ly_do` để tách "cổng chặn" khỏi "chưa đủ frame xác nhận".
- [ ] Ticket: thêm `ly_do` vào `status.json`/`web` nếu HUD cần hiện lý do (hiện chỉ CSV).

## 📚 Tài liệu tham khảo

- `AGENTS.md` §6 (các kết luận đã đo: mask-cos vùng sai 0,752–0,989; "0/None ≠ đã đo"; cột mới thêm
  ở cuối CSV; mọi cột của một bước lấy từ `StampedResult`).
- `docs/task/23-11-2026-demo-nen-dua-vao-co-che-nao.md` (diễn biến `clip_be2`, 25 lần `reacquired=1`
  trong cửa sổ vắng).
- `docs/task/30-11-2026-chot-so-cong-mat-theo-dung-buoc.md` (luật snapshot `StampedResult`).
- Artifact: `data/verify_neo_2026-12-02_metrics.json`.
