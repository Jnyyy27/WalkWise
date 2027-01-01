import {
  Bar, BarChart, ComposedChart, Line, ReferenceLine, Tooltip,
} from 'recharts'
import { bar, ChartCard, cursor, grid, INK, margin, roundAxis, Tip, xAxis, yAxis } from '../Charts.jsx'
import { useLoad } from '../data.js'
import {
  count, dayMonth, dayTime, hourMinute, hourRange, hourStart, isoDate, number, percent, signed, weekdayDay,
} from '../format.js'
import Heatmap, { DAYS } from '../Heatmap.jsx'
import FilterBar, { rangeOf } from './FilterBar.jsx'

const COLOUR = 'var(--series-1)'
const OTHER = 'var(--context)'
const DESIGN_STEP = 6 // speeds are counted in steps of 0.2 m/s; step 6 starts at 1.2 m/s
const speedName = (i) => (i === 9 ? '1.8 m/s or faster' : `${(i / 5).toFixed(1)}–${((i + 1) / 5).toFixed(1)} m/s`)
const speedTick = (i) => (i / 5).toFixed(1)
const share = (part, whole) => (whole ? part / whole : null)
const plural = (n, one, many) => `${count(n)} ${n === 1 ? one : many}`

const CARDS = [
  ['People', (s) => count(s.people), null, (s) => `${number(share(s.people, s.crossings))} per crossing`],
  ['Crossings', (s) => count(s.crossings), null,
    (s) => (s.camera_offline ? `${s.camera_offline} with the camera offline` : 'camera always online')],
  ['Peak hour', (s) => (s.peak_hour ? hourRange(s.peak_hour.hour) : '–'), null,
    (s) => (s.peak_hour ? plural(s.peak_hour.people, 'person', 'people') : 'nobody counted')],
  ['Average walking speed', (s) => number(s.avg_speed_mps, 2), 'm/s', () => null],
  ['Fixed timing too short', (s) => percent(share(s.fixed_too_short, s.measured)), null,
    (s) => `${s.fixed_too_short} of ${plural(s.measured, 'crossing', 'crossings')}`],
  ['Extra time given', (s) => signed(s.avg_extra_s), 's', () => 'average per crossing'],
]

function Cards({ summary }) {
  return (
    <div className="cards">
      {CARDS.map(([label, value, unit, note]) => (
        <div className="card kpi" key={label}>
          <div className="label">{label}</div>
          <div className="figure">{value(summary)}{unit && value(summary) !== '–' && <small> {unit}</small>}</div>
          {note(summary) && <div className="note">{note(summary)}</div>}
        </div>
      ))}
    </div>
  )
}

function PeopleOverTime({ data: { bucket, over_time: rows } }) {
  const hourly = bucket === 'hour'
  const name = (start) => (hourly ? `${hourMinute(start)}–${hourMinute(start + 3600)}` : weekdayDay(start))
  const best = rows.reduce((a, b) => (b.people > a.people ? b : a))
  return (
    <ChartCard title={`People per ${bucket}`} wide={hourly}
      finding={best.people ? `Busiest ${name(best.start)}, ${plural(best.people, 'person', 'people')}.`
        : 'Nobody was counted.'}
      columns={[hourly ? 'Hour' : 'Day', 'People']}
      rows={rows.map((r) => [name(r.start), count(r.people)])}>
      <BarChart data={rows} margin={margin}>
        {grid}{xAxis({ dataKey: 'start', tickFormatter: hourly ? hourMinute : dayMonth })}
        {yAxis(roundAxis(rows.map((r) => r.people)))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, name(r.start)], [count(r.people), 'people']]} />} />
        <Bar dataKey="people" {...bar} fill={COLOUR} />
      </BarChart>
    </ChartCard>
  )
}

function PeopleByHour({ data: { hours, summary: { peak_hour: peak } } }) {
  const rows = hours.map((people, hour) => ({ hour, people }))
  return (
    <ChartCard title="People by time of day"
      finding={peak ? `Peak ${hourRange(peak.hour)}, ${plural(peak.people, 'person', 'people')}.`
        : 'Nobody was counted.'}
      columns={['Hour', 'People']}
      rows={rows.map((r) => [hourRange(r.hour), count(r.people)])}>
      <BarChart data={rows} margin={margin}>
        {grid}{xAxis({ dataKey: 'hour', tickFormatter: hourStart, interval: 0, ticks: [0, 4, 8, 12, 16, 20] })}
        {yAxis(roundAxis(hours))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, hourRange(r.hour)], [count(r.people), 'people']]} />} />
        <Bar dataKey="people" {...bar} fill={COLOUR} />
      </BarChart>
    </ChartCard>
  )
}

function BusyTimes({ data }) {
  const weekdays = data.weekdays.map((hours) => hours ?? Array(24).fill(null))
  const peak = weekdays.flatMap((hours, day) => hours.map((people, hour) => ({ day, hour, people })))
    .reduce((a, b) => (b.people > (a?.people ?? 0) ? b : a), null)
  return (
    <ChartCard title="Busy times of the week" wide plain
      finding={peak ? `Busiest: ${DAYS[peak.day]} ${hourRange(peak.hour)}, ${plural(peak.people, 'person', 'people')}.`
        : 'Nobody was counted.'}
      columns={['Hour', ...DAYS.map((d) => d.slice(0, 3))]}
      rows={weekdays[0].map((_, hour) => [hourRange(hour), ...weekdays.map((hours) => count(hours[hour]))])}>
      <Heatmap weekdays={weekdays} peak={peak} />
    </ChartCard>
  )
}

