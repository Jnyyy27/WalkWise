import { useEffect, useState } from 'react'
import Charts from './Charts.jsx'
import { useHistory } from './data.js'
import {
  count, dayTime, hourRange, isoDate, isTest, number, perDay, percent, signed, today,
} from './format.js'
import {
  comparedWith, isCurrent, periodName, PERIODS, readAddress, step, writeAddress,
} from './period.js'

const DATA = [['real', 'Real crossings'], ['test', 'Real + test crossings'], ['demo', 'Demo (simulated)']]
const CURRENT = { day: 'Today', week: 'This week', month: 'This month', year: 'This year' }

const NOTABLE = 5 // %: smaller changes are normal and stay uncoloured

/** Change since the previous period. `lessIsBetter` colours it; most changes are neutral. */
function Change({ now, before, lessIsBetter, points }) {
  if (now == null || before == null || (!points && !before)) return null
  const change = points ? now - before : now / before - 1
  const size = Math.round(Math.abs(change) * 100)
  const unit = points ? (size === 1 ? ' point' : ' points') : '%'
  const colour = size >= NOTABLE && lessIsBetter ? (change < 0 ? 'better' : 'worse') : ''
  return (
    <span className={`change ${colour}`}>
      {size ? `${change > 0 ? '▲' : '▼'} ${size}${unit}` : 'No change'}
    </span>
  )
}

function Tile({ label, value, unit, change, note }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="figure">{value}{value !== '–' && unit && <small> {unit}</small>}</div>
      {change}
      <div className="note">{note}</div>
    </div>
  )
}

function Tiles({ history }) {
  const { summary: s, previous, period } = history
  const p = previous.crossings ? previous : {} // nothing to compare with
  const peak = s.peak_hour
  const samePeak = p.peak_hour && peak?.hour === p.peak_hour.hour
  const offline = (x) => (x.crossings ? x.camera_offline / x.crossings : null)
  return (
    <div className="card tiles">
      <Tile label="Peak hour" value={peak ? hourRange(peak.hour) : '–'}
        change={peak && p.peak_hour && (
          <span className="change">{samePeak ? 'Same as before' : `Was ${hourRange(p.peak_hour.hour)}`}</span>
        )}
        note={peak && `${perDay(peak.people_per_day)} people${period === 'day' ? '' : ' on an average day'}`} />
      <Tile label="Pedestrians" value={count(s.pedestrians)}
        change={<Change now={s.pedestrians} before={p.pedestrians} />}
        note={`${number(s.avg_pedestrians)} per crossing`} />
      <Tile label="Crossings" value={count(s.crossings)}
        change={<Change now={s.crossings} before={p.crossings} />}
        note={s.nobody_counted ? `${count(s.nobody_counted)} with nobody counted`
          : `${count(s.late_arrivals)} late ${s.late_arrivals === 1 ? 'arrival' : 'arrivals'} included`} />
      <Tile label="Waiting time" value={number(s.avg_wait_s)} unit="s"
        change={<Change now={s.avg_wait_s} before={p.avg_wait_s} lessIsBetter />}
        note="average until walk" />
      <Tile label="Extra time given" value={signed(s.avg_extra_s)} unit="s"
        change={p.avg_extra_s != null && <span className="change">Was {signed(p.avg_extra_s)} s</span>}
        note="average, against fixed timing" />
      <Tile label="Camera offline" value={percent(offline(s))}
        change={<Change now={offline(s)} before={offline(p)} lessIsBetter points />}
        note="of crossings on fixed timing" />
    </div>
  )
}

