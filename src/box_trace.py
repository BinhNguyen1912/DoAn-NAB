"""Ghi dấu (trace) chuỗi ảnh → kết quả → frame vẽ của đường hiển thị MƯỢT.

Chức năng:
    Một dòng JSONL cho MỖI lần vẽ overlay, đủ để trả lời: "ô đang vẽ được suy ra từ ảnh nào,
    suy luận xong lúc nào, vẽ lúc nào, vẽ ô nào". Không có nó thì `age_ms` hiện tại (tính từ lúc
    publish, tức SAU khi model chạy xong) không phải tuổi dữ liệu đầu vào — xem plan
    `docs/plan/05-12-2026-demoip-box-bam-sat-vat.md` mục "Protocol đo".

Input:
    `BoxTrace(path)` — đường dẫn file JSONL. Ba hàm ghi: `capture`, `publish`, `render`, cùng
    `close()`. Mọi mốc thời gian do nơi gọi truyền vào, đã đo bằng `time.perf_counter_ns()`
    (AGENTS §6: số đo thời lượng không dùng `time.time()`).

Output:
    File JSONL: dòng `publish` (mỗi kết quả suy luận) + dòng `render` (mỗi lần vẽ overlay).
    `summary()` trả dict đếm/tuổi để phiên tự khai vào `summary.json`.

Lưu ý:
    - Ghi file là FAIL-OPEN: lỗi đĩa chỉ cảnh báo MỘT lần rồi tắt trace, không được giết phiên demo.
    - `None` KHÁC `0`: trường chưa đo được ghi `None`, không ghi 0 (bẫy "0 ≠ đã đo", AGENTS §6).
    - Trace KHÔNG đổi hành vi: không sửa `TrackingResult`, không đổi cổng nghi/MẶT, không đổi ô.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path


def now_ns() -> int:
    """Mốc thời gian đơn điệu (ns) — dùng CHUNG một đồng hồ cho mọi mốc của một tiến trình."""
    return time.perf_counter_ns()


def ms(delta_ns) -> float | None:
    """Đổi chênh lệch ns → ms; `None` khi thiếu mốc (KHÔNG trả 0)."""
    if delta_ns is None:
        return None
    return round(float(delta_ns) / 1e6, 3)


class BoxTrace:
    """Bộ ghi trace bất biến theo từng lần vẽ; mặc định TẮT (`path=None`).

    Vì sao bật/tắt bằng `path=None` thay vì cờ riêng: nơi gọi chỉ cần truyền `None` là toàn bộ
    đường cũ chạy y nguyên (artifact/benchmark cũ tái lập được), còn khi bật thì mọi nhánh đều
    ghi cùng một schema.
    """

    def __init__(self, path=None):
        self.path = None if not path else str(path)
        self._fh = None
        self._loi = False
        # HAI thread cùng ghi: `publish` ở luồng suy luận, `render` ở vòng hiển thị. Thiếu khoá thì
        # hai dòng JSON có thể chen ký tự vào nhau ⇒ file hỏng và scorer đọc ra "thiếu slot".
        self._lock = threading.Lock()
        self._n_publish = 0
        self._n_render = 0
        self._n_render_co_o = 0
        if self.path:
            try:
                target = Path(self.path)
                target.parent.mkdir(parents=True, exist_ok=True)
                self._fh = open(target, "w", encoding="utf-8")  # noqa: SIM115 — đóng ở close()
            except OSError as exc:                      # fail-open: không giết phiên
                print(f"[canh-bao] không mở được trace {self.path}: {exc} — tắt trace")
                self.path = None

    # ------------------------------------------------------------------ API

    @classmethod
    def mo(cls, path):
        """Mở trace; `None`/rỗng ⇒ trả `None` để nơi gọi không phải rẽ nhánh."""
        if not path:
            return None
        return cls(path)

    @property
    def bat(self) -> bool:
        return self._fh is not None

    def publish(self, **fields) -> None:
        """Một kết quả suy luận vừa được chốt (chưa chắc đã được vẽ)."""
        self._ghi({"loai": "publish", **fields})

    def render(self, *, bbox_model=None, bbox_draw=None, drawn=True, **fields) -> None:
        """Một lần vẽ overlay. `drawn=False` (ẩn/không có ô) vẫn ghi — mẫu số không được rơi."""
        self._ghi({
            "loai": "render",
            "drawn": bool(drawn),
            "bbox_model": None if bbox_model is None else [int(v) for v in bbox_model],
            "bbox_draw": None if bbox_draw is None else [int(v) for v in bbox_draw],
            **fields,
        })

    def summary(self) -> dict:
        """Số đếm + trạng thái cho `summary.json`. `None` = trace tắt hoặc chưa ghi dòng nào."""
        if not self.path:
            return {"bat": False}
        with self._lock:
            return {
            "bat": True,
            "duong_dan": self.path,
                "so_publish": self._n_publish,
                "so_render": self._n_render,
                "so_render_co_o": self._n_render_co_o,
                "loi_ghi": bool(self._loi),
            }

    def close(self) -> None:
        with self._lock:
            fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            fh.close()
        except OSError:                              # fail-open ở bước đóng
            pass

    # ------------------------------------------------------------------ nội bộ

    def _ghi(self, row) -> bool:
        """Ghi một dòng JSON; trả True nếu ĐÃ ghi được (counter phải tăng trong cùng lock). Khoá vì HAI thread cùng ghi (publish ở luồng suy luận, render ở vòng
        hiển thị): thiếu khoá thì hai dòng có thể chen ký tự vào nhau ⇒ file hỏng và scorer đọc ra
        "thiếu slot" thay vì "trace hỏng"."""
        loi = None
        with self._lock:
            if self._fh is None or self._loi:
                return False
            try:
                self._fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                # Đếm TRONG CÙNG lock với lần ghi: bản trước tăng ở lần acquire thứ hai ⇒
                # `summary()` có thể hụt 1 dòng nếu ai đó đọc đúng lúc đang ghi.
                ty = row.get("loai")
                if ty == "publish":
                    self._n_publish += 1
                elif ty == "render":
                    self._n_render += 1
                    if row.get("drawn"):
                        self._n_render_co_o += 1
                return True
            except (OSError, TypeError, ValueError) as exc:
                # TypeError: một trường không serialize được (vd numpy scalar lọt vào) — cảnh báo
                # một lần rồi tắt, KHÔNG nuốt im lặng để người đọc tưởng trace đã đủ dòng.
                self._loi = True
                loi = exc
        print(f"[canh-bao] ghi trace thất bại ({type(loi).__name__}: {loi}) — tắt trace")
        return False
