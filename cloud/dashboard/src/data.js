// Gets data from the Python API. The browser never talks to MQTT.
import { useEffect, useState } from 'react'

const LOST_AFTER_MS = 5000 // the server sends at least once per second

/** Live status, pushed by the server. `receivedAt` is on the performance.now() clock. */
export function useLive() {
  const [live, setLive] = useState(null)
  const [lost, setLost] = useState(false)

  useEffect(() => {
    let last = performance.now()
    const source = new EventSource('/api/stream') // reconnects by itself
    source.onmessage = (message) => {
      last = performance.now()
      setLive({ ...JSON.parse(message.data), receivedAt: last })
      setLost(false)
    }
    const timer = setInterval(() => setLost(performance.now() - last > LOST_AFTER_MS), 1000)
    return () => {
      source.close()
      clearInterval(timer)
    }
  }, [])
  return { live, lost }
}

/** The live state of every crossing (new pages). `receivedAt` as in useLive. */
export function useSites() {
  const [state, setState] = useState(null)
  const [lost, setLost] = useState(false)

  useEffect(() => {
    let last = performance.now()
    const source = new EventSource('/api/sites/stream')
    source.onmessage = (message) => {
      last = performance.now()
      const { now, sites } = JSON.parse(message.data)
      setState({ now, sites: sites.map((site) => ({ ...site, receivedAt: last })) })
      setLost(false)
    }
    const timer = setInterval(() => setLost(performance.now() - last > LOST_AFTER_MS), 1000)
    return () => {
      source.close()
      clearInterval(timer)
    }
  }, [])
  return { now: state?.now, sites: state?.sites, lost }
}

/** Loads one or more addresses; again when `version` changes and once per minute. */
export function useLoad(urls, version) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState(false)
  const key = urls.join(' ')

  useEffect(() => {
    const abort = new AbortController()
    const load = async () => {
      try {
        const data = await Promise.all(key.split(' ').map(async (url) => {
          const response = await fetch(url, { signal: abort.signal })
          if (!response.ok) throw new Error(response.statusText)
          return response.json()
        }))
        setResult({ key, data })
        setError(false)
      } catch {
        if (!abort.signal.aborted) setError(true)
      }
    }
    load()
    const timer = setInterval(load, 60_000)
    return () => {
      abort.abort()
      clearInterval(timer)
    }
  }, [key, version])

  // `key` tells which addresses the data belongs to; older data stays visible but faded
  return { data: result?.data, loaded: result?.key, loading: result?.key !== key, error }
}

/** Crossing history. Loads again when a new crossing is saved, and once per minute.
 *  date: null = the current period. */
export function useHistory({ period, date, data }, lastEventId) {
  const [history, setHistory] = useState(null)
  const [error, setError] = useState(false)
  const view = `${period} ${date} ${data}`

  useEffect(() => {
    const abort = new AbortController()
    const load = async () => {
      try {
        const query = new URLSearchParams({ period, data, ...(date && { date }) })
        const response = await fetch(`/api/history?${query}`, { signal: abort.signal })
        if (!response.ok) throw new Error(response.statusText)
        setHistory({ ...(await response.json()), view })
        setError(false)
      } catch {
        if (!abort.signal.aborted) setError(true)
      }
    }
    load()
    const timer = setInterval(load, 60_000)
    return () => {
      abort.abort()
      clearInterval(timer)
    }
  }, [period, date, data, view, data === 'demo' ? null : lastEventId])

  // While another view loads, the old numbers stay visible but faded.
  return { history, loading: history?.view !== view, error }
}

/** Seconds left of a value sent by the laptop, counted down between messages. */
export function useCountdown(live, seconds) {
  const [, redraw] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => redraw((n) => n + 1), 200)
    return () => clearInterval(timer)
  }, [])
  if (seconds == null) return null
  const age = live.signal_age_s + (performance.now() - live.receivedAt) / 1000
  return Math.max(0, Math.ceil(seconds - age)) // rounded up, like the Feather's display
}
