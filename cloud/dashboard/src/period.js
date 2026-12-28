// The chosen day, week, month or year. Dates are 'YYYY-MM-DD' in Malaysia time.
import { dayMonth, today } from './format.js'

export const PERIODS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['year', 'Year']]

const DAY_S = 86_400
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
  if (period === 'year') return `${date.slice(0, 4)}-01-01`
  return date
}

/** A date in the period before (-1) or after (+1); null if that is in the future. */
export function step(period, date, by) {
  const d = parse(firstDay(period, date))
  if (period === 'day') d.setUTCDate(d.getUTCDate() + by)
  if (period === 'week') d.setUTCDate(d.getUTCDate() + 7 * by)
  if (period === 'month') d.setUTCMonth(d.getUTCMonth() + by)
  if (period === 'year') d.setUTCFullYear(d.getUTCFullYear() + by)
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
  if (period === 'year') return date.slice(0, 4)
  const first = firstDay('week', date)
  const last = addDays(first, 6)
  const start = show(first, { day: 'numeric', ...(first.slice(0, 7) !== last.slice(0, 7) && { month: 'short' }) })
  return `${start} – ${show(last, { day: 'numeric', month: 'short', year: 'numeric' })}`
}

/** What the numbers are compared with, e.g. "14 Dec – 20 Dec". */
export function comparedWith(history) {
  const { period, previous_start: start, previous_end: end, unfinished } = history
  if (period === 'day') return `last week, ${dayMonth(start)}${unfinished ? ', up to the same time' : ''}`
  const first = dayMonth(start)
  const last = dayMonth(end - 1)
  const range = first === last ? first : `${first} – ${last}`
  const year = period === 'year' ? ` ${new Date((start + DAY_S) * 1000).getUTCFullYear()}` : ''
  return `${range}${year}`
}

/** The view is kept in the address, so a reload or a bookmark shows the same thing. */
export function readAddress() {
  const query = new URLSearchParams(window.location.search)
  const pick = (name, allowed, fallback) =>
    allowed.includes(query.get(name)) ? query.get(name) : fallback
  const date = query.get('date') ?? ''
  const valid = /^20[2-9]\d-\d\d-\d\d$/.test(date) && !Number.isNaN(parse(date).getTime())
    && date <= today()
  return {
    period: pick('period', PERIODS.map(([key]) => key), 'week'),
    data: pick('data', ['real', 'test', 'demo'], 'real'),
    date: valid ? date : null, // null = always the current period, also after midnight
  }
}

export function writeAddress(view) {
  const query = new URLSearchParams({ period: view.period, data: view.data })
  if (view.date) query.set('date', view.date)
  window.history.replaceState(null, '', `?${query}${window.location.hash}`)
}
