import { useState } from 'react'
import Charts from './Charts.jsx'
import { useHistory } from './data.js'
import { dayTime, isTest, number, signed } from './format.js'

const PERIODS = [['today', 'Today'], ['7d', 'Last 7 days'], ['30d', 'Last 30 days']]

function Tile({ label, value, unit, note }) {
  return (
    <div className="card tile">
      <div className="label">{label}</div>
      <div className="figure">{value}{value !== '–' && unit && <small> {unit}</small>}</div>
      <div className="note">{note}</div>
    </div>
  )
}

function Tiles({ s }) {
  return (
    <div className="tiles">
      <Tile label="Crossings" value={s.crossings} note={`${s.pedestrians} pedestrians in total`} />
      <Tile label="Extra time given" value={signed(s.avg_extra_s)} unit="s"
        note="average, compared with fixed timing" />
      <Tile label="Slowest walker" value={number(s.slowest_speed_mps, 2)} unit="m/s"
        note="lowest measured speed" />
      <Tile label="Waiting time" value={number(s.avg_wait_s)} unit="s"
        note="average, request to walk" />
      <Tile label="Group size" value={number(s.avg_pedestrians)} unit="people"
        note={`average; ${s.late_arrivals} arrived late`} />
    </div>
  )
}

function EventTable({ events }) {
  return (
    <section className="card">
      <h3>Crossing records</h3>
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
            {[...events].reverse().map((e) => (
              <tr key={e.id}>
                <td>
                  {dayTime(e.ts)}
                  {isTest(e.mode) && <span className="tag">Test</span>}
                  {e.mode === 'fallback' && <span className="tag">Camera offline</span>}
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
        {events.length === 0 && <div className="empty">No crossings in this period</div>}
      </div>
    </section>
  )
}

export default function History({ lastEventId }) {
  const [period, setPeriod] = useState('today')
  const [includeTest, setIncludeTest] = useState(false)
  const { history, loading, error } = useHistory(period, includeTest, lastEventId)

  return (
    <section aria-label="History">
      <div className="filters">
        <h2>History</h2>
        <div className="segments" role="group" aria-label="Period">
          {PERIODS.map(([key, name]) => (
            <button key={key} type="button" aria-pressed={period === key}
              onClick={() => setPeriod(key)}>{name}</button>
          ))}
        </div>
        <label>
          <input type="checkbox" checked={includeTest}
            onChange={(e) => setIncludeTest(e.target.checked)} />
          Include test data
        </label>
        {includeTest && <span className="tag">Numbers below include simulated crossings</span>}
        {error && <span className="tag">Could not load history. Trying again…</span>}
      </div>
      {history && (
        <div className={loading ? 'loading' : undefined}>
          <Tiles s={history.summary} />
          <Charts history={history} />
          <EventTable events={history.events} />
        </div>
      )}
    </section>
  )
}
