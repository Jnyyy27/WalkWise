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

/** Loads an address; again when `version` changes and once per minute. */
export function useLoad(url, version) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const abort = new AbortController()
    const load = async () => {
      try {
        const response = await fetch(url, { signal: abort.signal })
        if (!response.ok) throw new Error(response.statusText)
        setResult({ url, data: await response.json() })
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
  }, [url, version])

  // While other dates load, the old data stays visible but faded.
  return { data: result?.data, loading: result?.url !== url, error }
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
