import { useState } from 'react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, ComposedChart, Line, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import {
  count, dayNumber, hourMinute, hourRange, hourStart, month, monthYear, number, perDay, percent,
  signed, weekdayDay, weekdayNumber,
} from './format.js'
import Heatmap, { DAYS } from './Heatmap.jsx'

const HEIGHT = 250
const MIN_CROSSINGS = 5 // fewer crossings than this are not enough to name an hour "longest"
export const INK = 'var(--text-2)'
const SERIES = 'var(--series-1)'
const CONTEXT = 'var(--context)'
const tick = { fill: INK, fontSize: 12 }
export const margin = { top: 20, right: 12, bottom: 0, left: 0 }

// How each period is divided in the "over time" chart
const BUCKETS = {
  day: { unit: 'hour', tick: hourMinute, name: (s) => hourMinute(s) },
  week: { unit: 'day', tick: weekdayNumber, name: weekdayDay, opens: 'day' },
  month: { unit: 'day', tick: dayNumber, name: weekdayDay, opens: 'day' },
  year: { unit: 'month', tick: month, name: monthYear, opens: 'month' },
}
const PREVIOUS = {
  day: 'Same day last week', week: 'Week before', month: 'Month before', year: 'Year before',
}

const highest = (rows, value) =>
  rows.reduce((best, row) => (value(row) > (best ? value(best) : 0) ? row : best), null)

/** Axis props with round numbers: steps of 1, 2 or 5 (times 10, 100 ...). */
export function roundAxis(values, whole = true) {
  const known = values.filter((v) => v != null)
  const low = Math.min(0, ...known)
  const high = Math.max(0, ...known)
  const rough = Math.max((high - low) / 5, whole ? 1 : 0.01)
  const power = 10 ** Math.floor(Math.log10(rough))
  const size = [1, 2, 5, 10].find((n) => n * power >= rough * 0.999) * power
  const first = Math.floor(low / size)
  const last = Math.max(Math.ceil(high / size), first + 1)
  const ticks = Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * size).toFixed(2)))
  return { ticks, domain: [ticks[0], ticks.at(-1)], interval: 0 }
}

/** A chart with a table of the same numbers. `finding` says what the chart shows. */
export function ChartCard({ title, finding, simulated, wide, legend, columns, rows, empty, plain, children }) {
  const [table, setTable] = useState(false)
  return (
    <figure className={`card chart ${wide ? 'wide' : ''}`}>
      <figcaption>
        <div>
          <h3>{title}{simulated && <span className="tag">Simulated</span>}</h3>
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
const hourAxis = xAxis({ dataKey: 'hour', tickFormatter: hourStart, interval: 0, ticks: [0, 4, 8, 12, 16, 20] })
export const cursor = { fill: 'var(--text-1)', fillOpacity: 0.05 }
export const bar = { maxBarSize: 24, radius: [4, 4, 0, 0], isAnimationActive: false, activeBar: { fillOpacity: 0.8 } }

function OverTime({ history, open, simulated }) {
  const { period } = history
  const bucket = BUCKETS[period]
  const length = Math.max(history.over_time.length, history.previous_over_time.length)
  const hasPrevious = history.previous_over_time.some((b) => b.crossings)
  const rows = Array.from({ length }, (_, i) => {
    const now = history.over_time[i]
    const before = history.previous_over_time[i]
    return {
      i, start: now?.start, people: now?.pedestrians, crossings: now?.crossings,
      offline: now?.camera_offline, before: hasPrevious ? before?.pedestrians : undefined,
    }
  }).filter((row) => row.start) // a month can be shorter than the one before
  const peak = highest(rows, (row) => row.people)
  const name = (row) => (period === 'day' ? hourRange(row.i) : bucket.name(row.start))
  return (
    <ChartCard title={`Pedestrians per ${bucket.unit}`} simulated={simulated} wide={period === 'day'}
      finding={peak ? `Busiest: ${name(peak)}, ${count(peak.people)} people.${
        bucket.opens ? ` Select a bar to open that ${bucket.opens}.` : ''}`
        : 'Nobody was counted.'}
      columns={[bucket.unit === 'hour' ? 'Hour' : bucket.unit === 'day' ? 'Day' : 'Month',
        'People', PREVIOUS[period], 'Crossings', 'Camera offline']}
      rows={rows.map((r) => [name(r), count(r.people), count(r.before), count(r.crossings), count(r.offline)])}
      legend={(
        <>
          <span><i className="swatch" />{{ day: 'This day', week: 'This week', month: 'This month', year: 'This year' }[period]}</span>
          {hasPrevious && <span><i className="stroke" />{PREVIOUS[period]}</span>}
        </>
      )}>
      <ComposedChart data={rows} margin={margin}
        className={bucket.opens ? 'opens' : undefined}>
        {grid}
        {xAxis({ dataKey: 'start', tickFormatter: bucket.tick, ...(period === 'week' && { interval: 0 }) })}
        {yAxis(roundAxis(rows.flatMap((r) => [r.people, r.before])))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, name(r)],
          [count(r.people), `people in ${count(r.crossings)} crossings`],
          r.before != null && [count(r.before), PREVIOUS[period].toLowerCase()],
          r.offline > 0 && [count(r.offline), 'crossings with the camera offline, people not counted'],
        ]} />} />
        <Bar dataKey="people" {...bar} fill={SERIES}
          onClick={(clicked) => bucket.opens && open(bucket.opens, clicked.payload.start)} />
        {hasPrevious && (
          <Line dataKey="before" stroke={CONTEXT} strokeWidth={2} dot={false} strokeLinecap="round"
            activeDot={{ r: 4, fill: CONTEXT, stroke: 'var(--surface)', strokeWidth: 2 }}
            isAnimationActive={false} />
        )}
      </ComposedChart>
    </ChartCard>
  )
}