function EventTable({ history }) {
  const { events, summary } = history
  const all = events.length === summary.crossings
  return (
    <section className="card">
      <h3>Crossing records{history.data === 'demo' && <span className="tag">Simulated</span>}</h3>
      {!all && <p className="note">Newest {events.length} of {count(summary.crossings)}</p>}
      <div className="scroll records">
        <table>
          <thead>
            <tr>
              <th>Time</th><th>People</th><th>Slowest (m/s)</th><th>Waited (s)</th>
              <th>WalkWise (s)</th><th>Fixed (s)</th><th>Difference (s)</th>
              <th>Added for late arrivals (s)</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td>
                  {dayTime(e.ts)}
                  {isTest(e.mode) && <span className="tag">Test</span>}
                  {e.mode === 'fallback' ? <span className="tag">Camera offline</span>
                    : !e.pedestrian_count && <span className="tag">Nobody counted</span>}
                </td>
                <td>{e.pedestrian_count}</td>
                <td>{number(e.slowest_speed_mps, 2)}{!e.slowest_measured && ' (assumed)'}</td>
                <td>{number(e.wait_s)}</td>
                <td>{number(e.total_s)}</td>
                <td>{number(e.baseline_total_s)}</td>
                <td>{signed(e.total_s - e.baseline_total_s)}</td>
                <td>{number(e.extended_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default function History({ lastEventId, testRunning }) {
  const [view, setView] = useState(readAddress)
  const change = (changes) => setView((old) => ({ ...old, ...changes }))
  useEffect(() => writeAddress(view), [view])
  const { history, loading, error } = useHistory(view, lastEventId)

  const { period, data } = view
  const date = view.date ?? today()
  const current = isCurrent(period, date)
  const next = step(period, date, 1)

  return (
    <section aria-label="Insights">
      <div className="filters">
        <h2>Insights</h2>
        <div className="segments" role="group" aria-label="Period">
          {PERIODS.map(([key, name]) => (
            <button key={key} type="button" aria-pressed={period === key}
              onClick={() => change({ period: key })}>{name}</button>
          ))}
        </div>
        <div className="stepper">
          <button type="button" aria-label={`Previous ${period}`}
            onClick={() => change({ date: step(period, date, -1) })}>‹</button>
          <strong aria-live="polite">{periodName(period, date)}</strong>
          <button type="button" aria-label={`Next ${period}`} disabled={!next}
            onClick={() => change({ date: next })}>›</button>
          {!current && (
            <button type="button" onClick={() => change({ date: null })}>{CURRENT[period]}</button>
          )}
        </div>
        <label className="field">Go to date
          <input type="date" value={date} min="2020-01-01" max={today()}
            onChange={(e) => e.target.validity.valid && e.target.value && change({ date: e.target.value })} />
        </label>
        <label className="field">Data
          <select value={data} onChange={(e) => change({ data: e.target.value })}>
            {DATA.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          </select>
        </label>
      </div>

      {data === 'demo' && (
        <p className="notice"><strong>Demo data.</strong> These crossings are simulated, not measured
          at Crossing 1. The live view above is not part of the demo.</p>
      )}
      {data === 'test' && <p className="notice">Numbers include test crossings from the simulator.</p>}
      {data === 'real' && testRunning && (
        <p className="notice">The simulator is running. Its crossings are hidden; choose
          “Real + test crossings” to see them.</p>
      )}
      {error && <p className="notice">Could not load the numbers. Trying again…</p>}
      {!error && loading && <p className="note" role="status">Loading…</p>}

      {history && (
        <div className={loading ? 'loading' : undefined}>
          {history.summary.crossings === 0 ? (
            <div className="card nothing">
              <h3>No crossings recorded in this {history.period}</h3>
              <p>New crossings appear here by themselves.</p>
              <div>
                {history.period !== 'year' && (
                  <button type="button" onClick={() => change({ period: 'year' })}>Show the whole year</button>
                )}
                {data !== 'demo' && (
                  <button type="button" onClick={() => change({ data: 'demo' })}>Show demo data</button>
                )}
              </div>
            </div>
          ) : (
            <>
              {history.previous.crossings > 0 && (
                <p className="note compared">Changes are compared with {comparedWith(history)}.</p>
              )}
              <Tiles history={history} />
              <Charts history={history}
                open={(to, start) => change({ period: to, date: isoDate(start) })} />
              <EventTable history={history} />
            </>
          )}
        </div>
      )}
    </section>
  )
}
