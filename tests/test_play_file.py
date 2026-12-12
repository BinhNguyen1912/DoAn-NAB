"""Test `tools/play_file.py` — đường TUA video để chọn vật (12-12).

Vì sao test riêng, không nhồi vào test_live_pipeline: tool này **cố ý KHÔNG import
`live_tracking`** (người dùng yêu cầu "không đụng luồng realtime"). Test ở đây chỉ chạm
`_Phat` (tua) + `PromptSelector` (kéo ô) — hai thứ quyết định tính năng chạy đúng hay không.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.play_file import _Phat  # noqa: E402

CLIP = ROOT / "data" / "demo_binh1_chai.mp4"


class TestTuaFrame:
    """`_Phat.seek` phải trả ĐÚNG frame — nếu không, người dùng chọn ô trên frame họ thấy,
    nhưng model nhận frame khác ⇒ bám sai mà không có lỗi nào."""

    @pytest.fixture
    def clip(self):
        if not CLIP.is_file():
            pytest.skip("thiếu data/demo_binh1_chai.mp4 (file nặng, không commit)")
        return CLIP

    def test_seek_tra_dung_frame(self, clip):
        import cv2

        p = _Phat(clip, 110, 30.0)
        try:
            for idx in (0, 10, 50, 100, 109):
                ok, f = p.seek(idx)
                assert ok and f is not None
                c = cv2.VideoCapture(str(clip))
                try:
                    c.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    _ok, chuan = c.read()
                finally:
                    c.release()
                assert np.array_equal(f, chuan), f"seek({idx}) trả frame KHÁC frame {idx}"
        finally:
            p.dong()

    def test_tua_LUI_duoc(self, clip):
        """Tua lùi là ca `read()` không làm được — phải seek. Người dùng tua tới/lui liên tục."""
        import cv2

        p = _Phat(clip, 110, 30.0)
        try:
            p.seek(81)
            ok, f = p.seek(20)
            assert ok
            c = cv2.VideoCapture(str(clip))
            try:
                c.set(cv2.CAP_PROP_POS_FRAMES, 20)
                _ok, chuan = c.read()
            finally:
                c.release()
            assert np.array_equal(f, chuan), "tua LÙI trả sai frame"
        finally:
            p.dong()

    def test_seek_kep_bien_khong_nem(self, clip):
        """Seek âm hoặc vượt tổng phải KẸP, không ném (người dùng bấm giữ phím tua)."""
        p = _Phat(clip, 110, 30.0)
        try:
            p.seek(-50)                      # kẹp về 0
            p.seek(99999)                    # kẹp về cuối
            assert 0 <= p.idx <= 110
        finally:
            p.dong()

    def test_doc_tien_lien_tuc_khop_clip(self, clip):
        """`doc()` phải đọc tuần tự đúng như clip (không nhảy frame)."""
        p = _Phat(clip, 110, 30.0)
        try:
            n = 0
            while True:
                ok, _f = p.doc()
                if not ok:
                    break
                n += 1
            assert n == 110, f"đọc được {n} frame, clip có 110"
        finally:
            p.dong()


class TestKeoOVaBamNgay:
    """Luồng người dùng: tua → kéo ô → THẢ CHUỘT là bám, từ ĐÚNG frame đó.

    Kiểm bằng `PromptSelector` thật + sự kiện chuột tổng hợp (không cần cửa sổ) — đúng cách
    module đó đã được thiết kế để test headless.
    """

    def test_tha_chuot_la_co_bbox_ngay(self):
        import cv2

        from src.prompt_selector import PromptSelector

        sel = PromptSelector((480, 640))
        sel.bind(np.zeros((480, 640, 3), np.uint8))
        assert not sel.has_bbox()

        sel.on_mouse(cv2.EVENT_LBUTTONDOWN, 100, 120, 0, None)
        sel.on_mouse(cv2.EVENT_MOUSEMOVE, 200, 260, 0, None)
        sel.on_mouse(cv2.EVENT_LBUTTONUP, 260, 300, 0, None)

        assert sel.has_bbox(), "thả chuột mà chưa có bbox ⇒ tool không bám ngay được"
        x1, y1, x2, y2 = sel.bbox
        assert (x1, y1, x2, y2) == (100, 120, 260, 300)

    def test_o_qua_nho_khong_duoc_nhan(self):
        """Ô < MIN_BOX phải bị từ chối — nếu nhận, SAM 2 bám vào ô rác (đo thật 27-10)."""
        import cv2

        from src.prompt_selector import PromptSelector

        sel = PromptSelector((480, 640))
        sel.bind(np.zeros((480, 640, 3), np.uint8))
        sel.on_mouse(cv2.EVENT_LBUTTONDOWN, 100, 100, 0, None)
        sel.on_mouse(cv2.EVENT_LBUTTONUP, 104, 104, 0, None)
        assert not sel.has_bbox(), "ô 4×4 vẫn được nhận ⇒ sẽ bám vào rác"


class TestTenCuaSoAscii:
    """Tên cửa sổ PHẢI là ASCII thuần.

    Đo 12-12 trên máy này (OpenCV 5.0, backend **QT5**): tên chứa dấu `—` (em dash) làm QT5
    KHÔNG tạo được window handle ⇒

        cv2.error: (-27:Null pointer) NULL window handler in setMouseCallbackImpl

    trong khi tên ASCII cùng độ dài chạy bình thường. Đây là lỗi của backend QT với chuỗi
    non-ASCII, KHÔNG phải do display/Wayland — nên đừng "sửa" bằng cách ép X11 hay đổi
    `WINDOW_*` flag (đã thử cả hai, đều không cứu).

    Test này rẻ và bắt đúng lớp lỗi đó: ai đổi tên cửa sổ sang tiếng Việt có dấu ⇒ ĐỎ ngay,
    không phải chờ đến lúc chạy mới thấy traceback.
    """

    def test_ten_cua_so_la_ascii(self):
        from tools.play_file import TEN_CUA_SO

        assert TEN_CUA_SO.isascii(), (
            f"tên cửa sổ có ký tự non-ASCII: {TEN_CUA_SO!r} — QT5 sẽ không gắn được "
            "setMouseCallback (lỗi 'NULL window handler')"
        )

    def test_moi_chuoi_hien_tren_cua_so_la_ascii(self):
        """Mọi câu vẽ bằng `cv2.putText` cũng phải ASCII: font Hershey KHÔNG có glyph dấu."""
        from tools.play_file import _HUONG_DAN

        for d in _HUONG_DAN:
            assert d.isascii(), f"câu hướng dẫn có dấu (Hershey không render được): {d!r}"


class TestChonCameraIndex:
    """12-12: relay PHẢI nhận được camera index.

    Người dùng có **camera RỜI** cắm ngoài. Đo bằng máy trên Windows (bỏ qua WSL/relay):
        index 0 (laptop, bị che) : mean **0,0**  → đen tuyệt đối
        index 1 (camera rời)     : mean **146,4** → có hình
    Trước bản sửa, `cam_relay.sh` gọi `start_cam_relay.cmd ${PORT}` **không truyền camera** ⇒ relay
    luôn mở index 0; bật lại bao nhiêu lần cũng đen, và triệu chứng đọc ra thành "camera hỏng".

    Nếu ai bỏ tham số đó đi, test này ĐỎ ngay thay vì để mất cả buổi.
    """

    def test_cam_relay_truyen_camera_index(self):
        run_sh = (ROOT / "scripts" / "cam_relay.sh").read_text(encoding="utf-8")
        assert "_cam=" in run_sh, "cam_relay.sh không đọc CAM_INDEX ⇒ không chọn được camera"
        dong = [d for d in run_sh.splitlines() if "start_cam_relay.cmd" in d and "Invoke-CimMethod" in d]
        assert dong, "không thấy dòng khởi động relay"
        assert "${_cam}" in dong[0], f"dòng khởi động relay KHÔNG truyền camera: {dong[0][:120]}"

    def test_cmd_nhan_va_truyen_camera(self):
        cmd = (ROOT / "tools" / "start_cam_relay.cmd").read_text(encoding="utf-8")
        assert "set CAM=%~2" in cmd, "start_cam_relay.cmd không nhận tham số camera thứ 2"
        assert "--camera %CAM%" in cmd, "start_cam_relay.cmd không truyền --camera xuống relay"

    def test_target_demoip_dat_cam_index(self):
        run_sh = (ROOT / "run").read_text(encoding="utf-8")
        assert "CAM_INDEX" in run_sh, "`run` không hỗ trợ CAM_INDEX ⇒ phải sửa tay mỗi lần"


class TestCameraIndexNamTrongNhanhDemoip:
    """`CAM_INDEX` phải nằm trong nhánh `demoip)`, KHÔNG phải `demoip-reid)`.

    Vì sao có test này: bản đầu tôi chèn nhầm vào `demoip-reid)` ⇒ `./run demoip` chạy bình
    thường (không lỗi) nhưng **không hề đọc camera đã lưu**, im lặng dùng index 0. Triệu chứng
    đúng như cũ: đen. Test này khoá ĐÚNG NHÁNH, không chỉ khoá "chuỗi có xuất hiện trong file".
    """

    @staticmethod
    def _nhanh(ten: str) -> str:
        """Nội dung một nhánh `case` của `run` (từ `  <ten>)` tới `    ;;`)."""
        s = (ROOT / "run").read_text(encoding="utf-8")
        dau = f"  {ten})\n"
        assert dau in s, f"không thấy nhánh {ten}) trong run"
        return s.split(dau, 1)[1].split("    ;;", 1)[0]

    def test_demoip_doc_camera_da_luu(self):
        khoi = self._nhanh("demoip")
        assert "camera_index" in khoi, "nhánh demoip) không đọc data/.camera_index"
        assert "camera index=" in khoi, "nhánh demoip) không in camera đang dùng"

    def test_demoip_co_canh_bao_anh_toi(self):
        """Phải kiểm **nội dung** cảnh báo, không chỉ tên biến.

        Bản đầu tôi khoá `"_sang" in khoi` ⇒ đột biến "đổi tên biến" vẫn XANH (đã đo: Đ2 xanh),
        tức test không chứng minh được là cảnh báo còn chạy. Khoá câu chữ người dùng SẼ ĐỌC.
        """
        khoi = self._nhanh("demoip")
        assert "ẢNH RẤT TỐI" in khoi, "nhánh demoip) không cảnh báo ảnh tối ⇒ lại đen mà không biết vì sao"
        assert "Nắp trượt" in khoi, "cảnh báo thiếu bước kiểm nắp che camera"
        assert "./run cam" in khoi, "cảnh báo không chỉ đường dò camera"

    def test_demoip_reid_cung_doc_camera(self):
        """`demoip-reid` cũng phải dùng camera đã lưu (nhất quán), nhưng KHÔNG cần cảnh báo sáng."""
        khoi = self._nhanh("demoip-reid")
        assert "camera_index" in khoi, "demoip-reid) không đọc camera đã lưu"

    def test_target_cam_ghi_file(self):
        khoi = self._nhanh("cam")
        assert ".camera_index" in khoi, "target cam không ghi file cấu hình"
        assert "cam_relay.sh\" stop" in khoi or "cam_relay.sh stop" in khoi, (
            "target cam phải DỪNG relay trước khi dò — không thì relay đang giữ cam ⇒ mọi index "
            "khác trả 'KHONG MO DUOC' và kết quả dò sai"
        )
