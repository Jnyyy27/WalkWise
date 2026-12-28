import { useCountdown } from '../data.js'
import { clock, count, dayTime, isTest, number, signed } from '../format.js'
import { Person, VEHICLE, Wifi } from '../Live.jsx'

const PARTS = {
  controller: 'Edge Processing Unit', camera: 'Camera', device: 'Signal Board',
}

// by the light that pedestrians see
const LIGHTS = {
  RED: { label: "DON'T WALK", colour: 'red' },
  GREEN: { label: 'WALK', colour: 'green' },
  GREEN_FLASHING: { label: 'WALK', colour: 'green', detail: 'Flashing green' },
}

const dayClock = (at) => (at ? `${dayTime(at)}:${clock(at).slice(-2)}` : null)

function Fact({ name, children }) {
  return <div><dt>{name}</dt><dd>{children ?? '–'}</dd></div>
}

function Condition({ good, children }) {
  return (
    <span className={`condition ${good ? 'good' : 'bad'}`}>
      <i aria-hidden="true">{good ? '✓' : '✕'}</i>{children}
    </span>
  )
}

function Part({ site, part, role, children }) {
  const online = site.online[part]
  return (
    <tr>
      <th scope="row">{PARTS[part]}<small>{role}</small></th>
      <td><Condition good={online}>{online ? 'Online' : 'Offline'}</Condition>{children}</td>
      <td>{dayClock(site.last_seen[part]) ?? 'No record'}</td>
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

function Crossing({ site }) {
  // Old messages must not look like the current state.
  const signal = site.online.controller ? site.signal : null
  const device = site.online.device ? site.device : null
  // Without the laptop, the board still reports the light it is showing.
  const light = LIGHTS[signal?.signal ?? device?.signal]
  const countdown = useCountdown(site, signal?.countdown_s)
  const walkIn = useCountdown(site, signal?.walk_in_s)
  const stopped = signal?.state === 'DONT_WALK'
  const seconds = stopped ? walkIn : countdown
  const updatedAt = Math.max(site.last_seen.controller ?? 0, site.last_seen.device ?? 0)
  const { people, crossings, last } = site.activity
  const detail = light?.detail ?? (light && !signal ? 'Countdown unavailable' : null)

  return (
    <section className="crossing" aria-label={site.name}>
      <header>
        <h2>{site.name}</h2>
        {signal && isTest(signal.mode) && <span className="tag">Test Mode</span>}
        <span className="updated">
          Last Updated <time>{dayClock(updatedAt) ?? '–'}</time>
        </span>
      </header>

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

      <h3>Equipment</h3>
      <table className="equipment">
        <thead><tr><th scope="col">Component</th><th scope="col">Status</th><th scope="col">Last Seen</th></tr></thead>
        <tbody>
          <Part site={site} part="controller" role="Detection and signal timing" />
          <Part site={site} part="camera" role="Video feed" />
          <Part site={site} part="device" role="Lights and countdown">
            {device && <small>Wi-Fi <Wifi rssi={device.rssi} /></small>}
            {device?.link === 'lost' && <small>No commands received</small>}
          </Part>
        </tbody>
      </table>

      <h3>Today's Crossings</h3>
      <dl className="readings">
        <Fact name="Crossings"><b>{count(crossings)}</b></Fact>
        <Fact name="Pedestrians"><b>{count(people)}</b></Fact>
      </dl>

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
    </section>
  )
}

function Banner({ title, good, children }) {
  return <div className={`banner ${good ? 'good' : 'bad'}`}>{title && <strong>{title}</strong>}{children}</div>
}

export default function LivePage({ sites, lost }) {
  const problems = sites?.filter((site) => site.alerts.length) ?? []
  return (
    <>
      <header><h1>Live Status</h1></header>
      <div role="status">
        {lost && <Banner><Condition>Dashboard Server — Offline</Condition></Banner>}
        {!lost && problems.map((site) => (
          <Banner key={site.id} title={site.name}>
            {site.alerts.map((part) => <Condition key={part}>{PARTS[part]} — Offline</Condition>)}
          </Banner>
        ))}
        {!lost && sites && !problems.length && <Banner good><Condition good>All Systems Operational</Condition></Banner>}
      </div>
      {!sites && !lost && <p className="note">Connecting…</p>}
      {!lost && <div className="crossings">{sites?.map((site) => <Crossing key={site.id} site={site} />)}</div>}
    </>
  )
}
