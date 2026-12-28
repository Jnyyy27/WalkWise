import { useCountdown } from './data.js'
import { dayTime, isTest, modeName } from './format.js'
import Scene from './Scene.jsx'

export const STATES = {
  DONT_WALK: { label: "Don't walk", colour: 'red' },
  WALK: { label: 'Walk', colour: 'green' },
  CLEARANCE: { label: 'Finish crossing', colour: 'green flashing' },
}
export const VEHICLE = { GREEN: 'Go', AMBER: 'Prepare to stop', RED: 'Stop' }
const BOARD = { RED: 'Red', GREEN: 'Green', GREEN_FLASHING: 'Flashing green' }

function uptime(seconds) {
  if (seconds == null) return '–'
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

export function Wifi({ rssi }) {
  if (rssi == null) return '–'
  const bars = rssi >= -60 ? 3 : rssi >= -75 ? 2 : 1
  return (
    <>
      <span className="wifi" aria-hidden="true">
        {[1, 2, 3].map((n) => <i key={n} className={n <= bars ? 'on' : ''} />)}
      </span>
      {['Weak', 'Fair', 'Good'][bars - 1]} <small>{rssi} dBm</small>
    </>
  )
}

export function Person({ walking }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"
      strokeWidth="2.7" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="3.4" r="2.1" fill="currentColor" stroke="none" />
      {walking
        ? <path d="M12 8.5 11 14l-3.5 7M11 14l3.5 2.5L16 21M12 8.5 8 11v3M12 8.5l3 3 2.5.8" />
        : <path d="M12 8.6v5M10.4 9v12M13.6 9v12M7.6 14V9.6q0-1.4 1.4-1.4h6q1.4 0 1.4 1.4V14" />}
    </svg>
  )
}

export default function Live({ live }) {
  // Without a connection to the laptop, the last signal is old: do not show it as current.
  const signal = live.controller_online ? live.signal : null
  const state = signal && STATES[signal.state]
  const countdown = useCountdown(live, signal?.countdown_s)
  const walkIn = useCountdown(live, signal?.walk_in_s)
  const device = live.device_online ? live.device : null
  const stopped = signal?.state === 'DONT_WALK'
  const seconds = stopped ? walkIn : countdown

  let detail = live.signal_at ? `Last signal ${dayTime(live.signal_at)}` : 'Waiting for the laptop'
  if (stopped) detail = seconds == null ? 'Nobody is waiting to cross' : 'seconds until walk'
  else if (signal) detail = `${seconds === 1 ? 'second' : 'seconds'} left to cross`

  return (
    <section className="live" aria-label="Live status">
      <div className="stage">
        <div className="now">
          <div className="lantern">
            <div className={`signal ${state?.colour ?? ''}`}>
              <Person walking={state && !stopped} />
            </div>
            <div className="state">{state?.label ?? 'No live signal'}</div>
          </div>
          {seconds != null && (
            <div className={`hero ${stopped ? '' : 'go'}`}>{seconds}</div>
          )}
          <div className="detail">{detail}</div>
        </div>
        <div className="view">
          <Scene state={signal?.state} vehicle={signal?.vehicle} waiting={signal?.request_pending}
            clearance={signal?.clearance_s}
            walkEnds={live.receivedAt + ((signal?.countdown_s ?? 0) - live.signal_age_s) * 1000} />
          {signal && isTest(signal.mode) && <span className="badge">Simulator test</span>}
          <span className="caption">Illustration, not camera video</span>
        </div>
      </div>
      <dl className="facts">
        <div>
          <dt>Vehicles</dt>
          <dd>
            <span className="lamps" aria-hidden="true">
              {['red', 'amber', 'green'].map((lamp) => (
                <i key={lamp} className={signal?.vehicle?.toLowerCase() === lamp ? lamp : ''} />
              ))}
            </span>
            {VEHICLE[signal?.vehicle] ?? '–'}
          </dd>
        </div>
        <div><dt>Timing mode</dt><dd>{signal ? modeName(signal.mode) : '–'}</dd></div>
        <div><dt>Signal board shows</dt><dd>{BOARD[device?.signal] ?? '–'}</dd></div>
        <div><dt>Board Wi-Fi</dt><dd><Wifi rssi={device?.rssi} /></dd></div>
        <div><dt>Board running for</dt><dd>{uptime(device?.uptime_s)}</dd></div>
      </dl>
    </section>
  )
}
