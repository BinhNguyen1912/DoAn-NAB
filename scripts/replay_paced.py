#!/usr/bin/env python3
"""Phát lại video theo ĐÚNG nhịp thời gian thực — để A/B đường `--smooth` mà không cần camera.

Chức năng
    Bọc một video file thành nguồn `read()` **chờ theo mốc đầu vòng** để mỗi frame ra đúng nhịp
    `fps` (hoặc nhanh/chậm theo `--he-so`). Nhờ vậy `LatitudeFrameSource` (đọc "frame mới nhất")
    không nuốt hết video trong một giây.

Input
    `--source video.mp4` (bắt buộc), `--fps` (mặc định: fps của file), `--he-so` (mặc định 1.0 =
    đúng nhịp thật; 0.5 = chậm gấp đôi), `--lap` (mặc định 1 = phát một lượt).

Output
    Như một nguồn video bình thường: chạy tiếp `tools/run_live.py --source` không được, nên script
    này **tự gọi** `tools/run_live.main()` với argv còn lại, sau khi tiêm nguồn paced.

Lưu ý
    - Vì sao cần (plan 05-12): `./run demoip` với nguồn FILE đọc hết tốc lực ⇒ mọi phép A/B "ô có
      bám sát hơn" trên file đều vô nghĩa. Nguồn paced cho ra **cùng loại lỗi** (kết quả cũ vẽ lên
      ảnh mới) mà KHÔNG cần camera, nên đo được lặp lại, không tốn công tay.
    - Đây KHÔNG phải camera thật: không có trễ cảm biến/relay. Số đo từ đây không được trích làm
      "độ trễ live"; dùng để so cấu hình trên cùng một trace.
    - `--he-so` để mô phỏng máy chậm/nhanh mà không đổi code. Không đổi nhịp trong lúc chạy.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


class PacedVideoSource:
    """Nguồn video phát theo nhịp đồng hồ thực (mốc ĐẦU vòng, không cộng dồn trôi)."""

    def __init__(self, path, fps=None, he_so=1.0, lap=1):
        self._path = str(path)
        self._fps_yeu_cau = float(fps) if fps else None
        self._he_so = max(1e-3, float(he_so))
        self._lap = max(1, int(lap))
        self._cap = None
        self._fps = 30.0
        self._idx = 0
        self._lan = 0
        self._t0 = None
        self._size = None
        self.reads = 0
        self.frames_returned = 0

    def open(self):
        cap = cv2.VideoCapture(self._path)
        if not cap.isOpened():
            raise FileNotFoundError(f"Không mở được video: {self._path}")
        fps = self._fps_yeu_cau or cap.get(cv2.CAP_PROP_FPS) or 30.0
        self._fps = float(fps) if fps and fps > 0 else 30.0
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.release()
            raise FileNotFoundError(f"Video không có frame đọc được: {self._path}")
        self._size = (frame.shape[1], frame.shape[0])
        self._cap = cap
        self._first = frame            # frame đầu đọc ở open ⇒ trả ở read đầu, không mất
        self._idx = 0
        self._lan = 1
        self._t0 = time.monotonic()
        return self

    @property
    def frame_size(self):
        if self._size is None:
            raise RuntimeError("Gọi open() trước khi đọc thuộc tính nguồn")
        return self._size

    @property
    def source_fps(self):
        return self._fps

    def read(self):
        if self._cap is None:
            raise RuntimeError("Gọi open() trước khi read()")
        frame = None
        if self._idx == 0:
            frame = self._first
            self._first = None
        else:
            ok, frame = self._cap.read()
            if not ok or frame is None:
                if self._lan < self._lap:
                    self._lan += 1
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, frame = self._cap.read()
                    if not ok:
                        frame = None
                else:
                    frame = None
        if frame is None:
            return None
        moc = self._t0 + (self.reads / (self._fps * self._he_so))
        self.reads += 1
        con_lai = moc - time.monotonic()
        if con_lai > 0:
            time.sleep(con_lai)
        self._idx += 1
        self.frames_returned += 1
        return frame

    def close(self):
        if self._cap is not None:
            self._cap.release()
        self._cap = None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Phát lại video theo nhịp thực rồi chạy tools/run_live.py với nguồn đó.")
    ap.add_argument("--source", required=True, help="video file để phát lại")
    ap.add_argument("--fps", type=float, default=None, help="nhịp phát (mặc định: fps của file)")
    ap.add_argument("--he-so", type=float, default=1.0,
                    help="1.0 = đúng thời gian thực; 0.5 = chậm gấp đôi (mô phỏng máy chậm)")
    ap.add_argument("--lap", type=int, default=1, help="số lượt phát (mặc định 1)")
    args, con_lai = ap.parse_known_args(argv)
    # `parse_known_args` GIỮ LẠI dấu `--` trong phần còn lại (đo bằng argparse 3.14) ⇒ phải bỏ,
    # nếu không `run_live` nhận `--` như một tham số lạ và thoát mã 2 dù lệnh in ra trông đúng.
    if con_lai and con_lai[0] == "--":
        con_lai = con_lai[1:]

    import src.live_pipeline as lp
    import src.smooth_display as sd
    import src.video_source as vs

    import tools.run_live as rl

    # BA chỗ giữ tham chiếu riêng vì đều `from src.video_source import open_video_source`:
    # `smooth_display.run_smooth_display` mở nguồn, `run_live` mở peek, `vs` là nguồn gốc.
    # Chỉ vá `run_live` (bản đầu) ⇒ nguồn paced KHÔNG được dùng và vòng "latest frame" nuốt hết
    # clip trong một giây — đo được: `input_seq` nhảy 340 frame trong 0,6 s.
    goc = vs.open_video_source
    da_dung = [False]
    so_frame_da_phat = [0]

    def _mo(source, *a, **kw):
        if str(source) == args.source:
            src = PacedVideoSource(source, fps=args.fps, he_so=args.he_so, lap=args.lap)
            da_dung[0] = True

            _goc_read = src.read

            def _read():
                f = _goc_read()
                if f is not None:
                    so_frame_da_phat[0] += 1
                return f

            src.read = _read
            return src
        return goc(source, *a, **kw)

    vs.open_video_source = _mo
    rl.open_video_source = _mo
    sd.open_video_source = _mo
    lp.open_video_source = _mo    # chỗ thứ TƯ: `--display` không `--smooth` đi qua đây
    # A/B trên file LUÔN phải dừng khi clip hết: để chạy tiếp là suy luận lặp trên cùng ảnh cuối
    # (đo được 1 790 bước / 182 s trên MỘT ảnh, bbox đứng yên 1 756 frame) ⇒ mẫu bị nhân bản.
    import src.smooth_display as _sd

    _goc_rsd = _sd.run_smooth_display

    def _rsd(*a, **kw):
        kw.setdefault("stop_on_source_end", True)
        return _goc_rsd(*a, **kw)

    _sd.run_smooth_display = _rsd
    try:
        import tools.run_live as _rl
        _rl.run_smooth_display = _rsd
    except Exception:                     # noqa: BLE001 — không chặn đường chạy
        pass
    sys.argv = [sys.argv[0], *con_lai]
    ma = rl.main()
    # Kiểm vá đã ăn: nguồn paced phải đã phục vụ ít nhất 1 frame. Bản đầu chỉ vá `run_live` ⇒
    # `smooth_display` vẫn mở nguồn THẬT, A/B chạy hết tốc lực mà không ai biết (đo được:
    # `input_seq` nhảy 340 frame trong 0,6 s). In RÕ để không đọc số vô nghĩa.
    if da_dung:
        print(f"[paced] nguồn phát theo nhịp phục vụ {so_frame_da_phat[0]} frame — "
              f"nhịp {args.fps or 'theo file'} fps, he_so {args.he_so}; "
              f"DỪNG khi hết clip (không quay vòng)")
    else:
        print("[CANH-BAO] nguồn PACE KHÔNG được dùng (vá `open_video_source` trượt) ⇒ phiên này "
              "đọc file hết tốc lực, KHÔNG dùng số đo để kết luận A/B")
    return ma


if __name__ == "__main__":
    raise SystemExit(main())
