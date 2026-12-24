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

export const number = (value, digits = 1) => (value == null ? '–' : value.toFixed(digits))
export const signed = (value) =>
  value == null ? '–' : `${value < 0 ? '−' : '+'}${Math.abs(value).toFixed(1)}`

export const isTest = (mode) => mode !== 'camera' && mode !== 'fallback'
export const modeName = (mode) =>
  ({ camera: 'Adaptive (camera)', fallback: 'Fixed (camera offline)' })[mode] ??
  'Adaptive (simulator)'
