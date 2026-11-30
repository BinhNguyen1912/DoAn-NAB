# Ngày 30-11-2026 — Chốt số của cổng MẶT theo ĐÚNG bước (đóng ticket `lech-buoc-smooth-display`)

## 🎯 Mục tiêu
- Đóng ticket `.scratch/cong-mat/ticket-cong-mat-lech-buoc-smooth-display.md`: trên đường `--smooth`, dòng
  CSV của bước N đang mang nguyên liệu cổng MẶT của bước **N+1** (vòng hiển thị đọc `worker.bam_mat()` /
  `worker.do_gan_day()` **sau** publish, mà publish xong worker chạy `kiem()` cho kết quả kế tiếp).
- Trả nợ P2-C của review 30-11 vòng 3: đường CLI không tự khai được "cổng MẶT **CÂM**" (thiếu
  `models/face/*.onnx`) ⇒ `cong_mat: true` + `bam_mat_n: 0` đọc y như "cổng bật, chưa gặp mặt".

## 📥 Input
- Ticket nêu trên + review độc lập 30-11 (3 vòng, xem log `30-11-2026-mat-moi-va-cham-lai-cong-theo-buoc.md`).
- Code liên quan: `src/smooth_display.py` (`InferenceWorker`, `StampedResult`, vòng hiển thị),
  `src/metrics_logger.py` (`CSV_HEADER`, `FrameRecord`), `src/live_pipeline.py` (`_record_from`,
  `InteractiveSummary`), `tools/run_live.py` (`_write_run_info`), `src/face_guard.py` (`CongMat`).
- `AGENTS.md` §6 (kết luận đã đo) + §9.1 (review độc lập bắt buộc).

## 🔨 Công việc đã thực hiện

