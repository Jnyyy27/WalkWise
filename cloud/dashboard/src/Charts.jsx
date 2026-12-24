import { useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, LineChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { dayMonth, dayTime, hourMinute, number, signed } from './format.js'

const HEIGHT = 230
const SHOWN = 30 // newest crossings in the per-crossing charts
const INK = 'var(--text-2)'
const SERIES = 'var(--series-1)'
const tick = { fill: INK, fontSize: 12 }
const margin = { top: 20, right: 12, bottom: 0, left: 0 }

/** A chart with a table of the same numbers. */
function ChartCard({ title, subtitle, legend, columns, rows, empty, children }) {
  const [table, setTable] = useState(false)
  return (
    <figure className="card chart">
      <figcaption>
        <div>
          <h3>{title}</h3>
          <p>{subtitle}</p>
        </div>
        {!empty && (
          <button type="button" aria-pressed={table} onClick={() => setTable(!table)}>
            {table ? 'Chart' : 'Table'}
          </button>
        )}
      </figcaption>
      {empty ? <div className="empty" style={{ height: HEIGHT }}>No crossings in this period</div>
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
        ) : (
          <>
            <ResponsiveContainer width="100%" height={HEIGHT}>{children}</ResponsiveContainer>
            {legend}
          </>
        )}
    </figure>
  )
}

function Tip({ active, payload, lines }) {
  if (!active || !payload?.length) return null
  return (
    <div className="tip">
      {lines(payload[0].payload).map(([value, label]) => (
        <div key={label}><strong>{value}</strong> {label}</div>
      ))}
    </div>
  )
}

const grid = <CartesianGrid vertical={false} stroke="var(--grid)" />
const yAxis = (props) => (
  <YAxis tick={tick} axisLine={false} tickLine={false} width={36} {...props} />
)
const xAxis = (props) => (
  <XAxis tick={tick} tickLine={false} axisLine={{ stroke: 'var(--axis)' }} minTickGap={24}
    {...props} />
)
const bar = (dataKey) => (
  <Bar dataKey={dataKey} fill={SERIES} maxBarSize={32} radius={[4, 4, 0, 0]}
    activeBar={{ fillOpacity: 0.8 }} isAnimationActive={false} />
)
const cursor = { fill: 'var(--text-1)', fillOpacity: 0.05 }

export default function Charts({ history }) {
  const events = history.events.slice(-SHOWN)
  const empty = events.length === 0
  const label = history.period === 'today' ? hourMinute : dayTime
  const timeOf = new Map(events.map((e) => [e.id, label(e.ts)]))
  const crossingAxis = xAxis({ dataKey: 'id', tickFormatter: (id) => timeOf.get(id) ?? '' })
  const newest = history.summary.crossings > SHOWN ? `, newest ${SHOWN} crossings` : ''

  // The fixed time is normally the same for every crossing: one reference line. If the
  // crossing length was changed in between, it is drawn as a stepped line instead.
  const fixed = [...new Set(events.map((e) => e.baseline_total_s))]
  const oneFixed = fixed.length === 1

  const hourly = history.bucket === 'hour'
  const bucketLabel = hourly ? hourMinute : dayMonth

  // Only measured speeds: an assumed speed says nothing about the pedestrian.
  const speeds = events.filter((e) => e.slowest_measured)

  return (
    <div className="charts">
      <ChartCard title="WalkWise compared with fixed timing" empty={empty}
        subtitle={`Seconds given to pedestrians at each crossing${newest}`}
        columns={['Time', 'WalkWise (s)', 'Fixed (s)', 'Difference (s)']}
        rows={events.map((e) => [label(e.ts), number(e.total_s), number(e.baseline_total_s),
          signed(e.total_s - e.baseline_total_s)])}
        legend={(
          <div className="legend">
            <span><i className="swatch" />WalkWise</span>
            <span><i className="dash" />Fixed timing{oneFixed && ` (${number(fixed[0])} s)`}</span>
          </div>
        )}>
        <ComposedChart data={events} margin={margin}>
          {grid}{crossingAxis}{yAxis()}
          <Tooltip cursor={cursor} content={<Tip lines={(e) => [
            [`${number(e.total_s)} s`, 'WalkWise'],
            [`${number(e.baseline_total_s)} s`, 'fixed timing'],
            [`${number(e.slowest_speed_mps, 2)} m/s`, 'slowest walker'],
            [label(e.ts), '']]} />} />
          {bar('total_s')}
          {/* a pale line underneath keeps the dashes visible on the bars */}
          {oneFixed && <ReferenceLine y={fixed[0]} stroke="var(--surface)" strokeWidth={4} />}
          {oneFixed
            ? <ReferenceLine y={fixed[0]} stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4"
                ifOverflow="extendDomain" />
            : <Line dataKey="baseline_total_s" type="step" stroke="var(--text-1)" strokeWidth={1.5}
                strokeDasharray="6 4" dot={false} activeDot={false} isAnimationActive={false} />}
        </ComposedChart>
      </ChartCard>

      <ChartCard title={`Crossings per ${history.bucket}`} empty={empty}
        subtitle="Number of crossings, Malaysia time"
        columns={[hourly ? 'Hour' : 'Day', 'Crossings']}
        rows={history.counts.map((c) => [bucketLabel(c.start), c.crossings])}>
        <BarChart data={history.counts} margin={margin}>
          {grid}{xAxis({ dataKey: 'start', tickFormatter: bucketLabel })}
          {yAxis({ allowDecimals: false })}
          <Tooltip cursor={cursor} content={<Tip lines={(c) => [
            [c.crossings, c.crossings === 1 ? 'crossing' : 'crossings'],
            [bucketLabel(c.start), '']]} />} />
          {bar('crossings')}
        </BarChart>
      </ChartCard>

      <ChartCard title="Slowest walker" empty={speeds.length === 0}
        subtitle={`Walking speed of the slowest person, m/s${newest}`}
        columns={['Time', 'Slowest (m/s)']}
        rows={speeds.map((e) => [label(e.ts), number(e.slowest_speed_mps, 2)])}>
        <LineChart data={speeds} margin={margin}>
          {grid}{crossingAxis}{yAxis({ domain: [0, 'auto'] })}
          <Tooltip cursor={{ stroke: 'var(--axis)' }} content={<Tip lines={(e) => [
            [`${number(e.slowest_speed_mps, 2)} m/s`, 'slowest walker'],
            [label(e.ts), '']]} />} />
          <Line dataKey="slowest_speed_mps" stroke={SERIES} strokeWidth={2}
            strokeLinecap="round" isAnimationActive={false}
            dot={{ r: 4, fill: SERIES, stroke: 'var(--surface)', strokeWidth: 2 }}
            activeDot={{ r: 6, fill: SERIES, stroke: 'var(--surface)', strokeWidth: 2 }} />
        </LineChart>
      </ChartCard>

      <ChartCard title="Pedestrians per crossing" empty={empty}
        subtitle={`People counted for each crossing${newest}`}
        columns={['Time', 'Pedestrians']}
        rows={events.map((e) => [label(e.ts), e.pedestrian_count])}>
        <BarChart data={events} margin={margin}>
          {grid}{crossingAxis}{yAxis({ allowDecimals: false })}
          <Tooltip cursor={cursor} content={<Tip lines={(e) => [
            [e.pedestrian_count, e.pedestrian_count === 1 ? 'pedestrian' : 'pedestrians'],
            [label(e.ts), '']]} />} />
          {bar('pedestrian_count')}
        </BarChart>
      </ChartCard>
    </div>
  )
}
