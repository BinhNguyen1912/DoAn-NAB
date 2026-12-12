import { useEffect, useRef, useState } from 'react'

export function ResultVideo({ src }: { src: string }): JSX.Element {
  const inline = useRef<HTMLVideoElement>(null)
  const screen = useRef<HTMLVideoElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const [active, setActive] = useState(false)
  const resume = useRef(false)

  useEffect(() => {
    const modal = dialog.current
    return () => { modal?.close() }
  }, [])

  function open(): void {
    const video = inline.current
    if (!video || !dialog.current) return
    resume.current = !video.paused && !video.ended
    video.pause()
    dialog.current.showModal()
    setActive(true)
  }

  function enter(): void {
    const video = inline.current
    const large = screen.current
    if (!video || !large || !dialog.current?.open) return
    large.currentTime = video.currentTime
    large.volume = video.volume
    large.muted = video.muted
    large.playbackRate = video.playbackRate
    if (resume.current) void large.play().catch(() => {})
  }

  function leave(): void {
    const video = inline.current
    const large = screen.current
    if (!video || !large) return
    const playing = !large.paused && !large.ended
    if (large.readyState >= HTMLMediaElement.HAVE_METADATA) {
      video.currentTime = large.currentTime
      video.volume = large.volume
      video.muted = large.muted
      video.playbackRate = large.playbackRate
    }
    large.pause()
    setActive(false)
    if (playing) void video.play().catch(() => {})
  }

  return (
    <div className="result-player">
      <button type="button" onClick={open} aria-haspopup="dialog">Mở chế độ rạp</button>
      <video ref={inline} controls playsInline preload="metadata" src={src} aria-label="Video kết quả" />
      <dialog ref={dialog} className="cinema" aria-label="Chế độ rạp" onClose={leave}>
        <div className="cinema-bar">
          <strong>Video kết quả</strong>
          <button type="button" autoFocus onClick={() => dialog.current?.close()}>Đóng</button>
        </div>
        {active && <video ref={screen} src={src} controls playsInline onLoadedMetadata={enter} aria-label="Video trong chế độ rạp" />}
      </dialog>
    </div>
  )
}
