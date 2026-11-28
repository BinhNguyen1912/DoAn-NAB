# Plan 28-11-2026 — Củng cố cổng "nghi đổi đối tượng" (chống bám sang mặt/tường/vùng cùng tông)

> Theo **AGENTS §9.2**: 3 ý kiến độc lập (vòng 1) → phản biện chéo (vòng 2) → người cha chốt.
> Ba ý kiến chạy bằng tiến trình `pi -p --tools read` riêng (session độc lập, đọc-only) vì tool `task`/`vibe`
> không được đăng ký trong phiên này; brief + tóm tắt vòng 1 và toàn văn 3 ý kiến: `/tmp/plan/`.

## 🎯 Câu hỏi cần quyết

Làm gì để hệ **không vẽ mask lên thứ không phải vật** (mặt người, tường/cửa cùng tông, áo, điều hoà) sau khi
vật rời khung hoặc bị che — trong **2 giờ tới**, không train lại model, không GPU, không bắt người dùng chọn
lại vật? Ràng buộc: giữ **7/7 ca báo đúng** đã kiểm, không nới ngưỡng cổng (`max_jump_ratio` 0,25), không bật
re-ID (mIoU 0,4236 vs 0,7794), không dùng `mask_area` làm đại lượng A/B (441/441 bước khác nhau), `vos_ms`
83–103 ms ⇒ mọi chi phí mới phải khai và phải **trừ khỏi đúng pha đã đo**.

## 🧭 Ba góc nhìn (vòng 1 — độc lập, không biết nhau)

### A. Chất lượng & số đo
Bảng phủ 4 ca lỗi × 5 tín hiệu rẻ: **không tín hiệu nào phủ 4/4**; `score` vô dụng (phantom `092343@f249` =
21,37; hai thang 17–22 vs 4–10); ca 24-11 (bám tường 130 bước) **không** tín hiệu rẻ nào tách. Đề xuất R1
ma trận phủ + 3 luật tự tham chiếu chạy offline trên 10 phiên/1 509 frame (2,5 h), R2 bật `track_cos` log-only,
R3 trừ `danh_tinh_ms` khỏi `post_ms`, R4 đóng băng replay thành test, R5 mới được buộc "tự về `ok`" phải có
bằng chứng. Chọn 1 việc: **R1**.

### B. Sản phẩm & bằng chứng bảo vệ
Phát hiện `./run demoip` đang bật **`--tu-do 17`** (tự về "tin cậy") mà **không một số đo nào**: không test,
không `run_info`, không artifact ⇒ đây là thứ duy nhất biến "nghi trung thực" thành "mask tô đặc trên vùng
sai". Đề xuất đo chi phí `--tu-do` bằng replay (1,5 h), ghi `run_info`, viết lại `docs/demo-ngay-mai.md` +
bảng "câu ĐƯỢC/CẤM nói", 3 lần diễn tập, người thứ 2 dán nhãn (hiện **14 261 nhãn, 100 % `nguoi_gan = "binh"`**).
Chọn 1 việc: đo chi phí `--tu-do`.

### C. Độ bền & hiệu năng
Cùng phát hiện, cộng 3 điểm đo: `tu_ve_do_steps` tính bằng **BƯỚC** (17 bước = 1,85–3,45 s tuỳ nhịp 4,9–9,2
bước/s của đường CLI, **không** phải 2,0 s ở 8,5 bước/s — 8,5 là nhịp đường web); `_write_run_info` không ghi
nó; `scripts/replay_latch_settle.py` dựng `IdentityWatch` **không** truyền `round_trip_steps` (mặc định 0,
runtime 2) và không có `tu_ve_do` ⇒ số đã công bố (4,16 % / 16,20 %) là của cấu hình **không ai ship**. Đề xuất
`tu_do` thành giây + envelope vị trí, `build_watch()` dùng chung 5 đường, fail-open cho `watch.update`.
Chọn 1 việc: `build_watch` (replay = runtime).

## ⚔️ Tranh chấp (vòng 2 — phản biện chéo)

