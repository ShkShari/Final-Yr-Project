import { useEffect, useRef } from 'react'

/**
 * Signature tide ruler: a thin gauge on the left edge that fills as the page scrolls.
 * 0 to 45 mm; the 27 mm alert line sits at 60 % of the height. Desktop only.
 */
export default function TideRuler() {
  const fillRef = useRef<HTMLDivElement>(null)
  const markerRef = useRef<HTMLDivElement>(null)
  const labelRef = useRef<HTMLElement>(null)

  useEffect(() => {
    let ticking = false
    const update = () => {
      ticking = false
      const fill = fillRef.current
      const marker = markerRef.current
      const label = labelRef.current
      if (!fill || !marker || !label) return
      const doc = document.documentElement
      const max = doc.scrollHeight - window.innerHeight
      const p = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0
      fill.style.height = `${p * 100}%`
      marker.style.top = `${p * window.innerHeight}px`
      label.textContent = `${(p * 45).toFixed(1)} mm`
    }
    const onScroll = () => {
      if (!ticking) {
        ticking = true
        window.requestAnimationFrame(update)
      }
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', update)
    update()
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', update)
    }
  }, [])

  return (
    <aside className="ruler" aria-hidden="true">
      <div className="ruler-rail" />
      <div className="ruler-fill" ref={fillRef} />
      <div className="ruler-ticks" />
      <div className="ruler-marker" ref={markerRef}>
        <i />
        <b ref={labelRef}>0 mm</b>
      </div>
    </aside>
  )
}
