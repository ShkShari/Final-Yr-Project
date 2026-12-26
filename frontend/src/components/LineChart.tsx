type Props = {
  labels: string[]
  data: number[]
  height?: number
  unit?: string
  area?: boolean
}

/** Small SVG line chart. Hover or focus a point to read its value. */
export default function LineChart({ labels, data, height = 220, unit = 'mm', area = true }: Props) {
  const W = 640
  const H = height
  const padL = 38
  const padR = 14
  const padT = 14
  const padB = 26
  const max = Math.max(...data) * 1.15 || 1
  const innerW = W - padL - padR
  const innerH = H - padT - padB
  const x = (i: number) => padL + (labels.length <= 1 ? innerW / 2 : (i / (labels.length - 1)) * innerW)
  const y = (v: number) => padT + innerH - (v / max) * innerH

  const line = data.map((v, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const areaPath = `${line} L${x(data.length - 1).toFixed(1)},${padT + innerH} L${x(0).toFixed(1)},${padT + innerH} Z`

  const ticks = [0, 0.5, 1].map((t) => Math.round(max * t * 0.87))
  const shown = [...new Set(ticks)]

  return (
    <svg className="linechart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Line chart in ${unit}`} preserveAspectRatio="none">
      {shown.map((t) => (
        <g key={t}>
          <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="var(--line)" strokeWidth="1" />
          <text x={padL - 8} y={y(t) + 4} textAnchor="end" className="chart-tick">
            {t}
          </text>
        </g>
      ))}
      {area && <path d={areaPath} fill="var(--aqua-fill)" />}
      <path d={line} fill="none" stroke="var(--aqua)" strokeWidth="2" strokeLinejoin="round" />
      {data.map((v, i) => (
        <g key={i} className="chart-point">
          <circle cx={x(i)} cy={y(v)} r="3" fill="var(--bg)" stroke="var(--aqua)" strokeWidth="2" />
          <title>{`${labels[i]}: ${v} ${unit}`}</title>
          <text x={x(i)} y={H - 8} textAnchor="middle" className="chart-tick">
            {labels[i]}
          </text>
        </g>
      ))}
    </svg>
  )
}
