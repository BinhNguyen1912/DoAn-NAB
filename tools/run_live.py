"""
Lệnh chạy pipeline live end-to-end: VideoSource → TrackerEngine → PromptSelector → overlay.

Cách chạy (env conda `samurai`):
  # Webcam live + chọn đối tượng bằng chuột (chạy trên máy có camera + màn hình):
  python tools/run_live.py --source 0 --display
  # Camera điện thoại/IP qua RTSP:
  python tools/run_live.py --source rtsp://IP:554/stream --display
  # Video file (headless — in số liệu console, không mở cửa sổ):
  python tools/run_live.py --source data/video.mp4 --bbox data/dog_bbox_frame0.txt

Phím trong cửa sổ (--display):
  - kéo chuột vẽ ô quanh đối tượng → thả chuột → track khởi động từ ô đó
  - r          : dừng track, quay về chế độ chọn lại trên frame hiện tại
  - q hoặc ESC : thoát đúng cách
  (chỉ định --bbox thì track ngay, không cần kéo; vẫn bấm r để chọn lại bằng chuột)

--record FILE : ghi video HUD; nguồn LIVE tự ghi thêm FILE có hậu tố `_raw` trước đuôi.
--config FILE : đọc cấu hình từ YAML (configs/default.yaml) — flag CLI đè file.
Số FPS/latency in ra console là THỰC ĐO trên máy (ADR-0002 — trung thực).
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# Tắt progress bar tqdm của SAM 2 cho output console gọn.
# Import có bảo vệ: `sam2` cài từ upstream (không vendor trong Git) → máy/CI chưa cài
# sam2 vẫn import được module này (CLI test bằng engine giả chạy được trong CI).
try:
    import sam2.sam2_video_predictor as _vp          # noqa: E402

    _vp.tqdm = lambda it, *a, **k: it
except ImportError:  # sam2 chưa cài — chỉ ảnh hưởng việc ẩn progress bar khi chạy thật
    pass

from src.identity_guard import DEFAULT_LOST_RESET_STREAK       # noqa: E402
from src.provenance import la_code_ban                        # noqa: E402
from src.identity_guard import DEFAULT_SETTLE_STEPS          # noqa: E402
from src.tracker_engine import MODEL_OVERRIDE_CHO_PHEP        # noqa: E402
from src.tracker_engine import TrackerEngine                 # noqa: E402
from src.live_pipeline import QUIT_KEYS, run_interactive, run_tracking  # noqa: E402
from src.live_tracking import xyxy_to_xywh                   # noqa: E402
from src.smooth_display import run_smooth_display             # noqa: E402
from src.prompt_selector import PromptSelector               # noqa: E402
from src.config import REPO_ROOT, load_config, merge_cli_overrides, resolve_checkpoint  # noqa: E402
from src.metrics_logger import run_info_path_for, write_run_info  # noqa: E402
from src.video_source import open_video_source               # noqa: E402
from src.visualizer import Visualizer                        # noqa: E402
from src.worker import find_ffmpeg, transcode_for_web          # noqa: E402
from src.url_safe import an_userinfo

WINDOW_NAME = "Camera AI - SAMURAI (keo chuot chon doi tuong)"

# Cờ cảnh báo ghi progress: chỉ in MỘT lần để không spam console mỗi frame
_PROGRESS_WARNED = [False]


def _safe_warning(message):
    """Cảnh báo về sidecar không được chặn việc chốt số liệu/video HUD."""
    try:
        print(message)
    except OSError:
        return


def _write_progress(path, frames, total=None):
    """Ghi tiến trình xử lý ra JSON để backend web hiển thị progress bar thật.

    Chức năng: dựng dict {"frames", "total", "updated_at"} rồi ghi ATOMIC ra `path`
               (file tạm + os.replace) — backend đọc không bao giờ thấy file dở.
    Input  : path (str|None — None thì bỏ qua, dùng cho đường chạy cũ),
             frames (int — số frame ĐÃ xử lý xong), total (int|None — tổng dự kiến).
    Output : None.
    Lưu ý  : lỗi ghi (đĩa đầy/quyền) chỉ cảnh báo một lần rồi thôi — không được làm
             chết pipeline chỉ vì file tiến trình.
    """
    if not path:
        return
    payload = {"frames": int(frames), "total": (None if total is None else int(total)),
               "updated_at": time.time()}
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, path)
    except OSError as exc:
        if not _PROGRESS_WARNED[0]:
            _PROGRESS_WARNED[0] = True
            print(f"[canh bao] không ghi được progress JSON ({exc}) — bỏ qua bước này")


def _total_frames_hint(source):
    """Tổng số frame dự kiến của nguồn (chỉ biết chắc với FILE video).

    Input  : source (int webcam | str đường dẫn file | str rtsp/http).
    Output : int (>0) hoặc None khi không xác định được (webcam/stream).
    Lưu ý  : webcam/RTSP trả về rác (0 hoặc số vô nghĩa) → phải lọc, nếu không
             thanh tiến trình sẽ nhảy sai. Chỉ tin khi là file thật trên đĩa.
    """
    if not isinstance(source, str) or not os.path.isfile(source):
        return None
    cap = cv2.VideoCapture(source)
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    return total if total > 0 else None

def _dump_cfg(args):
    """Đọc `--dump-mask-frames`/`--dump-mask-dir` ⇒ `(set[int], str)`. Sai định dạng ⇒ SystemExit."""
    raw = (getattr(args, "dump_mask_frames", "") or "").strip()
    if not raw:
        return set(), ""
    try:
        frames = {int(x) for x in raw.replace(" ", "").split(",") if x != ""}
    except ValueError:
        raise SystemExit(f"[LOI] --dump-mask-frames phải là danh sách số, nhận {raw!r}")
    if any(f < 0 for f in frames):
        raise SystemExit("[LOI] --dump-mask-frames: số frame không âm")
    src = str(getattr(args, "source", ""))
    # P2 review độc lập 23-11: với webcam/relay/RTSP thì "số frame" là bộ đếm PHIÊN, không phải frame
    # của clip ⇒ `mask_NNNNNN.png` không ghép được với GT nào. Và không có `--bbox` thì `_load_bbox`
    # im lặng dùng ô giữa 80×80 (bẫy "hộp mặc định rơi vào nền", AGENTS §6 ca Colab 13-11).
    if not (Path(src).is_file() if src else False):
        raise SystemExit(f"[LOI] --dump-mask-frames chỉ dùng cho nguồn là FILE (đang là {src!r}): "
                         "với webcam/RTSP số frame là bộ đếm phiên, không ghép được với GT")
    if not getattr(args, "bbox", None) and not getattr(args, "bbox_file", None):
        raise SystemExit("[LOI] --dump-mask-frames cần --bbox/--bbox-file tường minh: ô mặc định "
                         "giữa frame hay rơi vào nền ⇒ mask chấm ra số vô nghĩa")
    out_dir = getattr(args, "dump_mask_dir", "") or ""
    if not out_dir:
        csv = getattr(args, "metrics_csv", None)
        if not csv:
            raise SystemExit("[LOI] --dump-mask-frames cần --dump-mask-dir (hoặc --metrics-csv)")
        out_dir = str(Path(csv).with_suffix("")) + "_masks"
    return frames, out_dir


def _dump_mask_callback(out_dir, frames, info, base=None):
    """Tạo `on_frame` ghi `mask_<số frame video>.png` cho các frame trong `frames`.

    Vì sao cần ở đường CLI: `tools/live_worker.py` (web) đã có `--dump-mask-frames`, còn
    `tools/run_live.py` thì KHÔNG ⇒ không chấm được `./run miou` cho bất kỳ phiên CLI nào (kể cả
    phiên có Re-ID — đường mà web không có). Đo 23-11: A/B `binh1` phải chấm mask-vs-GT thì mới
    trả lời được "Re-ID nhận lại ĐÚNG vật hay nhận bừa", mà không có file mask nào để chấm.

    Tên file đi theo **số frame video** (đếm theo thứ tự callback, nguồn đọc tuần tự từ frame 0),
    KHÔNG theo `result.frame_idx` (bộ đếm nội bộ engine) — bài học P0 14-11: đặt tên theo engine
    làm `mask_000013.png` chứa mask của frame 42 ⇒ mIoU sai mà không cảnh báo.

    Mask RỖNG vẫn ghi (file toàn 0): "model trả rỗng" là kết quả ĐO ĐƯỢC, phải chấm 0,0 khi GT có
    vật — không có file sẽ bị đọc thành "chưa đo" (AGENTS §6).
    """
    if not out_dir or not frames:
        return base
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    da_ghi, ghi_de = [], []
    state = {"n": 0}

    def _cb(img, result):
        n = state["n"]
        state["n"] = n + 1
        if n in frames:
            mask = getattr(result, "mask", None)
            if mask is None:
                print(f"[canh-bao] frame {n}: model không trả mask ⇒ không ghi file "
                      "(chấm điểm sẽ đếm là 'thiếu mask', KHÔNG phải 0,0)")
            else:
                arr = np.asarray(mask)
                if arr.size == 0:
                    # P0 tự bắt (23-11): `_lost_result()` trả mask **0×0** (không phải `None`) ⇒
                    # `cv2.imwrite` NÉM `!_img.empty()` và **giết cả phiên đo** (lần chạy re-ID trên
                    # `clip_be2` dừng ở frame 259/444 mà không ai báo). Mask 0×0 = "model trả RỖNG"
                    # ⇒ ghi file TOÀN 0 đúng kích thước frame (mới chấm được 0,0) thay vì bỏ qua.
                    shape = img.shape[:2] if img is not None else (1, 1)
                    arr = np.zeros(shape, bool)
                d = target / f"mask_{n:06d}.png"
                if d.exists():
                    ghi_de.append(n)
                ok = cv2.imwrite(str(d), (arr > 0).astype(np.uint8) * 255)
                if not ok:
                    print(f"[canh-bao] frame {n}: ghi mask thất bại ({d})")
                else:
                    da_ghi.append(n)
            if len(da_ghi) + len(ghi_de) >= len(frames):
                _write_mask_manifest(target, info, frames, da_ghi, ghi_de, state["man"])
                state["man"] = True
        return base(img, result) if base is not None else True

    state["man"] = False
    _cb.write_manifest = lambda: _write_mask_manifest(target, info, frames, da_ghi, ghi_de,
                                                      state["man"])
    return _cb


def _write_mask_manifest(target, info, frames, da_ghi, ghi_de, da_ghi_lan_nay=False):
    """Ghi `manifest.json` cạnh mask để `score_miou` đối chiếu được (cùng clip, cùng frame)."""
    path = Path(target) / "manifest.json"
    if da_ghi_lan_nay:
        return                  # `finally` gọi lần hai trong CÙNG phiên ⇒ không phải cảnh báo
    if path.exists():           # hai lần chạy vào cùng thư mục: KHÔNG ghi đè rồi im lặng
        print(f"[canh-bao] {path} đã có — KHÔNG ghi đè manifest (mask có thể của lần chạy khác) "
              "⇒ dùng --dump-mask-dir MỚI cho mỗi lần chạy")
        return
    data = dict(info)
    data.update({"frames_yeu_cau": sorted(frames), "frames_da_ghi": sorted(da_ghi),
                 "so_file_ghi_de": len(ghi_de), "frame_goc_cua_phien": 0})
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as exc:
        print(f"[canh-bao] không ghi được {path}: {exc}")


def _progress_callback(path, total, every=5):
    """Tạo callback `on_frame` ghi progress mỗi `every` frame; luôn trả True (không dừng).

    Input  : path (str|None), total (int|None), every (int ≥ 1).
    Output : hàm callback(img, result) -> True; hoặc None khi không cần ghi progress.
    Lưu ý  : trả False sẽ làm run_tracking DỪNG vòng lặp — nên tuyệt đối không trả False.
    """
    if not path:
        return None

    def _cb(_img, result):
        frames = getattr(result, "frame_idx", 0) + 1
        if frames % every == 0 or (total is not None and frames >= total):
            _write_progress(path, frames, total)
        return True

    return _cb


def _git_rev() -> str:
    """Git SHA ngắn của lần chạy ("unknown" nếu không phải repo) — số liệu còn khớp code không."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# Trần thời gian cho `git status --porcelain` (đo 02-12: **9,7 s** trên `/mnt/d` của WSL khi `.scratch/`
# có nhiều frame mask chưa track). Trần cũ **10 s** sát đúng số đo ⇒ `_git_dirty()` trả `(None, None)`
# NGẪU NHIÊN: cùng một cây, lần chạy 1 ra `git_dirty_code: null`, lần chạy 2 ra `false` — đúng loại
# provenance "khi có khi không" mà `run_info` sinh ra để chống. `(None, None)` vẫn là giá trị hợp lệ
# (không phải repo), nhưng KHÔNG được xảy ra vì hết giờ một cách tình cờ.
_GIT_STATUS_TIMEOUT_S = 60


def _git_dirty() -> tuple:
    """`(git_dirty, git_dirty_code)`; `(None, None)` = không hỏi được (không phải repo/hỏng git).

    AGENTS §6: artifact phải có `git_dirty` — số đo trên cây bẩn KHÔNG tái lập được (review vòng 3
    bắt đúng ca `veto_demo_21-11`: `git_rev ee3058a` mà CSV đã có cột của commit sau).

    `git_dirty_code` = bẩn **bỏ qua `data/` và `.scratch/`** — artifact đang ghi nằm trong `data/` nên
    `git_dirty` luôn `true` một cách vô nghĩa (đo lại lần hai là file artifact bị sửa). Tái lập được
    ⇔ `git_dirty_code == false` (cùng quy ước `scripts/measure_watchdog.py`, review 08-11).
    Không ném: provenance không được làm chết phiên đo.
    """
    try:
        out = subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                             text=True, check=True, timeout=_GIT_STATUS_TIMEOUT_S).stdout
    # BUG THẬT 21-11 (phiên `demoip_1121-103854`): hàm này chạy trong `finally` sau Ctrl+C ⇒
    # `subprocess.run` ném **KeyboardInterrupt** ⇒ mất `run_info` VÀ bản H.264 hỏng (moov atom
    # not found). Cleanup KHÔNG được ném: bắt cả KeyboardInterrupt ở đây (Ctrl+C lần hai vẫn thoát
    # ở chỗ khác), đúng tinh thần "Ctrl+C không được làm mất số liệu" của `_finish_outputs`.
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
        return None, None
    lines = [ln for ln in out.splitlines() if ln.strip()]
    # `.scratch/` là VÙNG NHÁP (AGENTS §8) — tính nó là "code bẩn" thì mọi phiên đo đều
    # `git_dirty_code=True` và artifact không bao giờ tái lập được. Nay `data/` + `.scratch/`
    # nằm trong MỘT định nghĩa ở `src/provenance.la_code_ban`.
    return bool(lines), la_code_ban(out)


