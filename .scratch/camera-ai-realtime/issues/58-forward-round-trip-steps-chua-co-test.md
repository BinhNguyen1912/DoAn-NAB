# 58: Dòng forward `round_trip_steps` xuống `run_interactive` KHÔNG có test canh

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
