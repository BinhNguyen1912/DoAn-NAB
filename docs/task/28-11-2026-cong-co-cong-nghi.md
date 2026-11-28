# Ngày 28-11-2026 — Củng cố cổng "nghi đổi đối tượng": plan 3 ý kiến + sửa P0 `--tu-do`

## 🎯 Mục tiêu
- Trả lời câu hỏi còn treo từ các phiên trước: *"vật rời khung thì hệ bám sang mặt/tường — chữa gốc bằng gì?"*
  bằng **plan 3 ý kiến + phản biện** theo AGENTS §9.2, không đoán.
- Sửa mọi thứ plan phát hiện là lỗi thật **trước** khi bàn tới cơ chế mới.

## 📥 Input
- Nhánh `feat/nghi-tu-ve-do` @ `9fd3159` (cổng MẶT + `IdentityWatch` 3 trạng thái + `--tu-do 17` trên `./run demoip`).
- `AGENTS.md` §6 (các kết luận đã đo, 4 ca bám nhầm: `demoip_1121-121732`, `1123-092343`, `1124-193026`, `1125-121456`),
  `docs/plan/23-11-2026-chon-co-che-tu-tim-lai.md`, `docs/plan/24-11-2026-cong-nghi-bao-oan.md`.
- Yêu cầu người dùng (28-11): "tự hết, **không bấm phím**" ⇒ `--tu-do`; và "không bắt chọn lại vật".

## 🔨 Công việc đã thực hiện
1. **Review độc lập phần sửa của vòng 2/3/4** (`ac06ddd..a6ab12e`): `task` và `vibe` **không được đăng ký** trong
   phiên này (`unsupported top-level tool`), `vibe -p --auto-approve` bị managed config khoá
   (`enable_auto_approve = false`) ⇒ theo §9.3 chạy reviewer bằng **tiến trình `pi -p --tools read` riêng**
   (session độc lập, đọc-only; diff chuẩn bị sẵn ra file). Kết quả: **0 P0 · 0 P1 · 3 P2 · 9 P3**; đã sửa cả 3 P2
   + 2 P3 trong commit `9fd3159` (xem log `docs/task/28-11-2026-cong-mat.md`, mục "Vòng 5").
2. **Plan 3 ý kiến (§9.2)** — 3 tiến trình `pi -p --tools read` song song (góc nhìn Chất lượng&số đo / Sản phẩm&
   bằng chứng / Độ bền&hiệu năng), rồi **vòng 2 phản biện chéo** (gửi cả 3 bản tóm tắt cho cả 3). Toàn văn:
   `/tmp/plan/{out,r2}_{a,b,c}.txt`. Quyết định + điểm tranh chấp: `docs/plan/28-11-2026-cong-co-cong-nghi.md`.
3. **Kiểm tay điểm tranh chấp quyết định** (A nói P0, C nói "không phải lỗi"): đọc `src/identity_guard.py:240-360`
   và chạy máy trạng thái thật ⇒ **A đúng**: nhánh `if nhay:` `return` **trước** khối `tu_ve_do` (nơi có phép
   `else 0`) nên `_on_dinh` **không** bị xoá khi có cú nhảy.
4. **Sửa P0** `src/identity_guard.py`: thêm `self._on_dinh = 0` trong nhánh cú nhảy mới + comment nêu số đo.
5. **Ghi provenance** `tools/run_live.py`: thêm `_tu_ve_do_steps(args)` + `tu_ve_do_steps=` vào `run_info`
   (`None` khi không phải đường `--smooth` — "đường này không dùng cờ", KHÔNG phải 0).
6. **Test bắt hồi quy** `tests/test_identity_guard.py::TestTuVeDoSauCuNhay` (3 test) và **diễn tập test cắn**:
   `sed` bỏ dòng sửa ⇒ 2 test **ĐỎ** (`AssertionError: 17 bước mới về, không sớm hơn` / `assert 1 == 0`),
   khôi phục ⇒ **49 passed**.

