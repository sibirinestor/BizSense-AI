/**
 * Ajustement de stock tracé (Catalogue §6) — construction et validation
 * pures du payload envoyé à `POST /api/products/{id}/stock-movements`.
 *
 * Deux modes exclusifs, jamais mélangés :
 * - delta : `movement_type` (`in`/`out`) + `quantity` > 0 ;
 * - comptage : `set_quantity_to` >= 0 (quantité réelle constatée).
 * Le motif (`reason`) est toujours requis : c'est la trace métier.
 * Aucun appel réseau ici ; le backend reste l’autorité (403/404/409/422).
 */

export const STOCK_MOVEMENT_KINDS = [
  { value: 'perte', label: 'Perte', movementType: 'out', mode: 'delta' },
  { value: 'casse', label: 'Casse', movementType: 'out', mode: 'delta' },
  { value: 'reception', label: 'Réception', movementType: 'in', mode: 'delta' },
  {
    value: 'inventaire',
    label: 'Ajustement d’inventaire (comptage)',
    movementType: null,
    mode: 'count',
  },
]

const KIND_BY_VALUE = Object.fromEntries(STOCK_MOVEMENT_KINDS.map((k) => [k.value, k]))

const MESSAGES = {
  mixed:
    'Choisissez soit un ajout ou un retrait (quantité), soit un comptage (quantité réelle constatée), pas les deux.',
  reason: 'Indiquez un motif pour cet ajustement.',
  reasonTooLong: 'Le motif est trop long (255 caractères maximum).',
  type: 'Choisissez le type d’ajustement : perte, casse, réception ou comptage.',
  quantityMissing: 'Indiquez la quantité concernée.',
  quantityInvalid: 'Indiquez une quantité valide.',
  quantityNotPositive: 'La quantité doit être supérieure à zéro.',
  countMissing: 'Indiquez la quantité réelle constatée.',
  countInvalid: 'Indiquez une quantité réelle constatée valide.',
  countNegative: 'La quantité constatée ne peut pas être négative.',
}

function hasValue(raw) {
  return raw !== undefined && raw !== null && String(raw).trim() !== ''
}

/** Nombre depuis un champ texte (« 3,5 », « 1 000 ») ou un nombre ; NaN si illisible. */
export function parseStockQuantity(raw) {
  if (typeof raw === 'number') return raw
  if (typeof raw !== 'string') return NaN
  const cleaned = raw.trim().replace(/\s/g, '').replace(',', '.')
  return cleaned ? Number(cleaned) : NaN
}

/**
 * Payload backend depuis les choix du formulaire :
 * `{ kind?, mode?, movementType?, quantity?, setQuantityTo?, reason }`.
 * `kind` (perte/casse/réception/inventaire) déduit le mode et le sens quand
 * ils ne sont pas fournis explicitement. Lève une Error au message FR
 * affichable si l’entrée est invalide ou mélange les deux modes.
 */
export function buildStockMovementPayload(input = {}) {
  const {
    kind,
    mode,
    movementType,
    quantity,
    setQuantityTo,
    set_quantity_to,
    reason,
  } = input || {}
  const target = setQuantityTo ?? set_quantity_to
  const hasQuantity = hasValue(quantity)
  const hasTarget = hasValue(target)

  if (hasQuantity && hasTarget) throw new Error(MESSAGES.mixed)
  if (hasTarget && hasValue(movementType)) throw new Error(MESSAGES.mixed)
  if (mode === 'count' && (hasQuantity || hasValue(movementType))) throw new Error(MESSAGES.mixed)
  if (mode === 'delta' && hasTarget) throw new Error(MESSAGES.mixed)

  const kindDef = kind ? KIND_BY_VALUE[kind] : undefined
  if (kind && !kindDef) throw new Error(MESSAGES.type)
  if (kindDef?.mode === 'count' && (hasQuantity || hasValue(movementType))) {
    throw new Error(MESSAGES.mixed)
  }
  if (kindDef?.mode === 'delta' && hasTarget) throw new Error(MESSAGES.mixed)

  const effectiveMode = mode || (hasTarget ? 'count' : kindDef?.mode || 'delta')
  if (kindDef && effectiveMode !== kindDef.mode) throw new Error(MESSAGES.mixed)

  const cleanReason = String(reason ?? '').trim()
  if (!cleanReason) throw new Error(MESSAGES.reason)
  if (cleanReason.length > 255) throw new Error(MESSAGES.reasonTooLong)

  if (effectiveMode === 'count') {
    if (!hasTarget) throw new Error(MESSAGES.countMissing)
    const value = parseStockQuantity(target)
    if (!Number.isFinite(value)) throw new Error(MESSAGES.countInvalid)
    if (value < 0) throw new Error(MESSAGES.countNegative)
    return { set_quantity_to: value, reason: cleanReason }
  }

  const resolvedType = movementType || kindDef?.movementType
  if (resolvedType !== 'in' && resolvedType !== 'out') throw new Error(MESSAGES.type)
  if (!hasQuantity) throw new Error(MESSAGES.quantityMissing)
  const value = parseStockQuantity(quantity)
  if (!Number.isFinite(value)) throw new Error(MESSAGES.quantityInvalid)
  if (value <= 0) throw new Error(MESSAGES.quantityNotPositive)
  return { movement_type: resolvedType, quantity: value, reason: cleanReason }
}

/** Message d’erreur FR affichable, ou null si l’entrée est valide. */
export function validateStockMovementInput(input) {
  try {
    buildStockMovementPayload(input)
    return null
  } catch (error) {
    return error.message
  }
}

/**
 * Message FR pour un échec d’enregistrement. 403/404 sont traduits ici
 * (le détail backend « Permission denied » n’est pas destiné au commerçant) ;
 * 409/422 conservent le détail backend quand il est déjà en français
 * (« Stock insuffisant… », « Produit inactif… », comptage inchangé…).
 */
export function stockMovementErrorMessage(error) {
  const status = error?.status
  if (status === 403) {
    return 'Vous n’avez pas le droit de modifier le stock de ce commerce.'
  }
  if (status === 404) {
    return 'Ce produit est introuvable ou ne fait plus partie de votre commerce.'
  }
  const message = String(error?.message ?? '').trim()
  if (status === 409) {
    return message || 'Ce produit ne permet pas cet ajustement (suivi de stock inactif ou produit désactivé).'
  }
  if (status === 422) {
    if (!message || message === 'Certaines informations sont invalides.') {
      return 'Les informations saisies sont invalides. Vérifiez la quantité et le motif.'
    }
    return message
  }
  return message || 'Impossible d’enregistrer cet ajustement. Réessayez dans un instant.'
}
