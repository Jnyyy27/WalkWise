import { useState } from 'react'
import { CartesianGrid, ResponsiveContainer, XAxis, YAxis } from 'recharts'

const HEIGHT = 250
export const INK = 'var(--text-2)'
const tick = { fill: INK, fontSize: 12 }
export const margin = { top: 20, right: 12, bottom: 0, left: 0 }

/** Axis props with round numbers: steps of 1, 2 or 5 (times 10, 100 ...). */
export function roundAxis(values) {
  const known = values.filter((v) => v != null)
  const low = Math.min(0, ...known)
  const high = Math.max(0, ...known)
  const rough = Math.max((high - low) / 5, 1)
  const power = 10 ** Math.floor(Math.log10(rough))
  const size = [1, 2, 5, 10].find((n) => n * power >= rough * 0.999) * power
  const first = Math.floor(low / size)
  const last = Math.max(Math.ceil(high / size), first + 1)
  const ticks = Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * size).toFixed(2)))
  return { ticks, domain: [ticks[0], ticks.at(-1)], interval: 0 }
}

/** A chart with a table of the same numbers. `finding` says what the chart shows. */
export function ChartCard({ title, finding, wide, legend, columns, rows, empty, plain, children }) {
  const [table, setTable] = useState(false)
  return (
    <figure className={`card chart ${wide ? 'wide' : ''}`}>
      <figcaption>
        <div>
          <h3>{title}</h3>
          <p>{finding}</p>
        </div>
        {!empty && (
          <button type="button" aria-pressed={table} onClick={() => setTable(!table)}
            aria-label={`${title}: show ${table ? 'chart' : 'table'}`}>
            {table ? 'Chart' : 'Table'}
          </button>
        )}
      </figcaption>
      {empty ? <div className="empty" style={{ height: HEIGHT }}>{empty}</div>
        : table ? (
          <div className="scroll" style={{ height: HEIGHT }}>
            <table>
              <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : plain ? children : (
          <>
            <ResponsiveContainer width="100%" height={HEIGHT}>{children}</ResponsiveContainer>
            {legend && <div className="legend">{legend}</div>}
          </>
        )}
    </figure>
  )
}

export function Tip({ active, payload, lines }) {
  if (!active || !payload?.length) return null
  return (
    <div className="tip">
      {lines(payload[0].payload).filter(Boolean).map(([value, label]) => (
        <div key={label}>{value != null && <strong>{value}</strong>} {label}</div>
      ))}
    </div>
  )
}

export const grid = <CartesianGrid vertical={false} stroke="var(--grid)" />
export const yAxis = (props) => (
  <YAxis tick={tick} axisLine={false} tickLine={false} width={40}
    tickFormatter={(v) => v.toLocaleString('en-GB')} {...props} />
)
export const xAxis = (props) => (
  <XAxis tick={tick} tickLine={false} axisLine={{ stroke: 'var(--axis)' }} minTickGap={12}
    {...props} />
)
export const cursor = { fill: 'var(--text-1)', fillOpacity: 0.05 }
export const bar = { maxBarSize: 24, radius: [4, 4, 0, 0], isAnimationActive: false, activeBar: { fillOpacity: 0.8 } }
