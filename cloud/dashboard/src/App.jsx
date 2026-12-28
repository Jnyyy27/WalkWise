import { useEffect, useState } from 'react'
import { useSites } from './data.js'
import { clock, today } from './format.js'
import InsightsPage from './pages/InsightsPage.jsx'
import LivePage from './pages/LivePage.jsx'
import RecordsPage from './pages/RecordsPage.jsx'
import './pages.css'

const PAGES = [
  ['live', 'Live Status', <path key="i" d="M4 12h4l2.5-7 4 14L17 12h3" />],
  ['analytics', 'Analytics', <path key="i" d="M5 20V11M12 20V4M19 20v-6" />],
  ['records', 'Crossing Records', <path key="i" d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" />],
]
const readPage = () => {
  const name = window.location.hash.replace('#/', '')
  return PAGES.some(([key]) => key === name) ? name : 'live'
}

export default function App() {
  const [page, setPage] = useState(readPage)
  // the filters stay the same when the officer moves between Analytics and Records
  const [filter, setFilter] = useState({ period: 'month', date: today(), start: today(), end: today() })
  const [site, setSite] = useState('all')
  const { now, sites, lost } = useSites()

  useEffect(() => {
    const changed = () => {
      setPage(readPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', changed)
    return () => window.removeEventListener('hashchange', changed)
  }, [])

  const problems = lost ? 0 : sites?.filter((s) => s.alerts.length).length
  const shared = { filter, setFilter, site, setSite, sites }
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <svg viewBox="0 0 40 40" aria-hidden="true">
            <rect width="40" height="40" rx="9" />
            <path d="M9 11h22M9 17h22M9 23h22M9 29h22" />
          </svg>
          <strong>WalkWise</strong>
        </div>
        <nav aria-label="Pages">
          {PAGES.map(([key, name, icon]) => (
            <a key={key} href={`#/${key}`} aria-current={page === key ? 'page' : undefined}>
              <svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>
              <span>{name}</span>
              {key === 'live' && problems > 0 && (
                <b title={`${problems} crossing${problems > 1 ? 's' : ''} with a problem`}>{problems}</b>
              )}
            </a>
          ))}
        </nav>
        {now && !lost && <time>{clock(now)}<small>Malaysia time</small></time>}
      </aside>
      <main className="page">
        {page === 'live' && <LivePage sites={sites} lost={lost} />}
        {page === 'analytics' && <InsightsPage {...shared} />}
        {page === 'records' && <RecordsPage {...shared} />}
      </main>
    </div>
  )
}