function BusyTimes({ history, simulated }) {
  const cells = history.weekdays.flatMap((hours, day) =>
    hours.map((people, hour) => ({ day, hour, people })))
  const peak = highest(cells, (cell) => cell.people ?? 0)
  return (
    <ChartCard title="Busy times of the week" simulated={simulated} plain
      finding={peak ? `Busiest: ${DAYS[peak.day]} ${hourRange(peak.hour)}, ${
        history.period === 'week' ? '' : 'about '}${perDay(peak.people)} people.`
        : 'Nobody was counted.'}
      columns={['Hour', ...DAYS.map((d) => d.slice(0, 3))]}
      rows={history.typical_day.map(({ hour }) =>
        [hourRange(hour), ...history.weekdays.map((hours) => perDay(hours[hour]))])}>
      <Heatmap weekdays={history.weekdays} peak={peak} />
    </ChartCard>
  )
}

function Waiting({ history, simulated }) {
  const hours = history.typical_day
  const average = history.summary.avg_wait_s
  const longest = highest(hours.filter((h) => h.crossings >= MIN_CROSSINGS), (h) => h.avg_wait_s ?? 0)
  return (
    <ChartCard title="Waiting time by hour" simulated={simulated}
      finding={longest ? `Longest: ${hourRange(longest.hour)}, ${number(longest.avg_wait_s)} s on average.`
        : 'Average seconds from request until walk.'}
      empty={average == null && 'No waiting times recorded'}
      columns={['Hour', 'Average wait (s)', 'Crossings']}
      rows={hours.map((h) => [hourRange(h.hour), number(h.avg_wait_s), count(h.crossings)])}
      legend={<span><i className="dash" />Average {number(average)} s</span>}>
      <AreaChart data={hours} margin={margin}>
        {grid}{hourAxis}{yAxis(roundAxis(hours.map((h) => h.avg_wait_s), false))}
        <Tooltip isAnimationActive={false} cursor={{ stroke: 'var(--axis)' }} content={<Tip lines={(h) => [
          [null, hourRange(h.hour)],
          [`${number(h.avg_wait_s)} s`, 'average wait'],
          [`${number(average)} s`, 'average of all hours'],
          [count(h.crossings), 'crossings']]} />} />
        <ReferenceLine y={average} stroke={INK} strokeWidth={1.5} strokeDasharray="6 4" />
        <Area dataKey="avg_wait_s" type="linear" stroke={SERIES} strokeWidth={2} fill={SERIES}
          fillOpacity={0.1} isAnimationActive={false}
          dot={hours.filter((h) => h.avg_wait_s != null).length < 4 && { r: 4, fill: SERIES, fillOpacity: 1 }}
          activeDot={{ r: 5, fill: SERIES, stroke: 'var(--surface)', strokeWidth: 2 }} />
      </AreaChart>
    </ChartCard>
  )
}

