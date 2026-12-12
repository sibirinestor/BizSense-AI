/**
 * Construction du payload produit (formulaire catalogue).
 *
 * L6 / produits : la mise à jour (PATCH) ne doit jamais envoyer `quantity`
 * (rejetée par le backend) ; seul `track_stock` est accepté en modification.
 * La création conserve `initial_quantity`. Fonctions pures, sans DOM.
 */

function priceValue(raw) {
  const digits = String(raw ?? '').replace(/[^\d]/g, '')
  return digits ? Number(digits) : null
}

function quantityValue(raw) {
  const cleaned = String(raw ?? '').replace(/\s/g, '').replace(',', '.')
  if (!cleaned) return null
  const value = Number(cleaned)
  return Number.isFinite(value) && value >= 0 ? value : null
}

/**
 * Payload d'envoi depuis les champs bruts du formulaire.
 * `isNew=true` → `initial_quantity` ; `isNew=false` → aucun `quantity`.
 */
export function buildProductPayload(form, { isNew = false } = {}) {
  const payload = {
    name: String(form?.name ?? '').trim(),
    category_id: form?.category_id || null,
    unit: String(form?.unit ?? '').trim(),
    purchase_price: priceValue(form?.purchase_price),
    sale_price: priceValue(form?.sale_price),
    image_url: String(form?.image_url ?? '').trim() ? String(form.image_url).trim() : null,
    track_stock: Boolean(form?.track_stock),
  }
  if (isNew) payload.initial_quantity = quantityValue(form?.quantity)
  return payload
}

/**
 * Défense en profondeur pour tout appelant PATCH : retire `quantity` et
 * `initial_quantity` d'un payload de mise à jour, sans toucher au reste.
 */
export function stripQuantityForUpdate(payload) {
  if (!payload || typeof payload !== 'object') return payload
  const { quantity, initial_quantity, ...rest } = payload
  void quantity
  void initial_quantity
  return rest
}
