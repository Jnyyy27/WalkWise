import { useState } from 'react'
import { hourRange, hourStart, perDay } from './format.js'

export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const STEPS = 6

/** Weekday by hour. The darker the cell (lighter in dark mode), the more people. */
export default function Heatmap({ weekdays, peak, unit = 'people per hour' }) {
  const [shown, setShown] = useState(null) // the cell under the mouse
  const max = Math.max(1, peak?.people ?? 0)
  const level = (people) => (people ? Math.max(1, Math.ceil((people / max) * STEPS)) : 0)

  return (
    <div className="heat" onMouseLeave={() => setShown(null)}>
      <div className="cells" role="img"
        aria-label="People per hour for each weekday. The Table button shows the numbers.">
        {weekdays.map((hours, day) => (
          <div className="row" key={DAYS[day]}>
            <span className="name">{DAYS[day].slice(0, 3)}</span>
            {hours.map((people, hour) => (
              <i key={hour} onMouseEnter={() => setShown({ day, hour, people })}
                className={`${people == null ? 'none' : `h${level(people)}`}${
                  peak?.day === day && peak.hour === hour ? ' peak' : ''}`} />
            ))}
          </div>
        ))}
        <div className="row hours">
          <span className="name" />
          {weekdays[0].map((_, hour) => <span key={hour} className={hour % 6 ? 'minor' : undefined}>{hour % 3 ? '' : hourStart(hour)}</span>)}
        </div>
        {shown && (
          <div className="tip" style={{
            top: `calc(${shown.day} * (100% - 24px) / 7)`,
            ...(shown.hour < 12 ? { left: `calc(44px + ${shown.hour + 1.4} * (100% - 44px) / 24)` }
              : { right: `calc(${24.4 - shown.hour} * (100% - 44px) / 24)` }),
          }}>
            <div>
              {shown.people == null ? 'No records' : <><strong>{perDay(shown.people)}</strong> people</>}
            </div>
            <div>{DAYS[shown.day]}, {hourRange(shown.hour)}</div>
          </div>
        )}
      </div>
      <div className="scale">
        <span>0</span>
        {Array.from({ length: STEPS }, (_, i) => <i key={i} className={`h${i + 1}`} />)}
        <span>{perDay(max)} {unit}</span>
        {peak && <span className="peakkey"><i className="peak" />Busiest hour</span>}
      </div>
    </div>
  )
}