## 📤 Output / Kết quả
- **Số đo bug (máy trạng thái, cấu hình ship `settle 8 · lost_reset 3 · grace 2 · round_trip 2 · tu_do 17`):**

  | chuỗi | trước khi sửa | sau khi sửa |
  |---|---|---|
  | 20 bước bám êm → nhảy 400 px | `nghi` **1 bước** rồi `ok` (`chua_xac_minh` = 0) | `nghi` 8 bước → `chua_xac_minh` → `ok` ở bước 17 |
  | 5 bước bám êm → nhảy 400 px | tự về ở bước **12** (cộng dồn 5 bước cũ) | tự về đúng bước **17** kể từ cú nhảy |

  ⇒ `--tu-do 17` trên `run:351` đang thoái hoá thành "tự về sau **1 frame**" đúng ở ca nó sinh ra để chữa
  (bám êm rồi trôi sang vùng khác) ⇒ mask tô đặc trên vùng sai gần như ngay lập tức.
- 3 ý kiến độc lập **cùng** chỉ ra: mọi số cổng đã công bố (`7/7` · `4,24 %` · `16,20 %`) đo bằng
  `IdentityWatch` dựng **thiếu `round_trip_steps`** (mặc định 0, runtime 2) và **không có** `tu_ve_do_steps`
  ⇒ là số của một cấu hình **không ai ship** (`scripts/replay_latch_settle.py:91`, `scripts/eval_gate_rules.py:197,264`).
- File thay đổi:
  - `src/identity_guard.py` — xoá bộ đếm `_on_dinh` khi có cú nhảy mới (P0)
  - `tools/run_live.py` — `_tu_ve_do_steps()` + `run_info.tu_ve_do_steps`
  - `tests/test_identity_guard.py` — `TestTuVeDoSauCuNhay` (3 test, đã chứng minh đỏ khi bỏ phép sửa)
  - `docs/plan/28-11-2026-cong-co-cong-nghi.md` — plan 3 ý kiến + tranh chấp + quyết định + việc bác
  - `docs/task/28-11-2026-cong-co-cong-nghi.md` — log này

## 🐞 Vấn đề gặp phải & cách xử lý
- **Tool review/plan không có trong phiên** (`task`, `vibe` đều "unsupported top-level tool") ⇒ §9.3: không được
  bỏ bước, nên dùng `pi -p --tools read` (tiến trình + session riêng, chỉ đọc). Ghi lại cách làm ở đây để phiên
  sau không tưởng là "đã review bằng task".
- **`python` trong Git Bash là stub Microsoft Store** ⇒ lần diễn tập "test cắn" đầu tiên **im lặng không chạy**
  (in "Python was not found" ở stderr) và tôi suýt đọc thành "test vẫn xanh". Phải dùng `.venv/bin/python` qua
  `wsl -e bash -lc`, và luôn đọc `returncode`/stderr.
- **Ba ý kiến mâu thuẫn nhau ở đúng điểm quyết định** ⇒ không chọn theo "2 phiếu": đọc mã + chạy máy trạng thái.
  Kết quả: A đúng, C sai (C khẳng định "đã kiểm, không phải lỗi" — nhưng chỉ đọc dòng `else 0` mà không thấy
  nhánh `return` phía trên).
- **Chưa quyết** `tu_do` nên về `ok` (như hiện tại, đúng yêu cầu "không bấm phím") hay `chua_xac_minh`
  (trung thực hơn nhưng phải bấm `c`) ⇒ để người dùng quyết, đã ghi vào ticket của plan.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Replay khớp runtime rồi công bố lại (1,5 h)**: thêm `--round-trip/--tu-do` vào `scripts/replay_latch_settle.py`
      **và** `scripts/eval_gate_rules.py` (cả `:197` và `:264`), chạy cấu hình ship trên 10 phiên đóng băng +
      4 phiên thất bại, **đính chính** số cũ. Tiêu chí: cờ cũ tái lập từng frame số 24-11; cờ ship ra bộ số mới;
      `fire` + 7/7 ca đúng không đổi; `git_dirty_code = false`.
