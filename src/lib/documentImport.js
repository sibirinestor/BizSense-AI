/**
 * Helpers purs pour l’import documentaire de produits (§10).
 *
 * Contrat backend consommé (services/document_import.py + routes/documents.py) :
 * - aperçu (`POST /api/documents/preview`) : `detected_kind`, `filename`,
 *   `mapped_columns`, `errors`, `warnings`, `duplicate_count`, `rejected_rows`
 *   et lignes acceptées typées en chaînes décimales (`quantity`, `unit_price`,
 *   `purchase_price`, `sale_price`, `total_variance`, …), drapeaux
 *   `is_duplicate` / `total_mismatch`, résumé `summary` (totaux déclarés /
 *   recomputés et écarts). Aucun champ n’est inventé ici : seuls ceux-là sont lus.
 * - import confirmé (`POST /api/documents/import-products`) : lignes
 *   `{ name, purchase_price, sale_price, unit_price, category, unit }`
 *   revalidées côté serveur ; la quantité n’est jamais envoyée (l’import ne
 *   crée aucun stock), les prix doivent être des entiers XOF >= 0 ou absents.
 *
 * Fonctions pures, sans DOM ni réseau : testables avec `node --test`.
 */

function cleanText(value) {
  if (value === null || value === undefined) return null
  const cleaned = String(value).replace(/\s+/g, ' ').trim()
  return cleaned || null
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

/**
 * Détail d’un prix saisi ou lu dans l’aperçu.
 * Vide -> absent valide. Entier >= 0 (séparateurs d’espaces / milliers FR,
 * décimales nulles type « 1500,00 ») -> valeur entière. Tout le reste
 * (négatif, fractionnaire, texte) -> invalide, valeur absente : le serveur
 * revalide chaque ligne, le client ne tronque jamais un prix fractionnaire.
 */
export function parsePriceDetail(value) {
  if (value === null || value === undefined) {
    return { value: null, valid: true, empty: true }
  }
  if (typeof value === 'boolean') return { value: null, valid: false, empty: false }
  if (typeof value === 'number') {
    const ok = Number.isFinite(value) && Number.isInteger(value) && value >= 0 && Number.isSafeInteger(value)
    return { value: ok ? value : null, valid: ok, empty: false }
  }
  if (typeof value !== 'string') return { value: null, valid: false, empty: false }

  // Espaces (dont insécables), apostrophes et suffixe monétaire sont ignorés,
  // comme le fait le parseur backend des montants.
  let text = value.replace(/[\s  ']/g, '').replace(/(fcfa|f\s*cfa|cfa)$/i, '')
  if (!text) return { value: null, valid: true, empty: true }
  if (text.startsWith('+')) text = text.slice(1)
  if (!text || text.startsWith('-') || !/^\d[\d.,]*$/.test(text)) {
    return { value: null, valid: false, empty: false }
  }

  let decimalText = text
  if (text.includes(',') && text.includes('.')) {
    // Dernier séparateur = décimal, l’autre = milliers (« 1.500,50 »).
    if (text.lastIndexOf(',') > text.lastIndexOf('.')) {
      decimalText = text.replace(/\./g, '').replace(',', '.')
    } else {
      decimalText = text.replace(/,/g, '')
    }
  } else if (text.includes(',')) {
    // « 1,500 » = milliers pour un montant ; « 1500,50 » = décimal.
    decimalText = /^\d{1,3}(,\d{3})+$/.test(text) ? text.replace(/,/g, '') : text.replace(',', '.')
  } else if (text.includes('.') && /^\d{1,3}(\.\d{3})+$/.test(text)) {
    decimalText = text.replace(/\./g, '')
  }
  if (!/^\d+(\.\d+)?$/.test(decimalText)) return { value: null, valid: false, empty: false }
  const amount = Number(decimalText)
  const ok = Number.isFinite(amount) && Number.isInteger(amount) && amount >= 0 && Number.isSafeInteger(amount)
  return { value: ok ? amount : null, valid: ok, empty: false }
}

/** Prix entier >= 0, ou `null` quand il est absent ou invalide (« filtré »). */
export function parsePriceInput(value) {
  return parsePriceDetail(value).value
}

export function isValidPriceInput(value) {
  return parsePriceDetail(value).valid
}

/** Clé stable d’une ligne d’aperçu : feuille + numéro de ligne source. */
export function rowKey(row, index = 0) {
  if (!isPlainObject(row)) return `row-${index}`
  const sheet = cleanText(row.sheet) || ''
  const number = row.source_row_number ?? index
  return `${sheet}#${number}`
}

function editablePrice(value) {
  return value === null || value === undefined ? '' : String(value)
}

/**
 * Transforme les lignes acceptées de l’aperçu en lignes éditables : tous les
 * champs en texte (les prix sont conservés tels que renvoyés par le service),
 * sélectionnées par défaut. La quantité reste celle du document, en lecture
 * seule côté page — elle ne fera jamais partie du payload d’import.
 */
export function buildEditableRows(rows) {
  if (!Array.isArray(rows)) return []
  return rows.filter(isPlainObject).map((row, index) => ({
    key: rowKey(row, index),
    sheet: row.sheet ?? '',
    source_row_number: row.source_row_number ?? null,
    product_name: cleanText(row.product_name ?? row.name) || '',
    quantity: row.quantity ?? null,
    unit_price: editablePrice(row.unit_price),
    purchase_price: editablePrice(row.purchase_price),
    sale_price: editablePrice(row.sale_price),
    category: cleanText(row.category) || '',
    unit: cleanText(row.unit) || '',
    is_duplicate: Boolean(row.is_duplicate),
    duplicate_of_row_number: row.duplicate_of_row_number ?? null,
    total_mismatch: row.total_mismatch ?? null,
    total_variance: row.total_variance ?? null,
    warnings: Array.isArray(row.warnings) ? [...row.warnings] : [],
    selected: true,
  }))
}

function editForRow(edits, key, index) {
  if (Array.isArray(edits)) {
    const byIndex = edits[index]
    return isPlainObject(byIndex) ? byIndex : null
  }
  if (isPlainObject(edits)) {
    const byKey = edits[key] ?? edits[String(index)]
    return isPlainObject(byKey) ? byKey : null
  }
  return null
}

function isSelectedRow(selected, row, edit, key, index) {
  if (selected !== null && selected !== undefined) {
    if (selected instanceof Set) {
      return selected.has(key) || selected.has(index) || selected.has(String(index))
    }
    if (Array.isArray(selected)) {
      if (selected.includes(key) || selected.includes(index)) return true
      if (typeof selected[index] === 'boolean') return selected[index]
      return false
    }
    if (isPlainObject(selected)) {
      if (key in selected) return Boolean(selected[key])
      if (String(index) in selected) return Boolean(selected[String(index)])
      if (row.source_row_number != null && String(row.source_row_number) in selected) {
        return Boolean(selected[String(row.source_row_number)])
      }
      return false
    }
    return Boolean(selected)
  }
  if (typeof row.selected === 'boolean') return row.selected
  if (edit && typeof edit.selected === 'boolean') return edit.selected
  return true
}

/**
 * Lignes prêtes pour `POST /import-products`, après relecture humaine.
 *
 * `rows` : lignes d’aperçu ou lignes éditables (`buildEditableRows`).
 * `options.edits` : carte `clé de ligne -> corrections partielles`
 *   (`product_name`/`name`, `purchase_price`, `sale_price`, `unit_price`,
 *   `category`, `unit`) ou tableau aligné sur `rows`.
 * `options.selected` : `Set`/tableau de clés (ou d’index) inclus, tableau de
 *   booléens aligné, ou carte clé -> booléen. Sans sélection explicite, la
 *   propriété `selected` d’une ligne éditable prime, sinon tout est inclus.
 *
 * Règles : ligne décochée exclue ; nom vide après nettoyage exclu ; prix
 * invalides ou fractionnaires ramenés à `null` (absent) ; jamais de quantité.
 */
export function buildImportRows(rows, { edits = null, selected = null } = {}) {
  if (!Array.isArray(rows)) return []
  const payload = []
  rows.forEach((row, index) => {
    if (!isPlainObject(row)) return
    // Une ligne rejetée de l’aperçu n’est jamais importable.
    if (Array.isArray(row.reasons) && row.reasons.length) return

    const key = row.key || rowKey(row, index)
    const edit = editForRow(edits, key, index)
    if (!isSelectedRow(selected, row, edit, key, index)) return

    const has = (field) => Boolean(edit) && field in edit
    const name = cleanText(
      has('product_name') || has('name')
        ? (edit.product_name ?? edit.name)
        : (row.product_name ?? row.name),
    )
    if (!name) return

    const priceFrom = (field) => parsePriceInput(has(field) ? edit[field] : row[field])
    payload.push({
      name,
      purchase_price: priceFrom('purchase_price'),
      sale_price: priceFrom('sale_price'),
      // Conservé tel quel : sans prix de vente, le serveur en fait le prix
      // de vente (comportement documenté de la route d’import).
      unit_price: priceFrom('unit_price'),
      category: cleanText(has('category') ? edit.category : row.category),
      unit: cleanText(has('unit') ? edit.unit : row.unit),
    })
  })
  return payload
}

export const IMPORT_STATUS_LABELS = {
  created: 'Créé',
  skipped_exact_duplicate: 'Doublon exact sauté',
  probable_duplicate: 'Doublon probable signalé',
  rejected: 'Rejeté',
}

const IMPORT_STATUS_ORDER = [
  'created',
  'skipped_exact_duplicate',
  'probable_duplicate',
  'rejected',
]

function normalizeResult(result, index) {
  const status = IMPORT_STATUS_ORDER.includes(result?.status) ? result.status : 'unknown'
  return {
    row: result?.row ?? index + 1,
    status,
    label: IMPORT_STATUS_LABELS[status] || 'Statut inconnu',
    reason: result?.reason ?? null,
    name: cleanText(result?.name),
    product_id: result?.product_id ?? null,
    existing_product_id: result?.existing_product_id ?? null,
    category_requested: cleanText(result?.category_requested),
    category_unresolved: Boolean(result?.category_unresolved),
  }
}

/**
 * Résumé FR des résultats d’import. Accepte le tableau `results`, la réponse
 * complète `{ summary, results }`, ou un simple résumé `{ total, created, … }`.
 */
export function summarizeImportResults(input) {
  const results = Array.isArray(input)
    ? input
    : (Array.isArray(input?.results) ? input.results : [])
  const summary = isPlainObject(input?.summary) ? input.summary : null
  const items = results.filter(isPlainObject).map(normalizeResult)

  const counts = { created: 0, skipped_exact_duplicate: 0, probable_duplicate: 0, rejected: 0, unknown: 0 }
  if (items.length) {
    for (const item of items) counts[item.status] += 1
  } else if (summary) {
    for (const status of IMPORT_STATUS_ORDER) counts[status] = Number(summary[status]) || 0
  }

  const total = items.length || Number(summary?.total) || IMPORT_STATUS_ORDER.reduce((sum, s) => sum + counts[s], 0)
  const countRows = IMPORT_STATUS_ORDER.map((status) => ({
    status,
    count: counts[status],
    label: IMPORT_STATUS_LABELS[status],
  }))
  if (counts.unknown > 0) {
    countRows.push({ status: 'unknown', count: counts.unknown, label: 'Statut inconnu' })
  }

  return {
    total,
    created: counts.created,
    skipped_exact_duplicate: counts.skipped_exact_duplicate,
    probable_duplicate: counts.probable_duplicate,
    rejected: counts.rejected,
    unknown: counts.unknown,
    labels: { ...IMPORT_STATUS_LABELS },
    counts: countRows,
    items,
  }
}

export function detectedKindLabel(kind) {
  if (kind === 'csv') return 'CSV'
  if (kind === 'xlsx') return 'Excel (XLSX)'
  if (kind === 'unknown') return 'Format non reconnu'
  return kind ? String(kind) : 'Format non reconnu'
}

/** Message FR lisible pour un échec d’aperçu ou d’import (statut HTTP si présent). */
export function documentImportErrorMessage(error) {
  const hasStatus = typeof error?.status === 'number'
  const status = hasStatus ? error.status : 0
  if (status === 403) {
    return 'Accès refusé : votre rôle ne permet pas d’importer des produits dans ce commerce. Demandez à un responsable.'
  }
  if (status === 404) {
    return 'Commerce introuvable ou inaccessible : vérifiez que vous êtes bien connecté avec un compte membre de ce commerce.'
  }
  if (status === 413) {
    return 'Document trop volumineux : choisissez un fichier plus petit.'
  }
  if (status === 422) {
    return 'Le document envoyé est invalide. Choisissez un fichier CSV, TSV ou Excel (XLSX) lisible.'
  }
  if (error?.isNetwork || (hasStatus && status === 0)) {
    return 'Impossible de joindre le serveur. Vérifiez votre connexion puis réessayez.'
  }
  if (typeof error?.message === 'string' && error.message.trim()) return error.message
  return 'Un problème est survenu. Réessayez dans un instant.'
}
