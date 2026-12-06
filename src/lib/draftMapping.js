/**
 * Lecture d'un brouillon d'assistant par le formulaire de transaction.
 *
 * Deux formes coexistent :
 * - une opération financière (`operations[].amount`, `occurred_at`) ;
 * - une vente (`operations[]` ou `lines[]` avec `quantity`, `unit_price`,
 *   `line_total_hint`, et une date portée par `sale_date`).
 *
 * Le formulaire lisait uniquement la première forme : pour une vente, le
 * montant restait vide et la date était remplacée par celle du jour. Ces
 * fonctions pures centralisent la conversion, sans jamais inventer de valeur.
 */

/** Un brouillon de vente porte des lignes produit, pas des opérations financières. */
export function isSaleDraft(draft) {
  return Boolean(draft && (draft.intent === 'record_sale' || draft.target_form === 'sale_review'))
}

function firstItem(draft) {
  if (Array.isArray(draft?.operations) && draft.operations.length) {
    return draft.operations[0]
  }
  if (Array.isArray(draft?.lines) && draft.lines.length) {
    return draft.lines[0]
  }
  return null
}

/** Montant total du premier élément du brouillon, ou 0 si inconnu. */
export function draftAmount(draft) {
  const item = firstItem(draft)
  if (!item) return 0
  if (item.amount != null) {
    const amount = Number(item.amount)
    return Number.isFinite(amount) && amount > 0 ? amount : 0
  }
  const quantity = Number(item.quantity || 1)
  if (item.line_total_hint != null) {
    const total = Number(item.line_total_hint)
    return Number.isFinite(total) && total > 0 ? total : 0
  }
  if (item.unit_price != null) {
    const unit = Number(item.unit_price)
    if (!Number.isFinite(unit) || unit <= 0) return 0
    return Math.round((Number.isFinite(quantity) && quantity > 0 ? quantity : 1) * unit)
  }
  return 0
}

/** Date ISO (AAAA-MM-JJ) du brouillon, ou chaîne vide si inconnue. */
export function draftDate(draft) {
  const item = firstItem(draft)
  const raw = item?.occurred_at || draft?.sale_date || draft?.payload?.sale_date || ''
  const value = String(raw)
  return /^\d{4}-\d{2}-\d{2}/.test(value) ? value.slice(0, 10) : ''
}

/** Description à préremplir : celle de la ligne de vente ou de l'opération. */
export function draftDescription(draft) {
  const item = firstItem(draft)
  return String(item?.description || '').slice(0, 60)
}

/** Moyen de paiement normalisé pour le formulaire (`cash` | `momo` | ''). */
export function draftPaymentMethod(draft) {
  const item = firstItem(draft)
  const raw = draft?.payment_method || item?.payment_method || ''
  if (raw === 'cash') return 'cash'
  if (raw === 'mobile_money' || raw === 'momo') return 'momo'
  return ''
}

/** Client éventuellement déjà nommé dans le brouillon. */
export function draftCustomer(draft) {
  const item = firstItem(draft)
  return String(draft?.customer_name || item?.customer_name || '')
}

/**
 * Quantité de la première ligne de vente. Sert à convertir un total saisi en
 * prix unitaire cohérent ; vaut 1 par défaut.
 */
export function draftQuantity(draft) {
  const item = firstItem(draft)
  const quantity = Number(item?.quantity || 1)
  return Number.isFinite(quantity) && quantity > 0 ? quantity : 1
}
