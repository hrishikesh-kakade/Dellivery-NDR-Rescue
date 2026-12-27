import { useCallback, useEffect, useRef, useState } from 'react'
import { notifications } from '@mantine/notifications'

export async function call(path, body) {
  const res = await fetch('/api' + path, body === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'x-console': '1' },
    body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/console/login')) window.dispatchEvent(new Event('signed-out'))
    const detail = typeof data.detail === 'string' ? data.detail : res.statusText
    throw Object.assign(new Error(detail), { status: res.status })
  }
  return data
}

export const toast = (message, color = 'teal') => notifications.show({ message, color })
export const fail = (error) => toast(error.message, 'red')

// Loads a path now and every `ms`. A slow, older answer never replaces a newer one.
export function useApi(path, ms = 10000) {
  const [state, setState] = useState({ data: null, error: '', at: null, path: null })
  const latest = useRef(0)
  const reload = useCallback(() => {
    if (!path) return Promise.resolve()
    const mine = ++latest.current
    return call(path)
      .then((data) => mine === latest.current && setState({ data, error: '', at: new Date(), path }))
      .catch((e) => mine === latest.current && setState((s) => ({ ...s, error: e.message, path })))
  }, [path])
  useEffect(() => {
    reload()
    const timer = setInterval(() => document.hidden || reload(), ms)
    return () => clearInterval(timer)
  }, [reload, ms])
  return { ...state, loading: state.path !== path, reload }
}