| Điểm tranh chấp | A nói | B nói | C nói | Chốt (tôi kiểm) |
|---|---|---|---|---|
| `--tu-do 17` là P0 hay chỉ là thiếu provenance | "P0: `_on_dinh` không bị xoá khi nhảy ⇒ thực tế **1 bước**" | "bug provenance, cần số" | "**đã kiểm, KHÔNG phải lỗi** — `_on_dinh` tự zero-hoá" | **A ĐÚNG, C SAI.** `sed -n 240,360p src/identity_guard.py`: nhánh `if nhay:` `return` **trước** khối `tu_ve_do` (nơi có `else 0`). Chạy máy trạng thái thật: 20 bước êm + nhảy 400 px ⇒ `nghi` **1 bước** rồi `ok`, `chua_xac_minh` = 0. **P0, đã sửa** |
| `track_cos` có được ghi trên đường demo không | "gán cứng `None` ⇒ không ai ghi" | "đã ghi (`smooth_display.py:394-408`, 765/945 dòng)" | "đã ghi, A lỗi thời" | **A SAI** (chỉ đúng cho `live_pipeline.py:270,523` = đường headless). R2 của A mất nửa việc |
| Replay khớp runtime? | "`replay_latch_settle` thiếu `round_trip`" | "thiếu ở `replay_latch_settle` **và** `eval_gate_rules`" | "thiếu ở `replay_latch_settle`" | **B + C đúng, phạm vi B nêu rộng nhất**: `eval_gate_rules.py:197` **và** `:264`. Tức cả con số "7/7" cũng của cấu hình không ship |
| Nghiệm thu "`nghi` ≤ 5 %" | dùng làm điều kiện pool | "ngưỡng phẳng SAI: phiên thật đã 5,3 % (`092953` 17/322)" | "phải in bước/s, không in %" | **B đúng**: so **cùng phiên** với `--tu-do 0`, không dùng ngưỡng tuyệt đối |
| `tu_do` nên về `ok` hay `chua_xac_minh` | để sau | "về `chua_xac_minh` (nét đứt)" | "envelope vị trí" hoặc `chua_xac_minh` | **Chưa chốt — cần người dùng.** Envelope đã bị chính mã đo bác (`identity_guard.py:218-224`: band 0,7–1,6× ⇒ "17 bước: **0 lần** trên `1128-074451`"). Về `chua_xac_minh` thì **trái yêu cầu 28-11** ("tự hết, không bấm phím") ⇒ đây là quyết định của người dùng, không phải của agent |
| `danh_tinh_ms` trừ khỏi `post_ms` | "đủ 6 tầng" | "`post_ms` chỉ có ở `live_tracking` ⇒ 1 chỗ" | "đúng, chưa làm" | **B đúng về phạm vi** (CLI không có `post_ms`), nhưng lỗi có thật: `live_tracking.py:1145` gọi trong cửa sổ `post_ms`, `:1157` chỉ trừ `dump_ms` + `cong_mat_ms` |
| `build_watch()` refactor 5 đường | — | "bỏ trước demo" | "làm ngay (1,5 h)" | **B đúng**: chạm `live_tracking` (web) trước demo là rủi ro không đổi lấy gì; hằng số chung 20 phút đủ cho mục tiêu "số replay tái lập" |

## ✅ Quyết định

- **Chọn 1 — sửa P0 ngay (0,5 h):** `IdentityWatch` xoá `_on_dinh` khi có cú nhảy mới + test khoá
  (`tests/test_identity_guard.py::TestTuVeDoSauCuNhay`, 3 test). **Đã làm** trong commit cùng plan này.
  *Vì sao trước mọi thứ khác:* cờ đang bật trên `./run demoip`, nên "17 bước" thoái hoá thành "1 bước" đúng ở
  ca nó sinh ra để chữa; và nó **âm thầm** (màn hình tô mask đặc lại, không ai biết luật đã chạy sai).
- **Chọn 2 — `run_info` ghi `tu_ve_do_steps` (0,3 h).** Thiếu trường này thì phiên `--tu-do 17` và phiên
  `--tu-do 0` trông y hệt nhau trong artifact — đúng lớp lỗi khối provenance cạnh nó đã ghi cho
  `round_trip_steps`. **Đã làm.**
- **Chọn 3 — replay phải khớp runtime rồi mới công bố lại (1,5 h, việc TIẾP THEO):** thêm `--round-trip/--tu-do`
  vào `scripts/replay_latch_settle.py` **và** `scripts/eval_gate_rules.py` (cả `:197` và `:264`), chạy cấu hình
  ship (`settle 8 · lost_reset 3 · grace 2 · round_trip 2 · tu_do 17`) trên 10 phiên đóng băng + 4 phiên thất
  bại, **đính chính** các số cũ (`4,24 %` · `16,20 %` · `7/7` đo khi `round_trip = 0`).
