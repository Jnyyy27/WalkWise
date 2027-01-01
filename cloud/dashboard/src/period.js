// The chosen day, week or month. Dates are 'YYYY-MM-DD' in Malaysia time.
import { today } from './format.js'

const parse = (date) => new Date(`${date}T00:00:00Z`)
const text = (d) => d.toISOString().slice(0, 10)
const show = (date, options) =>
  new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', ...options }).format(parse(date))

function addDays(date, days) {
  const d = parse(date)
  d.setUTCDate(d.getUTCDate() + days)
  return text(d)
}

function firstDay(period, date) {
  if (period === 'week') return addDays(date, -((parse(date).getUTCDay() + 6) % 7)) // Monday
  if (period === 'month') return `${date.slice(0, 7)}-01`
  return date
}

/** A date in the period before (-1) or after (+1); null if that is in the future. */
export function step(period, date, by) {
  const d = parse(firstDay(period, date))
  if (period === 'day') d.setUTCDate(d.getUTCDate() + by)
  if (period === 'week') d.setUTCDate(d.getUTCDate() + 7 * by)
  if (period === 'month') d.setUTCMonth(d.getUTCMonth() + by)
  return text(d) > today() ? null : text(d)
}

/** First and last date of the day, week or month that contains `date`. */
export function datesOf(period, date) {
  const first = firstDay(period, date)
  const next = parse(first)
  if (period === 'month') next.setUTCMonth(next.getUTCMonth() + 1)
  else next.setUTCDate(next.getUTCDate() + (period === 'week' ? 7 : 1))
  return { start: first, end: addDays(text(next), -1) }
}

export const isCurrent = (period, date) => firstDay(period, date) === firstDay(period, today())

export function periodName(period, date) {
  if (period === 'day') {
    return show(date, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
  }
  if (period === 'month') return show(date, { month: 'long', year: 'numeric' })
  const first = firstDay('week', date)
  const last = addDays(first, 6)
  const start = show(first, { day: 'numeric', ...(first.slice(0, 7) !== last.slice(0, 7) && { month: 'short' }) })
  return `${start} – ${show(last, { day: 'numeric', month: 'short', year: 'numeric' })}`
}