function ExtraTime({ history, simulated }) {
  const enough = (h) => h.crossings >= MIN_CROSSINGS
  const hours = history.typical_day.map((h) => ({ ...h, fill: enough(h) ? SERIES : CONTEXT }))
  const few = hours.some((h) => h.avg_extra_s != null && !enough(h))
  const most = highest(hours.filter(enough), (h) => h.avg_extra_s ?? 0)
  return (
    <ChartCard title="Extra crossing time by hour" simulated={simulated}
      finding={most ? `Slow walkers need most help at ${hourRange(most.hour)}: ${signed(most.avg_extra_s)} s.`
        : 'Average seconds more than fixed timing.'}
      empty={history.summary.avg_extra_s == null && 'No crossings with the camera online'}
      columns={['Hour', 'WalkWise (s)', 'Fixed (s)', 'Extra (s)']}
      rows={hours.map((h) => [hourRange(h.hour), number(h.avg_total_s), number(h.avg_baseline_s), signed(h.avg_extra_s)])}
      legend={(
        <>
          <span><i className="swatch" />Average extra seconds</span>
          {few && <span><i className="swatch context" />Under {MIN_CROSSINGS} crossings</span>}
        </>
      )}>
      <BarChart data={hours} margin={margin}>
        {grid}{hourAxis}{yAxis(roundAxis(hours.map((h) => h.avg_extra_s), false))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(h) => [
          [null, hourRange(h.hour)],
          [`${signed(h.avg_extra_s)} s`, 'compared with fixed timing'],
          [`${number(h.avg_total_s)} s`, 'WalkWise'],
          [`${number(h.avg_baseline_s)} s`, 'fixed timing'],
          [count(h.crossings), h.crossings === 1 ? 'crossing' : 'crossings']]} />} />
        <ReferenceLine y={0} stroke="var(--axis)" />
        <Bar dataKey="avg_extra_s" {...bar} />
      </BarChart>
    </ChartCard>
  )
}

function Speeds({ history, simulated }) {
  const found = new Map(history.speeds.map((s) => [s.step, s]))
  const steps = [...found.keys()]
  const rows = []
  for (let i = Math.min(...steps); i <= Math.max(...steps); i++) {
    const { crossings = 0, longer = 0 } = found.get(i) ?? {}
    rows.push({ speed: (i / 10).toFixed(1), longer, enough: crossings - longer })
  }
  const name = (r) => (r.speed === '2.0' ? '2.0 m/s or faster'
    : `${r.speed}–${(Number(r.speed) + 0.1).toFixed(1)} m/s`)
  return (
    <ChartCard title="Slowest walker at each crossing" simulated={simulated}
      finding={`${percent(history.summary.longer_share)} of crossings needed more time than fixed timing gives.`}
      empty={!steps.length && 'No walking speeds measured'}
      columns={['Slowest walker', 'Fixed too short', 'Fixed enough']}
      rows={rows.map((r) => [name(r), count(r.longer), count(r.enough)])}
      legend={(
        <>
          <span><i className="swatch" />Fixed timing too short</span>
          <span><i className="swatch context" />Fixed timing enough</span>
        </>
      )}>
      <BarChart data={rows} margin={margin} barCategoryGap={2}>
        {grid}{xAxis({ dataKey: 'speed' })}{yAxis(roundAxis(rows.map((r) => r.longer + r.enough)))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, name(r)],
          [count(r.longer), 'crossings, fixed timing too short'],
          [count(r.enough), 'crossings, fixed timing enough']]} />} />
        <Bar dataKey="longer" stackId="speed" {...bar} fill={SERIES} />
        <Bar dataKey="enough" stackId="speed" {...bar} fill={CONTEXT} />
      </BarChart>
    </ChartCard>
  )
}

export default function Charts({ history, open }) {
  const props = { history, simulated: history.data === 'demo' }
  return (
    <>
      <div className="charts two">
        <OverTime {...props} open={open} />
        {history.period !== 'day' && <BusyTimes {...props} />}
      </div>
      <div className="charts three">
        <Waiting {...props} />
        <ExtraTime {...props} />
        <Speeds {...props} />
      </div>
    </>
  )
}
