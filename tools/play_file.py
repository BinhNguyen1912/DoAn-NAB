"""
play_file — mở VIDEO, TUA để tìm vật, kéo ô là bám ngay. Đường RIÊNG cho file (12-12).

Chức năng: cửa sổ phát video có thanh tua; người dùng kéo ô quanh vật ở BẤT KỲ frame nào, thả
    chuột là bắt đầu bám TỪ ĐÚNG FRAME ĐÓ rồi phát tiếp tới hết clip.
Input  : --source (đường dẫn video), tuỳ chọn --image-size / --no-reid / --record / --thumbs.
Output : cửa sổ HUD + (tuỳ chọn) video mp4 + CSV/summary số liệu.

Vì sao có tool này thay vì sửa `run_live.py`/`live_tracking.py`:
    Người dùng yêu cầu **"KHÔNG đụng luồng realtime"**. `live_tracking` (đường web + worker) là
    đường đang chạy demo live và có 30+ test canh; thêm chức năng tua file vào đó là rủi ro không
    cần thiết. Tool này **không import `live_tracking`**, chỉ dùng 3 mảnh đã có test riêng:
        `src.video_source.open_video_source` · `src.tracker_engine.TrackerEngine` ·
        `src.prompt_selector.PromptSelector` · `src.visualizer.Visualizer`

Luồng sử dụng:
    1. Cửa sổ mở ở frame 0.  D/→ hoặc kéo thanh tua = tua tới/lui;  A = lùi 1 frame;  S = tiến 1 frame
    2. Kéo chuột vẽ ô quanh vật ở frame đang xem.
    3. **THẢ CHUỘT là bám NGAY** — không cần bấm phím, không cần chọn frame 0.
    4. Trong lúc bám:  R = tua lại để chọn vật khác · SPACE = tạm dừng · Q/ESC = thoát.

Lưu ý  : đây là tool CLI (OpenCV highgui). Trên WSL cần WSLg (mặc định có ở Win11) hoặc X server.
         `--thumbs` in ra lưới ảnh mẫu dạng MỘT ảnh (dùng khi không mở được cửa sổ).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.prompt_selector import PromptSelector                      # noqa: E402
from src.metrics_logger import FrameRecord, MetricsLogger           # noqa: E402
from src.tracker_engine import TrackerEngine                        # noqa: E402
from src.visualizer import Visualizer                              # noqa: E402

# ⚠ TÊN CỬA SỔ PHẢI LÀ ASCII THUẦN. Đo 12-12: tên có dấu `—` (em dash) làm QT5 KHÔNG tạo được
# window handle ⇒ `setMouseCallback` ném
#   "cv2.error: (-27:Null pointer) NULL window handler in setMouseCallbackImpl"
# trong khi tên ASCII cùng độ dài chạy bình thường. Đây là lỗi của backend QT với chuỗi non-ASCII,
# không phải do display/Wayland — nên ĐỪNG "sửa" bằng cách bật X11 hay đổi WINDOW_* flag.
TEN_CUA_SO = "play_file - keo o quanh vat (tha chuot la bam)"


def _record(r) -> FrameRecord:
    """TrackingResult → FrameRecord (chỉ các cột tool này có).

    Tự viết thay vì mượn `live_pipeline._record_from`: yêu cầu của người dùng là **không đụng
    luồng realtime**, và dù `live_pipeline` chỉ là thư viện hàm (không phải vòng lặp live), mượn
    nó làm tool kéo theo `identity_guard`/`url_safe`… không cần cho đường file. Đo 12-12:
    `import tools.play_file` trước khi sửa kéo 9 module `src.*`; mục tiêu là chỉ kéo 5
    (tracker_engine · prompt_selector · visualizer · metrics_logger · video_source).
    """
    x1, y1, x2, y2 = [int(v) for v in r.bbox]
    mask = getattr(r, "mask", None)
    area = int(mask.sum()) if mask is not None and getattr(mask, "size", 0) else 0
    center = ((x1 + x2) // 2, (y1 + y2) // 2) if (x2 > x1 and y2 > y1) else None
    return FrameRecord(
        frame_idx=r.frame_idx,
        latency_ms=r.elapsed_ms,
        score=r.score,
        center=center,
        lost=not (mask is not None and mask.any()),
        bbox_w=max(0, x2 - x1),
        bbox_h=max(0, y2 - y1),
        mask_area=area,
    )

# ⚠ PHẢI ASCII THUẦN: `cv2.putText` dùng font Hershey — KHÔNG có glyph dấu tiếng Việt, nên chữ
# có dấu sẽ hiện thành `?` trên cửa sổ. Đây là cùng loại ràng buộc đã ghi trong `visualizer.py`
# (chữ ASCII) và `live_tracking` (chữ HUD viết không dấu). Bản đầu tôi viết "·" và "→" ⇒ hiện lỗi.
_HUONG_DAN = [
    "TUA:  D / phai  tien 1s  |  A / trai  lui 1s  |  W/S  +-1 frame  |  G  nhay so frame",
    "BAM :  keo chuot ve o quanh vat  ->  THA CHUOT la bam NGAY tu frame do",
    "KHAC:  R chon lai vat  |  SPACE tam dung  |  Q/ESC thoat",
]


def _doc_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Phat video + tua de chon vat; tha chuot la bam tu dung frame do.",
    )
    ap.add_argument("--source", required=True, help="duong dan video (mp4/avi/mov/mkv)")
    ap.add_argument("--image-size", type=int, default=192,
                    help="do phan giai model (192 nhanh tren CPU; 320 chi tiet vat nho, cham ~2.8x)")
    ap.add_argument("--no-reid", action="store_true", default=True,
                    help="tat tang nhan lai (mac dinh TAT — dung cau hinh da do)")
    ap.add_argument("--reid", dest="no_reid", action="store_false",
                    help="BAT re-ID (chi dung cho kich ban 'vat roi khung roi vao lai')")
    ap.add_argument("--record", default=None, help="ghi video HUD ra file mp4")
    ap.add_argument("--thumbs", type=int, default=0, metavar="N",
                    help="khong mo cua so: xuat 1 anh luoi N khung de chon frame bang mat")
    ap.add_argument("--out", default=".scratch", help="thu muc ghi anh luoi / video")
    ap.add_argument("--device", default="cpu", help="cpu | cuda")
    ap.add_argument("--metrics-csv", default=None,
                    help="ghi số liệu từng bước (cùng định dạng demoip để ./run miou / replay đọc được)")
    ap.add_argument("--metrics-summary", default=None, help="ghi summary.json")
    return ap.parse_args(argv)


def _xuat_luoi(src, so_anh: int, out_dir: Path) -> Path:
    """Ghi MỘT ảnh chứa `so_anh` khung trải đều — để xem bằng mắt khi không có cửa sổ."""
    cap = cv2.VideoCapture(str(src))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if n <= 0:
        raise SystemExit(f"[-] không đọc được số frame của {src}")
    idxs = sorted({round(i * (n - 1) / max(1, so_anh - 1)) for i in range(so_anh)})
    o = []
    for idx in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, f = cap.read()
        if not ok:
            continue
        h = 220
        f = cv2.resize(f, (max(1, int(f.shape[1] * h / f.shape[0])), h))
        cv2.rectangle(f, (0, 0), (f.shape[1] - 1, 22), (0, 0, 0), -1)
        cv2.putText(f, f"f{idx}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
                    cv2.LINE_AA)
        o.append(f)
    cap.release()
    if not o:
        raise SystemExit("[-] không đọc được khung nào")
    w = max(x.shape[1] for x in o)
    o = [np.pad(x, ((0, 0), (0, w - x.shape[1]), (0, 0))) for x in o]
    cot = 4
    while len(o) % cot:
        o.append(np.zeros_like(o[0]))
    luoi = np.vstack([np.hstack(o[i:i + cot]) for i in range(0, len(o), cot)])
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"luoi_{Path(src).stem}.jpg"
    cv2.imwrite(str(p), luoi)
    return p


def main(argv=None) -> int:
    a = _doc_args(argv)
    src_path = Path(a.source)
    if not src_path.is_file():
        print(f"[-] không thấy file: {src_path}")
        return 2

    if a.thumbs:
        p = _xuat_luoi(src_path, max(4, a.thumbs), Path(a.out))
        print(f"[luoi] {p}  — mở ảnh này để thấy khung nào có vật")
        return 0

    engine = TrackerEngine.build_default(device=a.device, image_size=a.image_size)
    viz = Visualizer(show_thanh=False)
    if a.record:
        viz.open_recorder(a.record)

    # tổng số frame / fps để dựng thanh tua (đo trước, không đoán)
    _c = cv2.VideoCapture(str(src_path))
    total = int(_c.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap_fps = float(_c.get(cv2.CAP_PROP_FPS) or 30.0)
    _c.release()

    src = _Phat(src_path, total, cap_fps)
    ok, frame = src.seek(0)
    if not ok or frame is None:
        print("[-] không đọc được frame đầu")
        return 2

    h, w = frame.shape[:2]
    metrics = None
    if a.metrics_csv:
        Path(a.metrics_csv).parent.mkdir(parents=True, exist_ok=True)
        # API thật của `MetricsLogger`: KHÔNG nhận đường dẫn trong __init__, chỉ nhận `sampler`
        # (kiểm 12-12). Ghi file do `write_csv`/`write_summary_json` làm lúc kết thúc.
        metrics = MetricsLogger()
        metrics.note_frame_shape(frame.shape)
    print(f"[play_file] {src_path.name}: {w}×{h} · model image_size={a.image_size} · "
          f"re-ID {'TẮT' if a.no_reid else 'BẬT'}")
    for d in _HUONG_DAN:
        print("   " + d, flush=True)   # flush: không có nó thì hướng dẫn nằm trong buffer và
                                       # người dùng thấy cửa sổ trống không biết bấm gì

    selector = PromptSelector(frame.shape)
    # ⚠ QT5 (OpenCV 5.0 trên máy này, backend QT5 + Wayland) tạo window handle **BẤT ĐỒNG BỘ**:
    # `namedWindow` chỉ đăng ký TÊN, `imshow` mới yêu cầu tạo, và handle chỉ tồn tại SAU khi vòng
    # lặp event chạy. `waitKey(1)` là **KHÔNG ĐỦ** — đo thật: lỗi
    #   "cv2.error: (-27:Null pointer) NULL window handler in setMouseCallbackImpl"
    # vẫn xảy ra (người dùng gặp 12-12), trong khi cùng đoạn code chạy được ở script nhỏ.
    #
    # Cách chắc chắn: BƠM `imshow` + `waitKey` vài lần (mỗi lần để QT xử lý một vòng event), rồi
    # THỬ gắn callback; nếu vẫn lỗi thì chờ tiếp. Có trần 3 s để không treo vô hạn khi máy không
    # có display (khi đó báo lỗi rõ ràng thay vì traceback).
    cv2.namedWindow(TEN_CUA_SO, cv2.WINDOW_NORMAL)
    _gan_duoc = False
    _t0 = time.monotonic()
    while time.monotonic() - _t0 < 3.0:
        cv2.imshow(TEN_CUA_SO, frame)
        cv2.waitKey(50)                      # 50 ms: đủ cho QT xử lý event tạo cửa sổ
        try:
            cv2.setMouseCallback(TEN_CUA_SO, selector.on_mouse)
            _gan_duoc = True
            break
        except cv2.error:
            continue
    if not _gan_duoc:
        print("[-] Không mở được cửa sổ có chuột. Nguyên nhân thường gặp:")
        print("    · Không có display (SSH / WSL không WSLg)  → thử:  ./run play <clip> --thumbs 16")
        print("    · Backend GUI của OpenCV không hỗ trợ Wayland native (QT5 cần X11)")
        cv2.destroyAllWindows()
        return 4

    tracking = False          # đang bám chưa
    paused = True             # ở chế độ chọn thì luôn dừng hình
    buoc_tua = max(1, int(round(cap_fps)))            # "1 giây" = cap_fps frame

    def hien(anh):
        cv2.imshow(TEN_CUA_SO, anh)

    while True:
        if not tracking:
            # ---- CHẾ ĐỘ CHỌN: hiện frame + thanh tua + gợi ý ----
            view = selector.draw(frame.copy())
            _ve_thanh_tua(view, src, total)
            _ve_huong_dan(view)
            hien(view)
            if selector.has_bbox():
                bbox = selector.bbox          # (x1,y1,x2,y2) — ngay frame ĐANG hiện
                pts = selector.points
                lbls = selector.labels
                print(f"[bam] ô {bbox} tại frame đang xem — bám từ ĐÂY")
                try:
                    r = engine.start(frame, tuple(int(v) for v in bbox),
                                     points=pts or None, labels=lbls or None)
                except TypeError:
                    r = engine.start(frame, tuple(int(v) for v in bbox))
                viz.reset()
                tracking = True
                paused = False
                last = r
                if metrics is not None:
                    metrics.log(_record(r))
                continue

            key = cv2.waitKey(0) & 0xFF           # chờ phím (đang dừng hình)
            if key in (27, ord("q")):
                break
            if key in (ord("d"), 83, 3):          # 'd' hoặc phím phải
                ok, f = src.seek(src.idx + buoc_tua)
            elif key in (ord("a"), 81, 2):         # 'a' hoặc phím trái
                ok, f = src.seek(src.idx - buoc_tua)
            elif key in (ord("s"), 115):
                ok, f = src.seek(src.idx + 1)
            elif key == ord("w"):
                ok, f = src.seek(src.idx - 1)
            elif key == ord("g"):
                so = _hoi_so_frame(total)
                ok, f = (False, None) if so is None else src.seek(so)
            else:
                continue
            if ok and f is not None:
                frame = f
            continue

        # ---- CHẾ ĐỘ BÁM ----
        viz.consume(last)
        img = viz.render(frame, last)
        _ve_huong_dan(img, bam=True)
        hien(img)
        key = cv2.waitKey(1) & 0xFF
        if key in (27, ord("q")):
            break
        if key == ord(" "):
            paused = not paused
        if key == ord("r"):
            tracking = False
            selector.reset()
            continue
        if paused:
            continue
        ok, frame = src.doc()
        if not ok or frame is None:
            print("[het] đã hết clip")
            break
        last = engine.process(frame)
        if metrics is not None:
            metrics.log(_record(last))

    cv2.destroyAllWindows()
    src.dong()
    if a.record:
        viz.close_recorder()
        print(f"[ghi] {a.record}")
    if metrics is not None:
        metrics.write_csv(a.metrics_csv)
        if a.metrics_summary:
            metrics.write_summary_json(a.metrics_summary)
        print(f"[so-lieu] {a.metrics_csv}  ({len(metrics.records)} bước)")
    return 0


class _Phat:
    """Đọc video có TUA THẬT (tiến bằng `read`, lùi bằng seek trên handle riêng).

    Vì sao cần lớp này: `VideoSource` của repo (`src/video_source.py`) chỉ có `read()`, không có
    `seek()` — đủ cho đường live/worker (chỉ đọc tiến) nhưng KHÔNG đủ cho "tua để tìm vật".
    Thay vì thêm `seek()` vào `VideoSource` (đụng đường realtime — người dùng yêu cầu KHÔNG đụng),
    tool này tự giữ handle `cv2.VideoCapture` riêng.

    Đo 12-12 trên `data/clip_be2.mp4`: `set(CAP_PROP_POS_FRAMES, N)` trả ĐÚNG frame N ở 4/4 mốc
    (10/100/250/400) — nên seek dùng được. Trên video VFR thì có thể lệch (đo bởi review: 11/20
    vị trí) — chấp nhận cho tool chọn vật, vì người dùng NHÌN ảnh chứ không tin số frame.
    """

    def __init__(self, path, total: int, fps: float):
        self._path = str(path)
        self._cap = cv2.VideoCapture(self._path)
        self._total = int(total)
        self._fps = float(fps)
        self._idx = 0

    @property
    def idx(self) -> int:
        return self._idx

    @property
    def total(self) -> int:
        return self._total

    @property
    def fps(self) -> float:
        return self._fps

    def doc(self):
        ok, f = self._cap.read()
        if ok:
            self._idx += 1
        return (ok, f)

    def seek(self, idx: int):
        """Nhảy tới frame `idx` (kẹp trong [0, total-1]). Trả frame đọc được sau seek."""
        idx = max(0, min(int(idx), max(0, self._total - 1)))
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, f = self._cap.read()
        if ok:
            self._idx = idx + 1
        return (ok, f)

    def dong(self):
        self._cap.release()


def _hoi_so_frame(total: int):
    try:
        s = input(f"  nhảy tới frame (0..{max(0, total - 1)}): ").strip()
    except EOFError:
        return None
    return int(s) if s.isdigit() and int(s) < total else None


def _ve_thanh_tua(img, src, total: int) -> None:
    """Thanh tua đơn giản ở đáy khung: vị trí hiện tại của nguồn file."""
    h, w = img.shape[:2]
    y = h - 22
    cv2.rectangle(img, (0, y), (w, h), (24, 24, 26), -1)
    pos = src.idx
    ti = 0.0 if total <= 0 else min(1.0, pos / total)
    x = int(ti * (w - 1))
    cv2.line(img, (0, y + 10), (w, y + 10), (70, 74, 82), 2, cv2.LINE_AA)
    cv2.line(img, (0, y + 10), (x, y + 10), (78, 195, 70), 3, cv2.LINE_AA)
    cv2.circle(img, (x, y + 10), 5, (255, 255, 255), -1, cv2.LINE_AA)


def _ve_huong_dan(img, bam: bool = False) -> None:
    dong = _HUONG_DAN if not bam else [
        "DANG BAM:  R chon lai vat  |  SPACE tam dung  |  Q/ESC thoat",
    ]
    for i, t in enumerate(dong):
        y = 20 + i * 20
        cv2.putText(img, t, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, t, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 235), 1, cv2.LINE_AA)


if __name__ == "__main__":
    raise SystemExit(main())