def _make_reid_session(engine, args):
    """Dựng ReIdSession khi bật re-ID (ADR-0003); None nếu tắt. Thiều model → báo lỗi có hướng dẫn."""
    if not getattr(args, "reid", False):
        return None
    from src.reid import DEFAULT_GOI_LAI_NGHI_BUOC, FaceEmbedder, ReIdSession

    def _abs(path):
        return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)

    detector, recognizer = _abs(args.reid_detector_model), _abs(args.reid_recognizer_model)
    cue = getattr(args, "reid_cue", "face")
    embedder = None
    if cue in ("face", "both"):
        missing = [p for p in (detector, recognizer) if not os.path.isfile(p)]
        if missing:
            if cue == "face":
                print(f"[LOI] thiếu model khuôn mặt: {missing[0]}\n"
                      f"  → tải theo docs/adr/0003 (đặt vào models/face/), rồi chạy lại")
                raise SystemExit(1)
            # cue=both mà thiếu model mặt → vẫn chạy được bằng cue vật thể
            print("[re-ID] thiếu model khuôn mặt → lùi về cue vật thể (object)")
            cue = "object"
        else:
            from src.reid import FaceEmbedder
            embedder = FaceEmbedder(detector, recognizer,
                                    min_face_px=args.reid_min_face_px,
                                    min_score=args.reid_min_detect_score)
    # In cả cổng NCC: người dùng phải THẤY ngưỡng nào đang bảo vệ buổi demo (tắt = 0).
    # Hiệu chuẩn: `data/reid_2clip_calib.json` (01-11) ⇒ ncc_min 0,35 tách được, cosine thì không.
    _ncc = float(getattr(args, "reid_obj_ncc_min", 0.0) or 0.0)
    print(f"[re-ID] bật cue={cue}: ngưỡng cosine mặt={args.reid_threshold}, "
          f"ngưỡng vật thể={getattr(args, 'reid_obj_threshold', 0.6)}, "
          f"ncc_min={_ncc:g}{' (TẮT)' if _ncc <= 0.0 else ''}, "
          f"đóng băng sau {args.lost_after_frames} frame mất dấu")
    if cue == "face":
        # Bug thật 01-11: test bằng VẬT với cue=face → 0 mẫu mặt → reid_score = -1 suốt phiên,
        # mất dấu là mất luôn. Nói ngay lúc khởi động thay vì để người dùng đoán.
        print("[re-ID] cue=face CHỈ nhận lại được KHUÔN MẶT. Đang bám VẬT (chai, hộp, remote)? "
              "thêm --reid-cue object (hoặc both).")
    # Veto "nhận lại vào MẶT/ĐẦU": dùng chính bộ dò mặt của cảnh báo ô chọn (`src/face_guard.py`).
    # Chỉ bật khi cue có VẬT THỂ (cue=face thì mặt là đích, veto sẽ tự im vì `_ref_phu_mat` True).
    face_veto = None
    if cue in ("object", "both") and getattr(args, "reid_face_veto", True):
        try:
            from src.face_guard import BoDoMat
            face_veto = BoDoMat()
        except Exception:                     # fail-open: thiếu model/opencv ⇒ như cũ
            face_veto = None
    session = ReIdSession(engine, embedder, threshold=args.reid_threshold,
                          lost_after_frames=args.lost_after_frames, ref_max=args.reid_ref_max,
                          min_face_px=args.reid_min_face_px, min_score=args.reid_min_detect_score,
                          cue=cue, obj_threshold=getattr(args, "reid_obj_threshold", 0.6),
                          obj_ncc_min=getattr(args, "reid_obj_ncc_min", 0.0),
                          lost_score_threshold=getattr(args, "lost_score_threshold", 0.0),
                          reacquire_confirm=getattr(args, "reid_confirm", 2),
                          verify_frames=getattr(args, "reid_verify", 2),
                          # 02-12: cổng nghỉ dò lại sau khi cổng NHẬN loại. `None` (không truyền
                          # cờ) = mặc định của `src/reid.py`; `0` = tái lập hành vi trước 02-12.
                          goi_lai_nghi_buoc=(DEFAULT_GOI_LAI_NGHI_BUOC
                                             if getattr(args, "reid_goi_lai_nghi_buoc", None) is None
                                             else args.reid_goi_lai_nghi_buoc),
                          face_veto=face_veto)
    # Giá trị HIỆU LỰC + session cho `_write_run_info`: không ghi thì phiên có/không cờ cổng nghỉ
    # TRÔNG Y HỆT NHAU, và "bao nhiêu lần bị cổng nhận loại" chỉ còn cách đọc CSV (P2 review 02-12).
    # Gán vào `args` theo đúng lối `args._metrics`.
    args._reid_goi_lai_nghi_buoc = session.goi_lai_nghi_buoc
    args._reid_session = session
    if face_veto is not None:
        # P3 review 21-11: `BoDoMat` là LƯỜI — thiếu `.onnx` thì `detect()` im lặng trả `[]`.
        # In "đã bật" lúc đó là hứa suông (clone mới không có model vì `models/` bị gitignore).
        _co_model = os.path.isfile(os.path.join(getattr(face_veto, "_model", "") or ""))
        if _co_model:
            print("[re-ID] veto: KHÔNG nhận lại ứng viên trùm khuôn mặt/đầu (khi ô chọn ban đầu không phải mặt)")
        else:
            print("[re-ID] veto mặt/đầu TẮT THẬT (thiếu models/face/face_detection_yunet_2023mar.onnx) "
                  "— xem docs/adr/0003 để tải model")
    return session


def _window_closed(window_name, seen_visible=None, max_misses=3):
    """True nếu người dùng đã đóng cửa sổ bằng nút X (OpenCV không tự thoát chương trình).

    Lưu ý WSLg/X11-từ-xa: cửa sổ được map TRỄ vài trăm ms sau `imshow` đầu tiên, và có thể
    báo "không thấy" một hai frame khi cửa sổ đang được vẽ lại/di chuyển → nếu tin ngay thì
    chương trình tự thoát trước khi người dùng kịp kéo chuột (lỗi thật 27-10-2026).
    Vì vậy: (a) chỉ coi là đóng khi cửa sổ TỪNG hiện ra, và (b) phải "không thấy" liên tiếp
    `max_misses` lần mới kết luận.

    seen_visible: dict trạng thái dùng chung ({"ok": bool, "miss": int}); bỏ trống thì giữ
    hành vi cũ (tin ngay lần đầu).
    """
    try:
        visible = cv2.getWindowProperty(window_name, cv2.WND_PROP_VISIBLE)
    except cv2.error:
        return True          # cửa sổ đã bị huỷ hẳn
    if visible >= 1:
        if seen_visible is not None:
            seen_visible["ok"] = True
            seen_visible["miss"] = 0
        return False
    if seen_visible is None:
        return True
    if not seen_visible.get("ok"):
        return False         # chưa từng thấy cửa sổ → đang map trễ, chưa phải đóng
    seen_visible["miss"] = int(seen_visible.get("miss", 0)) + 1
    return seen_visible["miss"] >= max_misses


def _device_note(device):
    """Câu ghi chú nêu đúng phần cứng đã chạy (CPU laptop hay GPU)."""
    if device == "cuda":
        try:
            import torch
            return f"GPU {torch.cuda.get_device_name(0)}"
        except Exception:
            return "GPU CUDA"
    return "máy CPU (không GPU NVIDIA)"


def _la_nguon_live(source):
    """Nguồn có phải LIVE (webcam / RTSP / HTTP relay) — tức nhịp frame không do mình quyết?

    Dùng để bật `pace_realtime` cho bản ghi video (ticket #44): chỉ nguồn live mới cần giữ
    nhịp theo đồng hồ thực; nguồn file phải ghi đúng fps của clip.
    """
    from src.video_source import is_camera_source

    if source is None:            # stub/test không khai `source` ⇒ coi như KHÔNG live (an toàn)
        return False
    text = str(source).strip().lower()
    if is_camera_source(source):
        return True
    return text.startswith(("rtsp://", "rtspt://", "http://", "https://"))


def _fps_nguon(source):
    """fps khai báo của nguồn; `0.0` khi không đọc được (caller tự fallback).

    Vì sao KHÔNG tự `cv2.VideoCapture`: `VideoSource` đã có property `source_fps` đọc đúng
    `CAP_PROP_FPS`. Mở nguồn lần hai bằng cv2 là thêm một chỗ có thể lỗi và (với webcam) tranh
    thiết bị. Cách mở-rồi-đóng ở đây theo đúng tiền lệ `_run_headless` (dòng ~1228,
    comment "nguồn mở 2 lần — chấp nhận được với webcam").

    CHỈ được gọi cho nguồn FILE: với webcam/RTSP, mở lần hai là tranh thiết bị (AGENTS §6
    "Device busy"). Caller (`_run_display`) chặn bằng `_la_nguon_live` trước.
    """
    try:
        vs = open_video_source(source).open()
        try:
            return float(vs.source_fps or 0.0)
        finally:
            vs.close()
    except Exception:                 # noqa: BLE001 — nguồn lạ không được làm chết phiên
        return 0.0


def _make_visualizer(args, record_size=None, record_fps=30.0):
    """Tạo Visualizer; nguồn LIVE ghi cả HUD và sidecar `_raw` chưa vẽ overlay.

    record_size=None → mở trì hoãn ở update() đầu tiên (display mode không biết trước
    kích thước frame — headless truyền thẳng từ peek).
    """
    # 11-12: `--hud-scale` chỉ đổi CỠ CHỮ HUD (tầng hiển thị). Mặc định 1.0 ⇒ 16 px như cũ, nên
    # artifact/số đo của mọi phiên cũ vẫn tái lập được (chữ không vào CSV).
    _hud_scale = float(getattr(args, "hud_scale", 1.0) or 1.0)
    viz = Visualizer(max_trajectory=args.max_trajectory,
                     font_size=max(8, int(round(16 * _hud_scale))),
                     # Fallback `False` (03-12): thiếu thuộc tính thì phải theo MẶC ĐỊNH MỚI, không
                     # theo mặc định cũ — nếu không, một caller quên set cờ sẽ lặng lẽ bật đường tím.
                     show_trajectory=getattr(args, "show_trajectory", False),
                     trajectory_seconds=getattr(args, "trajectory_seconds", None))
    if args.record:
        # Nguồn LIVE: giữ nhịp thời gian THỰC trong file (ticket #44 — đo 23-11: phiên 30,76 s
        # nhưng video chỉ 20,83 s ⇒ nhanh 1,48×). Nguồn FILE: ghi 1:1 đúng fps khai báo.
        args._record_fps = float(record_fps)
        args._record_pace = _la_nguon_live(getattr(args, "source", None))
        if viz.open_recorder(args.record, fps=record_fps, frame_size=record_size,
                             pace_realtime=args._record_pace):
            _safe_warning(f"[pipeline] ghi video: {args.record} ({record_fps:.0f} fps)")
            if args._record_pace:
                raw_path = _raw_record_path(args.record)
                if viz.open_raw_recorder(raw_path, fps=record_fps, frame_size=record_size):
                    args._raw_record_path = raw_path
                    _safe_warning(f"[pipeline] sẽ ghi nguồn sạch (frame trước HUD): {raw_path}")
        else:
            _safe_warning(f"[LOI] không ghi được video tới {args.record} — chạy không ghi")
    return viz


def _raw_record_path(path):
    """Tên file nguồn sạch cạnh video HUD, không ghi đè file gốc."""
    source = Path(path)
    return str(source.with_name(f"{source.stem}_raw{source.suffix or '.mp4'}"))


def _web_record_path(path):
    """Bản H.264 cạnh file ghi gốc: `demo.mp4` → `demo_web.mp4` (không bao giờ ghi đè bản gốc).

    Đuôi LUÔN là `.mp4`: `--record demo.avi` cho ra `demo_web.mp4` — H.264 nhét trong AVI thì Chrome
    vẫn không phát được, mà console lại báo "phát được" (review độc lập 09-11, P3).
    """
    source = Path(path)
    return source.with_name(f"{source.stem}_web.mp4")


def _export_web_record(args):
    """Xuất bản H.264 cho `--record` — Chrome/Edge KHÔNG giải mã mp4v của OpenCV.

    Đo 08-11 bằng Chrome headless thật: `canPlayType('video/mp4; codecs="mp4v.20.9")` trả `""` và
    `videoWidth = 0` ⇒ mở video demo bằng trình duyệt ra màn hình đen. Dùng lại
    `src/worker/web_export.py` (libx264 + yuv420p + faststart) mà API đã dùng cho job.

    KHÔNG BAO GIỜ ném lỗi: bản ghi gốc đã xong, thiếu ffmpeg chỉ là cảnh báo. Bắt cả
    `KeyboardInterrupt` — người vẫn hay bấm Ctrl+C lần hai khi thấy CLI "đứng" lúc chuyển mã
    (ffmpeg chạy im lặng, `capture_output`); Ctrl+C không được làm mất CSV/summary (18-10).
    """
    recorded = getattr(args, "record", None)
    if not recorded or not Path(recorded).is_file():
        return None
    target = _web_record_path(recorded)
    print(f"[pipeline] đang xuất bản H.264: {target}", flush=True)
    try:
        web = transcode_for_web(recorded, str(target))
    except (Exception, KeyboardInterrupt) as exc:   # noqa: BLE001 — xuất bản phụ không được làm sập CLI
        print(f"[canh bao] không xuất được bản H.264: {exc}")
        return None
    if web:
        print(f"[pipeline] bản H.264 phát được trên Chrome/Edge: {web}")
        return web
    # `transcode_for_web` trả None vì 5 lý do khác nhau (thiếu ffmpeg, ffmpeg lỗi, đích rỗng,
    # lỗi OS, timeout) ⇒ phải phân biệt, không được đổ hết cho "thiếu ffmpeg".
    if find_ffmpeg() is None:
        print(f"[canh bao] không có ffmpeg (cài `pip install imageio-ffmpeg`) — "
              f"{Path(recorded).name} là mp4v, Chrome/Edge KHÔNG phát được")
    else:
        print(f"[canh bao] chuyển mã H.264 thất bại (ffmpeg trả lỗi) — "
              f"{Path(recorded).name} vẫn là mp4v, Chrome/Edge KHÔNG phát được")
    return None


def _finish_recording(viz, args):
    """Đóng recorder rồi (chỉ khi đã ghi thật) xuất bản H.264.

    Thứ tự quan trọng: chưa đóng thì moov box chưa ghi, file còn dở. Còn việc có xuất hay không
    phải hỏi `viz.recording` TRƯỚC khi đóng: nếu `--record` mở ra lỗi mà file cùng tên từ lần chạy
    trước còn đó thì chuyển mã bản CŨ rồi in "phát được trên Chrome" — thành công giả (review 09-11).
    """
    if viz is None:
        return
    recorded = bool(getattr(viz, "recording", False))
    if not hasattr(args, "_raw_recorded"):
        args._raw_recorded = bool(getattr(viz, "raw_recording", False))
        try:
            viz.close_raw_recorder()
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 — sidecar không được chặn HUD.
            args._raw_recorded = False
            args._raw_record_path = None
            _safe_warning(f"[cảnh báo] không đóng được video nguồn sạch: {exc}")
    raw_recorded = bool(getattr(args, "_raw_recorded", False))
    raw_path = getattr(args, "_raw_record_path", None)
    viz.close_recorder()
    if raw_recorded:
        _safe_warning(f"[pipeline] đã ghi video nguồn sạch: {raw_path}")
    if recorded:
        _export_web_record(args)


