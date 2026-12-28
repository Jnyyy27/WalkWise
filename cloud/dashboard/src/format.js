const TIME_ZONE = 'Asia/Kuala_Lumpur'
const formatter = (options) => {
  const f = new Intl.DateTimeFormat('en-GB', { timeZone: TIME_ZONE, ...options })
  return (seconds) => f.format(new Date(seconds * 1000))
}
const time = { hour: '2-digit', minute: '2-digit' }
const day = { day: 'numeric', month: 'short' }

export const clock = formatter({ ...time, second: '2-digit' })
export const hourMinute = formatter(time)
export const dayMonth = formatter(day)
export const dayTime = formatter({ ...day, ...time })

export const weekdayDay = formatter({ weekday: 'short', day: 'numeric', month: 'short' })
export const weekdayNumber = formatter({ weekday: 'short', day: 'numeric' })
export const dayNumber = formatter({ day: 'numeric' })
export const month = formatter({ month: 'short' })
export const monthYear = formatter({ month: 'long', year: 'numeric' })

/** 'YYYY-MM-DD' in Malaysia. */
export const isoDate = (seconds) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE }).format(new Date(seconds * 1000))
export const today = () => isoDate(Date.now() / 1000)

const hh = (hour) => String(hour % 24).padStart(2, '0')
export const hourRange = (hour) => `${hh(hour)}:00–${hh(hour + 1)}:00`
export const hourStart = (hour) => `${hh(hour)}:00`

export const count = (value) => (value == null ? '–' : Math.round(value).toLocaleString('en-GB'))
/** People per day: small averages need a decimal. */
export const perDay = (value) => (value != null && value < 10 && value % 1 ? number(value) : count(value))
export const percent = (share) => {
  if (share == null) return '–'
  return share > 0 && share < 0.01 ? 'under 1%' : `${Math.round(share * 100)}%`
}
export const number = (value, digits = 1) => (value == null ? '–' : value.toFixed(digits))
export const signed = (value) =>
  value == null ? '–' : `${value <= -0.05 ? '−' : '+'}${Math.abs(value).toFixed(1)}`

export const isTest = (mode) => mode !== 'camera' && mode !== 'fallback'
export const modeName = (mode) =>
  ({ camera: 'Adaptive (camera)', fallback: 'Fixed (camera offline)' })[mode] ??
  'Adaptive (simulator)'