- [ ] Người dùng quyết `tu_do` → `ok` hay `chua_xac_minh` (cần nhãn người để chấm `ve_ok_tren_vung_sai`).
- [ ] `danh_tinh_ms` trừ khỏi `post_ms` (lỗi thật, 3 dòng + 1 test theo mẫu `cong_mat_ms`).
- [ ] `--tu-do` đi qua `run_interactive` (đang nuốt cờ im lặng) + web (`live_tracking.py:857` không có `tu_ve_do_steps`).
- [ ] `so_lan_tu_ve_do`/`so_lan_round_trip` đi đủ 6 tầng + `web/src`.
- [ ] Tách PR: nhánh 20 commit / 3 285 dòng (bỏ `data/`: G1 34 · G2 26 · G3a 1 625 · G3b 400 · G3c 348 · G3d 440)
      ⇒ đề xuất 4 PR, trong đó PR "lõi cổng MẶT" vượt hạn mức 400 dòng nên phải ghi lý do trong PR body.

## 📚 Tài liệu tham khảo
- `docs/plan/28-11-2026-cong-co-cong-nghi.md` (plan của ngày), `docs/plan/_template.md`
- `AGENTS.md` §6, §9.1, §9.2, §9.3; `docs/thuoc-do-bam-dung.md`; `docs/demo-clip-va-o-chon.md`
- `src/identity_guard.py`, `scripts/replay_latch_settle.py`, `scripts/eval_gate_rules.py`, `tools/run_live.py`

## 🔁 Bổ sung cuối ngày 28-11 — replay khớp runtime (P1 của plan) + đính chính số

**Input.** Plan 28-11 chốt P1: hai script replay dựng `IdentityWatch` **thiếu** `round_trip_steps`
(0 trong khi runtime 2) và **không có** `tu_ve_do_steps` (0 trong khi `./run demoip` 17) ⇒ `7/7` ·
`4,24 %` · `16,20 %` là số của cấu hình **không ai chạy**.

**Xử lý.**

1. `src/identity_guard.py`: thêm `DEMOIP_TU_VE_DO_STEPS = 17` (một nguồn duy nhất cho giá trị `run:351`
   truyền) + đính chính khối comment "Vẫn CẤM … tự tin lại" (đã bị 28-11 vượt qua khi ship `--tu-do`).
2. `scripts/replay_latch_settle.py`, `scripts/eval_gate_rules.py`: `replay()`/`chay()`/`khop_nhan()` nhận
   `round_trip_steps`/`tu_ve_do_steps`, **mặc định = cấu hình ship**; thêm `--round-trip`/`--tu-do` để tái
   lập số cũ; artifact ghi `round_trip_steps`, `tu_ve_do_steps`, `khop_cau_hinh_ship` + in CẢNH BÁO khi lệch.
3. Test: `TestCauHinhShip` (4 test — mặc định phải là 2/17 **và** hành vi phải đổi theo; `--tu-do 0` tái lập
   số cũ + có cảnh báo; chính chữ ký `replay()` cũng phải mang mặc định ship) + `TestHangSoCauHinhShip`
   (đọc `run`, so `--tu-do N` với hằng số). Các test cũ khoá hành vi `settle_steps` nay truyền `**CU`
   (`round_trip_steps=0, tu_ve_do_steps=0`) tường minh.

**Output (số đo trên cây sạch, `.venv/bin/python`).**

| cấu hình (cùng bộ CSV đã commit: 31 phiên ĐO ĐƯỢC / 6 002 frame, settle 8 · lost 3) | ẩn | chưa-xác-minh |
|---|---|---|
| cũ (`--round-trip 0 --tu-do 0`) | 4,50 % (270) | **16,11 %** (967) |
| ship (`2`/`17`) | **4,22 %** (253) | **2,92 %** (175) |
> Bộ **chưa commit** trên máy này (20 CSV, 51 phiên / 13 196 frame) cho cùng chiều: 4,58 %/18,28 % → 4,33 %/2,24 % — **không trích**: clone sạch không tái lập được.

