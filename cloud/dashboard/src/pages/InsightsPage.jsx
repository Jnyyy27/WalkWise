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

const COLOUR = { crossing1: 'var(--series-1)', crossing2: 'var(--series-2)' } // a crossing keeps its colour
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

/** One card per number. With two crossings, both values are shown; they are never added up. */
function Cards({ parts }) {
  return (
    <div className={`cards ${parts.length > 1 ? 'both' : ''}`}>
      {CARDS.map(([label, value, unit, note]) => (
        <div className="card kpi" key={label}>
          <div className="label">{label}</div>
          {parts.map(({ site, data: { summary } }) => (
            <div className="value" key={site.id}>
              {parts.length > 1 && <span className="who"><i style={{ background: COLOUR[site.id] }} />{site.name}</span>}
              <div className="figure">{value(summary)}{unit && value(summary) !== '–' && <small> {unit}</small>}</div>
              {note(summary) && <div className="note">{note(summary)}</div>}
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}

const legendOf = (parts) => parts.map(({ site }) => (
  <span key={site.id}><i className="swatch" style={{ background: COLOUR[site.id] }} />
    {site.name}</span>
))

function PeopleOverTime({ parts }) {
  const { bucket } = parts[0].data
  const hourly = bucket === 'hour'
  const rows = parts[0].data.over_time.map(({ start }, i) => ({
    start, ...Object.fromEntries(parts.map(({ site, data }) => [site.id, data.over_time[i].people])),
  }))
  const name = (start) => (hourly ? `${hourMinute(start)}–${hourMinute(start + 3600)}` : weekdayDay(start))
  const top = parts.map(({ site, data }) => ({
    site, best: data.over_time.reduce((a, b) => (b.people > a.people ? b : a)),
  })).filter(({ best }) => best.people)
  return (
    <ChartCard title={`People per ${bucket}`} wide={hourly}
      finding={top.map(({ site, best }) =>
        `${parts.length > 1 ? `${site.name} b` : 'B'}usiest ${name(best.start)}, ${plural(best.people, 'person', 'people')}.`).join(' ')
        || 'Nobody was counted.'}
      columns={[hourly ? 'Hour' : 'Day', ...parts.map(({ site }) => site.name)]}
      rows={rows.map((r) => [name(r.start), ...parts.map(({ site }) => count(r[site.id]))])}
      legend={parts.length > 1 && legendOf(parts)}>
      <BarChart data={rows} margin={margin} barGap={2}>
        {grid}{xAxis({ dataKey: 'start', tickFormatter: hourly ? hourMinute : dayMonth })}
        {yAxis(roundAxis(rows.flatMap((r) => parts.map(({ site }) => r[site.id]))))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, name(r.start)],
          ...parts.map(({ site }) => [count(r[site.id]), `people, ${site.name}`])]} />} />
        {parts.map(({ site }) => <Bar key={site.id} dataKey={site.id} {...bar} fill={COLOUR[site.id]} />)}
      </BarChart>
    </ChartCard>
  )
}

function PeopleByHour({ parts }) {
  const rows = Array.from({ length: 24 }, (_, hour) => ({
    hour, ...Object.fromEntries(parts.map(({ site, data }) => [site.id, data.hours[hour]])),
  }))
  return (
    <ChartCard title="People by time of day"
      finding={parts.map(({ site, data: { summary: { peak_hour: p } } }) => p
        && `${parts.length > 1 ? `${site.name} peak` : 'Peak'} ${hourRange(p.hour)}, ${plural(p.people, 'person', 'people')}.`)
        .filter(Boolean).join(' ') || 'Nobody was counted.'}
      columns={['Hour', ...parts.map(({ site }) => site.name)]}
      rows={rows.map((r) => [hourRange(r.hour), ...parts.map(({ site }) => count(r[site.id]))])}
      legend={parts.length > 1 && legendOf(parts)}>
      <BarChart data={rows} margin={margin} barGap={2}>
        {grid}{xAxis({ dataKey: 'hour', tickFormatter: hourStart, interval: 0, ticks: [0, 4, 8, 12, 16, 20] })}
        {yAxis(roundAxis(rows.flatMap((r) => parts.map(({ site }) => r[site.id]))))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, hourRange(r.hour)],
          ...parts.map(({ site }) => [count(r[site.id]), `people, ${site.name}`])]} />} />
        {parts.map(({ site }) => <Bar key={site.id} dataKey={site.id} {...bar} fill={COLOUR[site.id]} />)}
      </BarChart>
    </ChartCard>
  )
}

/** One per crossing: real and simulated people are never added up. */
function BusyTimes({ part: { site, data }, compare }) {
  const weekdays = data.weekdays.map((hours) => hours ?? Array(24).fill(null))
  const peak = weekdays.flatMap((hours, day) => hours.map((people, hour) => ({ day, hour, people })))
    .reduce((a, b) => (b.people > (a?.people ?? 0) ? b : a), null)
  return (
    <ChartCard title={`Busy times of the week${compare ? `, ${site.name}` : ''}`}
      wide={!compare} plain
      finding={peak ? `Busiest: ${DAYS[peak.day]} ${hourRange(peak.hour)}, ${plural(peak.people, 'person', 'people')}.`
        : 'Nobody was counted.'}
      columns={['Hour', ...DAYS.map((d) => d.slice(0, 3))]}
      rows={weekdays[0].map((_, hour) => [hourRange(hour), ...weekdays.map((hours) => count(hours[hour]))])}>
      <Heatmap weekdays={weekdays} peak={peak} unit="people" />
    </ChartCard>
  )
}

/** Each crossing if there are few, otherwise the average of each hour or day. */
function AgainstFixed({ part: { site, data } }) {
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
          <span><i className="swatch" style={{ background: COLOUR[site.id] }} />
            WalkWise, {crossings ? 'each crossing' : `average per ${bucket}`}</span>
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
        <Bar dataKey="total" {...bar} fill={COLOUR[site.id]} />
        {rows.length > 1
          ? <Line dataKey="fixed" stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4" dot={false}
              activeDot={false} isAnimationActive={false} />
          : <ReferenceLine y={rows[0]?.fixed} stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4" />}
      </ComposedChart>
    </ChartCard>
  )
}

function AverageGreen({ parts }) {
  const rows = parts.map(({ site, data: { summary: s } }) => ({
    name: site.name, total: s.avg_total_s, fixed: s.avg_fixed_s, extra: s.avg_extra_s, fill: COLOUR[site.id],
  }))
  const known = rows.filter((r) => r.total != null)
  const most = known.reduce((a, b) => (!a || b.extra > a.extra ? b : a), null)
  return (
    <ChartCard title="Average green time"
      finding={most ? `${most.name} needs the most extra time: ${signed(most.extra)} s per crossing.` : ''}
      empty={!known.length && 'No crossings with the camera online'}
      columns={['Place', 'WalkWise (s)', 'Fixed (s)', 'Extra (s)']}
      rows={rows.map((r) => [r.name, number(r.total), number(r.fixed), signed(r.extra)])}
      legend={<span><i className="dash" />Fixed timing ({number(known[0]?.fixed)} s)</span>}>
      <BarChart data={rows} margin={margin}>
        {grid}{xAxis({ dataKey: 'name' })}{yAxis(roundAxis(rows.map((r) => r.total)))}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, r.name], [`${number(r.total)} s`, 'WalkWise'], [`${number(r.fixed)} s`, 'fixed timing']]} />} />
        <Bar dataKey="total" {...bar} maxBarSize={56} />
        <ReferenceLine y={known[0]?.fixed} stroke="var(--text-1)" strokeWidth={1.5} strokeDasharray="6 4" />
      </BarChart>
    </ChartCard>
  )
}