- **Tiêu chí nghiệm thu (có SỐ):**
  - [x] 3 test mới **đỏ** khi bỏ dòng `self._on_dinh = 0` (đã diễn tập bằng `sed`), **xanh** khi có.
  - [x] 20 bước êm + nhảy 400 px ⇒ `nghi` ≥ `settle_steps` bước, `chua_xac_minh` > 0, `so_lan_tu_ve_do = 0`.
  - [x] `run_info` của một phiên `--tu-do 17` có `tu_ve_do_steps: 17`; phiên `--tu-do 0` có `0`; đường
        `--display` (không `--smooth`) có `null` + cảnh báo. **Làm 28-11 (cuối ngày):** `_canh_bao_co_bi_nuot()`
        in CẢNH BÁO cho mọi cờ cổng nghi mà đường đang chạy không dùng; test `TestCanhBaoCoBiNuot` (5 test)
        ghi `run_info` THẬT qua `_write_run_info` để chứng 3 trạng thái `17`/`0`/`None`. Đọc mã khi làm ô này
        bắt thêm **lỗi cùng lớp**: `_tu_ve_do_steps` chỉ kiểm `args.smooth` ⇒ phiên headless có
        `smooth_display: true` từ YAML khai `17` cho luật chưa chạy (đã thêm guard `_co_cong_nghi`, test đỏ
        khi bỏ — đã diễn tập).
  - [x] Replay với cờ cũ tái lập số 24-11; với cờ ship ra bộ số mới **duy nhất** được phép trích;
        `git_dirty_code = false`. **Đo 28-11 — ĐẠT Ở MỨC TỪNG FRAME:** với đủ 3 núm cũ
        (`--lost-reset 0 --round-trip 0 --tu-do 0`) và `--chi-phien` trỏ artifact 24-11 (39 phiên; 22 đo
        được/4 346 frame): **0/117 dòng lệch**. Đọc **đủ 4 cột** `ẩn / còn-mask / chưa-xác-minh / fire`:
        settle 0 → **1 420 / 1 291 / 0 / 14**; settle 8 → **181 / 147 / 1 239 / 18**; settle 12 →
        **243 / 205 / 1 177 / 18** (trùng khít artifact 24-11). Artifact:
        `data/replay_latch_settle_2026-11-28_tailap2411_metrics.json`. **Phát hiện khi làm:** `round_trip 0
        · tu_do 0` một mình **KHÔNG** tái lập 24-11 — `lost_reset` mặc định nay là 3 (hồi đó 0) ⇒ ra
        940/165/218, lệch 34 % ở settle 0. Nên artifact `data/replay_latch_settle_2026-11-28_cu_metrics.json`
        là **"cũ-một-phần"** (`lost 3 · rt 0 · tu_do 0`, 16,11 %), không phải cấu hình 24-11; nhãn này phải
        nói đúng khi trích.
  - [x] Cấu hình ship trên 48 CSV đã commit: ẩn `4,22 %` · chưa-xác-minh `2,92 %`;
        `git_dirty_code = false` (`data/replay_latch_settle_2026-11-28_metrics.json`).
  - [x] Trên 10 phiên đóng băng/1 509 frame: `fire` 6 và **7/7 ca báo đúng** không đổi; `cham_noi_theo_dt`
        ẩn `3,71 %` · chưa-xác-minh `2,39 %` · đuôi `1,33 %` · vẫn báo ca SAI `1/1`.

- **Bác (để sau không mở lại):**
  - **Envelope vị trí cho `tu_do`** — chính mã đã đo band hình học làm bộ đếm **không bao giờ** đạt ngưỡng
    (0 lần trên `1128-074451`) ⇒ thêm điều kiện = dead code, và người dùng vẫn phải bấm `c`.
  - **3 luật tự tham chiếu (aspect/fill/diện tích) làm việc #1** — §6 đã đo `fill` med 0,77 và `mask_area`
    max 2,0× trung vị trên ca 23-11; cả 3 bất biến với phép **tịnh tiến** ⇒ về mặt toán học **không thể** bắt
    ca 24-11 (ô bò 60–150 px/bước). Làm sau, nhưng là để **đóng bằng số âm**, không phải để cứu.
  - **`verify_cos` / cổng `score` / cổng `ncc` / bật re-ID / nới trần 0,25** — đã bác kèm số ở §6 và plan 23-11, 24-11.
  - **`build_watch()` refactor 5 đường trước demo** — hằng số dùng chung là đủ cho mục tiêu tái lập (20 phút).

## 📌 Việc tách ra ticket

