"""Kiểm tra tiến trình upload sống qua lần tải lại API trên Linux/WSL."""

import sys
from pathlib import Path

import pytest

from src.api.adapters import subprocess_runner as adapter
from src.worker.process import fcntl


@pytest.mark.skipif(fcntl is None, reason="Chỉ có flock trên Unix")
def test_upload_survives_api_reload(tmp_path: Path, monkeypatch):
    job = tmp_path / "20261214-140247-4a0aa4"
    job.mkdir()
    marker = tmp_path / "ready"
    monkeypatch.setattr(adapter, "build_command", lambda *a, **kw: [
        sys.executable, "-c",
        """import pathlib, sys, time
for _ in range(200):
    if pathlib.Path(sys.argv[1]).exists():
        break
    time.sleep(0.02)
""",
        str(marker),
    ])
    first = adapter.SubprocessPipelineRunner(tmp_path, jobs_root=tmp_path)
    proc = first.start(job.name, job, params={}, bbox=(0, 0, 4, 4))
    try:
        second = adapter.SubprocessPipelineRunner(tmp_path, jobs_root=tmp_path)
        assert second.is_running(job.name)
        assert not second.is_running("other")
        with pytest.raises(BlockingIOError):
            second.start(job.name, job, params={}, bbox=(0, 0, 4, 4))
    finally:
        marker.touch()
        proc.wait(timeout=6)
    assert not second.is_running(job.name)


@pytest.mark.parametrize("code", [0, 1])
def test_reload_checks_exit_even_when_summary_exists(tmp_path, monkeypatch, code):
    job = tmp_path / "test"
    job.mkdir()
    (job / "summary.json").write_text('{"total_frames": 3}')
    (job / "worker.exit").write_text("0")
    monkeypatch.setattr(adapter, "build_command", lambda *a, **kw: [
        sys.executable, "-c", f"raise SystemExit({code})",
    ])
    first = adapter.SubprocessPipelineRunner(tmp_path, jobs_root=tmp_path)
    proc = first.start(job.name, job, params={}, bbox=(0, 0, 4, 4))
    second = adapter.SubprocessPipelineRunner(tmp_path, jobs_root=tmp_path)
    assert proc.wait(timeout=6) == code
    assert not second.is_running(job.name)
    assert (second.load_summary(job) is not None) == (code == 0)


def test_already_exported_web_video_is_preserved(tmp_path, monkeypatch):
    (tmp_path / "out.mp4").write_bytes(b"source")
    (tmp_path / "out_web.mp4").write_bytes(b"ready")
    monkeypatch.setattr(adapter, "transcode_for_web", lambda src: pytest.fail("duplicate export"))
    adapter.SubprocessPipelineRunner._export_web(tmp_path)