Bảng luật (10 phiên đóng băng / 1 509 frame, cấu hình ship): `hien_tai` = `cham_noi_theo_dt` **6 báo · ẩn
3,71 % · chưa-xác-minh 2,39 % · không-tin-cậy 6,10 % · đuôi 1,33 % · 7/7 ca đúng · vẫn báo ca SAI 1/1**;
`theo_dt` **3/7** · `van_toc_lich_su` **6/7** (không-tin-cậy 7,89 %, bảng cũ ghi 26,57 %) · `chi_khi_cham_600`
**1/7** ⇒ **xếp hạng recall không đổi** ⇒ kết luận "cấm nới ngưỡng" giữ nguyên, nay đo trên cấu hình thật.

**Diễn tập test cắn:** hạ `tu_ve_do_steps` mặc định của `replay()` về 0 ⇒ `test_ham_replay_cung_phai_co_mac_dinh_ship`
đỏ (`assert 0 == 17`); hạ mặc định `--tu-do` của argparse về 0 ⇒ `test_mac_dinh_la_cau_hinh_ship` đỏ
(`CHƯA XÁC MINH 23` thay vì 8/9). Khôi phục ⇒ 66 test xanh, `ruff` sạch.

**Cái giá phải nói kèm.** `tu_do 17` chính là thứ kéo "chưa-xác-minh" 16,11 % → 2,92 %: mask **tô đặc lại**
sau 17 bước bám êm, có thể trên VÙNG SAI. Bộ đo này không phân biệt "về đúng" với "về sai" (cần nhãn người
trên chính phiên đó) ⇒ **cấm** đọc 2,92 % thành "bám đúng hơn".

**Artifact.** `data/replay_latch_settle_2026-11-28_metrics.json` (cấu hình ship; **48 file đã commit /
31 phiên ĐO ĐƯỢC / 6 002 frame**; 20 CSV chưa commit bị loại bằng `--chi-csv-da-commit`) ·
`data/replay_latch_settle_2026-11-28_cu_metrics.json` (`--round-trip 0 --tu-do 0`, **cùng pool** — cột
"cũ" của bảng trên) ·
`data/eval_gate_rules_2026-11-28_metrics.json` (10 phiên đóng băng, cấu hình ship) — cả ba có
`round_trip_steps`, `tu_ve_do_steps`, `cau_hinh_duong`, `nguon_loc`, `git_dirty_code: false`.

## 🧪 Review độc lập — 2 vòng (§9.1), kết quả và nợ

**Cách làm:** tool `task`/`vibe` không đăng ký trong phiên này và `vibe -p --auto-approve` bị managed
config khoá ⇒ chạy reviewer bằng **tiến trình `pi -p --tools read`** riêng (session độc lập, chỉ đọc,
diff ghi sẵn ra tệp). Reviewer tự đọc mã/artifact, không nhận kết luận của tác giả.

**Vòng 1** (diff `9d77640..3486dda`): **0 P0 · 2 P1 · 5 P2 · 5 P3 — VERDICT: chưa merge được.**
P1: (a) `lenh` ghi `--glob data/demoip_*_metrics.csv` nhưng pool chỉ dùng 48/68 file ⇒ chạy lại ra 51
phiên thay vì 31 mà không cảnh báo; (b) cột "cấu hình cũ" (4,50 %/16,11 %) **không** có artifact đã
commit. P2: `scripts/eval_gate_rules.py` không có test nào; `khop_cau_hinh_ship` là nhãn SAI cho đường
web; `_round_trip_steps` thiếu guard `_co_cong_nghi` (phiên headless khai cổng chưa chạy) và cờ không
được forward xuống `run_interactive`; log ghi sai "(cấu hình ship, **51 phiên**)".
⇒ Đã sửa hết trong `01449ff` (thêm `scripts/provenance_csv.py`, `duong_dung_cua_cong()`, 3 file test
mới/sửa) + sinh lại 3 artifact trong `29a0140`.