/** Each crossing if there are few, otherwise the average of each hour or day. */
function AgainstFixed({ data }) {
  const { summary, crossings, bucket } = data
  const rows = crossings
    ? crossings.map((c, i) => ({
      i, name: dayTime(c.ts), total: c.total_s, fixed: c.baseline_total_s, speed: c.slowest_speed_mps,
    }))
    : data.over_time.filter((b) => b.avg_extra_s != null).map((b, i) => ({
      i, name: bucket === 'hour' ? hourMinute(b.start) : dayMonth(b.start),
      total: summary.avg_fixed_s + b.avg_extra_s, fixed: summary.avg_fixed_s,
    }))
  return (
    <ChartCard title="Green time: WalkWise and fixed timing"
      finding={summary.measured
        ? `Fixed timing was too short in ${summary.fixed_too_short} of ${plural(summary.measured, 'crossing', 'crossings')}.` : ''}
      empty={!rows.length && 'No crossings with the camera online'}
      columns={[crossings ? 'Crossing' : 'Average of', 'WalkWise (s)', 'Fixed (s)', 'Extra (s)']}
      rows={rows.map((r) => [r.name, number(r.total), number(r.fixed), signed(r.total - r.fixed)])}
      legend={(
        <>
          <span><i className="swatch" />WalkWise, {crossings ? 'each crossing' : `average per ${bucket}`}</span>
          <span><i className="dash" />Fixed timing ({number(summary.avg_fixed_s)} s)</span>
        </>
      )}>
      <ComposedChart data={rows} margin={margin}>
        {grid}{xAxis({ dataKey: 'i', tickFormatter: (i) => rows[i]?.name ?? '' })}
        {yAxis(roundAxis(rows.map((r) => r.total)))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, r.name],
          [`${number(r.total)} s`, 'WalkWise'],
          [`${number(r.fixed)} s`, 'fixed timing'],
          r.speed != null && [`${number(r.speed, 2)} m/s`, 'slowest walker']]} />} />
        <Bar dataKey="total" {...bar} fill={COLOUR} />
        {rows.length > 1
          ? <Line dataKey="fixed" stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4" dot={false}
              activeDot={false} isAnimationActive={false} />
          : <ReferenceLine y={rows[0]?.fixed} stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4" />}
      </ComposedChart>
    </ChartCard>
  )
}

function Speeds({ data: { speeds, summary: s } }) {
  const rows = speeds.map((people, i) => ({ i, people, fill: i < DESIGN_STEP ? COLOUR : OTHER }))
  return (
    <ChartCard title="Walking speed of each person"
      finding={s.speeds > 0 && `${percent(s.slow_walkers / s.speeds)} walk slower than fixed timing assumes.`}
      empty={!s.speeds && 'No walking speeds measured'}
      columns={['Speed', 'People']}
      rows={rows.map((r) => [speedName(r.i), count(r.people)])}
      legend={(
        <>
          <span><i className="swatch" />Slower than 1.2 m/s</span>
          <span><i className="swatch context" />1.2 m/s or faster</span>
          <span><i className="dash" />Fixed timing assumes 1.2 m/s</span>
        </>
      )}>
      <BarChart data={rows} margin={margin}>
        {grid}{xAxis({ dataKey: 'i', tickFormatter: speedTick, interval: 0 })}
        {yAxis(roundAxis(speeds))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, speedName(r.i)], [count(r.people), 'people']]} />} />
        <Bar dataKey="people" {...bar} />
        <ReferenceLine x={DESIGN_STEP} position="start" stroke={INK} strokeWidth={1.5} strokeDasharray="6 4" />
      </BarChart>
    </ChartCard>
  )
}

/** Shown instead of zeros and empty charts. `newest`: time of the newest crossing, if there is one. */
export function Nothing({ newest, filter, setFilter }) {
  return (
    <div className="card nothing">
      <h3>{newest ? 'No crossings in this period' : 'No data available'}</h3>
      <p>{newest ? `The newest crossing was on ${dayMonth(newest)}.` : 'No crossings have been recorded.'}</p>
      {newest && (
        <div>
          <button type="button" onClick={() => setFilter({ ...filter, period: 'day', date: isoDate(newest) })}>
            Show {dayMonth(newest)}
          </button>
        </div>
      )}
    </div>
  )
}

export default function InsightsPage({ filter, setFilter, live }) {
  const { start, end } = rangeOf(filter)
  const { data, loading, error } = useLoad(`/api/insights?start=${start}&end=${end}`, live?.last_event_id)
  return (
    <>
      <header>
        <h1>Analytics</h1>
      </header>
      <FilterBar filter={filter} setFilter={setFilter} />
      {error && <p className="notice">Could not load the numbers. Trying again…</p>}
      {!data && !error && <p className="note" role="status">Loading…</p>}
      {data && (
        <div className={loading ? 'loading' : undefined}>
          {data.summary.crossings ? <Results data={data} />
            : <Nothing newest={live?.today.last?.ts} filter={filter} setFilter={setFilter} />}
        </div>
      )}
    </>
  )
}

function Results({ data }) {
  const hourly = data.bucket === 'hour'
  return (
    <>
      <Cards summary={data.summary} />
      <div className="charts two">
        <PeopleOverTime data={data} />
        {!hourly && <PeopleByHour data={data} />}
        <AgainstFixed data={data} />
        <Speeds data={data} />
        {!hourly && <BusyTimes data={data} />}
      </div>
    </>
  )
}