def _finish_outputs(viz, metrics, args, reid_session=None):
    """Chốt số liệu TRƯỚC, xuất video SAU — nhưng video PHẢI luôn được đóng/xuất.

    `try/finally` là bắt buộc (review vòng 2, P2): `_finish_metrics` có thể ném (đĩa đầy, git không
    chạy được, Ctrl+C lần hai). Nếu không có `finally` thì recorder không được đóng TƯỜNG MINH và
    `demo_web.mp4` (bản duy nhất Chrome phát được) không bao giờ được tạo — đúng thứ PR này muốn có.
    """
    # P2 review 21-11: số ứng viên bị veto phải tới được artifact — nếu không thì "veto không chặn
    # oan" là câu không kiểm được. Gắn vào `args` (đã có sẵn ở mọi nhánh finally).
    if reid_session is not None:
        args._reid_veto_n = int(getattr(reid_session, "veto_mat_n", 0) or 0)
    if viz is not None:
        raw_path = getattr(args, "_raw_record_path", None)
        raw_recorded = bool(getattr(viz, "raw_recording", False))
        try:
            viz.close_raw_recorder()
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 — giữ được HUD dù sidecar lỗi.
            raw_recorded = False
            _safe_warning(f"[cảnh báo] không đóng được video nguồn sạch: {exc}")
        args._raw_recorded = raw_recorded
        if not raw_recorded:
            args._raw_record_path = None
            if raw_path:
                _safe_warning(f"[cảnh báo] chưa có video nguồn sạch hợp lệ: {raw_path}")
    try:
        if metrics is not None:
            if getattr(args, "_box_trace", None) is None:
                _finish_metrics(metrics, args, viz)
            else:
                _finish_metrics(metrics, args, viz, trace=args._box_trace)
    finally:
        _finish_recording(viz, args)


def _make_metrics(args):
    """Tạo MetricsLogger nếu `--metrics-csv`; tắt thì trả None (không log).

    Kèm `ResourceSampler` (yêu cầu 10 của GVHD: "mức sử dụng CPU/GPU") → lấy mẫu mỗi frame,
    ghi vào `summary["resources"]`. Không đo được (thiếu /proc, không GPU) thì trường = None.
    """
    if not args.metrics_csv:
        return None
    from src.metrics_logger import MetricsLogger
    from src.resource_usage import ResourceSampler

    sampler = ResourceSampler()
    sampler.start()
    print(f"[pipeline] ghi metrics: {args.metrics_csv} (+summary JSON nếu --metrics-summary)")
    return MetricsLogger(sampler=sampler)


def _finish_metrics(metrics, args, viz=None, trace=None):
    """Xuất CSV + (tuỳ chọn) summary JSON — gọi trong finally để Ctrl+C không mất số liệu.

    Nếu phiên KHÔNG có frame nào (mở camera lỗi, Ctrl+C quá sớm) thì **không ghi**, để không
    ghi đè kết quả tốt của lần chạy trước bằng file rỗng (bug gặp 21-10).
    """
    if metrics is None:
        return
    if not metrics.records:
        print("[metrics] chưa có frame nào — không ghi file (giữ nguyên kết quả lần chạy trước)")
        return
    metrics.write_csv(args.metrics_csv)
    # Nhịp phát / độ dài video (ticket #44): không có mấy field này thì bug "video nhanh 1,48×"
    # chỉ phát hiện được bằng ffprobe trên file mp4 — đúng chỗ artifact KHÔNG có số nào.
    extra = {}
    if viz is not None:
        try:
            extra = viz.phat_stats() or {}
        except Exception as exc:            # không được chặn việc ghi số chính
            print(f"[canh bao] không lấy được nhịp phát: {type(exc).__name__}: {exc}")
    # Trace ghép frame→kết quả→lần vẽ: `None` = trace TẮT (không phải "0 dòng").
    if trace is not None:
        try:
            extra["box_trace"] = trace if isinstance(trace, dict) else trace.summary()
        except Exception as exc:            # số đo phụ không được giết việc ghi số chính
            print(f"[canh bao] không lấy được box_trace: {type(exc).__name__}: {exc}")
    if args.metrics_summary:
        metrics.write_summary_json(args.metrics_summary, extra=extra)
    if isinstance(extra.get("box_trace"), dict) and extra["box_trace"].get("bat"):
        _bt = extra["box_trace"]
        print(f"[metrics] trace: {_bt.get('so_publish')} kết quả, {_bt.get('so_render')} lần vẽ "
              f"({_bt.get('so_render_co_o')} có ô) → {_bt.get('duong_dan')}")
    if extra.get("ti_le_thoi_luong") is not None:
        print(f"[metrics] nhịp phát: {extra['frames_rendered']} lần vẽ / {extra['wall_s']:.1f} s "
              f"= {extra['display_fps_mean']:.1f} FPS | video {extra.get('video_s', 0):.1f} s "
              f"⇒ tỉ lệ thời lượng {extra['ti_le_thoi_luong']:.2f} (1,00 là đúng)")
    try:
        _write_run_info(args, metrics)
    except Exception as exc:            # provenance KHÔNG được chặn phần in số liệu bên dưới
        print(f"[canh bao] không ghi được run_info: {type(exc).__name__}: {exc}")
    s = metrics.summary()
    mean_txt = ("chưa đo" if not s.get("mean_latency_ms_n")
                else f"{s['mean_latency_ms']:.0f} ms (n={s['mean_latency_ms_n']})")
    _veto_n = getattr(args, "_reid_veto_n", None)
    if _veto_n:
        print(f"[re-ID] bỏ {_veto_n} ứng viên vì TRÙNG KHUÔN MẶT/ĐẦU (veto) — "
              f"xem cột `vetoed` (=1) trong CSV để biết các frame đó")
    # Chi phí TÌM LẠI phải in ra, không chỉ nằm trong JSON (review vòng 2, 23-11): phiên `095901`
    # in "mean 161,8 ms (n=93)" trong khi **160 bước tìm lại (66,8 ms/bước)** không nằm trong con
    # số nào ⇒ mọi tuyên bố "không chậm hơn" trước đó là không kiểm được.
    _search_txt = ""
    if s.get("search_n"):
        _search_txt = (f" | tìm lại {s['search_mean_ms']:.1f} ms/bước "
                       f"(p95 {s.get('search_p95_ms') or 0:.1f}, n={s['search_n']})")
    print(f"[metrics] {s['total_frames']} frame | mean={mean_txt}{_search_txt} | "
          f"p95={_p95_txt(s)} | mất dấu {s['lost_count']}/{s['total_frames']} "
          f"({s['lost_ratio']:.0%}) | score tb={s['mean_score']:.2f}")
    res = s.get("resources") or {}
    if res.get("cpu_percent_mean") is not None:
        gpu = res.get("gpu") or {}
        gpu_txt = (f" | GPU {gpu['gpu_name']} {gpu.get('gpu_mem_alloc_mb', 0):.0f} MB"
                   if gpu else " | GPU: không có (CPU)")
        print(f"[metrics] CPU {res['cpu_percent_mean']:.0f}% (1 lõi, "
              f"≈{res['cpu_percent_of_machine_mean']:.0f}% máy) · đỉnh {res['cpu_percent_peak']:.0f}% "
              f"| RAM đỉnh {res['rss_mb_peak']:.0f} MB{gpu_txt}")


def _p95_txt(s: dict) -> str:
    """`p95` của summary dạng đọc được — `None` = CHƯA ĐO, in ra "chưa đo" chứ không phải "0 ms".

    `0 ms` là số đo được (frame tức thì); in `nan`/`0` cho "chưa có mẫu" là bẫy `0/None` (ticket #32).
    """
    if s.get("p95_latency_ms") is None:
        return "chưa đo (0 mẫu đo được)"
    n = s.get("p95_latency_ms_n")
    return f"{s['p95_latency_ms']:.0f} ms (n={'?' if n is None else n})"


def _loadavg_1m():
    """Tải trung bình 1 phút của máy (`None` nếu nền tảng không có — Windows không có getloadavg)."""
    try:
        return round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        return None


def _dem_worker_mo_coi():
    """Số `live_worker.py` KHÁC đang sống — chúng ăn CPU và có thể giữ luôn nguồn.

    Đo 21-11: một worker web bỏ quên ăn **461 % CPU** ⇒ `./run demoip` ra 1484 ms thay vì 158 ms.
    """
    try:
        from src.proc_pid import find_live_workers

        return len(find_live_workers())
    except Exception:
        return None


def _model_overrides(args) -> dict:
    """`--model-override k=v` (lặp được) → dict đã ép kiểu; khoá lạ ⇒ SystemExit.

    Ép kiểu theo `MODEL_OVERRIDE_CHO_PHEP` để `samurai_mode=false` không bị truyền thành chuỗi.
    """
    ra = {}
    for item in getattr(args, "model_override", None) or []:
        key, sep, raw = item.partition("=")
        key = key.strip()
        if not sep:
            raise SystemExit(f"[LOI] --model-override cần dạng KEY=VALUE, nhận {item!r}")
        if key not in MODEL_OVERRIDE_CHO_PHEP:
            raise SystemExit(f"[LOI] --model-override: khoá {key!r} không hợp lệ. "
                             f"Chọn trong: {', '.join(sorted(MODEL_OVERRIDE_CHO_PHEP))}")
        loai = MODEL_OVERRIDE_CHO_PHEP[key]
        try:
            if loai is bool:
                ra[key] = raw.strip().lower() in ("1", "true", "yes", "on")
            elif loai is int:
                ra[key] = int(raw)
            else:
                ra[key] = float(raw)
        except ValueError as exc:
            raise SystemExit(f"[LOI] --model-override {key}={raw!r}: {exc}") from exc
    return ra


def _settle_steps(args):
    """Số bước ổn định trước khi hạ `nghi` → `chua_xac_minh`; `None` = KHÔNG dùng cổng.

    `None` nghĩa là "đường này không dựng `IdentityWatch`" (headless: `run_tracking` không có cổng)
    ⇒ `run_info` phải ghi `None`, KHÔNG được ghi 8 — ghi 8 là mô tả một cổng chưa từng chạy
    (review độc lập 24-11, P1).

    `0` là giá trị HỢP LỆ nhưng nghĩa của nó là **TẮT: ẩn tới khi bấm `r`/`c`** (KHÔNG phải "hạ mức
    ngay" — `IdentityWatch` chỉ hạ mức khi `settle_steps > 0`). Biểu thức `x or default` cũ nuốt `0`
    thành 8 ⇒ người dùng bấm `--settle-steps 0` mà vẫn thấy hạ mức sau 8 bước, im lặng.
    Kẹp âm về 0 ở ĐÂY (cùng chỗ `IdentityWatch` kẹp) để `run_info` ghi đúng giá trị đã dùng.
    """
    from src.identity_guard import DEFAULT_SETTLE_STEPS

    # Kiểm `_co_cong_nghi` TRƯỚC giá trị: `./run video --settle-steps 3` đi đường headless (KHÔNG dựng
    # `IdentityWatch`) ⇒ ghi 3 vào run_info vẫn là provenance giả (review vòng 2, P2-A).
    if not getattr(args, "_co_cong_nghi", True):
        return None
    v = getattr(args, "settle_steps", None)
    return DEFAULT_SETTLE_STEPS if v is None else max(0, int(v))


def _round_trip_steps(args):
    """`--round-trip-steps` (25-11): số bước ĐẦU của đợt nghi để coi là "nhảy rồi quay về chỗ cũ".

    `None` ⇒ mặc định của `IdentityWatch` (2, số đã đo là an toàn). `0` = TẮT (hành vi trước 25-11,
    để tái lập số phiên cũ). Luật này KHÔNG phải "sửa báo oan": đo trên 10 phiên có nhãn ⇒ không đổi
    frame nào; ca báo oan đã xác nhận `085815#47` vẫn báo.

    `None` cũng là giá trị ĐÚNG cho đường headless (`run_tracking` không dựng `IdentityWatch`): thiếu
    guard `_co_cong_nghi` thì `./run video` ghi `round_trip_steps: 2` — khai một cổng CHƯA TỪNG CHẠY
    (review độc lập 28-11, P2; cùng lớp với `_settle_steps` 24-11).
    """
    from src.identity_guard import DEFAULT_ROUND_TRIP_STEPS

    if not getattr(args, "_co_cong_nghi", True):
        return None
    v = getattr(args, "round_trip_steps", None)
    return DEFAULT_ROUND_TRIP_STEPS if v is None else max(0, int(v))


def _lost_reset_streak(args):
    """Số bước vắng để coi là "vật rời khung" ĐÃ DÙNG; `None` = đường này KHÔNG có cổng.

    Song song `_settle_steps`: ghi giá trị vào `run_info` để phiên sau replay được. `0` là giá trị
    HỢP LỆ (tái lập hành vi trước 24-11) nên KHÔNG được nuốt thành mặc định.
    """
    from src.identity_guard import DEFAULT_LOST_RESET_STREAK

    if not getattr(args, "_co_cong_nghi", True):
        return None
    v = getattr(args, "lost_reset_streak", None)
    return DEFAULT_LOST_RESET_STREAK if v is None else max(0, int(v))


def _max_jump_ratio(args):
    """Ngưỡng cổng nghi ĐÃ DÙNG; `None` = đường này KHÔNG có cổng (headless `run_tracking`).

    Ghi 0.25 cho một phiên headless là mô tả một cổng chưa từng chạy (review độc lập 24-11, P1).
    """
    from src.identity_guard import DEFAULT_MAX_JUMP_RATIO

    if not getattr(args, "_co_cong_nghi", True):
        return None
    v = getattr(args, "max_jump_ratio", None)
    return DEFAULT_MAX_JUMP_RATIO if v is None else float(v)


def _tu_ve_do_steps(args):
    """`--tu-do` (28-11): số bước bám êm để TỰ về `ok` (vẽ lại mask đặc + quỹ đạo).

    `None` = đường này KHÔNG dùng cờ (`--display` thuần nuốt cờ im lặng, và đường headless không dựng
    `IdentityWatch`) ⇒ phải ghi `None`, **không** ghi 0: `0` là một khẳng định khác ("cổng bật, đã tắt
    luật tự về"). Chỉ có tác dụng trên đường `--smooth` (`src/smooth_display.py:479`).

    Thiếu trường này trong `run_info` thì phiên `--tu-do 17` và phiên `--tu-do 0` TRÔNG Y HỆT NHAU —
    đúng lớp lỗi mà khối provenance cạnh nó đã ghi cho `round_trip_steps`, và là thứ khiến 3 bản
    replay "cùng cấu hình" ra 3 bộ số khác nhau (plan 28-11).

    Kiểm `_co_cong_nghi` TRƯỚC `smooth` (28-11, đọc mã khi làm ô nghiệm thu): `smooth_display` có thể
    bật từ YAML (`smooth_display: true`) trong khi phiên đi đường HEADLESS ⇒ chỉ kiểm `args.smooth`
    là khai `17` cho một luật chưa từng chạy — đúng lỗi `_settle_steps` 24-11 và `_round_trip_steps`
    28-11.
    """
    if not getattr(args, "_co_cong_nghi", True):
        return None
    if not getattr(args, "smooth", False):
        return None
    v = getattr(args, "nghi_tu_ve_do_steps", None)
    return 0 if v is None else max(0, int(v))


