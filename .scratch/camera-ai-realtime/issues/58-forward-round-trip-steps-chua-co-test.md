# 58: Dòng forward `round_trip_steps` xuống `run_interactive` KHÔNG có test canh

Status: done (29-11)

**What to build:** `tools/run_live.py` (nhánh `--display` không `--smooth`) nay truyền
`round_trip_steps=_round_trip_steps(args)` vào `run_interactive(...)`, nhưng **không** test nào khẳng
định điều đó: gỡ đúng dòng ấy đi thì 84 test vẫn xanh. Đúng chuẩn mà chính PR này áp cho
`scripts/eval_gate_rules.py` ("sửa file mà không có test canh" = P2).

**Bối cảnh:** `tests/test_run_live_helpers.py::TestRoundTripSteps` chỉ test **helper**
`_round_trip_steps` (mặc định 2, `0` không bị nuốt, headless ⇒ `None`) — docstring của nó **mô tả** lỗi
forward nhưng không chứng minh.

**Cách làm (đề xuất):**

1. Test gọi `tools.run_live` với `--display` (không `--smooth`) nhưng monkeypatch
   `tools.run_live.run_interactive` bằng hàm ghi `kwargs` rồi trả summary giả; khẳng định
   `kwargs["round_trip_steps"] == 0` khi `--round-trip-steps 0`, và `is None` khi `_co_cong_nghi=False`.
2. Nếu `_run_display` quá nặng để gọi (dựng engine/selector), tách phần "gom kwargs cho runner" thành
   hàm thuần `_kwargs_cho_run_interactive(args)` rồi test hàm đó — **không** đổi hành vi.
3. Diễn tập: gỡ dòng forward ⇒ test đỏ; thêm lại ⇒ xanh.

**Nghiệm thu:** gỡ dòng forward khỏi `tools/run_live.py` thì ít nhất 1 test đỏ (chứng minh bằng lần chạy
thật, ghi số test đỏ vào log), và `--round-trip-steps 0` trên `./run video --display` thực sự dùng 0.

**Nguồn:** review độc lập vòng 2 ngày 28-11 (prompt `review_prompt_2811_v2.md`), mục "Lỗi MỚI" dòng 2.

## Comments

**29-11 — xong.** Chọn cách (2) của ticket nhưng làm đúng mức cần: tách 4 cờ (args → kwargs) thành
`tools/run_live.py::_co_cho_run_interactive(args)` (hàm THUẦN) rồi gọi runner bằng
`**_co_cho_run_interactive(args)`. Lý do **không** chỉ viết test gọi `_run_display`: nhánh đó mở cửa sổ
OpenCV (`namedWindow`, `setMouseCallback`) và dựng visualizer/metrics/Re-ID trước khi gọi runner ⇒ test
headless phải stub 8 thứ (đã có lớp `TestCoCongNghiDuocTruyenTuRunLive` làm vậy cho 2 cờ) nên thêm một
lớp nữa chỉ để canh 1 dòng là mong manh.

Hai lớp canh, cả hai ĐỎ khi gỡ dòng `"round_trip_steps": _round_trip_steps(args),`:
1. `TestCoCongNghiDuocTruyenTuRunLive::test_hai_co_toi_runner[False]` (đường dây thật, cv2 stub) — nay
   truyền `--round-trip-steps 0` và khẳng định kwargs nhận `0`.
2. `TestForwardCoCongNghiChoRunInteractive` (4 test): mặc định **2**, `--round-trip-steps 0` ⇒ **0**,
   headless (`_co_cong_nghi = False`) ⇒ **None** (không phải 2), và 3 cờ còn lại không rơi khi tách hàm.

**Diễn tập (chạy thật, không suy diễn):** gỡ dòng forward ⇒ **5 test ĐỎ**
(`test_hai_co_toi_runner[False]` + 4 test của lớp mới); khôi phục ⇒ **37 passed**. `ruff` sạch.
