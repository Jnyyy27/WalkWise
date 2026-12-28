import { useLoad } from '../data.js'
import { clock, number, signed, weekdayDay } from '../format.js'
import FilterBar, { rangeOf } from './FilterBar.jsx'
import { Nothing } from './InsightsPage.jsx'

export default function RecordsPage({ filter, setFilter, site, setSite, sites }) {
  const { start, end } = rangeOf(filter)
  const { data, loading, error } = useLoad(
    [`/api/records?start=${start}&end=${end}&site=${site}`],
    sites?.map((s) => s.last_event_id).join())
  const records = data?.[0]
  const place = Object.fromEntries((sites ?? []).map((s) => [s.id, s]))

  return (
    <>
      <header>
        <h1>Crossing Records</h1>
      </header>
      <FilterBar filter={filter} setFilter={setFilter}>
        <label className="field">Place
          <select value={site} onChange={(e) => setSite(e.target.value)}>
            <option value="all">Both crossings</option>
            {sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
      </FilterBar>
      {error && <p className="notice">Could not load the records. Trying again…</p>}
      {!records && !error && <p className="note" role="status">Loading…</p>}
      {records && !records.length && (
        <Nothing {...{ sites, site, filter, setFilter }} />
      )}
      {records?.length > 0 && (
        <section className={`card ${loading ? 'loading' : ''}`}>
          <p className="note">{records.length} {records.length === 1 ? 'crossing' : 'crossings'}, newest first</p>
          <div className="scroll all">
            <table className="records-table">
              <thead>
                <tr>
                  <th>Date</th><th>Place</th><th>Request</th><th>Walk started</th><th>People</th>
                  <th>Late arrivals</th><th>Slowest speed (m/s)</th>
                  <th>WalkWise (s)</th><th>Fixed (s)</th><th>Extra (s)</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.crossing_id + r.id}>
                    <td>{weekdayDay(r.ts)}</td>
                    <td>{place[r.crossing_id]?.name ?? r.crossing_id}</td>
                    <td>{r.request_at ? clock(r.request_at) : '–'}</td>
                    <td>{clock(r.walk_at)}</td>
                    <td>{r.pedestrian_count}</td>
                    <td>{r.late_arrivals ?? '–'}</td>
                    <td>{number(r.slowest_speed_mps, 2)}</td>
                    <td>{number(r.total_s)}</td>
                    <td>{number(r.baseline_total_s)}</td>
                    <td><strong>{signed(r.total_s - r.baseline_total_s)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  )
}
