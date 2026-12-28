import { useLive } from './data.js'
import { clock, dayTime, isTest } from './format.js'
import History from './History.jsx'
import Live from './Live.jsx'

export const ALERTS = {
  controller_offline: ['Laptop is offline', 'No new crossing decisions are being made.'],
  device_offline: ['Signal board is offline', 'The LEDs and countdown cannot be confirmed.'],
  camera_fallback: ['Camera is offline', 'Running on fixed timing until it returns.'],
}

export function Alert({ level, title, text }) {
  return (
    <div className={`alert ${level}`}>
      <span className="icon" aria-hidden="true">{{ critical: '✕', fine: '✓' }[level] ?? '!'}</span>
      <div><strong>{title}</strong> <span>{text}</span></div>
    </div>
  )
}

function Online({ name, online }) {
  return (
    <span className={`online ${online ? 'yes' : 'no'}`}>
      <i aria-hidden="true">{online ? '✓' : '✕'}</i>{name} {online ? 'online' : 'offline'}
    </span>
  )
}

/** The first dashboard, kept as it was. */
export default function Backup() {
  const { live, lost } = useLive()
  return (
    <main>
      <header>
        <div className="brand">
          <svg viewBox="0 0 40 40" aria-hidden="true">
            <rect width="40" height="40" rx="9" />
            <path d="M9 11h22M9 17h22M9 23h22M9 29h22" />
          </svg>
          <div>
            <h1>WalkWise</h1>
            <p>Smart pedestrian signal, Crossing 1</p>
          </div>
        </div>
        {live && !lost && (
          <div className="status">
            <Online name="Laptop" online={live.controller_online} />
            <Online name="Signal board" online={live.device_online} />
            <time>{clock(live.now)}</time>
          </div>
        )}
      </header>

      <div role="status" className="alerts">
        {lost && (
          <Alert level="critical" title="Dashboard is disconnected"
            text="Live values are hidden. Trying to reconnect…" />
        )}
        {!lost && live?.alerts.map(({ kind, level, since }) => (
          <Alert key={kind} level={level} title={ALERTS[kind][0]}
            text={`${ALERTS[kind][1]}${since ? ` Last seen ${dayTime(since)}.`
              : kind === 'device_offline' ? ' It has not connected yet.' : ''}`} />
        ))}
      </div>

      {live && !lost && <Live live={live} />}
      <History lastEventId={live?.last_event_id}
        testRunning={!lost && live?.controller_online && isTest(live.signal.mode)} />
    </main>
  )
}
