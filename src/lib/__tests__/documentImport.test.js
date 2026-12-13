import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildEditableRows,
  buildImportRows,
  detectedKindLabel,
  documentImportErrorMessage,
  isValidPriceInput,
  parsePriceDetail,
  parsePriceInput,
  summarizeImportResults,
} from '../documentImport.js'

const PREVIEW_ROWS = [
  {
    sheet: 'csv',
    source_row_number: 2,
    product_name: 'Riz',
    quantity: '2',
    unit_price: '1000',
    purchase_price: '1000',
    sale_price: '1500',
    category: 'Épicerie',
    unit: 'kg',
    is_duplicate: false,
  },
  {
    sheet: 'csv',
    source_row_number: 3,
    product_name: 'Huile',
    quantity: '1',
    unit_price: null,
    purchase_price: null,
    sale_price: '2600',
    category: null,
    unit: null,
    is_duplicate: true,
    duplicate_of_row_number: 2,
  },
]

test('prix texte « 1 500 » -> 1500 (espaces, NBSP, milliers, décimale nulle)', () => {
  assert.equal(parsePriceInput('1 500'), 1500)
  assert.equal(parsePriceInput('1 500'), 1500)
  assert.equal(parsePriceInput('1,500'), 1500)
  assert.equal(parsePriceInput('1500,00'), 1500)
  assert.equal(parsePriceInput('1500.00'), 1500)
  assert.equal(parsePriceInput(1500), 1500)
})

test('prix absent ou vide -> null, valide', () => {
  assert.deepEqual(parsePriceDetail(''), { value: null, valid: true, empty: true })
  assert.deepEqual(parsePriceDetail(null), { value: null, valid: true, empty: true })
  assert.equal(parsePriceInput('   '), null)
  assert.equal(isValidPriceInput(''), true)
})

test('prix invalide -> null et signalé invalide (négatif, fractionnaire, texte)', () => {
  for (const bad of ['-10', 'abc', '1500.50', '2,5', -5, 12.5, true]) {
    assert.equal(parsePriceInput(bad), null, String(bad))
    assert.equal(isValidPriceInput(bad), false, String(bad))
  }
})

test('montant « 1.500 » lu comme milliers (convention monétaire du service)', () => {
  assert.equal(parsePriceInput('1.500'), 1500)
  assert.equal(parsePriceInput('1.500,00'), 1500)
})

test('buildImportRows sans option : toutes les lignes, jamais de quantité', () => {
  const rows = buildImportRows(PREVIEW_ROWS)
  assert.equal(rows.length, 2)
  assert.deepEqual(rows[0], {
    name: 'Riz',
    purchase_price: 1000,
    sale_price: 1500,
    unit_price: 1000,
    category: 'Épicerie',
    unit: 'kg',
  })
  assert.deepEqual(rows[1], {
    name: 'Huile',
    purchase_price: null,
    sale_price: 2600,
    unit_price: null,
    category: null,
    unit: null,
  })
  assert.equal(rows.some((row) => 'quantity' in row), false)
})

test('sélection : une ligne décochée (Set de clés) est exclue', () => {
  const rows = buildImportRows(PREVIEW_ROWS, { selected: new Set(['csv#2']) })
  assert.deepEqual(rows.map((row) => row.name), ['Riz'])
})

test('sélection : carte clé -> booléen et tableau de booléens aligné', () => {
  assert.deepEqual(
    buildImportRows(PREVIEW_ROWS, { selected: { 'csv#2': true, 'csv#3': false } }).map((r) => r.name),
    ['Riz'],
  )
  assert.deepEqual(
    buildImportRows(PREVIEW_ROWS, { selected: [false, true] }).map((r) => r.name),
    ['Huile'],
  )
})

test('édition : nom corrigé et prix texte « 1 800 » -> 1800', () => {
  const rows = buildImportRows(PREVIEW_ROWS, {
    edits: { 'csv#2': { name: 'Riz parfumé', sale_price: '1 800' } },
  })
  assert.equal(rows[0].name, 'Riz parfumé')
  assert.equal(rows[0].sale_price, 1800)
})

test('lignes sans nom (ou nom vidé par l’édition) exclues', () => {
  const rows = buildImportRows([
    { product_name: '   ', sale_price: '100' },
    { product_name: 'Sucre', sale_price: '100' },
    { product_name: 'Sel', sale_price: '100' },
  ], {
    edits: { 2: { product_name: '  ' } },
  })
  assert.deepEqual(rows.map((row) => row.name), ['Sucre'])
})

