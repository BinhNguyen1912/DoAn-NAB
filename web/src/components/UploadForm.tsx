/**
 * UploadForm — bước 1: chọn file video + tham số track, rồi gọi callback upload.
 *
 * Chức năng: quản lý state của form; KHÔNG gọi API trực tiếp (do App truyền `onUpload` vào).
 * Input  : onUpload(file, opts), uploading (cờ đang gửi), jobId (để hiện mã job).
 * Output : JSX form.
 * Lưu ý  : tách khỏi App để đổi UI không phải chạm logic upload/polling.
 */

import { useState } from 'react'
import type { UploadOptions } from '../api'

interface Props {
  onUpload: (file: File, opts: UploadOptions) => Promise<void>
  uploading: boolean
  jobId: string | null
}

const IMAGE_SIZE_OPTIONS: Array<[number, string]> = [
  [192, '192 — nhanh nhất (~10 FPS)'],
  [256, '256 — cân bằng (~6,5 FPS)'],
  [320, '320 — chi tiết vật nhỏ (chậm)'],
]

/**
 * Mặc định của đường UPLOAD — phải KHỚP cấu hình đã đo của đường demo.
 *
 * `reid: false` (12-12): đường CLI đã tắt re-ID từ 23-11 sau bảng 2×2 trên clip **có GT**
 * (`binh1` mIoU **0,4236** có re-ID vs **0,7794** không; re-ID bịa mask 5/5 frame vật đã cất), và
 * `./run demoip-reid` bị KHOÁ cứng ngày 12-12 (`exit 2`) sau khi người dùng tự chạy và báo
 * *"khi mất dấu nó nhận diện tùm lum"* — đo lại trên phiên đó: cos 0,872 + verify 0,831/0,841 đều
 * PASS mà vùng nhận được không phải vật.
 *
 * Bản trước để `reid: true` ⇒ **đường web chạy đúng cấu hình đã bị bác**, trong khi CLI đã tắt.
 * Ai muốn re-ID cho kịch bản "vật rời khung rồi vào lại" thì TICK TAY (nhãn nói rõ đánh đổi).
 */
const DEFAULT_OPTIONS: UploadOptions = { image_size: 256, reid: false, cue: 'object' }

export function UploadForm({ onUpload, uploading, jobId }: Props): JSX.Element {
  const [file, setFile] = useState<File | null>(null)
  const [opts, setOpts] = useState<UploadOptions>(DEFAULT_OPTIONS)

  const form = (
    <>
      <label className="upload-well">
        <span className="upload-icon" aria-hidden="true">↑</span>
        <strong>{file?.name || 'Chọn hoặc thả video vào đây'}</strong>
        <span>MP4 · MOV · AVI · MKV</span>
        <input
          className="file-input"
          type="file"
          accept="video/mp4,video/x-msvideo,video/quicktime,video/x-matroska"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>

      <details className="settings">
        <summary>Tuỳ chọn bám vật</summary>
        <div className="grid-opts">
          <label>
            Độ phân giải model
            <select
              value={opts.image_size ?? 256}
              onChange={(event) => setOpts({ ...opts, image_size: Number(event.target.value) })}
            >
              {IMAGE_SIZE_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline">
            <input
              type="checkbox"
              checked={opts.reid ?? false}
              onChange={(event) => setOpts({ ...opts, reid: event.target.checked })}
            />
            Bật tái nhận diện khi mất dấu
            <span className="hint" style={{ display: 'block', marginTop: 2 }}>
              Dùng khi vật rời khung hình rồi xuất hiện lại.
            </span>
          </label>

          <label>
            Giới hạn frame
            <input
              type="number"
              style={{ width: '100%' }}
              min={1}
              placeholder="tất cả"
              onChange={(event) => {
                const raw = event.target.value
                setOpts({ ...opts, max_frames: raw === '' ? undefined : Number(raw) })
              }}
            />
          </label>
        </div>
      </details>

      <button
        type="button"
        onClick={() => {
          if (file) void onUpload(file, opts)
        }}
        disabled={!file || uploading}
      >
        {uploading ? 'Đang tải lên…' : 'Tải video lên'}
      </button>
    </>
  )

  return (
    <section className="card upload-card">
      {jobId ? (
        <details className="change-video">
          <summary>Chọn video khác</summary>
          {form}
        </details>
      ) : (
        <>
          <div className="card-head"><h2>Chọn video</h2></div>
          {form}
        </>
      )}
      {jobId && <p className="hint">Mã phiên: <span className="kbd">{jobId}</span></p>}
    </section>
  )
}