function Speeds({ parts }) {
  const compare = parts.length > 1
  // shares, because one place can have many more people than the other
  const rows = parts[0].data.speeds.map((_, i) => ({
    i, ...Object.fromEntries(parts.map(({ site, data }) => [site.id,
      compare ? 100 * (share(data.speeds[i], data.summary.speeds) ?? 0) : data.speeds[i]])),
    ...(!compare && { fill: i < DESIGN_STEP ? COLOUR[parts[0].site.id] : OTHER }),
  }))
  const values = rows.flatMap((r) => parts.map(({ site }) => r[site.id]))
  const show = (v) => (compare ? `${Math.round(v)}%` : count(v))
  const measured = parts.some(({ data }) => data.summary.speeds)
  return (
    <ChartCard title="Walking speed of each person"
      finding={parts.map(({ site, data: { summary: s } }) =>
        s.speeds > 0 && `${compare ? `${site.name}: ` : ''}${percent(s.slow_walkers / s.speeds)} walk slower than fixed timing assumes.`)
        .filter(Boolean).join(' ')}
      empty={!measured && 'No walking speeds measured'}
      columns={['Speed', ...parts.map(({ site }) => `${site.name} (${compare ? '% of people' : 'people'})`)]}
      rows={rows.map((r) => [speedName(r.i), ...parts.map(({ site }) => show(r[site.id]))])}
      legend={(
        <>
          {compare ? legendOf(parts) : (
            <>
              <span><i className="swatch" style={{ background: COLOUR[parts[0].site.id] }} />Slower than 1.2 m/s</span>
              <span><i className="swatch context" />1.2 m/s or faster</span>
            </>
          )}
          <span><i className="dash" />Fixed timing assumes 1.2 m/s</span>
        </>
      )}>
      <BarChart data={rows} margin={margin} barGap={2}>
        {grid}{xAxis({ dataKey: 'i', tickFormatter: speedTick, interval: 0 })}
        {yAxis({ ...roundAxis(values), ...(compare && { tickFormatter: (v) => `${v}%` }) })}
        <Tooltip isAnimationActive={false} cursor={cursor} content={<Tip lines={(r) => [
          [null, speedName(r.i)],
          ...parts.map(({ site }) => [show(r[site.id]), compare ? `of people, ${site.name}` : 'people'])]} />} />
        {parts.map(({ site }) => (
          <Bar key={site.id} dataKey={site.id} {...bar} {...(compare && { fill: COLOUR[site.id] })} />
        ))}
        <ReferenceLine x={DESIGN_STEP} position="start" stroke={INK} strokeWidth={1.5} strokeDasharray="6 4" />
      </BarChart>
    </ChartCard>
  )
}

