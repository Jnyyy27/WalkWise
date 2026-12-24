import { useCountdown } from './data.js'
import { modeName } from './format.js'

const STATES = {
  DONT_WALK: { label: "Don't walk", colour: 'red' },
  WALK: { label: 'Walk', colour: 'green' },
  CLEARANCE: { label: 'Finish crossing', colour: 'green flashing' },
}
const VEHICLE = { GREEN: 'Go', AMBER: 'Prepare to stop', RED: 'Stop' }

function wifi(rssi) {
  if (rssi == null) return '–'
  const quality = rssi >= -60 ? 'good' : rssi >= -75 ? 'fair' : 'weak'
  return `${rssi} dBm (${quality})`
}

function uptime(seconds) {
  if (seconds == null) return '–'
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

function Person({ walking }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"
      strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="3.6" r="2" fill="currentColor" stroke="none" />
      {walking
        ? <path d="M12 8.5 11 14l-3.5 7M11 14l3.5 2.5L16 21M12 8.5 8 11v3M12 8.5l3 3 2.5.8" />
        : <path d="M12 8.5V14M10 14v7M14 14v7M10 14h4M8 9v5.5M16 9v5.5M8 9h8" />}
    </svg>
  )
}

function Vehicle({ signal }) {
  return (
    <div className="vehicle">
      <div className="lamps" aria-hidden="true">
        {['RED', 'AMBER', 'GREEN'].map((lamp) => (
          <span key={lamp} className={signal === lamp ? `lamp ${lamp.toLowerCase()}` : 'lamp'} />
        ))}
      </div>
      <div>
        <div className="label">Vehicles</div>
        <div className="value">{VEHICLE[signal] ?? 'No data'}</div>
      </div>
    </div>
  )
}

export default function Live({ live }) {
  // Without a connection to the laptop, the last signal is old: do not show it as current.
  const signal = live.controller_online ? live.signal : null
  const state = signal && STATES[signal.state]
  const countdown = useCountdown(live, signal?.countdown_s)
  const walkIn = useCountdown(live, signal?.walk_in_s)
  const device = live.device_online ? live.device : null

  let detail = 'Waiting for the laptop'
  if (signal?.state === 'DONT_WALK') {
    detail = walkIn == null ? 'Nobody waiting' : `Crossing requested, walk in ${walkIn} s`
  } else if (signal) {
    detail = `${countdown === 1 ? 'second' : 'seconds'} left`
  }

  return (
    <section className="live" aria-label="Live status">
      <div className="card pedestrian">
        <div className={`signal ${state?.colour ?? ''}`}>
          <Person walking={state && signal.state !== 'DONT_WALK'} />
        </div>
        <div>
          <div className="label">Pedestrians</div>
          <div className="state">{state?.label ?? 'No signal'}</div>
          <div className="detail">
            {countdown != null && <span className="hero">{countdown}</span>}
            {detail}
          </div>
        </div>
      </div>
      <div className="card"><Vehicle signal={signal?.vehicle} /></div>
      <dl className="card facts">
        <div><dt>Mode</dt><dd>{signal ? modeName(signal.mode) : '–'}</dd></div>
        <div><dt>Signal board shows</dt><dd>{device?.signal?.replace('_', ' ') ?? '–'}</dd></div>
        <div><dt>Board Wi-Fi</dt><dd>{wifi(device?.rssi)}</dd></div>
        <div><dt>Board running for</dt><dd>{uptime(device?.uptime_s)}</dd></div>
      </dl>
    </section>
  )
}