**Vòng 2** (diff `3486dda..29a0140`): reviewer kết luận **cả 2 P1 + 4 P2 của vòng 1 = ĐÓNG** (kiểm từng
dòng, đối chiếu JSON), **VERDICT: merge được**, còn 4 P2/P3 mới:
- **đã sửa ngay:** nhãn `web` → `khong-tu-do` (`--display` không `--smooth` cũng dựng cổng với (2,0) nên
  nhãn "web" là sai); lệnh mẫu trong docstring thiếu `--chi-csv-da-commit` (copy-paste ra artifact không
  tái lập được); test bộ lọc chưa chạm nhánh file-ngoài-repo; test regex `--tu-do` sẽ đỏ oan nếu thêm
  target `web` có `--tu-do 0`.
- **tạo ticket:** **#57** — `loc_da_commit` lọc theo INDEX, **chưa** loại CSV *đang bị sửa* (nửa còn lại
  của P1); **#58** — dòng forward `round_trip_steps` chưa có test canh (gỡ dòng đó 84 test vẫn xanh).
- **Điều kiện merge phải nhớ:** artifact ghi `git_rev` của commit trên nhánh ⇒ **merge bằng
  merge-commit, KHÔNG squash** (squash làm rev chết ⇒ job CI "git_rev của artifact" đỏ — đúng bẫy
  25-11 đã ghi trong AGENTS §6). Nếu buộc squash thì phải sinh lại 3 artifact trên `main`.

## 🔁 Bổ sung cuối ngày — đóng 2 ô nghiệm thu còn lại của plan (Chọn 2)

**Input:** plan `docs/plan/28-11-2026-cong-co-cong-nghi.md` còn 2 ô chưa tick ở mục "Tiêu chí nghiệm thu":
`run_info` phải ghi `tu_ve_do_steps` (kèm cảnh báo khi cờ bị nuốt), và replay cờ cũ phải tái lập được số
24-11.

**Xử lý:**

1. `run_info` đã có `round_trip_steps`/`tu_ve_do_steps` (từ `_round_trip_steps`/`_tu_ve_do_steps`) — thiếu
   đúng phần **cảnh báo**. Thêm `tools/run_live.py::_canh_bao_co_bi_nuot(args, duong)`, gọi ở 2 chỗ đã biết
   đường (`_run_display` → `smooth`/`display`; `_run_headless` → `headless`), in
   `CẢNH BÁO: bỏ qua --tu-do 17 — chỉ có tác dụng khi có --smooth (run_info sẽ ghi null)`, cùng câu cho
   `--settle-steps` / `--lost-reset` / `--round-trip-steps` / `--max-jump-ratio` ở đường headless. Chỉ cảnh
   báo khi người dùng **truyền** cờ.
2. **Lỗi cùng lớp tìm được khi đọc mã:** `_tu_ve_do_steps` chỉ kiểm `args.smooth`, **không** kiểm
   `_co_cong_nghi` ⇒ phiên headless có `smooth_display: true` (bật từ YAML) khai `tu_ve_do_steps: 17` cho
   một luật **chưa từng chạy**. Đã thêm guard, đúng mẫu `_settle_steps` (24-11) và `_round_trip_steps`
   (28-11).
3. Test `tests/test_run_live_helpers.py::TestCanhBaoCoBiNuot` (5 test): ba trạng thái `run_info` ghi qua
   **`_write_run_info` thật** (`17` khi `--smooth --tu-do 17` · `0` khi smooth không truyền cờ · `None` khi
   `--display` không `--smooth`), cảnh báo in/không in đúng đường, mặc định im lặng.

**Output:** `./run lint` sạch · **103 test** trong 5 file liên quan xanh (`test_run_live_helpers` 27,
`test_identity_guard`, `test_replay_latch_settle`, `test_eval_gate_rules`, `test_provenance_csv`).
Diễn tập chứng test **cắn**: bỏ guard `_co_cong_nghi` khỏi `_tu_ve_do_steps` ⇒
`test_run_info_ghi_dung_ba_trang_thai` **ĐỎ**; khôi phục ⇒ xanh.

## 🧪 Vòng review thứ 3 (commit `49647c5`) + tái lập 24-11 ở mức TỪNG FRAME

