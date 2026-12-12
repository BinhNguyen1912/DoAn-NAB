import { useEffect, useRef, useState } from 'react'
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
      ? 'Đang kết nối…'
      : online
        ? 'Đã kết nối'
        : 'Chưa kết nối máy chủ'
  const cls = online === null ? 'pill' : online ? 'pill ok' : 'pill bad'
  return <p className={cls}>{text}</p>
}

const resultId = new URLSearchParams(window.location.search).get('result')
const initialJob = resultId && /^\d{8}-\d{6}-[a-f\d]{6}$/.test(resultId) ? resultId : null

export default function App(): JSX.Element {
  const [tab, setTab] = useState<'camera' | 'upload'>(initialJob ? 'upload' : 'camera')
  const submitted = useRef(false)
  const [starting, setStarting] = useState(false)
  const [jobId, setJobId] = useState<string | null>(initialJob)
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
    submitted.current = false
    setStarting(false)
    setJobId(null)
    setUploading(true)
    try {
      const id = await createJob(file, opts)
      const url = new URL(window.location.href)
      url.searchParams.set('result', id)
      window.history.replaceState(null, '', url)
      setJobId(id)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setUploading(false)
    }
  }

  const canSelect = job?.job_id === jobId && job?.state === 'uploaded' && !starting
  const onStart = async (selected: BBox): Promise<void> => {
    if (!jobId || !canSelect || submitted.current) return
    submitted.current = true
    setStarting(true)
    setError(null)
    try {
      await selectObject(jobId, selected, frame)
    } catch (err) {
      submitted.current = false
      setStarting(false)
      setError((err as Error).message)
    }
    await refresh()
  }

  return (
    <>
      <div className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="mark" aria-hidden="true" />
            <h1>Camera AI</h1>
          </div>
          <span className="spacer" />
          <HealthBadge />
        </div>
      </div>

      <main className="page">
        <div className="workspace-tabs" role="tablist" aria-label="Nguồn video">
          {(['camera', 'upload'] as const).map((id) => (
            <button key={id} role="tab" id={'tab-' + id} aria-controls={'panel-' + id}
              aria-selected={tab === id} tabIndex={tab === id ? 0 : -1}
              onClick={() => setTab(id)} onKeyDown={(event) => {
                const other = id === 'camera' ? 'upload' : 'camera'
                const next = { ArrowLeft: other, ArrowRight: other, Home: 'camera', End: 'upload' } as const
                if (!Object.prototype.hasOwnProperty.call(next, event.key)) return
                event.preventDefault()
                const target = next[event.key as keyof typeof next]
                setTab(target)
                document.getElementById('tab-' + target)?.focus()
              }}>
              {id === 'camera' ? 'Camera trực tiếp' : 'Tải video'}
            </button>
          ))}
        </div>
        <div id="panel-camera" role="tabpanel" aria-labelledby="tab-camera" hidden={tab !== 'camera'}>
          <LivePanel />
        </div>
        <div id="panel-upload" role="tabpanel" aria-labelledby="tab-upload" hidden={tab !== 'upload'}>
          {error && <p className="error" role="alert">{error}</p>}
          {job?.state === 'done' && job.job_id === jobId && jobId && <ResultPanel jobId={jobId} job={job} />}
          <UploadForm onUpload={onUpload} uploading={uploading || (starting && job?.state === 'uploaded')} jobId={jobId} />
          {jobId && job?.state !== 'done' && (
            <section className="card editor">
              <h2>Chọn đối tượng</h2>
              <p className="hint">Tua đến lúc vật xuất hiện. Kéo một ô quanh vật rồi thả tay.</p>
              <SelectionCanvas key={jobId + '/' + frame} src={previewUrl(jobId, frame)} originalSize={job?.video}
                value={box} onChange={setBox} disabled={!canSelect} onBoxCommitted={onStart} />
              <FrameTimeline info={job?.video ?? null} frame={frame} onFrame={setFrame} disabled={!canSelect} />
              <FrameStrip jobId={jobId} onPick={setFrame} disabled={!canSelect} />
              {starting && job?.state === 'uploaded' && <p role="status">Đang gửi vùng đã chọn…</p>}
            </section>
          )}
          {jobId && job?.job_id === jobId && job.state !== 'done' && <ResultPanel jobId={jobId} job={job} />}
        </div>
      </main>
    </>
  )
}
