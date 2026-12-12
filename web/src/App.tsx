/**
 * App — composition root của frontend: lắp hook + component, giữ state dùng chung.
 *
 * Chức năng: kiểm tra backend, upload video, giữ bbox đang chọn, nối kết quả poll vào UI.
 * Input  : thao tác người dùng (chọn file, kéo chuột, bấm nút).
 * Output : giao diện 3 bước.
 * Lưu ý  : KHÔNG gọi fetch ở đây (đi qua api.ts), KHÔNG tự đặt interval (đi qua useJobPolling).
 *          Muốn đổi backend/API chỉ sửa api.ts; muốn đổi nhịp poll chỉ sửa hook.
 */

import { useEffect, useState } from 'react'
import { createJob, health, previewUrl, selectObject, type BBox, type UploadOptions } from './api'
import { FrameStrip } from './components/FrameStrip'
import { FrameTimeline } from './components/FrameTimeline'
import { LivePanel } from './components/LivePanel'
import { ResultPanel } from './components/ResultPanel'
import { SelectionCanvas } from './components/SelectionCanvas'
import { UploadForm } from './components/UploadForm'
import { useJobPolling } from './hooks/useJobPolling'

function HealthBadge(): JSX.Element {
  const [online, setOnline] = useState<boolean | null>(null)

  useEffect(() => {
    let cancelled = false
    void health().then((ok) => {
      if (!cancelled) setOnline(ok)
    })
    return () => {
      cancelled = true
    }
  }, [])

  const text =
    online === null
      ? 'Đang kiểm tra backend…'
      : online
        ? 'Backend sẵn sàng'
        : 'Không kết nối được backend — chạy ./run api'
  const cls = online === null ? 'pill' : online ? 'pill ok' : 'pill bad'
  return <p className={cls}>{text}</p>
}

export default function App(): JSX.Element {
  const [jobId, setJobId] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const [box, setBox] = useState<BBox | null>(null)
  // 12-12: frame đang xem khi TUA để tìm vật. Reset về 0 mỗi lần upload.
  const [frame, setFrame] = useState(0)
  const [error, setError] = useState<string | null>(null)

  const { job, error: pollError, refresh } = useJobPolling(jobId)

  useEffect(() => {
    if (pollError) setError(pollError)
  }, [pollError])

  const onUpload = async (file: File, opts: UploadOptions): Promise<void> => {
    setError(null)
    setBox(null)
    setFrame(0)
    setJobId(null)
    setUploading(true)
    try {
      setJobId(await createJob(file, opts))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setUploading(false)
    }
  }

  const onStart = async (): Promise<void> => {
    if (!jobId || !box) return
    setError(null)
    try {
      // 12-12: gửi KÈM frame đang xem. Không có nó, ô vẽ ở frame N bị áp lên frame 0
      // (đo: `data/test-binh.mp4` frame 0 không có chai, chai vào khung ~frame 200).
      await selectObject(jobId, box, frame)
      await refresh()          // cập nhật ngay, không chờ nhịp poll kế tiếp
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const busy = job?.state === 'running' || job?.state === 'queued'
  const done = job?.state === 'done'

  return (
    <>
      <div className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="mark">◉</span>
            Camera AI
            <span className="ver">SAM 2 · live</span>
          </div>
          <span className="spacer" />
          <HealthBadge />
        </div>
      </div>

      <main className="page">
        <section className="hero">
          <h1>Camera AI — bám bắt đối tượng thời gian thực</h1>
          <p className="sub">
            SAM 2 + Motion Memory: chọn vật thể bằng chuột, hệ thống phân đoạn — bám theo — vẽ quỹ
            đạo trên luồng camera, và ghi lại số liệu đo thật (FPS phát, nhịp mask, độ trễ, số lần
            mất dấu). Số trên màn hình luôn là số ĐO, không phải số ước lượng.
          </p>
        </section>

        {error && <p className="error" role="alert">Lỗi: {error}</p>}

        <div className="layout">
          <div className="col col-live">
            <LivePanel />
          </div>

          <div className="col">
            <UploadForm onUpload={onUpload} uploading={uploading} jobId={jobId} />

            {jobId && (
              <section className="card">
                <div className="card-head">
                  <span className="step">2</span>
                  <h2>Chọn đối tượng</h2>
                </div>
                {/* 12-12 (yêu cầu người dùng: *"để tìm frame có vật"*): lưới ảnh mẫu để THẤY vật
                    ở đâu rồi bấm nhảy tới, thay vì tua mù. Đo: 16 ảnh = 239 ms / 645 KB. */}
                <FrameStrip jobId={jobId} onPick={setFrame} disabled={busy || done} />
                <SelectionCanvas src={previewUrl(jobId, frame)} value={box} onChange={setBox} />
                {/* 12-12 (yêu cầu người dùng): *"khi video có các thanh tương tác với video như tua
                    qua gì đó ... để tìm frame có vật"*.

                    VỊ TRÍ: thanh tua đặt SAU canvas, không phải trước. Không phải thẩm mỹ — đây là
                    bug E2E bắt được: đặt TRƯỚC làm ô chọn ra 24×24 thay vì 48×48 (đúng một nửa).
                    Nguyên nhân: thêm một hàng nút phía trên đẩy canvas xuống đáy khung nhìn ⇒ trình
                    duyệt hiện SCROLLBAR dọc ⇒ trang hẹp lại ~15px ⇒ `canvas { width: 100% }` co lại
                    GIỮA LÚC ĐANG KÉO CHUỘT (rect đọc lúc mouseDown khác lúc mouseUp). Đặt sau canvas
                    thì chiều cao khối không đổi trước khi canvas được vẽ ⇒ không có scrollbar mới.

                    ⚠ Cũng KHÔNG đặt `key` trên `SelectionCanvas`: bản đầu tôi đặt `key` "để buộc
                    dựng lại khi ảnh khác cỡ" — remount giữa lúc kéo làm mất mốc `mouseDown`, cũng ra
                    24×24. Canvas tự nạp lại ảnh trong `useEffect` (theo dõi `src`). */}
                <FrameTimeline
                  info={job?.video ?? null}
                  frame={frame}
                  onFrame={setFrame}
                  disabled={busy || done}
                />
                <button type="button" onClick={() => void onStart()} disabled={!box || busy || done}>
                  Bắt đầu bám
                </button>
              </section>
            )}

            {jobId && job && <ResultPanel jobId={jobId} job={job} />}
          </div>
        </div>
      </main>
    </>
  )
}