**Review vòng 3** (diff `0080359..49647c5`, tiến trình `pi -p --tools read` độc lập): **0 P0 · 0 P1 · 2 P2 ·
5 P3 — VERDICT: merge được**. Reviewer tự chạy lại `ruff` + 103 test và tự diễn tập "test có cắn" (thay
`_tu_ve_do_steps` bằng bản cũ **trong bộ nhớ**, không sửa file ⇒ `run_info` ra `0` thay vì `None`).

Đã sửa trong commit này:

- **P2** — câu khuyên cho `--tu-do` dùng chung cho mọi đường: khi `smooth_display: true` (từ YAML) thì
  `args.smooth` ĐÃ `True` ⇒ khuyên "thêm `--smooth`" là khuyên điều **không cứu được** (thứ thiếu là
  `--display`). Nay lý do chọn theo đường: `headless` / `display` + smooth-từ-YAML / còn lại.
- **P2** — `--cong-mat` vẫn bị nuốt **im lặng** trên đường headless (cờ của chính việc 28-11): `run_info`
  ghi `cong_mat: null` mà người chạy tưởng đã bật ⇒ thêm vào cảnh báo.
- **P3** — `--lost-reset` không phải tên cờ thật (`--lost-reset-streak`), trước chỉ chạy được nhờ viết tắt
  argparse ⇒ dùng tên đầy đủ trong thông điệp + test; `--box-smooth-tau-ms` cũng bị nuốt ⇒ khai luôn; cảnh
  báo headless in **trước** khi mở nguồn (nguồn hỏng thì trước đây không có dòng nào); sửa câu nói quá
  "`tu_ve_do_steps` từng ghi 17" → "**sẽ** ghi 17" (lỗ hổng tiềm ẩn: `configs/default.yaml` đang
  `smooth_display: false` nên chưa lệnh nào đi qua).

**Tái lập 24-11 ở mức TỪNG FRAME — ĐẠT.** Chạy
`replay_latch_settle.py --glob 'data/demoip_*_metrics.csv' --chi-phien
data/replay_latch_settle_2026-11-24_metrics.json --settle 0,8,12 --lost-reset 0 --round-trip 0 --tu-do 0`
(39 phiên của artifact 24-11, tất cả đã commit; 22 phiên đo được/4 346 frame): **0/117 dòng lệch** (39
phiên × 3 settle). Đọc **đủ 4 cột** `ẩn / còn-mask / chưa-xác-minh / fire`: settle 0 → **1 420 / 1 291 /
0 / 14**; settle 8 → **181 / 147 / 1 239 / 18**; settle 12 → **243 / 205 / 1 177 / 18** — trùng khít
artifact 24-11. Artifact: `data/replay_latch_settle_2026-11-28_tailap2411_metrics.json`.

**Phát hiện khi làm (đã ghi vào AGENTS §6 + plan):** `round_trip 0 · tu_do 0` **một mình KHÔNG** tái lập
24-11 — hồi đó `lost_reset` mặc định là **0**, nay là **3** ⇒ ra 940/165/218 (lệch **34 %** ở settle 0). Nên
"cấu hình cũ" phải nêu **đủ 3 núm**, và artifact `data/replay_latch_settle_2026-11-28_cu_metrics.json`
(`16,11 %`) là **"cũ-một-phần"** (`lost 3 · rt 0 · tu_do 0`), **không** phải cấu hình đã công bố 24-11.

## 🧪 Vòng review thứ 4 + `--chi-phien` (để artifact TÁI LẬP ĐƯỢC)

**Review vòng 4** (diff `49647c5..d3fc16c`, tiến trình `pi -p --tools read` độc lập): **2 P1 · 2 P2 · 4 P3
— VERDICT: merge được sau khi sửa**. Hai P1 đều đúng và đều là lỗi của tôi:

1. `run_info` vẫn khai `cong_mat` / `bam_mat_n` / `box_smooth_tau_ms` khi `--smooth` mà **KHÔNG** `--display`
   (phiên đi headless, `_co_cong_nghi = False`) ⇒ đúng lớp lỗi mà cả nhánh này tồn tại để đóng, và **trái với
   chính câu cảnh báo mới in ra** (`bam_mat_n: 0` là bẫy "0 ≠ chưa đo"). Nay cả 3 biểu thức qua
   `_co_cong_nghi`; test `test_cong_mat_bam_mat_box_smooth_qua_co_cong_nghi` khẳng định `None` cho cả 3.
2. Nhãn cột số tái lập **sai**: tôi viết "ẩn / còn-mask / fire" nhưng số thứ hai của settle 8/12 là
   **chưa-xác-minh** (`147` và `205` mới là còn-mask) ⇒ đã sửa thành **đủ 4 cột** ở cả AGENTS §6, plan và
   log. Đây đúng cặp đại lượng mà §6 cấm gọi lẫn.

P2/P3 đã sửa: `--box-smooth-tau-ms` bị nuốt trên `--display`; thông điệp in `--cong-mat True` cho cờ
boolean (copy vào lệnh là argparse báo `unrecognized arguments`); đuôi "(run_info sẽ ghi `null`)" in cả khi
phiên không có `--metrics`; bỏ nhánh `elif` không bao giờ chạm; thêm test canh cảnh báo in **trước** khi mở
nguồn.

**P2 còn lại — claim tái lập không chạy được bằng một lệnh:** đã thêm `--chi-phien <artifact>` cho
`scripts/replay_latch_settle.py` (lọc theo `phien` của artifact cũ, khai `chi_phien` trong payload, **từ
chối** khi artifact không có danh sách) ⇒ claim "0/117 dòng lệch" nay tái lập bằng **một** lệnh, không phải
copy 39 CSV vào thư mục tạm. Artifact: `data/replay_latch_settle_2026-11-28_tailap2411_metrics.json`.

## ⛔ NỢ: review vòng 5 CHƯA CHẠY ĐƯỢC (hết budget API) ⇒ nhánh chưa merge-ready

Sau khi sửa 2 P1 + 2 P2 của vòng 4 (commit `50f82db`, artifact `d35f19c`), bước §9.1 yêu cầu **review lại
phần vừa sửa**. Lần này **không chạy được**: tiến trình `pi -p --tools read` trả
`Mistral API error (402): {"type":"billing_api_budget_exhausted"}` — hạn mức Vibe đã cạn. Đây là lỗi hạ
tầng, không phải bỏ bước; nhưng theo §9.4 thì **chưa được báo "xong"**.

**Đã tự xác minh (không thay được review độc lập):**

- `ruff check .` = *All checks passed*.
- Làn nhanh đầy đủ (`pytest -m "not slow"`): **2 394 test** thu thập (`--co -q`), lần chạy đầy đủ chạm
  **100 %** với chỉ `.` và **một** `s` (skip) — **không có `F`/`E`** nào (pytest in `F` xen trong dòng tiến
  độ). Dòng tổng kết `N passed` **không lấy được**: tiến trình nền qua `nohup wsl` bị ngắt đúng lúc kết
  thúc, hai lần liền. Muốn con số chính xác thì chạy `./run test` ở terminal thật.
- Artifact `data/replay_latch_settle_2026-11-28_tailap2411_metrics.json`: `git_rev 50f82db`,
  `git_dirty_code false`, `chi_phien = {giu 39, bo 9}`, `nguon 39`, `tong` = **1420/1291/0/14**,
  **181/147/1239/18**, **243/205/1177/18** — khớp **từng số** với artifact 24-11 và với 4 cột trong
  AGENTS §6 / plan / log.
- Test cắn: `test_canh_bao_in_TRUOC_khi_mo_nguon` **ĐỎ** khi bỏ lời gọi cảnh báo (đã diễn tập rồi khôi
  phục); `TestCanhBaoCoBiNuot` + `TestCauHinhShip` chiếm 9 test trong làn nhanh.

**Việc phải làm trước khi merge:** chạy review độc lập trên `d3fc16c..d35f19c` khi có lại budget, hoặc
người phụ trách tự review rồi ghi rõ "miễn review vòng 5" vào log.