1. **Chốt số lúc publish (gốc của race)** — `src/smooth_display.py`
   - `StampedResult` thêm 2 field: `bam_mat: bool` và `gan_day: dict` (mặc định `False` / `{}`).
   - `InferenceWorker._loop`: cờ `cham_cong` = "bước này CÓ chấm cổng" (khác với "cổng bị tắt vì ô CHỌN
     phủ mặt"); tại chỗ publish, chốt `self._stamped = StampedResult(..., bam_mat=bam_mat,
     gan_day=_gd_buoc)` với `_gd_buoc = cong.do_gan_day()` **nếu** `cham_cong`, ngược lại `{}`.
     Một khoá, một chỗ ⇒ không còn cửa sổ giữa "publish" và "đọc số".
   - Vòng hiển thị: HUD dùng `bool(stamped.bam_mat)` (bỏ `worker.bam_mat()` ở `:548` cũ), CSV dùng
     `bam_buoc = bool(stamped.bam_mat)` + `_gd = stamped.gan_day or {}` (bỏ 2 lần lấy khoá ở `:597-600` cũ).
   - `InferenceWorker.hieu_luc()` (mới) trả `None` (cổng tắt) / `True` / `False` (cổng CÂM), đọc
     `CongMat.hieu_luc` dưới khoá. Docstring của `bam_mat()`/`do_gan_day()` ghi rõ: chỉ có nghĩa
     "**mới nhất**", không phải của kết quả đang hiển thị.
   - `run_smooth_display` ghi `summary.cong_mat_co_model = worker.hieu_luc()` trong `finally` (fail-open).

2. **Cột `buoc_seq` (dòng thuộc bước nào)** — `src/metrics_logger.py` + `src/live_pipeline.py`
   - `CSV_HEADER` thêm `buoc_seq` ở **CUỐI** (CSV cũ vẫn đọc được); `FrameRecord.buoc_seq: Optional[int]`;
     writer ghi TRỐNG khi `None` ("chưa khai"), không phải `0`.
   - `_record_from(..., buoc_seq=None)`; vòng hiển thị truyền `buoc_seq=stamped.seq`.

3. **`run_info` tự khai cổng CÂM** — `src/live_pipeline.py` + `tools/run_live.py`
   - `InteractiveSummary.cong_mat_co_model: Optional[bool]`; `tools/run_live.py` ghi
     `args._cong_mat_hieu_luc` rồi `cong_mat_hieu_luc=` vào `run_info`, đi qua `_co_cong_nghi` như 4 cờ cổng
     khác (`None` khi cổng không bật / đường headless không dựng `CongMat`).

4. **Đo được cái vừa sửa** — `scripts/do_hieu_qua_cong_mat.py`
   - `_buoc_chi_tiet` mang `buoc_seq` (cùng nguồn khoá với `_tong_hop`/`_kiem_seq` — bài học P0 30-11).
   - Hàm thuần mới `_kiem_seq(buoc)` → `{buoc_seq_co_cot, buoc_seq_n, buoc_seq_lech, buoc_seq_chua_ket_luan}`;
     `_do` gắn vào `tong`. **Đọc kèm cho đúng**: `buoc_seq_lech` đo *vòng hiển thị BỎ một lần publish*
     (bình thường khi vẽ chậm hơn suy luận), **không** phải "race quay lại" — `buoc_seq` sinh từ cùng stamp
     với `bam_mat`/`mat_*` nên dòng lệch vẫn mang đúng số của nó (review vòng 4, P1). `n < 2` ⇒ chưa kết luận.

5. **Test mới (đều đã diễn tập ĐỎ)**
   - `tests/test_smooth_display.py::TestCongMatChotTheoBuoc` (4 test): kết quả `seq N` mang số của bước N;
     snapshot không bị bước sau ghi đè; bước không chấm cổng ⇒ `gan_day == {}`; `hieu_luc()` ra ngoài.
   - `tests/test_smooth_display.py::TestDongCsvKhopBuoc` (1 test, đầu-cuối): mã hoá số bước vào `mat_phu`
     (`phu = n/100`) rồi đọc lại CSV ⇒ `round(mat_phu*100) == buoc_seq` cho **từng** dòng; **monkeypatch 8
     accessor của worker thành `raise`** nên ai quay lại đọc `worker.*()` là đỏ ngay (review vòng 4, P3#4).
   - `tests/test_smooth_display.py::TestMatNKhiCongKhongCham` (1 test): cổng không chấm (`moi = None`,
     `n_mat = 0`) ⇒ `mat_n`/`mat_phu`/`mat_moi` phải TRỐNG trong CSV (review vòng 4, P2#3).
   - `tests/test_run_live_helpers.py::test_run_info_tu_khai_cong_mat_cam` (3 trạng thái + đường headless).
   - `tests/test_hieu_qua_cong_mat.py::TestKiemSeq` (6 test, gồm ca "vòng hiển thị bỏ lần publish" và `n = 1`).
   - `tests/test_metrics_logger.py`: cập nhật header 25 cột cuối + `buoc_seq` TRỐNG khi không khai.

## 📤 Output / Kết quả
- Race đã bị đóng ở **một chỗ duy nhất**: `InferenceWorker._loop` chốt `(bam_mat, gan_day, reid)` vào
  `StampedResult`; HUD và CSV đọc **cùng** một giá trị. Phạm vi là **cả dòng CSV**, không riêng cổng MẶT:
  review vòng 4 **đo** 3/13 dòng của một phiên khoẻ lệch ở 9 cột re-ID ⇒ đã gom nốt vào stamp.
- CSV/`run_info` từ nay tự khai được hai thứ trước đây phải suy: dòng thuộc bước nào (`buoc_seq`), và cổng
  có model hay **CÂM** (`cong_mat_hieu_luc`).
- Diễn tập ĐỎ (gỡ tính năng ⇒ test đỏ, khôi phục ⇒ xanh):
  - bỏ snapshot (`StampedResult` không kèm `bam_mat`/`gan_day`) ⇒ **3 test đỏ**;
  - bỏ nhánh "không chấm cổng ⇒ `{}`" ⇒ **1 test đỏ**;
  - ghi thẳng `mat_n = _gd["n_mat"]` (bỏ lọc `moi is None`) ⇒ **1 test đỏ**;
  - trả `_gd` về `worker.do_gan_day()` ⇒ **1 test đỏ** (nhờ monkeypatch 8 accessor thành `raise`);
  - đổi khoá `_buoc_chi_tiet` về `mat_moi_csv` ⇒ **3 test đỏ** (bài học P0 của phiên trước).
- Cổng kiểm: `./run lint` xanh; làn nhanh `pytest -m "not slow"` **2536 passed, 6 deselected (4:58), thoát mã 0** (chạy lại sau khi xoá `__pycache__`); `./run provcheck` 172 artifact · 0 lệch · 0 CHẾT-MỚI · 0 lỗi schema.
- File thay đổi:
  - `src/smooth_display.py` — snapshot `(bam_mat, gan_day, reid)` lúc publish; `hieu_luc()`; HUD/CSV đọc
    `stamped.*`; `mat_n` TRỐNG khi cổng không chấm; truyền `buoc_seq`
  - `src/metrics_logger.py` — cột `buoc_seq` (cuối) + field `FrameRecord.buoc_seq`
  - `src/live_pipeline.py` — `_record_from(buoc_seq=)`; `InteractiveSummary.cong_mat_co_model`
  - `tools/run_live.py` — `run_info: cong_mat_hieu_luc`
  - `scripts/do_hieu_qua_cong_mat.py` — `_kiem_seq` + `buoc_seq` từng bước
  - `tests/test_smooth_display.py`, `tests/test_metrics_logger.py`, `tests/test_hieu_qua_cong_mat.py`,
    `tests/test_run_live_helpers.py` — test mới/cập nhật
  - `AGENTS.md` (§6: một bullet mới) — quy ước "mọi cột của MỘT bước phải lấy từ `StampedResult`"
  - `.scratch/cong-mat/ticket-cong-mat-lech-buoc-smooth-display.md` — đóng ticket (nháp, không commit)

### Review độc lập (AGENTS §9.1)
- **Vòng 4** (agent riêng, chỉ đọc, `.scratch/rev9_brief.md` → `.scratch/rev9_out.md`): **CHƯA merge**, 1 P1 +
  3 P2 + 4 P3. P1 đúng và đáng giá: `buoc_seq` **không** chứng minh được race (cùng stamp) — đã sửa lại câu
  chữ ở `AGENTS` + docstring `_kiem_seq` (đại lượng đúng là "vòng hiển thị bỏ một lần publish"). P2#2 (9 cột
  re-ID lệch 3/13 dòng) đã sửa bằng cùng mẫu; P2#3 (`mat_n = 0` khi cổng không chấm) đã sửa; P3#4 (test
  đầu-cuối không tất định) đã thành khoá cứng bằng monkeypatch. P3#6 (`hieu_luc = None` chưa tách "chưa dò"
  với "cổng không bật") để lại ticket.
- **Vòng 5** (`.scratch/rev10_out.md`): **CHƯA** — nhưng vì **câu chữ**, không phải code: P1 mới áp **2/3
  chỗ** (comment ngay chỗ phát số `scripts/do_hieu_qua_cong_mat.py` vẫn nói `buoc_seq_lech` phát hiện race, và
  reviewer đo được ca nó gây kết luận sai: 13 dòng khớp hoàn toàn mà `lech = 12`), cộng P2 `tong.buoc_seq_*`
  ra artifact mà thiếu `dinh_nghia` + không in. Xác nhận các mục khác **đã đóng có số**: probe 3/13 → **0/13**
  dòng lệch, `CongMat` thật + model thiếu ⇒ 5 cột TRỐNG, 4 diễn tập ĐỎ đúng số.
- **Vòng 6** (`.scratch/rev11_out.md`): **MERGE ĐƯỢC**, P0 = P1 = P2 = 0. Còn 2 câu comment P3 + 1 nit
  (test `_bang` chỉ chứng nhánh thiếu khoá) — **đã sửa cả ba** trong cùng commit này.

## 🐞 Vấn đề gặp phải & cách xử lý
- **`__pycache__` CŨ trên `/mnt/d` làm 9 test đỏ GIẢ** (và nguy hiểm hơn: `inspect.getsource` trả về thân
  hàm khác ⇒ test "khoá thứ tự" đọc nhầm nguồn). Lần chạy đủ làn nhanh đầu tiên báo 9 FAILED trong
  `tests/test_smooth_display.py`; `find . -name __pycache__ -prune -exec rm -rf {} +` rồi chạy lại ⇒ **xanh
  toàn bộ**. Bài học: sửa file từ phía Windows trong lúc chạy pytest trong WSL thì phải xoá `__pycache__`
  trước khi tin kết quả.
- **Test đầu-cuối lần đầu đỏ vì API sai, không phải vì bug**: `MetricsLogger(<path>)` — constructor chỉ
  nhận `sampler`, đường dẫn thuộc `write_csv()`. Sửa test, không sửa code.
- **Worker cần `LatestFrameSource` chứ không phải `FakeSource` thô** (`self._frames.latest()`); test mới
  phải bọc `LatestFrameSource(FakeSource(...))` rồi `src.start()`/`worker.start()`.
- **Diễn tập ĐỎ ở tầng vòng hiển thị KHÔNG tất định nếu chỉ đổi dòng `_gd`** (cửa sổ race vài ms trên bước
  ~120 ms). Cách làm đúng: monkeypatch 8 accessor của `InferenceWorker` thành `raise` ⇒ đỏ 100 %.
- **Bài học P1 của vòng 4/5: sửa "câu chữ sai" thì phải grep ĐỦ mọi chỗ.** Lần đầu sửa `AGENTS` + docstring
  mà bỏ sót comment ngay chỗ phát số ⇒ vòng 5 vẫn chặn merge, và reviewer còn đo được ca comment đó gây kết
  luận sai (13 dòng khớp mà `lech = 12`). Luật rút ra: sau khi đổi **nghĩa** một đại lượng, `grep` tên nó
  trên toàn repo (code + test + docs + ticket) rồi sửa từng chỗ, đừng sửa chỗ mình nhớ.
- **Chưa đo được "bao nhiêu % dòng lệch" trên phiên thật**: cần một phiên `--smooth` (SAM 2 + nguồn) rồi
  đọc `buoc_seq_lech`; con số "~1 %" trong ticket vẫn là **ước lượng từ code**. Đã ghi vào ticket.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] Chạy MỘT phiên `./run demoip` (hoặc `--smooth` trên clip) sau thay đổi này rồi đọc
      `buoc_seq_lech` trong artifact `scripts/do_hieu_qua_cong_mat.py` ⇒ có số thật thay cho ước lượng 1 %.
- [x] `cong_mat_hieu_luc = None` vẫn có HAI nghĩa ("cổng không bật" và "cổng bật mà chưa dò lần nào") ⇒ thêm
      `cong_mat_cham_n` (số bước cổng đã chấm) để tách (P3 review vòng 4) — ticket
      `.scratch/cong-mat/ticket-hieu-luc-null-hai-nghia.md`. **XONG 30-11 (`94f362d`)** — xem mục "➕ Bổ sung
      cuối phiên" ở cuối file.
- [x] `run_info` (CLI) vẫn thiếu `cong_mat_tat_do_o_chon` (chỉ `status.json` có) ⇒ chọn ô phủ mặt cho ra
      `cong_mat: true` + `hieu_luc: true` + `bam_mat_n: 0` = đọc y "cổng bật, chưa gặp mặt" — ticket
      `.scratch/cong-mat/ticket-run-info-thieu-tat-do-o-chon.md`. **XONG 30-11 (`94f362d`)**.
- [ ] `scripts/cham_cong_mat.py` (replay) chưa đọc `buoc_seq` — CSV trước 30-11 không có cột nên chưa cần,
      nhưng phiên mới thì có thể kiểm chéo thêm một lớp.
- [ ] Đường WEB (`src/live_tracking.py`) vẫn **không** ghi `mat_*` (chỉ có `bam_mat`/`bam_mat_n`) ⇒ muốn
      chấm offline phiên web phải replay; cân nhắc ghi `mat_*` + `buoc_seq` ở đó (việc riêng, > 1 giờ).
- [ ] Chưa push/PR: nếu merge thì **merge commit** (squash làm artifact ghi `git_rev` thành `chet`).

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (bullet cuối: số của cổng MẶT phải lấy từ `StampedResult`), §9.1 (review độc lập).
- Ticket: `.scratch/cong-mat/ticket-cong-mat-lech-buoc-smooth-display.md` (đã đóng, ghi rõ phần còn hở).
- Log phiên trước: `docs/task/30-11-2026-mat-moi-va-cham-lai-cong-theo-buoc.md`.
- `docs/thuoc-do-bam-dung.md` (vì sao `drift_iou`/`stability` không phải thước đo độ chính xác).

---

## ➕ Bổ sung cuối phiên 30-11 — đóng 2 ticket P3 (commit `94f362d`) + review vòng 12

**Input:** hai ticket P3 từ review vòng 4/5 —
`.scratch/cong-mat/ticket-hieu-luc-null-hai-nghia.md` và `ticket-run-info-thieu-tat-do-o-chon.md`.

**Xử lý (5 file, +243/−5):**

- `StampedResult.cham_cong` (chốt lúc publish, cùng khoá với `bam_mat`/`gan_day`/`reid`) +
  `InteractiveSummary.cong_mat_cham_n` + `run_info.cong_mat_cham_n` = số bước **ĐÃ PHÁT** mà cổng MẶT
  được HỎI (⇒ **cận dưới** của số lần `CongMat.kiem()`; vòng hiển thị bỏ publish là cơ chế **đã biết
  nhưng CHƯA có số** — `buoc_seq_lech` vẫn ở mục Next steps).
  → **ĐÍNH CHÍNH (xem "Bổ sung 13")**: nay đếm ở **WORKER** (`InferenceWorker.cham_cong_n()`), nên con số
  này KHÔNG còn là "cận dưới" và **có thể lớn hơn `processed`**; `None` = chưa đo (không có cổng hoặc
  phiên ném trước khi gán). Đọc câu ở bullet này theo nghĩa **cũ**, đừng trích nó làm định nghĩa hiện hành.
- `InferenceWorker._tat_do_o_chon` (sticky, gán **dưới lock** như `_bam_mat`) + accessor
  `tat_do_o_chon()` + `InteractiveSummary.cong_mat_tat_do_o_chon` + `run_info.cong_mat_tat_do_o_chon`.
- Cả hai khoá đi qua **cùng** guard `_co_cong_nghi` như 5 cờ cổng khác ⇒ đường headless ra `None`,
  không phải `0`/`False`.

**Output / Kết quả đo được:**

- `./run lint` → **All checks passed**. `pytest -m "not slow"` → **exit 0, 100 %, 2 skipped** (chạy trên
  cây trước bản sửa comment/lock); sau đó chạy lại `tests/test_smooth_display.py` +
  `tests/test_run_live_helpers.py` → **92 passed**.
- **4 diễn tập ĐỎ**: bỏ dòng `_tat_do_o_chon = True` ⇒ **2** test đỏ; `cham_cong=False` lúc publish ⇒
  **2** đỏ; bỏ guard `_co_cong_nghi` ⇒ **1** đỏ; buộc `cham_cong` vào `mask.any()` ⇒ **1** đỏ
  (`test_mask_rong_van_la_buoc_cong_duoc_hoi`, thêm trong vòng 12).
- Định nghĩa phải nhớ (ticket A **đã đính chính** câu "không thể" của chính nó): `cham_n = 0` +
  `hieu_luc = null` ⇒ phiên thoát **trước khi chọn ô**; `cham_n > 0` + `null` ⇒ cổng **sống** nhưng chưa
  bước nào dò tới YuNet (mask rỗng / ô suy biến).

**Vấn đề & cách xử lý:**

- **Review độc lập vòng 12**: công cụ `task` (backend herdr) **treo 45 phút, không trả kết quả** ⇒ theo
  §9.3 chuyển sang tiến trình `pi -p --provider mistral-bridge --tools read,bash` (session riêng, chỉ đọc;
  lần đầu gọi provider `mistral` bị **402 hết hạn mức**, phải chỉ định `mistral-bridge`). Kết quả:
  **MERGE ĐƯỢC**, **0 P0**, 1 P1 + 2 P2 + 5 P3 — đã sửa hết phần sửa được:
  - **P1** ticket tự khai "Log: … mục bổ sung cuối phiên" mà mục đó **chưa tồn tại** ⇒ chính là mục này
    (và Next steps đã đánh `[x]`).
  - **P2** `cham_n` bị gọi là "số bước cổng được HỎI" trong 4 comment, trong khi nó là "số bước **ĐÃ
    PHÁT** mà cổng được hỏi" ⇒ sửa cả 4 (AGENTS §6 + docstring + vòng hiển thị + `run_info`).
  - **P2** đường web có **đường thứ hai** tắt cổng (nút `confirm`, `src/live_tracking.py:2439`) mà
    **không** đặt `cong_mat_tat_do_o_chon` ⇒ hai artifact cùng tên khác nghĩa. Sửa là **quyết định nghĩa**
    (một cờ hay hai cờ, có đổi schema) ⇒ mở ticket
    `.scratch/cong-mat/ticket-web-confirm-tat-cong-khong-khai.md`, và **ghi rõ hở này** trong docstring.
  - **P3** câu "`bool(gan_day)` cũng nói đúng điều đó" ngược lý do ⇒ viết lại ("`gan_day` rỗng là do
    **caller** gán `{}`, `do_gan_day()` không bao giờ rỗng").
  - **P3** ghi `_tat_do_o_chon` ngoài lock trong khi accessor đọc dưới lock ⇒ gán dưới lock.
  - **P3** dòng bảng `cham_n > 0` + `hieu_luc = null` chỉ xảy ra khi `_can_chon_cong = False` ⇒ ghi chú
    vào ticket, đừng trích như "ca đã gặp".
  - **P3 (đã sửa)** thiếu test **mask rỗng** — đúng ca làm "hỏi ≠ dò được mặt" có nghĩa ⇒ thêm test.
  - **P3 (chưa sửa)** `cham_cong` không vào CSV ⇒ `run_info.cong_mat_cham_n` chưa tái lập được offline.
- **Cây làm việc có việc của PHIÊN KHÁC**: `src/reid.py`, `src/appearance.py`, `src/track_identity.py` +
  3 test tương ứng (mtime 13:54–14:09) ⇒ `git status` trông như "diff của tôi có 10 file". **Không đụng**;
  commit `94f362d` stage đúng 5 file của mình (`git diff --stat` sau commit chỉ còn việc của phiên kia).
  Cũng vì thế **không chạy** `./run demoip` hôm nay (máy đang bận + `--smooth` import `reid` đang sửa dở).
- **`nohup … &` trong `wsl -e bash -lc` không tạo được file log** (tiến trình chết cùng shell, `/tmp/lane12.log`
  không tồn tại dù `echo $!` in ra PID) ⇒ chạy làn nền bằng `tools.process.start` của harness.

**Next steps (bổ sung):**

- [ ] `cham_cong` vào `metrics_logger` (cột CSV) để `run_info.cong_mat_cham_n` **tái lập được** từ artifact.
- [ ] `.scratch/cong-mat/ticket-web-confirm-tat-cong-khong-khai.md` — quyết một cờ hay hai cờ rồi sửa đủ
      6 tầng như AGENTS §6 dặn.

### Review vòng 12b (delta `94f362d..afce3c2`, tiến trình `pi -p` độc lập): MERGE ĐƯỢC, 0 P0, 3 P2 + 3 P3

Đã sửa hết:

- **P2** ba comment mới viết "vòng hiển thị bỏ publish là **chuyện đã đo** (`buoc_seq_lech`)" — trong khi
  chính log này còn `[ ]` cho việc đo đó ⇒ đổi thành "cơ chế đã biết nhưng **CHƯA có số**" (đúng bẫy
  "0/None ≠ đã đo"). Sửa ở `src/live_pipeline.py`, vòng hiển thị, và mục "Xử lý" ở trên.
- **P2** việc sửa "ĐÃ PHÁT" chưa hết: còn **5 chỗ** (`AGENTS.md` ×2, docstring `hieu_luc`, comment gán
  `args` trong `tools/run_live.py`, ticket A) ⇒ sửa nốt.
- **P2** `.scratch/cong-mat/` **chưa được track** trong khi repo đã track 75 file `.scratch` ⇒ 6 đường dẫn
  trong code/docs trỏ vào file **không tồn tại trên clone sạch**. Nay **đã `git add .scratch/cong-mat/`**
  trong cùng PR (5 ticket).
- **P3** `AGENTS.md` chép bảng ba trạng thái mà thiếu điều kiện `chon()` **chưa chạy**
  (`_can_chon_cong = False`) ⇒ bổ sung.
- **P3** comment ở nhánh 2b nói **ngược** code ("chỉ chấm khi model THẬT SỰ trả mask") ⇒ viết lại: cổng
  vẫn được **HỎI** ở mọi bước, chỉ việc **ẨN** mới cần mask thật.
- **P3** số dòng lệch (`2436` vs `2439`, `968` vs `964`) ⇒ bỏ số dòng, giữ tên hàm.
- **P3** test đầu-cuối dùng trần **30 tick** hiển thị ⇒ nâng `>= 200` để không đỏ oan khi máy đói CPU.

Cổng sau khi sửa (cây đã commit): `ruff check .` **All checks passed**; `pytest -m "not slow"` **exit 0**
(100 %, 2 skipped); `tests/test_smooth_display.py` + `tests/test_run_live_helpers.py` = **92 passed**.

## ➕ Bổ sung 13 (kết quả review `task` vòng 12 đến MUỘN — sửa 1 P2 + 3 P3)

Tool `task` (`mx2w6npd-8dac`) trả kết quả **sau** khi việc đã đóng bằng đường `pi -p`. Verdict **MERGE
ĐƯỢC, 0 P0 / 0 P1**, nhưng có **1 P2 đúng và nặng**: `cong_mat_cham_n` đếm ở **vòng hiển thị** còn
`hieu_luc` đọc từ **worker** ⇒ hai nguồn cho hai khoá của cùng một câu hỏi ⇒ `hieu_luc: true` +
`cham_n: 0` vẫn xuất hiện khi phiên dừng giữa lúc publish và lúc tiêu thụ — tức đúng vẻ ngoài "phiên
thoát trước khi chọn ô" mà cờ này sinh ra để loại. Đã sửa:

- `InferenceWorker.cham_cong_n()`: đếm Ở LUỒNG SUY LUẬN (`self._cham_cong_n += 1` đặt ngay trong
  `with self._lock:` cạnh `self._bam_mat`) ⇒ **cùng nguồn** với `hieu_luc()`; vòng hiển thị **không**
  còn cộng `cong_mat_cham_n`. Hệ quả mới phải đọc kèm: số này **có thể LỚN HƠN `processed`** (không bị
  chặn bởi nhịp vẽ) và trả **`None`** khi không có cổng.
- **P3-3**: `run_info.cong_mat_cham_n` mặc định **`None`** (trước là `0`) ⇒ phiên ném trước khi đo không
  bị ghi thành "đo được 0 bước".
- **P3-6**: `finally` tách **3 `try` độc lập** (trước gộp 1) ⇒ `tat_do_o_chon()` ném không xoá
  `hieu_luc` tốt thành `None`.
- **P3-7**: bỏ `assert cham_cong == bool(gan_day)` — đẳng thức đó chỉ đúng vì `do_gan_day()` không bao
  giờ rỗng, đúng chi tiết mà cờ này sinh ra để **không** phụ thuộc.
- **P3-2**: "tắt cổng cho cả phiên" → "đã TẮT cổng (từ bước chọn ô đó tới lần chọn lại)" cho khớp tính
  sticky (`CongMat.reset()` mở lại cổng).
- Test mới `TestChamCongNDemOWorker` (2 ca): đếm được **dù không vòng hiển thị nào tiêu thụ**, và
  `cham_cong_n() is None` khi không có cổng. **Diễn tập ĐỎ**: bỏ `self._cham_cong_n += 1` ⇒
  `test_dem_du_khong_ai_tieu_thu` đỏ (`assert 0 >= 3`), đã khôi phục (grep lại thấy 1 dòng cộng).
- Test end-to-end đổi `== processed` → `>= processed` + `cong.n - 1 <= cham_n <= cong.n`: lần chạy đầu
  **đỏ thật (3 vs 4)** vì phép cộng nằm trong lock **sau** lời gọi `kiem()` ⇒ bước cuối đang bay lúc dừng
  không kịp cộng. Đó là hành vi đúng, không phải bug — nhưng để `==` thì test flaky.

**Chưa sửa (ticket `ticket-do-luong-cong-mat-ba-duong.md`):** `scripts/do_hieu_qua_cong_mat.py` tự định
nghĩa `tat_do_o_chon` kiểu thứ ba (`bool(cong.cho_phep_bam_mat)` = giá trị **hiện tại**, không sticky) và
không ghi `cong_mat_cham_n`; và **không có test** khoá dây `summary → args._cong_mat_*` — đúng lớp lỗi
28-11 (`bam_mat` sống 7 tầng rồi chết ở HTTP mà e2e vẫn xanh).

**Xác minh:** `ruff check .` = **All checks passed**; `pytest tests/test_smooth_display.py
tests/test_run_live_helpers.py` = **94 passed**; làn nhanh đầy đủ (`pytest -m "not slow"`) chạy lại sau
khi sửa hết ⇒ **exit 0** (100 %, 2 skipped).

## ➕ Bổ sung 13b (review độc lập vòng 13 trên `19e746d` — 1 P2 + 5 P3, đã sửa hết)

Review chạy bằng **subagent Vibe** (`tools.agents.spawn`, tên `rev13`) vì đường `pi -p` hỏng: provider
`mistral-bridge` không được discover (`Unknown provider`, `--list-models` chỉ ra provider `mistral` =
allowance API đã cạn 402), và tool `task`/`vibe` không có trong runtime này. Verdict: **MERGE ĐƯỢC,
0 P0 / 0 P1 / 1 P2 / 5 P3**. Tất cả đã sửa:

- **P2 (đúng, do chính tôi tạo ra)**: comment mới của `StampedResult.cham_cong` khai nó là "cờ TỪNG BƯỚC
  để dòng CSV/ảnh HUD của bước N nói đúng chuyện của bước N" — **sai**: `metrics.log()` không nhận khoá
  này, `visualizer.render()` cũng không, chỉ có test đọc. Đã viết lại: "hiện **CHƯA** vào CSV lẫn HUD (nợ
  P3-8); đừng trích nó như số đã có trong artifact". (Không thêm test khoá `"cham_cong" not in
  CSV_HEADER`: nó sẽ chặn chính bản sửa P3-8.)
- **P3 (thứ tự đọc số)**: 3 khoá được đọc **trước** `worker.stop()` ⇒ `cham_n` hụt 1 (bước đang bay).
  Nay `worker.stop(); frames.stop()` **trước**, rồi mới đọc ⇒ **số chốt**.
- **P3 (đếm lệch khi `kiem()` ném)**: phép cộng nằm **sau** lời gọi `kiem()` ⇒ bước làm `kiem()` ném
  được tính là "đã hỏi cổng" nhưng **không được đếm**. Nay cộng **ngay chỗ hỏi** (`cham_cong = True`,
  dưới lock), trước khi gọi `kiem()`.
  ⇒ Hai sửa trên làm **bỏ hẳn dung sai ±1**: test end-to-end và test worker giờ assert
  `cham_n == cong.n` (trước là `cong.n - 1 <= cham_n <= cong.n`).
- **P3**: comment "`0` ⇒ chưa bước nào được hỏi (… không thể mâu thuẫn với `hieu_luc`)" **sai ở ca ô CHỌN
  phủ mặt**: `chon()` đã `detect()` ⇒ `hieu_luc = true` mà cổng bị tắt ⇒ `(true, 0, true)`. Đã sửa 2
  comment + thêm **dòng thứ tư** vào bảng trạng thái của ticket A + test khoá cả bộ ba
  (`test_o_chon_phu_mat_thi_cong_tat_va_khai_ro` nay assert `cong_mat_co_model is True`).
- **P3**: `bam_mat_n` vẫn đếm ở **vòng hiển thị** còn `cham_n` đếm ở **worker** ⇒ đã thêm cảnh báo vào
  docstring `cham_cong_n`: **cấm** lấy `bam_mat_n / cham_n` làm "tỉ lệ cổng hoạt động".
- **P3**: cùng file log này còn 2 định nghĩa (bullet "ĐÃ PHÁT … cận dưới" ở mục Xử lý) ⇒ đã thêm dòng
  **ĐÍNH CHÍNH** ngay tại chỗ trỏ xuống mục này.

**Đã kiểm, không phải lỗi** (review tự xác nhận): không đếm trùng/âm; `CongMat.kiem()` **không** có lock
bên trong nên không thêm lock lồng ⇒ không deadlock; headless/không bật cổng ra `None` cho **cả 3** khoá;
không còn chỗ nào đọc `summary.cong_mat_cham_n` như `int`; test mới không flaky (lặp **3 lần** 7/7 xanh;
`worker.stop()` có `join(3.0)`).

**Xác minh sau khi sửa:** `ruff check .` All checks passed · 2 file test **94 passed** (với `== cong.n`) ·
**diễn tập ĐỎ mới**: bỏ `self._cham_cong_n += 1` ⇒ **3** test đỏ (trước chỉ 1, vì đã siết đẳng thức), đã
khôi phục · làn nhanh đầy đủ (`pytest -m "not slow"`) sau khi sửa ⇒ **exit 0**, 100 %, 2 skipped.
