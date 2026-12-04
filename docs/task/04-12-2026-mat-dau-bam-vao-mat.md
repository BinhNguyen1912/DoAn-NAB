# Ngày 04-12-2026 — Sửa lỗi "mất dấu rồi bám vào khuôn mặt"

## 🎯 Mục tiêu
- Sửa lỗi người dùng báo: *"khi mất dấu nó lại focus vào mặt của tôi"* (phiên `demoip_1204-083301`).
- Sửa ở **tầng bám**, không phải tầng vẽ — vì mask sai còn được nạp vào ký ức của model nên "vá tầng vẽ" thì frame sau vẫn ăn tiếp.

## 📥 Input
- Phiên thật: `data/demoip_1204-083301_metrics.csv` + `_run_info.json` + `_web.mp4` (269 bước, 29,6 s, `git_rev 10b9183`, `--no-reid`, `image_size 192`, `mask_threshold -1.0`, `--cong-mat` bật).
- Mã SAMURAI: `samurai/sam2/sam2/modeling/sam2_base.py:671-693, 855-874`, config `samurai/.../sam2.1_hiera_t.yaml:126-130`.
- Design doc có sẵn: `docs/research/12-identity-gated-long-term-object-tracking-design.md` §1.3–1.4, §3.1.

## 🔨 Công việc đã thực hiện

### 1. Chẩn đoán bằng số (không suy đoán)
Đọc CSV của phiên thật, tách theo `mask_area` + `mat_phu` (cổng MẶT đã ghi sẵn từng bước):

| Đại lượng | Số đo |
|---|---|
| Frame có mask được vẽ | **201/269** |
| Trong đó ô bị MẶT phủ ≥50% | **23 frame (11,4%)** |
| Frame có mask mà `score ≤ 0` | **25**, trong đó **23 là ô phủ mặt** |
| `score` ô phủ mặt | **−0,54 … −1,00** |
| `score` ô đúng vật (f0–60, f152–268) | trung vị **3,85**, p05 **0,76** |
| `fill` (mask/ô) ô phủ mặt | 0,03–0,37 |
| `fill` ô đúng vật | trung vị **0,675**, p25 0,588 |

Diễn biến: f0–60 bám đúng → f61–87 vắng 27 frame → f88 bám vào mặt → **11 chu kỳ** "mặt 1–7 frame → mất → mặt" tới f151 → f152 người dùng bấm `r` → bám đúng tới hết.

**Cổng MẶT chỉ ẩn được 3/23 frame** vì `mat_chua` 0,12–0,54 < 0,6: **mặt TO HƠN ô** (cùng kết luận 30-11 đã ghi trong AGENTS §6).

### 2. Nguyên nhân gốc — ba tầng
- **Tầng A:** SAM 2 zero-hoá mask ở `min_obj_score_logits = -1`, nên dải **(−1, 0]** vẫn trả mask dù model không tin có vật.
- **Tầng B:** `--lost-score-threshold` chỉ được đọc trong `src/reid.py:774` (`ReIdSession.step`) — đường `./run demoip` chạy `--no-reid` ⇒ **cờ chết** trên đường demo.
- **Tầng C (vì sao "vá thôi thì ăn tiếp"):** `sam2_base.py:677-679` — sau khi lọc ký ức bằng `obj_score > 0`, SAMURAI **luôn** thêm `frame_idx-1`:
  ```python
  if frame_idx - 1 not in valid_indices:
      valid_indices.append(frame_idx - 1)      # BỎ QUA bộ lọc
  ```
  ⇒ frame mặt vẫn vào ký ức, frame sau suy luận từ mặt, lại thua, lại được nạp. Khớp đúng 11 chu kỳ.

### 3. Sửa ở tầng bám (engine), không phải tầng vẽ
- `src/tracker_engine.py`: `TrackerEngine.__init__` + `build_default` nhận `min_obj_score_draw`; trong `_propagate_one`, sau khi đã có mask/bbox/score, **vứt mask** khi `score <= ngưỡng`:
  ```python
  if (self._min_obj_score_draw is not None and mask_bool.any()
          and score <= self._min_obj_score_draw):
      mask_bool = np.zeros_like(mask_bool)
      bbox = (0, 0, 0, 0)
  ```
  Vì sao đặt ở đây: **mọi đường** (CLI, web, có/không Re-ID) đều đi qua; mask rỗng ⇒ pipeline coi là mất dấu ⇒ HUD không vẽ, không nạp mẫu Re-ID, và `no_evidence` bật sau 2 bước.
- `src/config.py`: `"min_obj_score_draw": None` (TẮT mặc định ⇒ artifact cũ tái lập từng byte) + vào `_FLOAT_KEYS` để YAML ghi chuỗi nhầm thì báo lỗi rõ.
- `tools/run_live.py`: cờ `--min-obj-score-draw`, vào `_cfg_tu_cli` (**lỗi thật đã mắc và đã sửa** — xem mục Vấn đề), `args._min_obj_score_draw` cho `run_info`, truyền vào `build_default`.
- `run`: `./run demoip` thêm `--min-obj-score-draw 0`, kèm comment giải thích và số đo. Cờ người dùng vẫn đứng sau nên đè được.

