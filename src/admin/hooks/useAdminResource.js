import { useCallback, useEffect, useRef, useState } from 'react'

const INITIAL_STATE = Object.freeze({
  status: 'idle',
  data: null,
  error: null,
  updatedAt: null,
})

/**
 * Charge une ressource admin sans framework. States :
 * `idle | loading | ready | error | refreshing` ; abort sur défaut avec détection.
 */
export function useAdminResource(loader, { enabled = true, deps = [] } = {}) {
  const loaderRef = useRef(loader)
  loaderRef.current = loader
  const [state, setState] = useState(() => ({ ...INITIAL_STATE, status: enabled ? 'loading' : 'idle' }))
  const [reloadToken, setReloadToken] = useState(0)
  const reload = useCallback(() => setReloadToken((value) => value + 1), [])

  useEffect(() => {
    if (!enabled) {
      setState({ ...INITIAL_STATE, status: 'idle' })
      return undefined
    }

    const controller = new AbortController()
    let active = true

    setState((previous) => ({ ...previous, status: previous.data ? 'refreshing' : 'loading', error: null }))

    Promise.resolve()
      .then(() => loaderRef.current(controller.signal))
      .then((data) => {
        if (!active) return
        setState({ status: 'ready', data, error: null, updatedAt: new Date() })
      })
      .catch((error) => {
        if (!active || controller.signal.aborted) return
        setState((previous) => ({ ...previous, status: 'error', error }))
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [enabled, reloadToken, ...deps])

  return { ...state, reload }
}
