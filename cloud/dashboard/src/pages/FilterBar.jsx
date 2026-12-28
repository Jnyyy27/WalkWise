import { today } from '../format.js'
import { datesOf, isCurrent, periodName, step } from '../period.js'

const PERIODS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['custom', 'Custom']]
const CURRENT = { day: 'Today', week: 'This week', month: 'This month' }

/** First and last date (both included) of the filter. */
export const rangeOf = (filter) =>
  filter.period === 'custom' ? { start: filter.start, end: filter.end }
    : datesOf(filter.period, filter.date)

/** The dates every card, chart and row on the page belongs to. */
export default function FilterBar({ filter, setFilter, children }) {
  const { period, date } = filter
  const change = (changes) => setFilter({ ...filter, ...changes })
  const next = period !== 'custom' && step(period, date, 1)
  const picked = (event, use) => event.target.validity.valid && event.target.value && use(event.target.value)

  return (
    <div className="filters">
      <div className="segments" role="group" aria-label="Period">
        {PERIODS.map(([key, name]) => (
          <button key={key} type="button" aria-pressed={period === key}
            onClick={() => change({ period: key, ...(key === 'custom' && period !== 'custom' && rangeOf(filter)) })}>
            {name}
          </button>
        ))}
      </div>
      {period === 'custom' ? (
        <div className="stepper">
          <label className="field">From
            <input type="date" value={filter.start} min="2020-01-01"
              onChange={(e) => picked(e, (start) => change({ start, end: start > filter.end ? start : filter.end }))} />
          </label>
          <label className="field">to
            <input type="date" value={filter.end} min={filter.start}
              onChange={(e) => picked(e, (end) => change({ end }))} />
          </label>
        </div>
      ) : (
        <div className="stepper">
          <button type="button" aria-label={`Previous ${period}`}
            onClick={() => change({ date: step(period, date, -1) })}>‹</button>
          <strong aria-live="polite">{periodName(period, date)}</strong>
          <button type="button" aria-label={`Next ${period}`} disabled={!next}
            onClick={() => change({ date: next })}>›</button>
          {!isCurrent(period, date) && (
            <button type="button" onClick={() => change({ date: today() })}>{CURRENT[period]}</button>
          )}
        </div>
      )}
      {children}
    </div>
  )
}