def _canh_bao_co_bi_nuot(args, duong):
    """In CẢNH BÁO cho mọi cờ CỔNG NGHI mà đường `duong` (`smooth`/`display`/`headless`) KHÔNG dùng.

    Vì sao (ô nghiệm thu plan 28-11, Chọn 2): `run_info` ghi `tu_ve_do_steps: null` — đúng provenance,
    nhưng người chạy gõ `--tu-do 17` trên `--display` (không `--smooth`) rồi thấy nghi không tự hết mà
    KHÔNG có dòng nào nói vì sao. Im lặng đúng là thứ đã đẻ ra 5 vòng đính chính số của cổng, và mẫu
    câu đã có sẵn cho `--cong-mat` ngay trong `_run_display`.

    Chỉ cảnh báo khi người dùng TRUYỀN cờ (`is not None`): cảnh báo mặc định là nhiễu.
    """
    bo = []                                  # [(tên cờ, giá trị | None nếu boolean, lý do)]
    if duong == "headless":
        ly_do_headless = "đường headless không dựng cổng nghi"
        if getattr(args, "smooth", False):
            # `smooth_display: true` từ YAML + KHÔNG `--display` vẫn đi headless ⇒ khuyên "thêm
            # --smooth" là khuyên điều không cứu được (review vòng 3, P2).
            ly_do_headless += " (`--smooth` bật từ YAML không cứu được vì thiếu `--display`)"
    tu_do = getattr(args, "nghi_tu_ve_do_steps", None)
    if tu_do is not None and duong != "smooth":
        bo.append(("--tu-do", tu_do,
                   ly_do_headless if duong == "headless" else "chỉ có tác dụng khi có `--smooth`"))
    tau = getattr(args, "box_smooth_tau_ms", None)
    if tau is not None and duong != "smooth":
        # `--box-smooth-tau-ms` cũng bị nuốt trên `--display` không `--smooth` (review vòng 4, P2):
        # `run_interactive` không có tham số này nên cờ chết, `run_info` ghi `null`.
        bo.append(("--box-smooth-tau-ms", tau,
                   ly_do_headless if duong == "headless"
                   else "chỉ có tác dụng khi có `--smooth`"))
    if duong == "headless":
        # `--cong-mat` cũng thuộc lớp lỗi này (review vòng 4, P2): cờ của chính việc 28-11 mà `run_info`
        # ghi `cong_mat: null` trong khi người chạy tưởng đã bật. In KHÔNG kèm giá trị: cờ boolean mà in
        # `--cong-mat True` thì copy vào lệnh là argparse báo "unrecognized arguments: True" (P3).
        if getattr(args, "cong_mat", False):
            bo.append(("--cong-mat", None, "chỉ có tác dụng khi có `--display --smooth`"))
        for ten, gt in (("--settle-steps", getattr(args, "settle_steps", None)),
                        ("--lost-reset-streak", getattr(args, "lost_reset_streak", None)),
                        ("--round-trip-steps", getattr(args, "round_trip_steps", None)),
                        ("--max-jump-ratio", getattr(args, "max_jump_ratio", None))):
            if gt is not None:
                bo.append((ten, gt, ly_do_headless))
    if not bo:
        return
    # Đuôi "(run_info sẽ ghi null)" chỉ đúng khi phiên CÓ ghi run_info (review vòng 4, P3): không
    # `--metrics*` thì `_write_run_info` trả `None` và không có file nào để ghi.
    co_run_info = run_info_path_for(getattr(args, "metrics_csv", None),
                                    getattr(args, "metrics_summary", None)) is not None
    duoi = " (run_info sẽ ghi `null`)" if co_run_info else ""
    for ten, gt, ly_do in bo:
        hien = ten if gt is None else f"{ten} {gt}"
        print(f"[pipeline] CẢNH BÁO: bỏ qua `{hien}` — {ly_do}{duoi}")


def _reid_goi_lai(args):
    """Cổng nghỉ dò lại HIỆU LỰC để `run_info` khai (`None` = re-ID tắt hoặc chưa dựng session).

    Đọc từ `args._reid_goi_lai_nghi_buoc` (do `_make_reid_session` gán sau khi dựng session), KHÔNG
    đọc thẳng cờ CLI: cờ `None` nghĩa là "dùng mặc định của `src/reid.py`", và ghi `None` vào artifact
    trong khi cổng đang chạy 6 bước là provenance giả.
    """
    if not getattr(args, "reid", False):
        return None
    return getattr(args, "_reid_goi_lai_nghi_buoc", None)


def _ly_do_dem(args):
    """Đếm `ly_do` của phiên re-ID (`{"": không có lý do, "mask_thap": …}`) để `run_info` tự khai.

    Khoá `""` = frame **không có lý do**, KHÔNG phải "frame tracking": gồm cả frame ĐẦU của mỗi chuỗi
    LOST (5 nghĩa, xem `Step.ly_do` trong `src/reid.py`).
    `None` = re-ID TẮT **hoặc** chưa dựng session ⇒ **CHƯA ĐO**; `{}` = session có mà chưa bước nào
    (**đo được 0**) — đúng luật `0/None ≠ đã đo` (AGENTS §6). Số đếm là số lượt `step()` nên KHÔNG
    bằng số dòng CSV: lần đo công bố (02-12, 441 dòng, đường **headless**) lệch **−1** vì dòng ĐẦU là
    frame CHỌN Ô (`engine.start()`); trên `--smooth` offset là **−1 + số lần vòng vẽ bỏ publish** nên
    có thể bằng 0 hoặc dương. CSV là nguồn sự thật cho lý do TỪNG frame; đừng lấy số này làm mẫu số
    recall.
    """
    if not getattr(args, "reid", False):
        return None
    session = getattr(args, "_reid_session", None)
    return dict(session.ly_do_dem) if session is not None else None


def _write_run_info(args, metrics=None):
    """Ghi `{tag}_run_info.json` cạnh metrics → lần đo THẤT BẠI tự giải thích được.

    Bug thật 29-10: lần đo `fast_1029-212010` (234f, mất dấu từ f58 đến hết) không phân biệt
    được "vật rời khung" (đúng) với "re-ID lỗi" (bug) vì không lưu nguồn/config/git.
    """
    path = run_info_path_for(getattr(args, "metrics_csv", None),
                             getattr(args, "metrics_summary", None))
    if not path:
        return None
    _m = metrics if metrics is not None else getattr(args, "_metrics", None)
    rev = _git_rev()
    # Gọi `git status` ĐÚNG MỘT lần cho cả cặp (P1 review vòng 4): bản cũ gọi 2 lần
    # (`_git_dirty()[0]`, `_git_dirty()[1]`) ⇒ trần 60 s thành **120 s** ngay TRÊN ĐƯỜNG `finally`,
    # trước `_finish_recording` — đúng chỗ mà `src/worker/record` cảnh báo "chưa đóng thì moov box
    # chưa ghi, file còn dở" (ca 21-11 đã mất cả `run_info` lẫn H.264). Hai lần gọi còn có thể ra cặp
    # KHÔNG NHẤT QUÁN `(True, None)` — trạng thái không có trong hợp đồng `(None, None)`.
    _dirty = _git_dirty()
    write_run_info(
        path,
        git_rev=rev,
        # Che `user:pass@` (ticket 29): file `data/*_run_info.json` ĐƯỢC COMMIT
        # (`.gitignore` có `!data/*_run_info.json`).
        source=an_userinfo(str(getattr(args, "source", ""))),
        # P2 review 21-11: thêm/sửa một cổng re-ID mà artifact trước/sau TRÔNG Y HỆT NHAU thì
        # không tái lập được ("không chặn oan" nói trên wiki nhưng không có file nào chứng minh).
        # chỉ ghi khi re-ID BẬT: ghi `true` lúc re-ID tắt là hứa suông (P3 vòng 3)
        reid_face_veto=(bool(getattr(args, "reid_face_veto", False))
                        if getattr(args, "reid", False) else None),
        reid_veto_mat_n=getattr(args, "_reid_veto_n", None),
        image_size=getattr(args, "image_size", None),
        min_obj_score_logits=getattr(args, "min_obj_score_logits", None),
        # 04-12: ngưỡng VỨT mask (khác `min_obj_score_logits` = ngưỡng zero-hoá của MODEL).
        # Thiếu trường này thì hai phiên khác ngưỡng TRÔNG Y HỆT NHAU trong run_info.
        min_obj_score_draw=getattr(args, "_min_obj_score_draw", None),
        # 24-11 (sweep mask_threshold): ngưỡng logit quyết định mask phủ rộng/co. Thiếu trường này thì
        # hai phiên khác ngưỡng TRÔNG Y HỆT NHAU trong run_info ⇒ không tái lập được A/B.
        mask_threshold=getattr(args, "mask_threshold", None),
        reanchor_every=getattr(args, "reanchor_every", None),
        max_frames=getattr(args, "max_frames", None),
        reid=bool(getattr(args, "reid", False)),
        # Độ dài file video phụ thuộc 2 thứ này (ticket #44) — thiếu chúng thì artifact KHÔNG tự
        # giải thích được thời lượng (P3 review 23-11).
        record_fps=getattr(args, "_record_fps", None),
        # Video nguồn sạch là frame trước HUD; `None` nếu nguồn file hoặc không ghi.
        record_raw_path=getattr(args, "_raw_record_path", None),
        # Cửa sổ quỹ đạo: không ghi thì `./run demoip` (5 s) không phân biệt được với mặc định
        # 100 điểm ⇒ "quỹ đạo trong video dài 5 s" không tái lập được (P2 review 24-11).
        trajectory_seconds=getattr(args, "trajectory_seconds", None),
        max_trajectory=getattr(args, "max_trajectory", None),
        # 05-12: đường trace (`--box-trace`). Thiếu trường này thì artifact tự sinh số "ô bám sát"
        # mà KHÔNG khai nó có bật trace hay không ⇒ không tái lập được (P2 review 05-12).
        box_trace=getattr(args, "box_trace", None),
        motion_box=bool((getattr(args, "motion_box", False) and getattr(args, "smooth", False)
                         and getattr(args, "display", False))
                        or (getattr(args, "guard_upload", False) and not getattr(args, "display", False))),
        record_pace_realtime=getattr(args, "_record_pace", None),
        reid_cue=getattr(args, "reid_cue", None),
        reid_obj_threshold=getattr(args, "reid_obj_threshold", None),
        reid_obj_ncc_min=getattr(args, "reid_obj_ncc_min", None),
        # Thiết bị ĐÃ DÙNG (cpu|cuda): `resources.gpu` trong summary chỉ nói "MÁY có GPU hay không" ⇒
        # job chạy CPU trên máy GPU vẫn in tên GPU, dễ bị trích như "số GPU" (AGENTS §6, review 10-11).
        device=getattr(args, "device", None) or "cpu",
        # Tải của MÁY lúc đo (23-11): cùng một code cho 201–393 ms chỉ vì agent khác chạy pytest/npm.
        # Thiếu số này thì "model chậm 4×" là kết luận không kiểm được (review độc lập 23-11).
        loadavg_1m=_loadavg_1m(),
        cpu_count=os.cpu_count(),
        live_workers_khac=_dem_worker_mo_coi(),
        lost_score_threshold=getattr(args, "lost_score_threshold", None),
        # P3 review vòng 3: đọc SAI tên — `main()` gán `args.reid_confirm`/`args.reid_verify`
        # (`:759-760`) nên MỌI `data/*_run_info.json` tới nay ghi `null` cho 2 trường này.
        reid_reacquire_confirm=getattr(args, "reid_confirm",
                                       getattr(args, "reid_reacquire_confirm", None)),
        reid_verify_frames=getattr(args, "reid_verify",
                                   getattr(args, "reid_verify_frames", None)),
        # 02-12: cổng nghỉ dò lại (giá trị HIỆU LỰC, đọc từ session) + đếm `ly_do` theo từng lý do.
        # Thiếu 2 trường này thì phiên `--reid-goi-lai-nghi-buoc 0` (tái lập số trước 02-12) và phiên
        # mặc định TRÔNG Y HỆT NHAU, còn "bị cổng nhận loại bao nhiêu lần" phải đọc CSV mới biết.
        reid_goi_lai_nghi_buoc=_reid_goi_lai(args),
        reid_ly_do_dem=_ly_do_dem(args),
        # AGENTS §6: artifact phải có `git_dirty` — số đo trên cây bẩn thì không tái lập được
        # (review vòng 3 bắt đúng: `veto_demo_21-11` ghi `git_rev ee3058a` mà CSV đã có cột `vetoed`
        # của commit sau ⇒ sinh trên cây BẨN).
        git_dirty=_dirty[0],
        git_dirty_code=_dirty[1],
        # 23-11-2026: ô chọn ĐẦU TIÊN (hệ x1,y1,x2,y2) + số lần chọn lại giữa phiên.
        # `./run demoip` không truyền `--bbox` (người dùng kéo chuột) nên TRƯỚC ĐÂY không file nào
        # lưu bbox ⇒ không replay được phiên nào, và video `--record` đã cháy HUD nên cũng không
        # dùng làm nguồn thô. `None` = không chọn (hoặc phiên headless dùng ô mặc định).
        prompt_bbox=list(getattr(args, "_prompt_bbox", None) or []) or None,
        reselect_n=getattr(args, "_reselect_n", None),
        # `None` = đường HEADLESS (`run_tracking`) không đếm trạng thái này (chỉ 2 đường tương tác
        # đếm) — KHÔNG phải "đo được 0". Đường tương tác không hạ mức lần nào thì ghi `0` thật.
        chua_xac_minh_n=getattr(args, "_chua_xac_minh_n", None),
        # 28-11: cổng MẶT. `cong_mat` = cổng có bật không (chỉ `--smooth`), `bam_mat_n` = số bước
        # thật sự bị ẩn. Thiếu 2 trường này thì một phiên có/không cổng TRÔNG Y HỆT NHAU, và
        # "cổng có bắt đúng ca bám mặt không" chỉ còn cách đọc lại video bằng mắt.
        # 28-11 (review vòng 4, P1): phải qua `_co_cong_nghi` như 4 cờ cổng kia. `--smooth` mà KHÔNG
        # `--display` đi đường HEADLESS (`_run_headless` đặt `_co_cong_nghi = False`), không dựng
        # `CongMat`, nhưng biểu thức cũ chỉ kiểm `args.smooth` ⇒ run_info khai cổng ĐANG BẬT (và
        # `bam_mat_n: 0` đứng cạnh = đúng bẫy "0 ≠ chưa đo"), trái với chính câu cảnh báo in ra.
        cong_mat=(bool(getattr(args, "cong_mat", False))
                  if (getattr(args, "_co_cong_nghi", True)
                      and getattr(args, "smooth", False)) else None),
        # `None` khi cổng KHÔNG bật: `0` chỉ có nghĩa "cổng bật mà không ẩn bước nào". Thiếu phân
        # biệt này thì `bam_mat_n: 0` đứng cạnh `cong_mat: false` đọc thành "đã đo được 0" — đúng
        # bẫy "0/None ≠ đã đo" (AGENTS §6, review độc lập 28-11 P3).
        bam_mat_n=((getattr(args, "_bam_mat_n", None) or 0)
                   if (getattr(args, "_co_cong_nghi", True)
                       and getattr(args, "smooth", False)
                       and getattr(args, "cong_mat", False)) else None),
        # 30-11: cổng BẬT mà model mặt không nạp được thì cổng CÂM — khi đó `bam_mat_n: 0` không có
        # nghĩa "chưa gặp mặt". Ba trạng thái: `True` có model · `False` CÂM · `None` cổng không bật
        # / đường không khai (headless không dựng `CongMat`).
        cong_mat_hieu_luc=(getattr(args, "_cong_mat_hieu_luc", None)
                           if (getattr(args, "_co_cong_nghi", True)
                               and getattr(args, "smooth", False)
                               and getattr(args, "cong_mat", False)) else None),
        # 30-11: `hieu_luc = None` chỉ nói "chưa dò tới model", KHÔNG nói cổng đã được HỎI ở bước nào.
        # `cham_n` do CHÍNH WORKER đếm (`InferenceWorker.cham_cong_n()`) nên cùng nguồn với `hieu_luc`:
        # `0` ⇒ chưa bước nào được hỏi; `None` ⇒ **chưa đo được** (cổng không bật, hoặc phiên ném trước
        # khi gán) — mặc định `None` chứ không phải `0`, nếu không thì "cổng chết từ đầu" bị ghi thành
        # "đo được 0 bước" (review 30-11, P3-3). Ngoại lệ: ô CHỌN phủ mặt ⇒ `hieu_luc = true` CẠNH
        # `cham_n = 0` (cổng bị tắt, chưa bước nào được hỏi) ⇒ phải đọc kèm `cong_mat_tat_do_o_chon`.
        # Là số bước **ĐƯỢC HỎI**, KHÔNG phải số bước dò được mặt (mask rỗng ⇒ `kiem()` trả sớm).
        cong_mat_cham_n=(getattr(args, "_cong_mat_cham_n", None)
                         if (getattr(args, "_co_cong_nghi", True)
                             and getattr(args, "smooth", False)
                             and getattr(args, "cong_mat", False)) else None),
        # 30-11: ô CHỌN (ít nhất một lần) phủ khuôn mặt ⇒ `CongMat.chon()` đã TẮT cổng (từ bước chọn ô
        # đó tới lần chọn lại — `reset()` mở lại, nhưng cờ này giữ "đã từng"). Thiếu cờ này thì
        # `cong_mat: true` + `hieu_luc: true` + `bam_mat_n: 0` đọc y như "cổng bật, chưa gặp
        # mặt" — đúng ba giá trị mà AGENTS §6 cấm đọc như vậy (ticket `run-info-thieu-tat-do-o-chon`).
        cong_mat_tat_do_o_chon=(getattr(args, "_cong_mat_tat_do_o_chon", None)
                                if (getattr(args, "_co_cong_nghi", True)
                                    and getattr(args, "smooth", False)
                                    and getattr(args, "cong_mat", False)) else None),
        # `settle_steps` của cổng nghi — số frame ẩn phụ thuộc TRỰC TIẾP vào nó, và nó đổi theo nhịp
        # VOS (8 bước = 1,3 s ở 6,3 bước/s nhưng 1,94 s ở 4,12 bước/s). Thiếu trường này thì phiên
        # sau không so được với phiên trước (ticket #47).
        settle_steps=_settle_steps(args),
        # 24-11: "vắng >= N bước = vật rời khung" — đổi cờ này ĐỔI số lần báo oan sau khi vật vào lại
        # ⇒ phải ghi, nếu không phiên sau replay ra số khác mà không biết vì sao.
        lost_reset_streak=_lost_reset_streak(args),
        # Trần cổng nghi = `0,25 × đường chéo` ⇒ 640×480 = 200 px nhưng 1280×720 = 367 px. Scorer
        # replay GIẢ ĐỊNH 640×480 và CSV không có cột nào nói khác ⇒ phiên khung khác bị chấm sai
        # trong im lặng (review độc lập 24-11). Thiếu `frame_shape` (None) = CHƯA ĐO ĐƯỢC.
        frame_shape=getattr(_m, "frame_shape", None),
        # >0 ⇒ khung ĐỔI giữa phiên ⇒ `frame_shape` chỉ đúng cho phần đầu; scorer phải biết.
        frame_shape_doi=getattr(_m, "frame_shape_doi", None),
        max_jump_ratio=_max_jump_ratio(args),
        # 25-11: luật "nhảy rồi quay về chỗ cũ ⇒ xoá nghi" ĐỔI số frame ẩn/chưa-xác-minh (đo:
        # 100334 ẩn 9→1) ⇒ thiếu trường này thì hai phiên khác luật trông y hệt nhau trong run_info.
        round_trip_steps=_round_trip_steps(args),
        # 28-11: `--tu-do 17` TỰ về `ok` (tô mask đặc lại) sau 17 bước bám êm không có cú nhảy mới ⇒
        # đổi thẳng số frame ẩn/chưa-xác-minh. `run:351` đang bật sẵn trên `./run demoip`. Thiếu trường
        # này thì phiên `--tu-do 17` và phiên `--tu-do 0` trông y hệt nhau trong `run_info`.
        tu_ve_do_steps=_tu_ve_do_steps(args),
        # 25-11: `--box-smooth-tau-ms` ĐỔI THỨ NGƯỜI XEM THẤY (ô vẽ ra mượt hơn) mà không đổi
        # `result.bbox` ⇒ thiếu trường này thì 2 phiên TRÔNG KHÁC NHAU nhưng `run_info` y hệt, và
        # video dự phòng không tái lập được đúng cấu hình hiển thị (P2 do review độc lập 25-11 bắt).
        # `None` = TẮT (hành vi trước 25-11); chỉ có tác dụng khi `--smooth`. 28-11 (review vòng 4, P2):
        # đường `--display` không `--smooth` cũng không dựng box smoother ⇒ phải qua `_co_cong_nghi`
        # như `cong_mat`/`bam_mat_n`, nếu không `run_info` khai một bộ lọc chưa từng chạy.
        box_smooth_tau_ms=(getattr(args, "box_smooth_tau_ms", None)
                          if (getattr(args, "_co_cong_nghi", True)
                              and not getattr(args, "motion_box", False)
                              and getattr(args, "smooth", False)) else None),
        # 11-12: CỠ CHỮ HUD + CỠ CỬA SỔ. Cùng lớp lỗi `box_smooth_tau_ms` (25-11): hai thứ này ĐỔI
        # THỨ NGƯỜI XEM THẤY mà không đổi `result.bbox`/mask ⇒ thiếu trường thì hai phiên trông khác
        # nhau nhưng `run_info` y hệt, và ảnh chụp màn hình trong báo cáo không tái lập được.
        # Ghi giá trị HIỆU LỰC (đã áp mặc định), không ghi `None` khi người dùng không truyền.
        hud_scale=float(getattr(args, "hud_scale", 1.0) or 1.0),
        window_scale=float(getattr(args, "window_scale", 1.0) or 1.0),
        # 24-11: siêu tham số motion-memory ĐÃ ĐÈ (None = không đè). Thiếu trường này thì một phiên
        # thí nghiệm không phân biệt được với phiên mặc định ⇒ không tái lập được.
        model_overrides=_model_overrides(args) or None,
    )
    print(f"[metrics] provenance: {path} (git_rev={rev})")
    return path


