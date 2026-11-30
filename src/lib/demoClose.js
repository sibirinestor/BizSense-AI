/**
 * Clôture du mode démo : les montants comptés sont enregistrés séparément.
 *
 * Une clôture ne modifie jamais les soldes théoriques : l'écart reste visible
 * et aucun montant fictif n'est présenté comme un solde vérifié.
 */

export function applyDemoClose(state, payload, savedAt = '') {
  const declared = { ...payload.balances }
  return {
    ...state,
    lastClose: {
      date: payload.date,
      cash: declared.cash,
      mobile: (declared.tmoney || 0) + (declared.flooz || 0),
      declared,
      by: state.user?.name?.split(' ')[0] || '',
      at: payload.time,
      balanced: payload.difference === 0,
      difference: payload.difference,
      note: payload.note,
    },
    lastSaved: savedAt,
  }
}
