import { useEffect, useRef } from 'react'

/** Thin rain lines behind the hero. Stops for reduced-motion users. */
export default function RainCanvas() {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let w = 0
    let h = 0
    let raf = 0
    const drops = Array.from({ length: 90 }, () => ({
      x: Math.random(),
      y: Math.random(),
      len: 10 + Math.random() * 26,
      speed: 0.004 + Math.random() * 0.009,
      alpha: 0.08 + Math.random() * 0.22,
    }))

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      w = canvas.clientWidth
      h = canvas.clientHeight
      canvas.width = w * dpr
      canvas.height = h * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    const draw = () => {
      ctx.clearRect(0, 0, w, h)
      ctx.strokeStyle = '#3dd7e6'
      ctx.lineWidth = 1
      for (const d of drops) {
        ctx.globalAlpha = d.alpha
        ctx.beginPath()
        ctx.moveTo(d.x * w, d.y * h)
        ctx.lineTo(d.x * w - d.len * 0.18, d.y * h + d.len)
        ctx.stroke()
      }
      ctx.globalAlpha = 1
    }

    const tick = () => {
      for (const d of drops) {
        d.y += d.speed
        if (d.y > 1.05) {
          d.y = -0.05
          d.x = Math.random()
        }
      }
      draw()
      raf = requestAnimationFrame(tick)
    }

    resize()
    window.addEventListener('resize', resize)
    if (reduce) draw()
    else raf = requestAnimationFrame(tick)

    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return <canvas ref={ref} className="rain-canvas" aria-hidden="true" />
}
