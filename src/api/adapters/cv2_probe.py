"""
Adapter đọc video bằng OpenCV — hiện thực `VideoProbe`.

Chức năng: lấy (rộng, cao) để kiểm tra ô chọn, và xuất 1 frame thành JPEG cho canvas chọn đối tượng.
Input  : thư mục job (chứa source.mp4), chỉ số frame.
Output : tuple kích thước / bytes JPEG; None khi không đọc được.
Lưu ý  : đây là NƠI DUY NHẤT của tầng API import cv2 — service và routes không biết OpenCV.
"""

from pathlib import Path

import cv2

from src.api.ports import VideoProbe
from src.worker.command import SOURCE_NAME


class Cv2VideoProbe(VideoProbe):
    """Đọc thông tin video gốc của job bằng cv2.VideoCapture."""

    #: Cạnh DÀI tối đa của ảnh preview (12-12). Đo trên clip 4K (3840×2160), 1 lần/cấu hình:
    #:   không resize : 149,5 ms · JPEG **5 276 KB**
    #:   ≤ 960        : 147,2 ms · JPEG   **175 KB**
    #:
    #: ⚠ ĐỌC ĐÚNG SỐ NÀY: resize **KHÔNG làm nhanh** (149,5 → 147,2 ms, chênh nằm trong nhiễu) —
    #: nút thắt là MỞ FILE + decode 4K, không phải encode JPEG. Cái resize cứu là **DUNG LƯỢNG
    #: (30×) và RAM**, tức băng thông loopback và nguy cơ OOM khi kéo slider.
    #: Muốn nhanh thì phải cắt SỐ REQUEST (debounce ở `FrameTimeline`: 30 → ~2 request/giây).
    #:
    #: Ảnh chọn ô chỉ để NGƯỜI NHÌN (model đọc frame gốc từ video) nên hạ cỡ an toàn về chất lượng —
    #: nhưng **phải trả kèm cỡ gốc** cho UI, nếu không `SelectionCanvas` vẽ ô theo px ảnh đã resize
    #: ⇒ toạ độ lệch 4× trên video 4K (xem route `preview`, header `X-Video-Width`).
    PREVIEW_MAX_SIDE = 960

    def __init__(self, *, source_name: str = SOURCE_NAME, jpeg_quality: int = 85,
                 max_side: int | None = None) -> None:
        self._source_name = source_name
        self._quality = int(jpeg_quality)
        # `None` = dùng hằng của lớp (đổi được trong test); `0` = TẮT resize (giữ hành vi cũ).
        self._max_side = self.PREVIEW_MAX_SIDE if max_side is None else int(max_side)

    def preview_size(self, job_dir: Path) -> tuple[int, int] | None:
        """(rộng, cao) của ảnh preview SAU resize — UI cần để quy đổi toạ độ chuột.

        Khác `probe_size` (cỡ GỐC của video): cái đó dùng để kiểm ô chọn có nằm trong khung.
        """
        info = self.probe_info(job_dir)
        if not info:
            return None
        return self._co_sau_resize(int(info.get("width") or 0), int(info.get("height") or 0))

    def _co_sau_resize(self, w: int, h: int) -> tuple[int, int]:
        if self._max_side <= 0 or w <= 0 or h <= 0:
            return w, h
        dai = max(w, h)
        if dai <= self._max_side:
            return w, h
        ti = self._max_side / float(dai)
        return max(1, round(w * ti)), max(1, round(h * ti))

    def probe_size(self, job_dir: Path):
        cap = cv2.VideoCapture(str(self._video_path(job_dir)))
        try:
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        finally:
            cap.release()
        return (width, height) if width > 0 and height > 0 else None

    def probe_info(self, job_dir: Path):
        """Số frame / fps / kích thước — nền của thanh tua ở UI.

        Đo 12-12 trên `data/clip_be2.mp4`: `CAP_PROP_FRAME_COUNT` trả **444**, và đếm bằng cách đọc
        hết cũng ra **444** ⇒ con số này tin được với H.264 thường. Vẫn trả `None` khi ≤ 0: file
        hỏng/đang ghi dở cho ra 0, mà UI đọc 0 sẽ vẽ slider 1 nấc và người dùng tưởng video rỗng.

        KHÔNG dùng `fps` để tính tổng thời lượng thay cho `frames`: video VFR (điện thoại quay) có
        fps danh nghĩa sai, còn `frames` vẫn là số frame thật phải phát.
        """
        path = self._video_path(job_dir)
        if not path.is_file():
            return None
        cap = cv2.VideoCapture(str(path))
        try:
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        finally:
            cap.release()
        if frames <= 0:
            return None
        return {"frames": frames, "fps": fps, "width": width, "height": height}

    def frame_jpeg(self, job_dir: Path, index: int = 0):
        path = self._video_path(job_dir)
        if not path.is_file():
            return None
        cap = cv2.VideoCapture(str(path))
        try:
            # KẸP index: `set()` trả True cả với index ngoài dải, rồi `read()` trả False ⇒ route cũ
            # biến thành 404 và người dùng thấy "không đọc được frame" thay vì "ngoài phạm vi".
            if index > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, frame = cap.read()
        finally:
            cap.release()
        if not ok or frame is None:
            return None
        if self._max_side > 0:
            h, w = frame.shape[:2]
            rw, rh = self._co_sau_resize(w, h)
            if (rw, rh) != (w, h):
                frame = cv2.resize(frame, (rw, rh), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), self._quality])
        return bytes(buffer) if ok else None

    def _video_path(self, job_dir: Path) -> Path:
        return Path(job_dir) / self._source_name
