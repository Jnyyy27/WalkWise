// A drawing of the crossing that follows the real signal. It is an illustration: the cars
// and people are not detected by the camera.
import { useEffect, useRef } from 'react'

const STEP_OFF = 0.18 // how far people walk during the steady green (0 = kerb, 1 = across)
const CAR = 92        // car length plus gap
const LANES = [       // Malaysia drives on the left
  { y: 105, dir: 1, cars: ['#dfe4e8', '#7f93a6', '#b9a68a'] },
  { y: 215, dir: -1, cars: ['#93a5a0', '#e8e4dc', '#6d7f96'] },
]
const STOP = 268      // where the centre of the first car stops, from its own side
const LENGTH = 800
const PEOPLE = [[401, -7, '#5fa8f5'], [374, 3, '#f29a4a'], [428, 5, '#c78be0']]

const still = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Moves one lane of cars by dt seconds. cars[0] is in front. */
function drive(cars, go, dt) {
  cars.forEach((car, i) => {
    let gap = i ? cars[i - 1].s - car.s - CAR : Infinity
    if (!go && car.s <= STOP + 2) gap = Math.min(gap, STOP - car.s)
    const limit = Math.min(210, Math.sqrt(2 * 260 * Math.max(0, gap)))
    car.v = Math.min(limit, car.v + 120 * dt)
    car.s += car.v * dt
  })
  if (cars[0].s > LENGTH + CAR) {
    const car = cars.shift()
    car.s = Math.min(-CAR, cars.at(-1).s - CAR * (1.5 + 2 * Math.random()))
    cars.push(car)
  }
}

/** `walkEnds` is when the crossing time ends, on the performance.now() clock. */
export default function Scene({ state, vehicle, waiting, clearance, walkEnds }) {
  const latest = useRef()
  latest.current = { state, vehicle, waiting, clearance, walkEnds }
  const carNodes = useRef({})
  const people = useRef()

  useEffect(() => {
    const lanes = LANES.map((lane, n) =>
      lane.cars.map((_, i) => ({ id: `${n}-${i}`, s: 190 - n * 70 - i * 190, v: 150 })))
    let progress = 0
    let opacity = 0
    let before = performance.now()
    let frame

    const draw = (now) => {
      const dt = Math.min(0.05, (now - before) / 1000)
      before = now
      const { state, vehicle, waiting, clearance, walkEnds } = latest.current

      lanes.forEach((cars, n) => {
        if (!still()) drive(cars, vehicle === 'GREEN', dt)
        for (const { id, s } of cars) {
          const x = LANES[n].dir === 1 ? s : LENGTH - s
          carNodes.current[id]?.setAttribute('transform',
            `translate(${x} ${LANES[n].y}) scale(${LANES[n].dir} 1)`)
        }
      })

      const crossing = state === 'WALK' || state === 'CLEARANCE'
      let target = crossing ? STEP_OFF : progress
      if (state === 'CLEARANCE' && clearance) {
        const left = Math.max(0, (walkEnds - now) / 1000)
        target = STEP_OFF + (1 - STEP_OFF) * Math.max(0, 1 - left / clearance)
      }
      if (!crossing && opacity < 0.03) target = progress = 0 // next group: back at the kerb
      const visible = crossing || (waiting && progress === 0)
      progress += (target - progress) * Math.min(1, dt * 2.5)
      opacity += ((visible ? 1 : 0) - opacity) * Math.min(1, dt * 5)
      people.current?.setAttribute('transform', `translate(0 ${286 - 260 * progress})`)
      people.current?.setAttribute('opacity', opacity)
      frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(frame)
  }, [])

  const light = vehicle ? vehicle.toLowerCase() : ''
  return (
    <svg className="scene" viewBox="0 0 800 320" preserveAspectRatio="xMidYMid slice"
      aria-hidden="true">
      <rect width="800" height="320" className="pavement" />
      <rect y="50" width="800" height="220" className="road" />
      <path d="M0 50H800M0 270H800" className="kerb" />
      <path d="M0 160H318M482 160H800" className="centre" />
      {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
        <rect key={i} x="350" y={57 + i * 27.2} width="100" height="15" className="stripe" />
      ))}
      <rect x="325" y="54" width="7" height="102" className={`stop ${light}`} />
      <rect x="468" y="164" width="7" height="102" className={`stop ${light}`} />
      {vehicle && LANES.map((lane, n) => lane.cars.map((colour, i) => (
        <g key={`${n}-${i}`} ref={(node) => { carNodes.current[`${n}-${i}`] = node }}
          transform="translate(-200 0)">
          <rect x="-38" y="-19" width="76" height="38" rx="10" fill={colour} />
          <rect x="6" y="-15" width="13" height="30" rx="4" className="glass" />
          <rect x="-28" y="-14" width="9" height="28" rx="3" className="glass" />
          <path d="M37-13v6M37 7v6" className="headlight" />
        </g>
      )))}
      <g ref={people} opacity="0">
        {PEOPLE.map(([x, y, colour]) => (
          <g key={x} className="person" transform={`translate(${x} ${y})`}>
            <path d="M-8 14V1q0-7 8-7t8 7v13q0 3-3 3H-5q-3 0-3-3Z" fill={colour} />
            <circle cy="-13" r="6.5" fill={colour} />
          </g>
        ))}
      </g>
    </svg>
  )
}