- [ ] `tu_do` **về `chua_xac_minh` thay vì `ok`** — cần người dùng quyết (yêu cầu 28-11 là "tự hết, không bấm
      phím"), và cần nhãn người để chấm `ve_ok_tren_vung_sai` (hiện chỉ 1 người dán).
- [ ] `danh_tinh_ms` (cos + neo) trừ khỏi `post_ms` — lỗi thật, 3 dòng + 1 test theo mẫu `cong_mat_ms`.
- [ ] `--tu-do` đi qua `run_interactive` (hiện nuốt cờ im lặng) + đường web (`live_tracking.py:857` **không** có
      `tu_ve_do_steps` ⇒ web và CLI lệch cấu hình).
- [ ] `so_lan_tu_ve_do`/`so_lan_round_trip` đi đủ 6 tầng + `web/src` (hiện chỉ đếm trong bộ nhớ).
- [ ] Legend tĩnh cho ô nét đứt (chỉ làm nếu đo được `render` p95 tăng < 1 ms).

## 📚 Tham chiếu

- Toàn văn 3 ý kiến + tóm tắt vòng 2: `/tmp/plan/out_{a,b,c}.txt`, `/tmp/plan/r2_{a,b,c}.txt` (phiên này).
- `AGENTS.md` §6 (đặc biệt: "cổng nghi báo đúng 7/7 — đừng nới ngưỡng", "phải tự hạ mức", "`mask_area` hai chế độ").
- `docs/plan/23-11-2026-chon-co-che-tu-tim-lai.md`, `docs/plan/24-11-2026-cong-nghi-bao-oan.md`.
- `src/identity_guard.py`, `scripts/replay_latch_settle.py`, `scripts/eval_gate_rules.py`, `tools/run_live.py`.
- Log ngày: `docs/task/24-11-2026-cong-nghi-tu-ha-muc.md`, `docs/task/24-11-2026-vat-roi-khung-khong-bi-nghi.md`,
  `docs/task/28-11-2026-cong-mat.md`.

## 📈 Kết quả sau khi làm (bổ sung cuối ngày 28-11)

**P1 — replay khớp runtime: XONG.** Hai script nay dựng `IdentityWatch` với đủ hai núm
(`round_trip_steps = DEFAULT_ROUND_TRIP_STEPS` = **2**, `tu_ve_do_steps = DEMOIP_TU_VE_DO_STEPS` = **17** =
giá trị `run:351`), có `--round-trip`/`--tu-do` để tái lập số cũ, và artifact ghi
`round_trip_steps`/`tu_ve_do_steps`/`khop_cau_hinh_ship` + in CẢNH BÁO khi lệch cấu hình ship.

| cấu hình (cùng bộ **CSV đã commit: 31 phiên ĐO ĐƯỢC / 6 002 frame**, settle 8 · lost 3) | ẩn | chưa-xác-minh |
|---|---|---|
| cũ (`--round-trip 0 --tu-do 0`) — số đã công bố trước 28-11 | 4,50 % (270) | **16,11 %** (967) |
| ship (`2`/`17`) | **4,22 %** (253) | **2,92 %** (175) |
> Bộ **chưa commit** trên máy này (20 CSV, 51 phiên / 13 196 frame) cho cùng chiều: 4,58 %/18,28 % → 4,33 %/2,24 % — **không trích**: clone sạch không tái lập được.

Bảng luật (10 phiên đóng băng / 1 509 frame, cấu hình ship): `hien_tai` = `cham_noi_theo_dt` **6 báo · ẩn
3,71 % · chưa-xác-minh 2,39 % · không-tin-cậy 6,10 % · đuôi 1,33 % · 7/7 ca đúng · vẫn báo ca SAI 1/1**;
`theo_dt` **3/7** · `van_toc_lich_su` **6/7** (không-tin-cậy **7,89 %**, bảng 25-11 ghi 26,57 %) ·
`chi_khi_cham_600` **1/7**. ⇒ **Xếp hạng recall KHÔNG đổi** ⇒ kết luận 24-11 "cấm nới ngưỡng / mọi luật
giảm số lần báo đều giảm recall" giữ nguyên — nay đã đo trên cấu hình **thật**.

**Điều phải nói kèm (chưa đo được):** `tu_do 17` chính là thứ kéo "chưa-xác-minh" 16,11 % → 2,92 %, nghĩa là
mask **tô đặc lại** sau 17 bước bám êm — có thể trên VÙNG SAI. Bộ đo này **không** phân biệt "về đúng" với
"về sai" (cần nhãn người trên chính phiên đó) ⇒ **cấm** đọc 2,92 % thành "bám đúng hơn".

**Khoá hồi quy:** `TestCauHinhShip` (4 test; **2 diễn tập**: hạ mặc định hàm ⇒ 1 test đỏ, hạ mặc định CLI ⇒
1 test đỏ) + `TestHangSoCauHinhShip` (dòng `--tu-do` trong `run` vs hằng số).

**Còn nợ (không đổi):** `tu_do` → `ok` hay `chua_xac_minh` vẫn là quyết định của người dùng; `danh_tinh_ms`
trừ khỏi `post_ms`; `build_watch()` gom 5 đường; parity `tu_do` cho đường web (web đang **0**).
