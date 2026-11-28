import { useCallback, useMemo } from 'react'
import { useAdminRouter } from '../router/adminRouter.jsx'
import { merchantHref, parseMerchantQuery } from '../lib/adminMerchants.js'

/**
 * Synchronise filtres et pagination avec la query string du routeur admin.
 * Les patchs de filtres remettent automatiquement la page à 1, sauf lorsque
 * la page est explicitement fournie.
 */
export function useMerchantQueryParams() {
  const { query, navigate } = useAdminRouter()
  const params = useMemo(() => parseMerchantQuery(query), [query])

  const setParams = useCallback(
    (patch = {}) => {
      const changesPage = Object.prototype.hasOwnProperty.call(patch, 'page')
      const next = {
        ...params,
        ...patch,
        page: changesPage ? patch.page : 1,
      }
      navigate(merchantHref(next))
    },
    [params, navigate],
  )

  return { params, setParams }
}
