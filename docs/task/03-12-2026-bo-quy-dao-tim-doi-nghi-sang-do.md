# Ngày 03-12-2026 — BỎ HẲN đường quỹ đạo khỏi HUD + đổi ô "nghi đổi đối tượng" sang đỏ

## 🎯 Mục tiêu
- Theo yêu cầu người dùng: bỏ **đường quỹ đạo tím** khỏi HUD, và chuyển ô nét đứt cảnh báo "nghi đổi đối tượng / chưa xác minh" từ **vàng** sang **đỏ**.
- Lượt 2 (cùng ngày): người dùng nhắc lại *"bỏ hết các đường tím đi theo vậy đi cho đở dựt"* ⇒ **xoá
  hẳn code vẽ quỹ đạo**, không chỉ đổi mặc định. `show_trajectory` / `max_trajectory` /
  `trajectory_seconds` / API `max_trajectory` giữ lại nhưng là **no-op cho HUD** (client cũ không vỡ).
- Không đổi thuật toán bám; không đổi số đo mIoU.

## 📥 Input
- Yêu cầu người dùng (03-12): *"bỏ cái đường tím đi theo, bỏ luôn nghi đối tượng màu vàng m chuyển sang đỏ hết đi"*.
- Mã hiện tại: `src/visualizer.py`, `src/live_tracking.py`, `src/config.py`, `tools/run_live.py`, `tools/live_worker.py`, `configs/default.yaml`.

## 🔨 Công việc đã thực hiện
1. `src/visualizer.py`
   - `show_trajectory` mặc định `True` → **`False`** (thêm cờ `--show-trajectory` ở CLI để bật lại).
   - `_COLOR_NGHI` `(0,215,255)` (vàng) → **`(0,0,255)`** (đỏ) — dùng cho ô nét đứt "nghi"/"chưa xác minh" và viền mask chưa xác minh.
2. `src/live_tracking.py`
   - `LiveTrackConfig.show_trajectory: bool = False`; `_annotate` không vẽ `_trail` nữa trừ khi bật. Trước đây dòng `cv2.line(..., (255,0,255))` được vẽ **cứng**, không có cờ — nên tắt ở CLI không có tác dụng cho đường web.
   - Điểm vẫn được thu vào `_trail` để bật lại không phải sửa chỗ ghi.
3. `src/config.py`, `configs/default.yaml`: `show_trajectory: false`.
4. `tools/run_live.py`: thêm `--show-trajectory`; `--hide-trajectory` giữ nguyên để lệnh cũ tái lập; `_cfg_tu_cli` truyền `True`/`None`/`False` đúng ba trạng thái.
5. `tools/live_worker.py`: thêm `--show-trajectory`, truyền vào `LiveTrackConfig`.
6. Câu chữ bỏ chữ "màu vàng": `web/src/live.ts`, `src/api/schemas.py`, `docs/demo-ngay-mai.md` (nếu không, lần đổi màu sau lại làm câu sai).
7. `scripts/measure_hud_jitter.py`: ghi rõ giới hạn — `pct_net_dut` (dò vàng) sẽ **luôn 0** trên video quay từ 03-12, `pct_o_do` gộp cả ô đặc lẫn nét đứt.
8. Test: đổi các assert "kênh G > 180" → "kênh R > 200"; `test_mac_dinh_ve_quy_dao` → `test_mac_dinh_KHONG_ve_quy_dao` + thêm `test_bac_co_thi_ve_lai_quy_dao` (đối chứng dương) và `test_mac_dinh_khong_ve_quy_dao`.

## 📤 Output / Kết quả
- **Lượt 2 — đã xoá hẳn nhánh vẽ**: `src/visualizer.py` mất `_COLOR_TRAJECTORY` + khối `cv2.polylines`
  + `cv2.circle`; `src/live_tracking._annotate` mất vòng `cv2.line` trên `_trail`. Kiểm bằng dựng ảnh
  trực tiếp: `show_trajectory=False` → **0 pixel tím**, `show_trajectory=True` → **0 pixel tím**
  (điểm vẫn thu: 6 điểm), tức cờ đã thành no-op đúng như thiết kế.
- HUD kiểm bằng ảnh dựng trực tiếp (`.scratch/visual_check_ab.png`): bên trái = bình thường (ô đỏ **đặc** + mask, **không** có đường tím); bên phải = `switch_warning=True` (ô **nét đứt đỏ**, không tô mask, không quỹ đạo). Đúng yêu cầu.
- `./run lint` → **All checks passed!**
- `./run test` → **2710 passed, 1 timeout, 6 deselected** (614 s): test provenance
  `test_khong_artifact_nao_trong_data_co_loi_SCHEMA` timeout khi quét toàn bộ `data/` rồi **PASS khi
  chạy riêng** — flake do quét I/O, không phải do thay đổi HUD.
- `./run webtest` → **108 passed** (3 file); `npm run build` trong `web/` → OK (169 kB).
- Diễn tập đột biến (cả hai đều ĐỎ rồi khôi phục, md5 trùng): bỏ `if self._cfg.show_trajectory` trong
  `live_tracking._annotate` ⇒ `test_mac_dinh_KHONG_ve_duong_tim` đỏ; đổi `Visualizer` mặc định về
  `True` ⇒ 2 test quỹ đạo đỏ; đổi `DEFAULTS["show_trajectory"]` về `True` ⇒
  `test_show_trajectory_la_tri_state_va_hide_thang_yaml` đỏ. Tức test mới thật sự canh hành vi,
  không phải chỉ đổi tên test cũ.