def _load_bbox(args, first_frame=None):
    """bbox từ --bbox (x,y,w,h) hoặc --bbox-file (file txt).

    Interactive (--display): trả None khi không chỉ định → người dùng kéo chuột chọn.
    Headless: mặc định = ô trung tâm của frame đầu.
    """
    text = None
    if args.bbox:
        text = args.bbox
    elif args.bbox_file and os.path.isfile(args.bbox_file):
        with open(args.bbox_file) as f:
            text = f.readline().strip()
    if text:
        x, y, w, h = (int(v) for v in text.split(","))
        return (x, y, x + w, y + h)
    if first_frame is None:
        return None
    h, w = first_frame.shape[:2]
    return (w // 2 - 40, h // 2 - 40, w // 2 + 40, h // 2 + 40)


def _guess_bbox_file(args):
    """Quy ước đồ án: video `data/abc.mp4` đi kèm bbox `data/abc_bbox_frame0.txt` nếu có."""
    if args.bbox is None and args.bbox_file is None:
        name = os.path.splitext(os.path.basename(str(args.source)))[0]
        neighbor = os.path.join("data", f"{name}_bbox_frame0.txt")
        if os.path.isfile(neighbor):
            args.bbox_file = neighbor


def _chot_box_trace(cli_value, cfg_value, smooth, display):
    """Giá trị HIỆU LỰC của `--box-trace` sau khi merge CLI/YAML.

    Vì sao có hàm riêng: trace chỉ nối ở `_run_display` + `--smooth` (`run_tracking` của headless
    KHÔNG nhận `trace_path`). Chặn trong `main()` thì (a) không test được, (b) `box_trace` đến từ YAML
    **lọt** và `run_info` khai có trace trong khi không file nào được ghi (P3 review 05-12), hoặc
    `smooth_display: true` từ YAML + headless ⇒ cũng không ghi file mà vẫn khai đường dẫn (P2-2 vòng
    5). Hàm này THUẦN về quyết định (chỉ `print` cảnh báo, không I/O file, không đụng engine) để test
    canh đúng mọi nhánh mà không cần dựng engine/mở nguồn.
    """
    gia_tri = cli_value or cfg_value
    if gia_tri and not (smooth and display):
        thieu = " --smooth" if not smooth else ""
        print(f"[pipeline] --box-trace/box_trace chỉ có tác dụng khi có --smooth VÀ --display"
              f" (thiếu{thieu or ' --display'}): bỏ qua trace")
        return None
    return gia_tri


def _co_cho_run_interactive(args):
    """Bốn cờ CỔNG NGHI mà `run_interactive` nhận — tách ra để TEST canh được dòng forward (#58).

    Vì sao phải tách thay vì test thẳng `_run_display`: nhánh đó mở cửa sổ OpenCV
    (`namedWindow`/`setMouseCallback`) và dựng visualizer/metrics/Re-ID **trước** khi gọi runner ⇒ test
    chạy headless sẽ treo hoặc chết, và test như thế rồi cũng sẽ bị xoá. Hàm này THUẦN (chỉ đọc
    `args`), nên test khẳng định đúng điều cần canh: `--round-trip-steps 0` xuống runner là **0**, và
    đường không dựng cổng (headless) thì **None** — không phải 2.
    """
    return {
        "settle_steps": _settle_steps(args),
        "lost_reset_streak": _lost_reset_streak(args),
        "max_jump_ratio": args.max_jump_ratio,
        # 28-11 (review độc lập, P2): trước đây KHÔNG forward ⇒ `--round-trip-steps 0` bị nuốt im
        # lặng trên đường `--display` (không `--smooth`) trong khi `run_info` ghi 0.
        "round_trip_steps": _round_trip_steps(args),
    }


def man_hinh_kha_dung() -> tuple[int, int]:
    """Cỡ vùng làm việc của màn hình (trừ taskbar), hoặc `(0, 0)` = KHÔNG đo được.

    Đo trên máy này (11-12): `System.Windows.Forms.Screen.PrimaryScreen.WorkingArea` = **1280×672**
    (màn 1280×720 trừ taskbar). Không có `cmd.exe` (CI Linux) ⇒ trả `(0,0)` và nơi gọi phải coi đó
    là "chưa biết", KHÔNG đoán bừa một con số.
    """
    try:
        import os
        import shutil
        import subprocess

        if os.geteuid() == 0:
            return (0, 0)
        # `powershell` KHÔNG có trong PATH của WSL — phải `powershell.exe` (đo 11-12: gọi tên trần
        # ⇒ `FileNotFoundError` ⇒ hàm trả (0,0) và việc kẹp theo màn âm thầm không chạy).
        exe = shutil.which("powershell.exe") or shutil.which("powershell")
        if exe is None:
            return (0, 0)
        ra = subprocess.run(
            [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "Add-Type -AssemblyName System.Windows.Forms;"
             "$w=[System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea;"
             '"$($w.Width)x$($w.Height)"'],
            capture_output=True, text=True, timeout=8, check=False)
        w, h = ra.stdout.strip().split("x")
        return (int(w), int(h))
    except Exception:  # noqa: BLE001 — không đo được thì thôi, không được treo/giết phiên
        return (0, 0)


def _he_so_vua_man(rong: int, cao: int, mong_muon: float,
                   man: tuple[int, int] | None = None) -> float:
    """Hệ số phóng lớn nhất ≤ `mong_muon` mà khung vẫn NẰM GỌN trong màn hình.

    Hàm THUẦN (test không cần màn hình): `man = None` hoặc `(0, 0)` ⇒ trả `mong_muon` (không có
    thông tin thì không kẹp bừa).

    Vì sao cần kẹp: `--window-scale 1.6` trên frame 640×480 cho 1024×768, mà màn khả dụng chỉ
    **1280×672** ⇒ cửa sổ CAO hơn màn 96 px, mất phần đáy (chỗ chip trạng thái và box khi vật ở
    nửa dưới khung). Hệ số đúng cho máy này: **1,36** → 874×656.
    """
    if not man or man[0] <= 0 or man[1] <= 0 or rong <= 0 or cao <= 0:
        return float(mong_muon)
    # Chừa 8 px mỗi bên cho thanh tiêu đề cửa sổ của WSLg.
    du = min((man[0] - 16) / rong, (man[1] - 16) / cao)
    return float(min(mong_muon, du)) if du > 1.0 else 1.0


def _co_cho_smooth(args):
    """Hai tham số NHỊP NGUỒN mà `run_smooth_display` nhận — tách hàm THUẦN để test canh được.

    Vì sao phải tách (cùng lý do `_co_cho_run_interactive`, ticket #58): nhánh này nằm trong
    `_run_display` — hàm mở cửa sổ OpenCV nên KHÔNG test headless được; để nguyên trong đó thì
    xoá mất fix cũng không test nào đỏ.

    Hai lỗi đã đo (07-12, `./run video` trên clip 444 frame @30 fps):
      (1) `source_max_fps=None` cho nguồn FILE ⇒ `LatestFrameSource` đọc hết tốc lực: clip 14,8 s
          bị nuốt trong ~1 s, mỗi lần vẽ nhảy **4,8** frame nguồn ⇒ "vật đứng yên rồi giật".
      (2) `stop_on_source_end` KHÔNG được truyền bao giờ (mặc định False) ⇒ hết clip vẫn suy luận
          lặp trên frame CUỐI (đo được 1 790 bước / 182 s trên MỘT ảnh).

    Nguồn LIVE (webcam/RTSP/HTTP) KHÔNG đọc fps: mở lần hai là tranh thiết bị (AGENTS §6
    "Device busy"). Và nguồn live không có khái niệm "cạn".
    """
    live = _la_nguon_live(getattr(args, "source", None))
    return {
        "source_max_fps": 30.0 if live else (_fps_nguon(args.source) or 30.0),
        "stop_on_source_end": not live,
    }


def _run_display(engine, args):
    """Chế độ --display: cửa sổ OpenCV, kéo chuột chọn đối tượng + phím r chọn lại (ticket 05)."""
    selector = PromptSelector(frame_shape=(480, 640, 3))  # shape thật được bind lại khi chạy
    armed_bbox = _load_bbox(args, first_frame=None)
    viz = None
    metrics = None
    # P1 review vòng 2: phải có mặt TRƯỚC `try` — `finally` dùng nó, nên lỗi xảy ra trước dòng gán
    # (vd `_make_reid_session` ném SystemExit khi thiếu model mặt) sẽ thành `UnboundLocalError`
    # trong `finally`, che lỗi thật và bỏ `cv2.destroyAllWindows()`.
    reid_session = None
    interrupted = False

    try:
        cv2.namedWindow(WINDOW_NAME)
        cv2.setMouseCallback(WINDOW_NAME, selector.on_mouse)
        # 11-12: `--window-scale 2` cho cửa sổ 1280×960 trên frame 640×480 (demo một màn hình, không
        # projector). CHỈ đổi cỡ CỬA SỔ — ảnh gửi vào `imshow` vẫn là khung gốc, OpenCV tự phóng.
        # Phải làm ở lần `imshow` ĐẦU vì đó là lúc duy nhất biết kích thước frame thật (`_run_display`
        # không nhận frame trước khi chạy) — `resizeWindow` trước đó sẽ dùng cỡ đoán sai.
        _wscale = float(getattr(args, "window_scale", 1.0) or 1.0)
        # 11-12 tối: PHÓNG CHÍNH ẢNH thay vì trông vào `resizeWindow`.
        #
        # Vì sao (ĐO trên máy này): cửa sổ do **WSLg** quản (Wayland, `/mnt/wslg`), không phải cửa sổ
        # Windows gốc ⇒ `cv2.resizeWindow(1024,768)` KHÔNG có tác dụng (`getWindowImageRect` trả
        # 640×480 bất kể lệnh; Windows API cũng không thấy cửa sổ nào). Nên `--window-scale` chỉ
        # tạo một cửa sổ 4:3 nhỏ giữa màn. Nay: tự `cv2.resize` ảnh rồi `imshow` — WSLg chỉ việc
        # hiển thị đúng cỡ ảnh. Chi phí đo được: LINEAR 0,72 ms ở ×1,6 (không đáng kể so với
        # 100+ ms/bước VOS).
        #
        # Đồng thời KẸP theo màn hình khả dụng: màn đo được **1280×672** (720 trừ taskbar) nên
        # ×1,6 = 1024×768 CAO HƠN màn 96 px ⇒ mất phần đáy (chỗ chip trạng thái). `_he_so_vua_man`
        # chọn hệ số lớn nhất giữ đúng tỉ lệ khung.
        _phong = {"xong": _wscale <= 0 or _wscale == 1.0}

        if armed_bbox:
            print(f"[pipeline] bbox chỉ định sẵn {armed_bbox} — track ngay (r để chọn lại bằng chuột)")
        else:
            print("[pipeline] kéo chuột vẽ ô quanh đối tượng → thả chuột để bám; r chọn lại; q/ESC thoát")

        seen_visible = {"ok": False}

        def on_display(img, mode):
            if not _phong["xong"]:
                _phong["xong"] = True
                _s = _he_so_vua_man(img.shape[1], img.shape[0], _wscale, man_hinh_kha_dung())
                if _s > 1.001:
                    img = cv2.resize(img, None, fx=_s, fy=_s, interpolation=cv2.INTER_LINEAR)
                    print(f"[pipeline] cửa sổ {img.shape[1]}×{img.shape[0]} "
                          f"(hệ số {_s:.2f} — WSLg bỏ qua resizeWindow nên phóng thẳng ảnh)")
            cv2.imshow(WINDOW_NAME, img)
            key = cv2.waitKey(1) & 0xFF
            if _window_closed(WINDOW_NAME, seen_visible):
                print("[pipeline] cửa sổ đã đóng — thoát")
                return QUIT_KEYS[0]
            return key

        def on_result(result):
            print(f"[f{result.frame_idx}] bbox={result.bbox} ms={result.elapsed_ms:.0f}")

        viz = _make_visualizer(args)  # kích thước biết ở frame đầu → mở trì hoãn
        if viz is not None:
            # HUD hiện "khop X / can Y" → người xem thấy đây là ngưỡng, không phải bám bừa.
            viz.reid_threshold = (getattr(args, "reid_obj_threshold", None)
                                  if getattr(args, "reid_cue", "face") != "face" else None)
        metrics = _make_metrics(args)
        args._metrics = metrics          # `_write_run_info` đọc `frame_shape` từ đây
        reid_session = _make_reid_session(engine, args)
        # Cổng MẶT (28-11) — dựng Ở ĐÂY để `run_info` ghi được nó có bật hay không (cùng luật
        # "cổng đổi hành vi thì artifact phải khai", P2 review 21-11 cho veto re-ID).
        cong_mat = None
        if getattr(args, "cong_mat", False):
            if not args.smooth:
                # Đường mượt mới là đường dùng cổng (`src/smooth_display.py`). In "đã bật" ở đây mà
                # không nối gì là nói dối người chạy (review độc lập 28-11, P2).
                print("[pipeline] --cong-mat chỉ có tác dụng khi có --smooth: bỏ qua cổng MẶT")
            else:
                from src.face_guard import CongMat

                cong_mat = CongMat()
                print("[pipeline] cổng MẶT bật: vùng bám trùng khuôn mặt (dù ô chọn không phải mặt) "
                      "⇒ không vẽ mask/ô; mặt ra khỏi vùng bám là tự vẽ lại")
        _canh_bao_co_bi_nuot(args, "smooth" if args.smooth else "display")
        if args.smooth:
            # ĐÍNH CHÍNH 23-11: câu cũ hứa "video ~30 FPS" — SAI. Vòng hiển thị ngủ
            # `1/30 s` SAU khi đã làm việc (`smooth_display.py:528`) ⇒ nhịp thật ≈ 1/(0,016+0,033)
            # ≈ 20 fps; đo trên phiên `demoip_1123-144505`: 625 frame / 30,76 s = **20,3 fps**.
            print("[pipeline] chế độ MƯỢT: overlay cập nhật mỗi lần suy luận xong "
                  "(HUD hiện tuổi overlay); FPS thật in ở cuối phiên")
            _nhip = _co_cho_smooth(args)
            summary = run_smooth_display(
                source=args.source,
                engine=engine,
                selector=selector,
                display=on_display,
                max_frames=args.max_frames,
                preselect_bbox=armed_bbox,
                on_result=on_result,
                visualizer=viz,
                metrics=metrics,
                reid_session=reid_session,
                # Nguồn live: đọc tối đa 30 lần/s (đo 293/s trên relay 16 fps ⇒ 18 lần giải mã vô ích
                # mỗi khung + 0,36 lõi). Nguồn file: None (phải đọc nhanh nhất, đúng thứ tự).
                settle_steps=_settle_steps(args),
                lost_reset_streak=_lost_reset_streak(args),
                round_trip_steps=_round_trip_steps(args),
                tu_ve_do_steps=getattr(args, "nghi_tu_ve_do_steps", None),
                max_jump_ratio=args.max_jump_ratio,
                box_smooth_tau_ms=getattr(args, "box_smooth_tau_ms", None),
                cong_mat=cong_mat,
                # Nhịp nguồn: fps thật cho FILE, 30 cho LIVE, dừng khi file cạn. Xem
                # `_co_cho_smooth` (hàm thuần, có test).
                **_nhip,
                trace_path=getattr(args, "box_trace", None),
                motion_box=getattr(args, "motion_box", False),
            )
            args._prompt_bbox = summary.prompt_bbox
            args._reselect_n = summary.reselect_n
            # 28-11: số bước cổng MẶT đã ẩn — phiên tự sinh số, không phải suy từ video.
            args._bam_mat_n = getattr(summary, "bam_mat_n", 0)
            # ticket #47: đếm được "chưa xác minh" trên đường CLI ⇒ phiên live tự sinh số, không phải
            # suy từ replay. `0` = cổng không hạ mức lần nào (đúng nghĩa 0, không phải "chưa đo").
            args._chua_xac_minh_n = getattr(summary, "chua_xac_minh_n", 0)
            # 30-11: cổng MẶT có model chạy được không (`None` = cổng tắt/chưa dò, `False` = CÂM).
            # Trước đó `run_info` khai `cong_mat: true` + `bam_mat_n: 0` mà không có cách nào phân biệt
            # "cổng bật, chưa gặp mặt" với "YuNet không nạp được" (review độc lập 30-11, P2-C).
            args._cong_mat_hieu_luc = getattr(summary, "cong_mat_co_model", None)
            # 30-11: hai cờ còn thiếu — `cong_mat_cham_n` (số bước worker đã HỎI cổng, để `hieu_luc =
            # null` không bị đọc thành "cổng câm") và `cong_mat_tat_do_o_chon` (ô CHỌN phủ mặt đã tắt
            # cổng ⇒ `bam_mat_n = 0` không phải "chưa gặp mặt"). Mặc định `None` = chưa đo được.
            args._cong_mat_cham_n = getattr(summary, "cong_mat_cham_n", None)
            args._cong_mat_tat_do_o_chon = getattr(summary, "cong_mat_tat_do_o_chon", None)
            # Trace: `None` = TẮT (KHÔNG phải "0 dòng") — phân biệt này là bắt buộc theo AGENTS §6.
            args._box_trace = getattr(summary, "box_trace", None)
        else:
            summary = run_interactive(
                source=args.source,
                engine=engine,
                selector=selector,
                display=on_display,
                max_frames=args.max_frames,
                preselect_bbox=armed_bbox,
                on_result=on_result,
                visualizer=viz,
                metrics=metrics,
                reanchor_every=args.reanchor_every,
                reid_session=reid_session,
                start_frame=getattr(args, "start_frame", 0) or 0,
                # ticket #58: phần "args → kwargs" nằm trong hàm THUẦN `_co_cho_run_interactive` để
                # test canh được (gỡ một dòng ở đó là test đỏ), thay vì phải gọi `_run_display` —
                # hàm mở cửa sổ OpenCV nên không test headless được.
                **_co_cho_run_interactive(args),
            )
    except KeyboardInterrupt:
        interrupted = True
        print("\n[pipeline] dừng bằng Ctrl+C — thoát sạch")
    finally:
        # Ctrl+C cũng phải giữ lại số liệu đã đo + video đã ghi (demo hay dừng kiểu này).
        # Thứ tự: SỐ LIỆU trước, chuyển mã video sau (ffmpeg im lặng — người dùng hay bấm Ctrl+C
        # lần hai; số liệu không được phụ thuộc vào bước phụ này).
        _finish_outputs(viz, metrics, args, reid_session)
        cv2.destroyAllWindows()

    if interrupted:
        raise SystemExit(0)

    print("=" * 60)
    print(f"[kết quả] {summary.processed} frame đã track "
          f"(chọn lại bằng phím r không tính thêm phiên)")
    print(f"(số ms từng frame in trong vòng lặp; {_device_note(args.device)} — ADR-0002)")


def _run_headless(engine, args):
    """Chế độ mặc định (không --display): chạy hết nguồn, in số liệu console."""
    viz = None
    metrics = None
    summary = None
    reid_session = None        # P1 review vòng 2 (xem `_run_display`)
    progress_total = None
    on_frame = None
    interrupted = False
    # Khai cờ bị bỏ TRƯỚC khi mở nguồn (review độc lập 28-11, P3): nguồn hỏng thì phiên chết ngay và
    # người chạy không bao giờ đọc được lời giải thích vì sao `--tu-do`/`--settle-steps` không có tác dụng.
    _canh_bao_co_bi_nuot(args, "headless")
    try:
        # Đọc trước 1 frame để suy ra bbox mặc định (nguồn mở 2 lần — chấp nhận được với webcam)
        peek = open_video_source(args.source).open()
        first = peek.read()
        peek_fps = peek.source_fps  # đọc trước khi close (sau đó thuộc tính chết)
        peek.close()
        if first is None:
            print("[LOI] nguồn không đưa được frame")
            raise SystemExit(1)
        bbox = _load_bbox(args, first)

        # FPS ghi video: lấy từ nguồn (camera/file báo sai thì --record-fps đè)
        record_fps = args.record_fps or (peek_fps if peek_fps > 0 else 30.0)
        viz = _make_visualizer(args, record_size=(first.shape[1], first.shape[0]),
                               record_fps=record_fps)
        guard_upload = getattr(args, "guard_upload", False)
        if guard_upload and viz is not None:
            print("[motion] upload dùng MotionOverlay theo thời gian video")
            viz.selection_box = bbox
        print("[pipeline] bắt đầu tracking... (headless)")
        metrics = _make_metrics(args)
        args._metrics = metrics          # `_write_run_info` đọc `frame_shape` từ đây
        reid_session = _make_reid_session(engine, args)
        # Tổng frame dự kiến để backend vẽ progress bar (biết chắc khi nguồn là FILE)
        progress_total = args.max_frames or _total_frames_hint(args.source)
        dump_frames, dump_dir = _dump_cfg(args)
        on_frame = _progress_callback(args.progress_json, progress_total)
        if dump_frames:
            # P2 review độc lập 23-11: `image_size` phải tách YÊU CẦU vs HIỆU LỰC (bẫy AGENTS §6
            # 15-11: override không áp được thì model chạy 1024 mà không báo), và manifest phải mang
            # `git_rev`/`git_dirty_code` — không thì artifact mIoU (đọc `meta.mask_manifest`) biết rev
            # của lần CHẤM mà mất rev của lần SINH MASK.
            _dirty, _dirty_code = _git_dirty()
            info = {"nguon": str(args.source),
                    "image_size_yeu_cau": getattr(args, "image_size", None),
                    "image_size_hieu_luc": getattr(engine, "image_size_hieu_luc", None),
                    "vos_every": getattr(args, "vos_every", None) or 1,
                    # 12-12: mọi frame_idx trong CSV/mask-dump là TƯƠNG ĐỐI so với mốc này. Thiếu
                    # khoá này thì `./run miou score` ghép mask với GT TUYỆT ĐỐI ⇒ so lệch frame,
                    # và đó là loại sai "chỉ số đẹp, kết quả sai" (AGENTS §6).
                    "start_frame": getattr(args, "start_frame", 0) or 0,
                    "mask_smoothing": getattr(args, "mask_smoothing", None) or 1.0,
                    # `bbox` nội bộ là (x1,y1,x2,y2); manifest/GT dùng (x,y,w,h) — đổi trước khi ghi
                    "bbox_xywh": list(xyxy_to_xywh(bbox)) if bbox else None,
                    # 24-11 (Tầng 1): siêu tham số motion-memory ĐÃ ĐÈ — thiếu thì mask dump của hai
                    # cấu hình khác nhau TRÔNG Y HỆT NHAU ⇒ không tái lập được thí nghiệm.
                    "model_overrides": _model_overrides(args) or None,
                    "mask_threshold": getattr(args, "mask_threshold", None),
                    "lenh": " ".join(sys.argv),
                    "git_rev": _git_rev(), "git_dirty": _dirty, "git_dirty_code": _dirty_code,
                    "do_luc": time.strftime("%Y-%m-%dT%H:%M:%S")}
            on_frame = _dump_mask_callback(dump_dir, dump_frames, info, base=on_frame)
        # Đường HEADLESS: `run_tracking` KHÔNG dựng `IdentityWatch` (cổng nghi chỉ tồn tại trên 3
        # đường tương tác) ⇒ `run_info` phải ghi `settle_steps/max_jump_ratio = None` thay vì 8/0.25.
        args._co_cong_nghi = False
        summary = run_tracking(
            source=args.source,
            engine=engine,
            bbox=bbox,
            max_frames=args.max_frames,
            visualizer=viz,
            metrics=metrics,
            reanchor_every=args.reanchor_every,
            reid_session=reid_session,
            start_frame=getattr(args, "start_frame", 0) or 0,
            guard_upload=guard_upload,
            on_frame=on_frame,
        )
    except KeyboardInterrupt:
        interrupted = True
        print("\n[pipeline] dừng bằng Ctrl+C — thoát sạch")
    finally:
        # Ctrl+C cũng phải giữ lại số liệu đã đo + video đã ghi (số liệu trước, chuyển mã sau)
        if on_frame is not None and hasattr(on_frame, "write_manifest"):
            on_frame.write_manifest()      # dừng sớm (Ctrl+C/--max-frames) vẫn phải có manifest
        _finish_outputs(viz, metrics, args, reid_session)
        # Ghi progress lần cuối để backend chốt thanh tiến trình (kể cả khi lỗi/Ctrl+C)
        frames_done = summary.total_frames if summary is not None else 0
        _write_progress(args.progress_json, frames_done, progress_total)

    if interrupted:
        raise SystemExit(0)

    print("=" * 60)
    p95_txt = ("chưa đo (0 mẫu)" if summary.p95_ms is None
               else f"{summary.p95_ms:.0f} ms (n={summary.p95_n})")
    mean_txt = ("chưa đo" if summary.mean_n == 0 else f"{summary.mean_ms:.0f} ms (n={summary.mean_n})")
    print(f"[kết quả] {summary.total_frames} frame | mean={mean_txt} | "
          f"p95={p95_txt} | FPS hiệu dụng (chỉ bước ĐO ĐƯỢC) ≈ {summary.effective_fps:.2f}")
    print("(bước nghỉ dò lại KHÔNG chạy model nên không vào mean; số của riêng frame `tracking` "
          "là `mean_latency_ms` trong summary JSON — hai đại lượng khác nhau)")
    print(f"({_device_note(args.device)} — số liệu thực đo theo ADR-0002)")


def _canh_bao_worker_mo_coi() -> None:
    """CẢNH BÁO nếu có worker live KHÁC đang chạy (mồ côi) trước khi mở phiên mới.

    Vì sao (bug thật 21-11): người dùng đóng tab web mà không bấm Dừng ⇒ worker của phiên web vẫn
    chạy, ăn **461 % CPU** và **giữ webcam**. Lần `./run demoip` sau đó đo được **1484 ms/frame thay
    vì 158 ms** (chậm 9×) mà KHÔNG có thông báo nào — cả buổi demo bị kết luận sai là "model chậm".
    API chỉ reap worker cũ khi mở phiên MỚI trong CÙNG thư mục live; CLI không đụng thư mục đó nên
    phải tự cảnh báo, kèm pid + lệnh giết (không tự giết: có thể là phiên người khác đang dùng).
    """
    try:
        from src.proc_pid import find_live_workers

        others = find_live_workers(exclude_pid=os.getpid())
    except Exception:                     # noqa: BLE001 — cảnh báo không được làm hỏng lần chạy
        return
    if not others:
        return
    for pid, argv in others:
        out_dir = ""
        for index, arg in enumerate(argv):
            if arg == "--out-dir" and index + 1 < len(argv):
                out_dir = argv[index + 1]
        source = ""
        for index, arg in enumerate(argv):
            if arg == "--source" and index + 1 < len(argv):
                source = argv[index + 1]
        print(f"[WARN] có worker live KHÁC đang chạy (pid {pid}, nguồn {source or '?'}, "
              f"thư mục {out_dir or '?'}) — nó ăn CPU và có thể ĐANG GIỮ WEBCAM.")
        print("[WARN] đo được trên máy này 21-11: 1484 ms/frame thay vì 158 ms ⇒ số của phiên "
              "này SẼ SAI. Dừng nó trước:  kill -9 " f"{pid}")
        print("[WARN] (hoặc trên web bấm 'Dừng' — đóng tab KHÔNG dừng worker)")


def build_parser():
    """Dựng `argparse` đầy đủ — tách khỏi `main()` để test được cờ mà không cần model/nguồn."""
    ap = argparse.ArgumentParser(
        description="Live/headless pipeline: nguồn video → SAMURAI → HUD + metrics",
        epilog=("Cấu hình: --config configs/default.yaml (checkpoint, nguồn, ghi mp4, "
                "metrics) — flag CLI đè giá trị file YAML."),
    )
    ap.add_argument("--config", default=None, help="file YAML (VD configs/default.yaml)")
    ap.add_argument("--source", default=None,
                    help="index webcam (số) / rtsp://URL / đường dẫn file (mặc định lấy config)")
    ap.add_argument("--bbox", default=None, help="'x,y,w,h' frame 0 (headless: mặc định giữa frame; display: track ngay)")
    ap.add_argument("--bbox-file", default=None, help="file txt chứa 'x,y,w,h' frame 0")
    ap.add_argument("--display", action="store_true",
                    help="mở cửa sổ OpenCV + kéo chuột chọn đối tượng (mặc định headless)")
    # 11-12: demo trên MỘT màn hình (không projector). Chữ HUD 16 px trên khung 640×480 không đọc
    # được khi ngồi xa, và cửa sổ 640×480 chỉ chiếm 1/4 màn 1280×720. Hai cờ CHỈ đổi tầng hiển thị:
    # không đụng khung frame, không đụng mask/bbox/metrics (nên artifact vẫn tái lập được).
    ap.add_argument("--hud-scale", type=float, default=1.0, metavar="S",
                    help="phóng cỡ chữ HUD lên S lần (mặc định 1.0 = 16 px; 1.5 trên một màn hình)")
    ap.add_argument("--window-scale", type=float, default=1.0, metavar="S",
                    help="phóng cửa sổ lên S lần kích thước frame (vd 2 → 1280×960 từ 640×480)")
    ap.add_argument("--max-frames", type=int, default=None, help="giới hạn số frame xử lý")
    ap.add_argument("--record", default=None, help="ghi video mp4 HUD ra file này (đè config)")
    ap.add_argument("--record-fps", type=float, default=None,
                    help="fps file ghi (headless: mặc định lấy nguồn; display: 30)")
    ap.add_argument("--trajectory-seconds", type=float, default=None,
                    help="giữ quỹ đạo theo THỜI GIAN (giây) thay vì số điểm — cùng 5 s cho cùng "
                         "độ dài quỹ đạo dù máy chạy 6,3 hay 3,1 bước/s (mặc định: theo số điểm)")
    ap.add_argument("--max-trajectory", type=int, default=None,
                    help="số điểm quỹ đạo tối đa (đè config)")
    ap.add_argument("--smooth", action="store_true",
                    help="hiển thị tách luồng: video ~30 FPS, overlay cập nhật mỗi lần suy luận "
                         "(HUD ghi tuổi overlay) — dùng cho demo mượt")
    # KHÔNG `choices`: `validate_device` (src/device.py) chuẩn hoá hoa/thường + khoảng trắng và cho
    # CÙNG câu lỗi với worker live. `choices` từng chặn "--device CUDA" bằng usage thô (P2 review 10-11).
    ap.add_argument("--device", default=None,
                    help="thiết bị chạy model: cpu (mặc định) | cuda (Colab GPU/máy NVIDIA)")
    ap.add_argument("--mask-threshold", type=float, default=None,
                    help="ngưỡng logit của mask (0 = như model trả; 0.5–2.0 = cắt rìa mờ, "
                         "mask co lại — dùng khi mask 'ăn' cả tóc/viền)")
    ap.add_argument("--hide-trajectory", action="store_true",
                    help="tắt đường quỹ đạo (đã là mặc định từ 03-12; giữ cờ để tái lập lệnh cũ)")
    ap.add_argument("--show-trajectory", dest="show_trajectory", action="store_true",
                    help="BẬT đường quỹ đạo màu tím (mặc định TẮT từ 03-12)")
    ap.add_argument("--postprocess", action="store_true",
                    help="bật bước fill_holes của SAM 2 (mặc định TẮT: hết cảnh báo lỗi GPU, "
                         "số đo CPU/GPU so sánh được)")
    ap.add_argument("--image-size", type=int, default=None,
                    help="độ phân giải đầu vào của model (512 = nhanh ~5-6x trên CPU; "
                         "mặc định giữ 1024 của config SAM 2)")
    ap.add_argument("--start-frame", type=int, default=0, metavar="N",
                    help="bắt đầu ĐỌC từ frame N (mặc định 0). Dùng khi người dùng TUA video tới "
                         "frame có vật rồi chọn ô ở đó: ô được áp lên frame ĐỌC ĐẦU TIÊN, nên đọc "
                         "từ frame 0 sẽ áp ô lên SAI frame (đo trên data/test-binh.mp4: frame 0 "
                         "KHÔNG có chai, chai vào khung ở ~frame 200). Chỉ có nghĩa với nguồn FILE.")
    ap.add_argument("--tu-do", "--nghi-tu-ve-do-steps", dest="nghi_tu_ve_do_steps",
                    type=int, default=None, metavar="N",
                    help="sau N buoc khong co cu nhay moi thi tu tra o ve binh thuong "
                         "(het vien net dut canh bao); TAT neu khong truyen. 17 buoc ~2 s o 8,5 buoc/s")
    ap.add_argument("--cong-mat", action="store_true",
                    help="CỔNG MẶT: nếu vùng đang bám là KHUÔN MẶT mà ô CHỌN không phải mặt thì "
                         "KHÔNG vẽ mask/ô (chỉ nói lý do). Bắt ca 'focus vật → vật rời khung → hệ "
                         "bám vào mặt người' (đo 28-11: `demoip_1127-220109` bám mặt từ bước 219 "
                         "tới hết phiên). Mặc định TẮT để artifact cũ tái lập được; `./run demoip` "
                         "bật. Chỉ có tác dụng khi `--smooth`.")
    ap.add_argument("--settle-steps", type=int, default=None,
                    help="số bước ỔN ĐỊNH trước khi hạ 'nghi đổi đối tượng' xuống 'chưa xác minh' "
                         f"(mặc định {DEFAULT_SETTLE_STEPS}). Đổi cờ này ĐỔI số frame bị ẩn ⇒ số đo "
                         "cũ không so được với số mới. `0` = TẮT: ẩn tới khi bấm r/c (không bao giờ tự "
                         "hạ mức). Đường headless (`./run video|ab|miou`) không dựng cổng ⇒ cờ bị bỏ "
                         "qua và run_info ghi null.")
    ap.add_argument("--round-trip-steps", type=int, default=None,
                    help="số bước ĐẦU của đợt nghi để được coi là 'NHẢY RỒI QUAY VỀ chỗ cũ' ⇒ xoá "
                         "nghi (mặc định 2, `0` = TẮT). Vì sao cần: "
                         "đo 25-11 (`demoip_1125-100334`) cổng báo một cú nhảy 229 px rồi bước sau "
                         "quay lại cách chỗ cũ 47 px — vật CHƯA hề đổi, nhưng latch không có đường "
                         "tự xoá khi re-ID tắt ⇒ 33 frame (20,6 phần trăm) chỉ vẽ viền nét đứt. Đo lại: ẩn "
                         "9→1, chưa-xác-minh 33→0; 10 phiên có nhãn KHÔNG đổi frame nào; 7/7 ca "
                         "báo đúng giữ nguyên; ca báo OAN `085815#47` KHÔNG bị xoá ⇒ cờ này KHÔNG "
                         "phải 'sửa báo oan'. `k=8` bắt đầu xoá ca đật ở `144057`.")
    ap.add_argument("--lost-reset-streak", type=int, default=None,
                    help="số frame LIÊN TIẾP không có mask để coi là 'vật đã RỜI KHUNG' ⇒ lần có mask "
                         "kế tiếp là PHIÊN BÁM MỚI (xoá nghi + miễn chấm nhảy 2 bước đầu). Mặc định "
                         f"{DEFAULT_LOST_RESET_STREAK}. `0` = tái lập hành vi trước 24-11 (mẩu rác "
                         "sau khi vắng được dùng làm mốc so sánh ⇒ báo nghi oan). Đường headless "
                         "không dựng cổng ⇒ cờ bị bỏ qua và run_info ghi null.")
    ap.add_argument("--max-jump-ratio", type=float, default=None,
                    help="NGƯỠNG CHẨN ĐOÁN: tỉ lệ đường chéo khung mà tâm ô được phép nhảy trong một "
                         "bước VOS (mặc định 0.25 ⇒ 200 px ở 640x480). CẢNH BÁO: đổi cờ này KHÔNG "
                         "phải 'cải thiện độ chính xác' — bằng chứng 24-11 cho thấy mọi ngưỡng hình "
                         "học đều hoặc bỏ ca báo đúng, hoặc chỉ dời chỗ báo (xem "
                         "docs/plan/24-11-2026-cong-nghi-bao-oan.md). Dùng để DIỄN TẬP có ghi số, "
                         "không dùng để tuyên bố 'đã sửa'.")
    ap.add_argument("--box-smooth-tau-ms", type=float, default=None,
                    help="làm mượt Ô VẼ RA trên đường `--smooth` (hằng số thời gian, ms). Mặc định "
                         "TẮT để số artifact cũ tái lập được; `./run demoip` bật 125. Đo 25-11 trên "
                         "video HUD: cú nhảy lớn nhất 118 → 42 px, dịch chuyển/frame med 0 → 1,35 px, "
                         "trễ ổn định ~0. `result.bbox` KHÔNG đổi ⇒ cổng nghi/metrics/mIoU vẫn dùng "
                         "số model thật. Chỉ có tác dụng khi `--smooth`.")
    ap.add_argument("--model-override", action="append", default=None, metavar="KEY=VALUE",
                    help="CHẨN ĐOÁN: đè siêu tham số motion-memory của SAMURAI (lặp được). Khoá hợp lệ: "
                         f"{', '.join(sorted(MODEL_OVERRIDE_CHO_PHEP))}. Ví dụ "
                         "`--model-override kf_score_weight=0.5`. Ghi vào run_info để tái lập.")
    ap.add_argument("--reanchor-every", type=int, default=None,
                    help="N>0: reset + chọn lại bbox mỗi N frame (nhanh hơn trên CPU, "
                         "đánh đổi memory dài hạn; mặc định tắt)")
    # `default=None` = TRI-STATE: "không nói gì" KHÁC "nói không". Thiếu điều này thì
    # `--config configs/default.yaml --no-reid` bị YAML (`reid_enabled: true`) đè ngược và
    # re-ID vẫn BẬT — im lặng, đúng loại lỗi mà cờ này sinh ra để chống (P1 review 23-11).
    ap.add_argument("--reid", dest="reid", action="store_true", default=None,
                    help="bật tái nhận diện khuôn mặt: mất dấu thì ĐÓNG BĂNG, quay lại thì "
                         "tự bám lại đúng người (ADR-0003; cần model trong models/face/)")
    # Cần cờ TẮT được vì `./run demoip` luôn chèn `--reid`: người dùng không có cách nào chạy demo
    # theo cơ chế "lan truyền liên tục" để so. Đo 23-11 (`data/ab_binh1_*`, 3+3 lần, git_dirty_code
    # false): re-ID cho mIoU 0,4236 còn lan truyền liên tục cho 0,7794 trên CÙNG clip/ô chọn ⇒ tắt
    # được re-ID là điều kiện để chính người dùng kiểm chứng kết luận đó trên demo của mình.
    ap.add_argument("--no-reid", dest="reid", action="store_false",
                    help="TẮT tái nhận diện (giữ lan truyền liên tục của SAM 2 — cơ chế đo được là "
                         "tốt hơn trên clip binh1: mIoU 0,7794 vs 0,4236)")
    ap.add_argument("--reid-threshold", type=float, default=None,
                    help="ngưỡng cosine SFace để coi là cùng người (mặc định 0.363)")
    ap.add_argument("--lost-after-frames", type=int, default=None,
                    help="số frame mask rỗng liên tiếp trước khi đóng băng (mặc định 2)")
    ap.add_argument("--reid-min-face-px", type=int, default=None,
                    help="cạnh nhỏ nhất của ô mặt để dùng làm mẫu/ứng viên (mặc định 40)")
    ap.add_argument("--reid-ref-max", type=int, default=None,
                    help="số mẫu tham chiếu giữ lại (mặc định 8)")
    ap.add_argument("--reid-cue", default=None, choices=["face", "object", "both"],
                    help="cue tái nhận diện: face (mặt), object (đặc trưng vật thể — dùng được "
                         "cho remote TV), both (thử mặt trước, không khớp thì thử vật thể)")
    ap.add_argument("--reid-obj-threshold", type=float, default=None,
                    help="ngưỡng cosine đặc trưng vật thể để nhận lại (mặc định 0.6, phải hiệu chỉnh)")
    ap.add_argument("--reid-obj-ncc-min", type=float, default=None,
                    help="cổng NCC tối thiểu cho vật ít màu/texture (mặc định 0 = tắt; "
                         "đo: cùng vật 1,000 vs vật đen khác 0,897)")
    ap.add_argument("--no-reid-face-veto", dest="reid_face_veto", action="store_false",
                    default=True,
                    help="TẮT veto 'không nhận lại vào khuôn mặt/đầu' (mặc định BẬT khi "
                         "cue=object/both; veto tự im nếu ô chọn ban đầu phủ mặt)")
    ap.add_argument("--lost-score-threshold", type=float, default=None,
                    help="score ≤ ngưỡng này coi như mất dấu (mặc định 0; chống SAM 2 "
                         "tưởng tượng mask khi vật đã rời khung)")
    ap.add_argument("--reid-confirm", type=int, default=None,
                    help="số frame liên tiếp phải khớp cùng một chỗ mới nhận lại (mặc định 2)")
    ap.add_argument("--reid-verify", type=int, default=None,
                    help="số frame kiểm chứng sau khi nhận lại (mặc định 2; fail → về LOST)")
    # 02-12: cổng NHẬN chấm mask chặn được mask sai nhưng vòng dò lại chỉ dài 2 bước ⇒ 36 lần
    # `engine.start()` bị vứt trên 85 bước của cửa sổ vật vắng (clip_be2, ~260 ms/lần). Nghỉ 6 bước
    # cắt còn 9 lần mà KHÔNG đổi tiêu chí nhận (mIoU 0,7793 y nguyên từng frame, `reacquired`
    # [338,344] y nguyên). Cờ này để (a) tái lập số TRƯỚC 02-12 bằng `0`, (b) chỉnh trên clip khác.
    ap.add_argument("--reid-goi-lai-nghi-buoc", type=int, default=None,
                    help="số bước NGHỈ dò lại sau khi bị cổng nhận loại (mặc định 6; 0 = dò lại "
                         "ngay như trước 02-12; số ÂM bị kẹp về 0, KHÔNG báo lỗi)")
    ap.add_argument("--dump-mask-frames", default="",
                    help='ghi mask ra PNG cho các frame này, vd "0,30,181" (chấm ./run miou)')
    ap.add_argument("--dump-mask-dir", default="",
                    help="thư mục ghi mask (mặc định: cạnh --metrics-csv, thư mục <tag>_masks)")
    ap.add_argument("--metrics-csv", default=None,
                    help="ghi metrics từng frame ra CSV (đè config)")
    ap.add_argument("--metrics-summary", default=None,
                    help="ghi summary JSON (mean/p95/tỷ lệ mất dấu) — cần --metrics-csv")
    ap.add_argument("--motion-box", action="store_true",
                    help="Bù chuyển động và kiểm tra vật trên từng khung hình khi chạy --smooth")
    ap.add_argument("--guard-upload", action="store_true",
                    help="Kiểm tra vật đã chọn trước khi vẽ kết quả upload")
    ap.add_argument("--box-trace", default=None,
                    help="ghi JSONL trace ghép ảnh→kết quả→lần vẽ bbox (chỉ đường --smooth); "
                         "mặc định KHÔNG ghi (hành vi/artifact cũ giữ nguyên)")
    ap.add_argument("--progress-json", default=None,
                    help="ghi tiến trình từng frame ra JSON ({\"frames\",\"total\"}) — backend "
                         "web đọc để hiện progress bar; không truyền = hành vi cũ")
    ap.add_argument("--ckpt", default=None, help="checkpoint SAM 2 (đè config)")
    # 24-11 (plan đường B, P2): ngưỡng "có vật" của SAM 2. Mặc định `None` = giữ config (−1).
    # `0` = khớp với ngưỡng `>0` mà `sam2_base.py:867` đã dùng cho bộ nhớ (hai ngưỡng hiện LỆCH nhau).
    # `-100` = tắt hẳn cổng (CHẨN ĐOÁN: xem model có phân đoạn tốt mà bị cổng zero-hoá hay không).
    ap.add_argument("--min-obj-score-draw", type=float, default=None,
                    help="ngưỡng `object_score_logits` DƯỚI đó thì VỨT mask (coi là mất dấu) — "
                         "khác --min-obj-score-logits (ngưỡng zero-hoá bên trong model, mặc định "
                         "-1). Đo 04-12: dải (-1, 0] vẫn trả mask dù model không tin có vật, và 23/25 "
                         "frame như vậy là ô phủ KHUÔN MẶT. Mặc định TẮT (None) = hành vi cũ.")
    ap.add_argument("--min-obj-score-logits", type=float, default=None,
                    help="ngưỡng logit 'có vật' của SAM 2 (mặc định theo config = -1; "
                         "0 = khớp ngưỡng bộ nhớ; -100 = tắt cổng để chẩn đoán)")
    return ap


def _cfg_tu_cli(args) -> dict:
    """Cờ CLI → dict để `merge_cli_overrides` (CLI thắng YAML). Tách ra để TEST được đường hợp
    nhất thật: test chỉ kiểm `parse_args` từng bỏ lọt việc `--no-reid` có thắng `reid_enabled:
    true` trong YAML hay không (P2 review 24-11).
    """
    return {
        "checkpoint": args.ckpt,
        "source": args.source,
        "max_trajectory": args.max_trajectory,
        "trajectory_seconds": getattr(args, "trajectory_seconds", None),
        "reanchor_every": args.reanchor_every,
        "image_size": args.image_size,
        "device": args.device,
        "smooth_display": args.smooth or None,
        # Ba trạng thái: `--show-trajectory` = True, `--hide-trajectory` = False, không nói = None.
        # Cả hai cùng truyền ⇒ HIDE thắng (review 03-12 P3): trước đây `_cfg_tu_cli` trả True còn
        # dòng gán cuối trong `main()` lại AND với `not args.hide_trajectory` ⇒ cùng một câu lệnh có
        # hai câu trả lời, và câu bị vứt đi là câu người đọc `_cfg_tu_cli` thấy. Xem cũng `main()`.
        "show_trajectory": (False if args.hide_trajectory else
                            (True if getattr(args, "show_trajectory", False) else None)),
        "mask_threshold": args.mask_threshold,
        # 04-12: thiếu dòng này thì `--min-obj-score-draw` PARSE ĐƯỢC mà KHÔNG có tác dụng —
        # đúng loại "cờ chết" đã gặp với `show_trajectory` (review 03-12). `merge_cli_overrides`
        # chỉ đọc khoá có trong dict này.
        "min_obj_score_draw": getattr(args, "min_obj_score_draw", None),
        "max_frames": args.max_frames,
        "record_path": args.record,
        "record_fps": args.record_fps,
        "metrics_csv": args.metrics_csv,
        "metrics_summary": args.metrics_summary,
        "box_trace": getattr(args, "box_trace", None),
        "reid_enabled": args.reid,   # tri-state: None = không nói, False = --no-reid
        "reid_threshold": args.reid_threshold,
        "lost_after_frames": args.lost_after_frames,
        "reid_min_face_px": args.reid_min_face_px,
        "reid_ref_max": args.reid_ref_max,
        "reid_cue": args.reid_cue,
        "reid_obj_threshold": args.reid_obj_threshold,
        "reid_obj_ncc_min": args.reid_obj_ncc_min,
        "lost_score_threshold": args.lost_score_threshold,
        "reid_reacquire_confirm": args.reid_confirm,
        "reid_verify_frames": args.reid_verify,
    }


def main():
    args = build_parser().parse_args()
    # P3-3 (review 24-11): `--max-jump-ratio 0` ⇒ `search_window_radius` = 0 ⇒ MỌI bước bị nghi;
    # `>1` ⇒ trần > đường chéo. Cờ này dùng được trên sân khấu nên phải chặn từ đầu.
    if args.max_jump_ratio is not None and not 0.0 < args.max_jump_ratio <= 1.0:
        raise SystemExit("--max-jump-ratio phải trong (0, 1]: 0 ⇒ mọi bước bị nghi; >1 ⇒ trần vô lý")
    _canh_bao_worker_mo_coi()

    # --- hợp nhất cấu hình: defaults < YAML (--config) < CLI (--flag chỉ định) ---
    cfg = load_config(args.config)
    cfg = merge_cli_overrides(cfg, _cfg_tu_cli(args))
    checkpoint = resolve_checkpoint(cfg["checkpoint"])
    if cfg["source"] is None:
        print("[LOI] chưa chỉ định nguồn — truyền --source hoặc đặt 'source:' trong file config")
        raise SystemExit(1)
    args.source = cfg["source"]
    if isinstance(args.source, str) and args.source.isdigit():
        args.source = int(args.source)
    args.max_trajectory = cfg["max_trajectory"]
    # Cờ mới 24-11: CLI nói rõ thì thắng, không nói (None) thì lấy YAML.
    if getattr(args, "trajectory_seconds", None) is None:
        args.trajectory_seconds = cfg.get("trajectory_seconds")
    args.reanchor_every = cfg["reanchor_every"]
    args.image_size = cfg["image_size"]
    args.device = cfg["device"]
    args.smooth = bool(args.smooth or cfg["smooth_display"])
    if args.motion_box and args.smooth and args.display and args.device == "cpu":
        # Giữ tài nguyên cho SAM2 khi OpenCV vừa xử lý ảnh vừa ghi video.
        cv2.setNumThreads(min(2, cv2.getNumThreads()))
    # `and not args.hide_trajectory` là chốt cuối cho ca CẢ HAI cờ cùng truyền (hide thắng) — cùng
    # quy tắc với `_cfg_tu_cli`, để hai chỗ đọc ra một đáp án (review 03-12, P3).
    args.show_trajectory = bool(cfg["show_trajectory"]) and not args.hide_trajectory
    args.mask_threshold = cfg["mask_threshold"]
    # 04-12: giá trị HIỆU LỰC của ngưỡng vứt mask — `run_info` phải ghi số này, nếu không hai phiên
    # khác ngưỡng trông y hệt nhau và artifact không tái lập được.
    args._min_obj_score_draw = cfg["min_obj_score_draw"]
    args.max_frames = cfg["max_frames"]
    args.record_fps = cfg["record_fps"]
    # bật ghi: --record chỉ định, hoặc record_enabled trong config
    args.record = args.record or (cfg["record_path"] if cfg["record_enabled"] else None)
    args.metrics_csv = args.metrics_csv or cfg["metrics_csv"]
    args.metrics_summary = args.metrics_summary or cfg["metrics_summary"]
    # Trace ghép frame: hàm THUẦN để test canh được (bài học `_co_cho_run_interactive`, ticket #58 —
    # nhánh nằm trong `main()` thì không test được mà xoá đi cũng không ai biết).
    args.box_trace = _chot_box_trace(getattr(args, "box_trace", None), cfg.get("box_trace"),
                                     args.smooth, args.display)
    # Tri-state: CLI nói rõ (True/False) thì THẮNG; không nói (None) mới lấy từ YAML.
    args.reid = bool(cfg["reid_enabled"]) if args.reid is None else bool(args.reid)
    args.reid_threshold = cfg["reid_threshold"]
    args.lost_after_frames = cfg["lost_after_frames"]
    args.reid_min_face_px = cfg["reid_min_face_px"]
    args.reid_min_detect_score = cfg["reid_min_detect_score"]
    args.reid_ref_max = cfg["reid_ref_max"]
    args.reid_cue = cfg["reid_cue"]
    args.reid_obj_threshold = cfg["reid_obj_threshold"]
    args.reid_obj_ncc_min = cfg["reid_obj_ncc_min"]
    args.lost_score_threshold = cfg["lost_score_threshold"]
    args.reid_confirm = cfg["reid_reacquire_confirm"]
    args.reid_verify = cfg["reid_verify_frames"]
    args.reid_detector_model = cfg["reid_detector_model"]
    args.reid_recognizer_model = cfg["reid_recognizer_model"]
    if args.reid and args.reanchor_every:
        print("[re-ID] tắt --reanchor-every: re-anchor chọn lại ô cũ sẽ phá trạng thái "
              "mất dấu/nhận lại (ADR-0003)")
        args.reanchor_every = None

    _guess_bbox_file(args)

    if args.image_size:
        print(f"[pipeline] model image_size={args.image_size} (nhanh hơn trên CPU, "
              f"đánh đổi chi tiết vật thể nhỏ)")
    # Cùng một nguồn sự thật với worker live (`src/device.py`): cùng câu lỗi, cùng mã thoát 2,
    # cùng chấp nhận "--device CUDA"/"--device ' cuda '". Trước đây CLI tự viết thông điệp riêng.
    from src.device import validate_device
    try:
        import torch as _torch
        _cuda_ok = bool(_torch.cuda.is_available())
    except Exception:                    # noqa: BLE001 — thiếu/hỏng torch: coi như không có CUDA
        _cuda_ok = False
    try:
        device = validate_device(args.device, cuda_available=_cuda_ok)
    except ValueError as exc:
        print(f"[LOI] {exc}")
        raise SystemExit(2) from exc
    if device == "cuda":
        print(f"[pipeline] device=cuda ({_torch.cuda.get_device_name(0)})")
    engine = TrackerEngine.build_default(checkpoint=checkpoint, model_cfg=cfg["model_cfg"],
                                        min_obj_score_logits=args.min_obj_score_logits,
                                         model_overrides=_model_overrides(args),
                                         image_size=args.image_size, device=device,
                                         apply_postprocessing=args.postprocess,
                                         mask_threshold=args.mask_threshold,
                                         min_obj_score_draw=cfg["min_obj_score_draw"])

    if args.display:
        _run_display(engine, args)
    else:
        _run_headless(engine, args)


if __name__ == "__main__":
    main()
