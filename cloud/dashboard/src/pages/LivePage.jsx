import { useCountdown } from '../data.js'
import { clock, count, dayTime, isTest, number, signed } from '../format.js'

const PARTS = {
  controller: 'Edge Processing Unit', camera: 'Camera', device: 'Signal Board',
}

// by the light that pedestrians see
const LIGHTS = {
  RED: { label: "DON'T WALK", colour: 'red' },
  GREEN: { label: 'WALK', colour: 'green' },
  GREEN_FLASHING: { label: 'WALK', colour: 'green', detail: 'Flashing green' },
}

const VEHICLE = { GREEN: 'Go', AMBER: 'Prepare to stop', RED: 'Stop' }

const STATUS = {
  online: ['good', '✓', 'Online'], offline: ['bad', '✕', 'Offline'], no_data: ['none', '–', 'No Data'],
}

const dayClock = (at) => (at ? `${dayTime(at)}:${clock(at).slice(-2)}` : null)

function Wifi({ rssi }) {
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

function Person({ walking }) {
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

function Fact({ name, children }) {
  return <div><dt>{name}</dt><dd>{children ?? '–'}</dd></div>
}

function Condition({ status, children }) {
  const [colour, icon, name] = STATUS[status]
  return <span className={`condition ${colour}`}><i aria-hidden="true">{icon}</i>{children ?? name}</span>
}

function Part({ live, part, role, children }) {
  return (
    <tr>
      <th scope="row">{PARTS[part]}<small>{role}</small></th>
      <td><Condition status={live.status[part]} />{children}</td>
      <td>{dayClock(live.last_seen[part]) ?? 'No record'}</td>
    </tr>
  )
}

function waiting(signal) {
  // the request stays set until the crossing ends, and without a camera nobody is detected
  if (!signal || signal.state !== 'DONT_WALK' || signal.mode === 'fallback') return null
  return signal.request_pending ? 'Detected' : 'None'
}

function activity(signal) {
  if (!signal) return null
  if (signal.state !== 'DONT_WALK') return 'Crossing in Progress'
  return signal.request_pending ? 'Crossing Requested' : 'No Crossing Request'
}

function Crossing({ live }) {
  // Old messages must not look like the current state.
  const signal = live.status.controller === 'online' ? live.signal : null
  const device = live.status.device === 'online' ? live.device : null
  // Without the laptop, the board still reports the light it is showing.
  const light = LIGHTS[signal?.signal ?? device?.signal]
  const countdown = useCountdown(live, signal?.countdown_s)
  const walkIn = useCountdown(live, signal?.walk_in_s)
  const stopped = signal?.state === 'DONT_WALK'
  const seconds = stopped ? walkIn : countdown
  const updatedAt = Math.max(live.last_seen.controller ?? 0, live.last_seen.device ?? 0)
  const { people, crossings, last } = live.today
  const detail = light?.detail ?? (light && !signal ? 'Countdown unavailable' : null)

  return (
    <section className="crossing" aria-label="Crossing 1">
      <header>
        <h2>Crossing 1</h2>
        {signal && isTest(signal.mode) && <span className="tag">Test Mode</span>}
        <span className="updated">
          Last Updated <time>{dayClock(updatedAt) ?? '–'}</time>
        </span>
      </header>

      <div className="parts">
        <div>
          <div className="current">
            <div className={`signal ${light?.colour ?? ''}`}><Person walking={light?.colour === 'green'} /></div>
            <div>
              <div className="label">Pedestrian Signal</div>
              <div className="state">{light?.label ?? 'UNAVAILABLE'}</div>
              {detail && <div className="label">{detail}</div>}
            </div>
            {seconds != null && (
              <div className="remaining">
                <div className="label">{stopped ? 'Time Until Walk' : 'Time Remaining'}</div>
                <div className="seconds">{seconds}<small> s</small></div>
              </div>
            )}
          </div>
          <dl className="readings">
            <Fact name="Vehicle Signal">
              {signal?.vehicle && <><i className={`lamp ${signal.vehicle.toLowerCase()}`} />{VEHICLE[signal.vehicle]}</>}
            </Fact>
            <Fact name="Waiting Pedestrians">{waiting(signal)}</Fact>
            <Fact name="Crossing Activity">{activity(signal)}</Fact>
          </dl>
        </div>

        <div>
          <h3>Equipment</h3>
          <table className="equipment">
            <thead><tr><th scope="col">Component</th><th scope="col">Status</th><th scope="col">Last Seen</th></tr></thead>
            <tbody>
              <Part live={live} part="controller" role="Detection and signal timing" />
              <Part live={live} part="camera" role="Video feed" />
              <Part live={live} part="device" role="Lights and countdown">
                {device && <small>Wi-Fi <Wifi rssi={device.rssi} /></small>}
                {device?.link === 'lost' && <small>No commands received</small>}
              </Part>
            </tbody>
          </table>
        </div>

        <div>
          <h3>Today's Crossings</h3>
          {crossings ? (
            <dl className="readings">
              <Fact name="Crossings"><b>{count(crossings)}</b></Fact>
              <Fact name="Pedestrians"><b>{count(people)}</b></Fact>
            </dl>
          ) : <p className="label">No crossings recorded today</p>}
        </div>

        <div>
          <h3>Last Recorded Crossing</h3>
          {last ? (
            <dl className="readings">
              <Fact name="Time">{dayTime(last.ts)}</Fact>
              <Fact name="Pedestrians">{last.pedestrian_count}</Fact>
              <Fact name="Green Time">
                {number(last.total_s)} s <small>{signed(last.total_s - last.baseline_total_s)} s vs fixed</small>
              </Fact>
            </dl>
          ) : <p className="label">No records</p>}
        </div>
      </div>
    </section>
  )
}

function Banner({ good, children }) {
  return <div className={`banner ${good ? 'good' : 'bad'}`}>{children}</div>
}

export default function LivePage({ live, lost }) {
  const names = Object.keys(PARTS)
  const having = (status) => (live && !lost ? names.filter((part) => live.status[part] === status) : [])
  const offline = having('offline')
  // the crossing never sent anything
  const empty = having('no_data').length === names.length && !live.today.last
  return (
    <>
      <header><h1>Live Status</h1></header>
      <div role="status">
        {lost && <Banner><Condition status="offline">Dashboard Server — Offline</Condition></Banner>}
        {offline.length > 0 && (
          <Banner>
            {offline.map((part) => <Condition key={part} status="offline">{PARTS[part]} — Offline</Condition>)}
          </Banner>
        )}
        {having('online').length === names.length && (
          <Banner good><Condition status="online">All Systems Operational</Condition></Banner>
        )}
      </div>
      {!live && !lost && <p className="note">Connecting…</p>}
      {empty && (
        <div className="card nothing">
          <h3>No Data Available</h3>
          <p>No data has been received from the crossing.</p>
        </div>
      )}
      {live && !lost && !empty && <Crossing live={live} />}
    </>
  )
}