- `_make_visualizer` từng dùng `getattr(args, "show_trajectory", True)`: caller nào quên set cờ sẽ
  lặng lẽ bật lại đường tím. Đã đổi fallback về `False` (theo mặc định mới).

### Kết quả review độc lập (lượt 2 — lượt 1 timeout)
Reviewer kết luận **mergeable**; 4 finding đều P3 nhưng đều là lỗi thật, đã sửa hết:
1. **`live_tracking.py` viết cứng `(255,0,255)`** thay vì dùng `_COLOR_TRAJECTORY` ⇒ đổi màu một đường là
   đường kia lệch. Nay import chung hằng số (đặt trong `if points:` để không import khi tắt).
2. **Đường WEB không có cách bật lại quỹ đạo**: `build_live_worker_command` không có tham số nào cho cờ
   này ⇒ `--show-trajectory` của worker là cờ chết. Đã thêm `show_trajectory: bool = False` + append cờ;
   test `test_worker_command_co_duong_bat_lai_quy_dao` khoá (diễn tập đỏ khi vô hiệu nhánh).
3. **Hai cờ cùng truyền cho HAI đáp án**: `_cfg_tu_cli` trả True còn dòng gán trong `main()` AND với
   `not hide` ⇒ False. Nay `_cfg_tu_cli` cũng để HIDE thắng; test khoá cả hai chỗ đọc ra một đáp án
   (diễn tập đỏ khi trả lại thứ tự cũ).
4. **Chữ "vàng" còn sót**: help `--tu-do` ("het net dut vang") và comment ở `visualizer.py:330`. Đã bỏ
   tên màu, chỉ nói "viền nét đứt cảnh báo".
Reviewer nêu rõ chưa chạy test/e2e (chỉ đọc mã) và chưa xác nhận trên phiên web thật — hai điểm đó vẫn
là việc còn nợ bên dưới.

- Riêng `tests/test_visualizer.py` + `tests/test_live_tracking.py` + `test_run_live_cli` + `test_measure_hud_jitter` + `test_smooth_display` + `test_config` + `test_live_pipeline` đều xanh.

## 🐞 Vấn đề gặp phải & cách xử lý
- **Test cũ khoá đúng hành vi vừa bị đảo**: `test_mac_dinh_ve_quy_dao` khẳng định "mặc định PHẢI vẽ quỹ đạo". Đã đổi thành `test_mac_dinh_KHONG_ve_quy_dao` **và** thêm đối chứng dương — nếu chỉ đổi mặc định mà không đổi test thì hành vi mới không có gì canh.
- **`--hide-trajectory` một mình là bẫy**: đường web (`live_tracking`) trước đây vẽ tím cứng, không có cờ. Sửa mặc định ở `Visualizer` mà quên `LiveTrackConfig` thì HUD web vẫn còn đường tím.
- **Phép đo jitter dò theo màu**: đổi màu làm `pct_net_dut` mất nghĩa trên video mới. Đã ghi giới hạn ngay trong docstring thay vì để người sau trích "0 % nét đứt" như số thật.
- Lint ban đầu đỏ **4 lỗi** ở các script nháp trong `.scratch/` (E741 `l`, F401 `numpy`/`csv` thừa) — đã sửa, không liên quan thay đổi HUD.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa làm `./run e2e`**: thay đổi chỉ ở pixel do worker vẽ (không đổi DOM/route) và `webtest` +
  build đã xanh, nhưng e2e là bắt buộc theo AGENTS §5 cho thay đổi UI/API — chạy trước khi merge.
- [ ] **Xác nhận độ giật giảm**: người dùng nêu lý do "cho đỡ giựt". Phải đo lại trên cùng một phiên
  (`scripts/measure_hud_jitter.py`) trước/sau thì mới nói được giảm hay không — hiện chỉ biết đã bỏ
  được một phép vẽ polyline mỗi frame, **chưa đo** mức giảm nhịp.
- [ ] Lưu ý đề cương: `AGENTS.md` §1 yêu cầu 5 là "hiển thị quỹ đạo di chuyển". HUD giờ KHÔNG có;
  ảnh quỹ đạo cho báo cáo vẫn dựng được bằng `scripts/make_trajectory_media.py` từ deque điểm.
  Cần chốt với giảng viên/hội đồng nếu muốn giữ mục này trong báo cáo.
- [ ] Quay một phiên `./run demoip` mới để xác nhận HUD thật (không chỉ ảnh dựng) không còn đường tím và ô nghi là đỏ. Chưa làm vì cần relay webcam.
- [ ] Nếu vẫn muốn ĐO jitter trên video mới: đổi phép dò sang "mật độ pixel đỏ" để tách nét đứt khỏi ô đặc, rồi mới dùng `pct_*`.
- [ ] Cân nhắc `./run e2e` (UI web) — lượt này chỉ đổi màu/nét vẽ trên ảnh worker, không đổi DOM.
- [ ] Việc thuật toán "giữ đúng danh tính target khi mất dấu" vẫn tách riêng: phải lập plan 3 góc nhìn + phản biện 2 vòng (AGENTS §9.2) trước khi code.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (bullet mới về quỹ đạo/nghi màu đỏ)
- `src/visualizer.py`, `src/live_tracking.py`, `src/config.py`
- `docs/task/03-12-2026-smoke-test-reid-bang-clip-phase3.md` (A/B trước đó)