export function Nothing({ sites, site, setFilter, filter }) {
  const newest = Math.max(0, ...(sites ?? []).filter((s) => site === 'all' || s.id === site)
    .map((s) => s.today.last?.ts ?? 0))
  return (
    <div className="card nothing">
      <h3>No crossings in this period</h3>
      <p>{newest ? `The newest crossing was on ${dayMonth(newest)}.` : 'New crossings appear here by themselves.'}</p>
      {newest > 0 && (
        <div>
          <button type="button" onClick={() => setFilter({ ...filter, period: 'day', date: isoDate(newest) })}>
            Show {dayMonth(newest)}
          </button>
        </div>
      )}
    </div>
  )
}

export default function InsightsPage({ filter, setFilter, site, setSite, sites }) {
  const { start, end } = rangeOf(filter)
  const chosen = sites?.filter((s) => site === 'all' || s.id === site) ?? []
  const version = sites?.map((s) => s.last_event_id).join()
  return (
    <>
      <header>
        <h1>Analytics</h1>
      </header>
      <FilterBar filter={filter} setFilter={setFilter}>
        <div className="segments" role="group" aria-label="Place">
          {[['all', 'Compare both'], ...(sites ?? []).map((s) => [s.id, s.name])].map(([key, name]) => (
            <button key={key} type="button" aria-pressed={site === key} onClick={() => setSite(key)}>{name}</button>
          ))}
        </div>
      </FilterBar>
      {chosen.length > 0 && (
        <Results chosen={chosen} version={version} dates={`start=${start}&end=${end}`}
          nothing={<Nothing {...{ sites, site, filter, setFilter }} />} />
      )}
    </>
  )
}

function Results({ chosen, dates, version, nothing }) {
  const { data, loaded, loading, error } = useLoad(
    chosen.map((s) => `/api/insights?site=${s.id}&${dates}`), version)
  if (!data) return <p className="note" role="status">{error ? 'Could not load the numbers. Trying again…' : 'Loading…'}</p>

  // the numbers on screen belong to the crossings they were loaded for
  const ids = loaded.split(' ').map((url) => new URLSearchParams(url.split('?')[1]).get('site'))
  const names = { crossing1: 'Crossing 1', crossing2: 'Crossing 2' }
  const parts = data.map((d, i) => ({
    data: d,
    site: chosen.find((s) => s.id === ids[i]) ?? { id: ids[i], name: names[ids[i]] },
  }))
  const hourly = parts[0].data.bucket === 'hour'
  return (
    <div className={loading ? 'loading' : undefined}>
      {error && <p className="notice">Could not load the numbers. Trying again…</p>}
      {parts.every((p) => !p.data.summary.crossings) ? nothing : (
        <>
          <Cards parts={parts} />
          <div className="charts two">
            <PeopleOverTime parts={parts} />
            {!hourly && <PeopleByHour parts={parts} />}
            {parts.length > 1 ? <AverageGreen parts={parts} /> : <AgainstFixed part={parts[0]} />}
            <Speeds parts={parts} />
            {!hourly && parts.map((part) => (
              <BusyTimes key={part.site.id} part={part} compare={parts.length > 1} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