test('prix invalide dans une ligne ou une édition -> absent (null), ligne conservée', () => {
  const rows = buildImportRows(PREVIEW_ROWS, {
    edits: { 'csv#2': { purchase_price: '-100', sale_price: 'abc' } },
  })
  assert.equal(rows.length, 2)
  assert.equal(rows[0].purchase_price, null)
  assert.equal(rows[0].sale_price, null)
  // Prix fractionnaire lu dans l’aperçu : jamais tronqué silencieusement.
  const fractional = buildImportRows([{ product_name: 'Lait', sale_price: '1500.50' }])
  assert.equal(fractional[0].sale_price, null)
})

test('catégorie et unité nettoyées ; chaîne vide -> null', () => {
  const rows = buildImportRows([
    { product_name: '  Riz   local ', category: '  Épicerie  fine ', unit: '  ', sale_price: 100 },
  ])
  assert.equal(rows[0].name, 'Riz local')
  assert.equal(rows[0].category, 'Épicerie fine')
  assert.equal(rows[0].unit, null)
})

test('buildEditableRows : sélection par défaut, prix en texte, drapeaux conservés', () => {
  const editable = buildEditableRows(PREVIEW_ROWS)
  assert.equal(editable.length, 2)
  assert.equal(editable[0].key, 'csv#2')
  assert.equal(editable[0].selected, true)
  assert.equal(editable[0].sale_price, '1500')
  assert.equal(editable[0].quantity, '2')
  assert.equal(editable[1].purchase_price, '')
  assert.equal(editable[1].is_duplicate, true)
  assert.equal(editable[1].duplicate_of_row_number, 2)
  // Une ligne éditable décochée est exclue par buildImportRows.
  const unchecked = editable.map((row, i) => (i === 0 ? { ...row, selected: false } : row))
  assert.deepEqual(buildImportRows(unchecked).map((row) => row.name), ['Huile'])
})

test('résumé des résultats : compteurs par statut et libellés FR', () => {
  const résumé = summarizeImportResults([
    { row: 1, status: 'created', reason: 'created', name: 'Riz', product_id: 'p1' },
    { row: 2, status: 'skipped_exact_duplicate', reason: 'exact_duplicate', name: 'Sucre' },
    { row: 3, status: 'probable_duplicate', reason: 'probable_duplicate', name: 'Riz parfume' },
    { row: 4, status: 'rejected', reason: 'invalid_sale_price', name: 'Prix invalide' },
  ])
  assert.equal(résumé.total, 4)
  assert.equal(résumé.created, 1)
  assert.equal(résumé.skipped_exact_duplicate, 1)
  assert.equal(résumé.probable_duplicate, 1)
  assert.equal(résumé.rejected, 1)
  assert.deepEqual(résumé.counts.map((c) => c.label), [
    'Créé',
    'Doublon exact sauté',
    'Doublon probable signalé',
    'Rejeté',
  ])
  assert.equal(résumé.items[0].label, 'Créé')
  assert.equal(résumé.items[3].label, 'Rejeté')
})

test('résumé : accepte la réponse complète et compte un statut inconnu', () => {
  const résumé = summarizeImportResults({
    summary: { total: 2, created: 1, skipped_exact_duplicate: 0, probable_duplicate: 0, rejected: 1 },
    results: [
      { row: 1, status: 'created', name: 'Riz' },
      { row: 2, status: 'statut_bizarre', name: 'Surprise' },
    ],
  })
  assert.equal(résumé.created, 1)
  assert.equal(résumé.unknown, 1)
  assert.equal(résumé.items[1].label, 'Statut inconnu')

  const vide = summarizeImportResults([])
  assert.equal(vide.total, 0)
  assert.equal(vide.created, 0)
  assert.deepEqual(vide.items, [])
})

test('messages d’erreur FR selon le statut HTTP', () => {
  assert.match(documentImportErrorMessage({ status: 403 }), /Accès refusé/)
  assert.match(documentImportErrorMessage({ status: 404 }), /inaccessible/)
  assert.match(documentImportErrorMessage({ status: 413 }), /trop volumineux/)
  assert.match(documentImportErrorMessage({ isNetwork: true }), /connexion/)
  assert.match(documentImportErrorMessage(new Error('Session expirée.')), /Session expirée/)
})

test('libellé du type détecté', () => {
  assert.equal(detectedKindLabel('csv'), 'CSV')
  assert.equal(detectedKindLabel('xlsx'), 'Excel (XLSX)')
  assert.equal(detectedKindLabel('unknown'), 'Format non reconnu')
})
