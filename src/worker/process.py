"""
Quản lý tiến trình con — chỉ biết subprocess, không biết pipeline là gì.

Chức năng: khởi chạy argv ở nền, ghi log ra file, báo returncode qua callback trong thread riêng.
Input  : argv (từ src.worker.command), đường dẫn log, cwd.
Output : subprocess.Popen; hàm kiểm tra còn chạy hay không.
Lưu ý  : dùng start_new_session để dừng server không kéo theo việc kill oan tiến trình con.
"""

import subprocess
import threading
import sys
from pathlib import Path


try:
    import fcntl
except ImportError:  # Windows gốc vẫn dùng bảng tiến trình trong bộ nhớ
    fcntl = None


EXIT_FILE = "worker.exit"


def log_in_use(path: Path) -> bool:
    """Worker Linux/WSL còn giữ stdout sau khi API tải lại."""
    if fcntl is None:
        return False
    try:
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    return False


def start(argv: list[str], *, log_path, cwd=None, lock_log=False) -> subprocess.Popen:
    """Chạy argv ở nền; stdout+stderr gộp vào `log_path` (chế độ append)."""
    log_file = open(Path(log_path), "ab")
    try:
        if lock_log and fcntl is not None:
            # stdout/stderr kế thừa cùng mô tả tệp. Kernel tự nhả khóa
            # khi worker kết thúc, kể cả khi API cũ đã thoát.
            fcntl.flock(log_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock_log:
            # Đặt lại sau khi giữ khóa, trước khi chạy, tránh dùng kết quả cũ.
            marker = Path(log_path).resolve().with_name(EXIT_FILE)
            marker.write_text("running", encoding="ascii")
            monitor = Path(__file__).resolve().with_name("job_exit.py")
            argv = [sys.executable, str(monitor), str(marker), *argv]
        return subprocess.Popen(
            argv,
            cwd=str(cwd) if cwd is not None else None,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    finally:
        # Popen đã dup file descriptor → đóng bản của cha để không giữ khoá file
        log_file.close()


def notify_on_exit(proc: subprocess.Popen, on_exit) -> None:
    """Gọi `on_exit(returncode)` trong thread riêng sau khi tiến trình kết thúc.

    Lưu ý: lỗi bên trong callback bị nuốt — callback của tầng trên không được làm chết thread.
    """
    if on_exit is None:
        return

    def _wait() -> None:
        rc = proc.wait()
        try:
            on_exit(rc)
        except Exception:  # noqa: BLE001 — cố ý: không để callback làm chết thread nền
            pass

    threading.Thread(target=_wait, daemon=True).start()


def is_running(proc) -> bool:
    """True nếu tiến trình còn chạy; None hoặc đối tượng không có `poll` → False."""
    if proc is None:
        return False
    poll = getattr(proc, "poll", None)
    if not callable(poll):
        return False
    return poll() is None
