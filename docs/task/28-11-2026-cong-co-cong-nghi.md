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
