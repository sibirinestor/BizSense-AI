/**
 * Noms réels des services Mobile Money utilisés au Togo.
 *
 * Yas est l'ancien Togocel : ses services sont T-Money / Mixx by Yas.
 * Moov propose Flooz (Moov Money). Orange propose Orange Money.
 * Ces libellés sont affichés dans l'interface marchande ; les identifiants
 * techniques (`account_type`, `payment_method`) restent inchangés.
 */

export const MOBILE_MONEY_OPERATORS = Object.freeze([
  { id: 'flooz', label: 'Flooz (Moov Money)' },
  { id: 'moov_money', label: 'Moov Money / Flooz' },
  { id: 'tmoney', label: 'T-Money / Mixx by Yas (ex-Togocel)' },
  { id: 'mixx_by_yas', label: 'Mixx by Yas (ex-Togocel)' },
  { id: 'orange_money', label: 'Orange Money' },
])

const PROVIDER_LABELS = Object.freeze(
  Object.fromEntries(MOBILE_MONEY_OPERATORS.map(({ id, label }) => [id, label])),
)

/** Liste courte utilisée dans les libellés compacts (filtres, options). */
export const MOBILE_MONEY_SHORT = 'Flooz / T-Money / Orange Money'

/** Liste rédigée utilisée dans les explications. */
export const MOBILE_MONEY_SERVICES = 'Flooz, T-Money et Orange Money'

/** Libellé complet avec le préfixe générique, pour les écrans de réconciliation. */
export const MOBILE_MONEY_FULL_LABEL = `Mobile Money (${MOBILE_MONEY_SERVICES})`

/** Libellé d'un compte lorsque son opérateur est connu côté backend. */
export function mobileMoneyLabel(provider) {
  const key = String(provider || '')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_')
  return PROVIDER_LABELS[key] || 'Mobile Money'
}