## 📤 Output / Kết quả
- **Ngưỡng hiện tại là `0` trên đường `./run demoip`**; mặc định của `tools/run_live.py` vẫn `None` để artifact cũ không đổi.
- `./run lint` → **All checks passed!**
- `./run test` → **2717 passed, 7 deselected, 3 warnings** (404 s).
- Diễn tập đột biến (cả hai ĐỎ rồi khôi phục md5 trùng):
  - Xoá nhánh `if self._min_obj_score_draw is not None ...` trong `_propagate_one` ⇒ `test_qua_propagate_that_mask_bi_vut` **đỏ**.
  - Bỏ khoá `"min_obj_score_draw"` khỏi `_cfg_tu_cli` ⇒ `test_min_obj_score_draw_di_qua_duong_hop_nhat` **đỏ**.
- File thay đổi: `src/tracker_engine.py`, `src/config.py`, `tools/run_live.py`, `run`, `tests/test_tracker_engine.py`, `tests/test_run_live_cli.py`, `scripts/ab_min_obj_score.py` (công cụ đo, mới).

## 🐞 Vấn đề gặp phải & cách xử lý
| vấn đề | xử lý |
|---|---|
| **Phép đo A/B đầu tiên KHÔNG dùng được**: tôi chạy replay trên `data/demoip_1204-083301.mp4`, mà đó là **video đã vẽ HUD** (mask/ô đỏ in sẵn) ⇒ model bám vào chính vết vẽ. Số "6,4% → 1,1%" là số của một thí nghiệm hỏng. | Giữ nguyên kết luận dựa trên **CSV phiên thật** (23/201 frame ô phủ mặt). `scripts/ab_min_obj_score.py` đã ghi cảnh báo trong docstring: phải chạy trên clip THÔ, không phải bản `_web.mp4`/HUD. Chưa có số A/B hợp lệ ⇒ **chưa tuyên bố "giảm bao nhiêu %"**. |
| Thêm cờ vào argparse nhưng **quên khoá trong `_cfg_tu_cli`** ⇒ `./run demoip` truyền cờ mà engine vẫn chạy `None` (cờ chết). | Thêm khoá + test `test_min_obj_score_draw_di_qua_duong_hop_nhat` khoá cả 3 trạng thái (không truyền ⇒ None, `0`, `−0,5`) và "CLI thắng YAML". Đây là lần thứ **hai** mắc cùng lỗi này (lần đầu với `show_trajectory`, review 03-12). |
| Test số học của tôi đỏ vì kỳ vọng SAI (`−0,84 ≤ −0,5` là đúng nên ngưỡng −0,5 vẫn vứt). | Đổi sang ca phân biệt được (`score = −0,3`) và ghi lý do trong docstring — test sai không phải code sai. |
| Test `test_min_obj_score_draw_di_qua_duong_hop_nhat` ban đầu đỏ vì dựng base `dict()` rỗng, mà `merge_cli_overrides` chỉ cập nhật khoá **đã có** trong base. | Dùng `DEFAULTS` làm base như `main()` (`load_config`) — nếu không, test đỏ vì lý do sai. |
| Lượt trước tôi đi đọc log repo `doan-nab-exp` (DAM4SAM) khi người dùng chỉ đang thử nghiệm bên đó. | Người dùng đã chỉ rõ: chỉ tập trung `doan-nab`. Không dùng số liệu từ repo thí nghiệm cho kết luận của đồ án này. |

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Đo lại trên clip THÔ** để biết ngưỡng 0 giảm được bao nhiêu: cần một clip quay thô (không HUD) đúng kịch bản "chọn vật → vật ra khung → mặt vào khung". `scripts/ab_min_obj_score.py --ghi` đã sẵn sàng; **chưa chạy** vì cần người diễn.
- [ ] Kiểm ngưỡng 0 KHÔNG chặn oan vật thật: 2 frame `f60`/`f152` có `score ≤ 0` mà `mat_phu = 0` (có thể là vật thật bị cắt mép khung) ⇒ xem ảnh trước khi nâng ngưỡng.
- [ ] Nếu vẫn còn "ăn tiếp": theo `docs/research/12-...-design.md` §3.1, ký ức SAM 2 là *disposable tracker epoch* ⇒ phá epoch + re-prompt từ mask neo khi nghi/mất dấu. Việc >4 h ⇒ phải plan 3 góc nhìn trước (AGENTS §9.2).
- [ ] Cân nhắc dùng chung ngưỡng này cho nhánh Re-ID (`src/reid.py:774`) để chỉ còn MỘT định nghĩa "model không tin có vật".

## 📚 Tài liệu tham khảo
- `samurai/sam2/sam2/modeling/sam2_base.py:671-693` (bộ lọc ký ức + `frame_idx-1` bỏ qua bộ lọc), `:855-874` (`no_obj_embed`), `:398` (`min_obj_score_logits`)
- `samurai/sam2/sam2/configs/samurai/sam2.1_hiera_t.yaml:126-130`
- `docs/research/12-identity-gated-long-term-object-tracking-design.md` §1.2–1.4, §3.1
- `AGENTS.md` §6 (bullet 30-11: `mat_chua` thấp vì mặt to hơn ô; bullet 03-12: cờ phải đi hết đường)
- `data/demoip_1204-083301_metrics.csv`
