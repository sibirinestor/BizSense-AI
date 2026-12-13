import { useMemo, useState } from 'react'
import { PageHeader, Stat } from '../components/ui.jsx'
import { useRouter } from '../lib/router.jsx'
import { useStore } from '../lib/store.jsx'
import { documentsApi } from '../lib/api.js'
import { formatFCFA } from '../lib/format.js'
import {
  buildEditableRows,
  buildImportRows,
  detectedKindLabel,
  documentImportErrorMessage,
  isValidPriceInput,
  summarizeImportResults,
} from '../lib/documentImport.js'

const COLUMN_LABELS_FR = {
  product_name: 'Produit',
  quantity: 'Quantité',
  unit_price: 'Prix unitaire',
  purchase_price: 'Prix d’achat',
  sale_price: 'Prix de vente',
  total: 'Total',
  category: 'Catégorie',
  unit: 'Unité',
  supplier: 'Fournisseur',
  client: 'Client',
  date: 'Date',
  reference: 'Référence',
}

function moneyLabel(summary, xofKey, rawKey) {
  if (summary?.[xofKey] !== null && summary?.[xofKey] !== undefined) {
    return formatFCFA(summary[xofKey])
  }
  const raw = summary?.[rawKey]
  return raw === null || raw === undefined || raw === '' ? null : String(raw)
}

function resultReasonText(item) {
  switch (item.reason) {
    case 'created':
      return 'Produit créé dans le catalogue.'
    case 'exact_duplicate':
      return 'Un produit du même nom existe déjà : ligne sautée, rien n’a été modifié.'
    case 'probable_duplicate':
      return 'Un produit proche existe déjà : aucun produit créé, vérifiez le catalogue.'
    case 'invalid_name':
      return 'Nom invalide ou manquant.'
    case 'name_too_long':
      return 'Nom trop long.'
    case 'invalid_purchase_price':
      return 'Prix d’achat invalide.'
    case 'invalid_sale_price':
      return 'Prix de vente invalide.'
    case 'invalid_unit_price':
      return 'Prix unitaire invalide.'
    case 'invalid_unit':
      return 'Unité invalide.'
    case 'invalid_category':
      return 'Catégorie invalide.'
    case 'invalid_row':
      return 'Ligne invalide.'
    default:
      if (!item.reason) return ''
      return item.reason.includes(',')
        ? 'Ligne rejetée : le serveur n’a pas pu l’importer.'
        : item.reason
  }
}

function resultBadgeClass(status) {
  if (status === 'created') return 'badge badge--ok'
  if (status === 'rejected') return 'badge badge--danger'
  return 'badge badge--warn'
}

function rejectedRowLabel(raw) {
  if (!raw || typeof raw !== 'object') return '·'
  const preferred = raw.product_name || raw.name || raw.produit
  if (preferred) return String(preferred)
  const first = Object.values(raw).find((value) => value !== '' && value !== null && value !== undefined)
  return first ? String(first) : '·'
}

export default function DocumentImport() {
  const { isLive, businessId, refresh, notify } = useStore()
  const { navigate } = useRouter()

  const [selectedFilename, setSelectedFilename] = useState('')
  const [preview, setPreview] = useState(null)
  const [editableRows, setEditableRows] = useState([])
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [importBusy, setImportBusy] = useState(false)
  const [importError, setImportError] = useState('')
  const [importResult, setImportResult] = useState(null)

  const payloadRows = useMemo(() => buildImportRows(editableRows), [editableRows])
  const importSummary = useMemo(
    () => (importResult ? summarizeImportResults(importResult) : null),
    [importResult],
  )

  const invalidPriceRows = useMemo(
    () =>
      editableRows.filter(
        (row) =>
          row.selected &&
          row.product_name.trim() &&
          (!isValidPriceInput(row.purchase_price) ||
            !isValidPriceInput(row.sale_price) ||
            !isValidPriceInput(row.unit_price)),
      ).length,
    [editableRows],
  )
  const unnamedSelectedRows = useMemo(
    () => editableRows.filter((row) => row.selected && !row.product_name.trim()).length,
    [editableRows],
  )

  if (!isLive) {
    return (
      <>
        <PageHeader
          eyebrow="Documents importés"
          title="Importez vos produits depuis un document."
          subtitle="Un fichier CSV ou Excel devient une liste de produits à relire avant création."
        />
        <section className="card" aria-labelledby="doc-demo-title">
          <h2 className="card-title" id="doc-demo-title">
            Import de produits depuis un document.
          </h2>
          <p className="card-sub">
            Déposez un CSV, un TSV ou un fichier Excel (XLSX), relisez les lignes détectées, puis
            confirmez : seuls les produits choisis sont créés, sans aucun stock importé.
          </p>
          <div className="mode-banner" role="status" style={{ marginTop: 16 }}>
            <span className="badge badge--neutral">Mode démo</span>
            <p>
              Cet import est disponible avec un compte réel. En démo, aucun fichier n’est lu et
              aucun appel au serveur n’est effectué.
            </p>
          </div>
        </section>
      </>
    )
  }

  const summary = preview?.summary ?? {}
  const rejectedRows = Array.isArray(preview?.rejected_rows) ? preview.rejected_rows : []
  const isUnknown = preview?.detected_kind === 'unknown'
  const rowsAccepted = summary.rows_accepted ?? editableRows.length
  const rowsRejected = summary.rows_rejected ?? rejectedRows.length
  const duplicateRows = summary.duplicate_rows ?? preview?.duplicate_count ?? null
  const declaredTotal = moneyLabel(summary, 'declared_total_xof', 'declared_total')
  const recomputedTotal = moneyLabel(summary, 'recomputed_total_xof', 'recomputed_total')
  const detectedTotals = moneyLabel(summary, 'detected_line_totals_sum_xof', 'detected_line_totals_sum')
  const mappedEntries = Object.entries(preview?.mapped_columns ?? {})
  const allSelected = editableRows.length > 0 && editableRows.every((row) => row.selected)

  function updateRow(key, field, value) {
    setEditableRows((rows) => rows.map((row) => (row.key === key ? { ...row, [field]: value } : row)))
  }

  function toggleAll(checked) {
    setEditableRows((rows) => rows.map((row) => ({ ...row, selected: checked })))
  }

  async function onFileChosen(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setSelectedFilename(file.name)
    setPreview(null)
    setEditableRows([])
    setPreviewError('')
    setImportError('')
    setImportResult(null)
    setConfirming(false)
    setPreviewBusy(true)
    try {
      const data = await documentsApi.previewDocument(file, businessId)
      setPreview(data)
      setEditableRows(buildEditableRows(data?.rows))
    } catch (error) {
      setPreviewError(documentImportErrorMessage(error))
    } finally {
      setPreviewBusy(false)
    }
  }

  async function confirmImport() {
    if (!payloadRows.length || importBusy) return
    setImportBusy(true)
    setImportError('')
    try {
      const data = await documentsApi.importProducts(businessId, {
        filename: preview?.filename || selectedFilename || '',
        rows: payloadRows,
      })
      setImportResult(data)
      setConfirming(false)
      try {
        await refresh()
      } catch {
        // Le détail de l’import reste affiché même si le rechargement échoue.
      }
      const résumé = summarizeImportResults(data)
      if (notify) {
        notify(
          'Import terminé',
          résumé.created > 0
            ? `${résumé.created} produit${résumé.created > 1 ? 's créés' : ' créé'} dans votre catalogue.`
            : 'Aucun produit créé : consultez le détail ligne par ligne ci-dessous.',
        )
      }
    } catch (error) {
      setImportError(documentImportErrorMessage(error))
      setConfirming(false)
    } finally {
      setImportBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Documents importés"
        title="Importez vos produits depuis un document."
        subtitle="Relisez les lignes détectées, corrigez-les, puis confirmez : rien n’est créé avant votre accord."
      />

      <section className="card" aria-labelledby="doc-upload-title">
        <h2 className="card-title" id="doc-upload-title">
          1. Choisir un document.
        </h2>
        <p className="card-sub">
          CSV, TSV ou Excel (XLSX). L’aperçu ne crée aucun produit et n’écrit aucun stock : il sert
          uniquement à vérifier ce que le document contient.
        </p>
        <div className="field" style={{ marginTop: 16, maxWidth: 520 }}>
          <label htmlFor="doc-file">Document à importer</label>
          <input
            id="doc-file"
            className="input"
            type="file"
            accept=".csv,.tsv,.xlsx"
            onChange={onFileChosen}
            disabled={previewBusy || importBusy || !businessId}
            aria-describedby="doc-file-hint"
          />
          <p className="field-hint" id="doc-file-hint">
            Formats acceptés : .csv, .tsv, .xlsx. Les PDF et les images ne sont pas encore lus ici.
          </p>
        </div>
        {!businessId && (
          <p className="tiny" role="alert" style={{ marginTop: 10 }}>
            Commerce introuvable : reconnectez-vous pour importer des produits.
          </p>
        )}
        {previewBusy && (
          <p role="status" aria-live="polite" style={{ marginTop: 12 }}>
            Lecture du document… Aucun produit n’est créé.
          </p>
        )}
        {selectedFilename && !previewBusy && (
          <p className="tiny" style={{ marginTop: 10 }}>
            Fichier : {selectedFilename}
          </p>
        )}
      </section>

      {previewError && (
        <div className="mode-banner mode-banner--error mt-gap" role="alert">
          <span className="badge badge--danger">Lecture impossible</span>
          <p>{previewError}</p>
        </div>
      )}

      {preview && isUnknown && (
        <div className="mode-banner mode-banner--error mt-gap" role="alert">
          <span className="badge badge--danger">Format non reconnu</span>
          <p>
            Format non reconnu : ce document n’a pas pu être lu comme un tableau CSV, TSV ou Excel
            (XLSX). Les PDF et images ne sont pas encore pris en charge ici.
          </p>
          {Array.isArray(preview.errors) && preview.errors.length > 0 && (
            <p className="tiny">{preview.errors.join(' · ')}</p>
          )}
        </div>
      )}

      {preview && !isUnknown && (
        <>
          <div className="grid grid--4 mt-gap" aria-label="Résumé de l’aperçu">
            <Stat
              label="Type détecté"
              value={detectedKindLabel(preview.detected_kind)}
              foot={preview.filename || selectedFilename || undefined}
            />
            <Stat label="Lignes acceptées" value={rowsAccepted} foot="Relisables ci-dessous" />
            <Stat label="Lignes rejetées" value={rowsRejected} foot="Motif affiché plus bas" />
            <Stat
              label="Doublons dans le document"
              value={duplicateRows ?? '·'}
              foot={duplicateRows ? 'Signalés dans le tableau' : 'Aucun signalé'}
            />
          </div>

          {(declaredTotal || recomputedTotal || detectedTotals) && (
            <section className="card mt-gap" aria-labelledby="doc-totals-title">
              <h2 className="card-title" id="doc-totals-title">
                Totaux du document.
              </h2>
              <p className="card-sub">
                Le total déclaré n’est jamais corrigé silencieusement : tout écart est signalé.
              </p>
              <div style={{ marginTop: 12 }}>
                {declaredTotal && (
                  <div className="toggle-row" style={{ alignItems: 'center' }}>
                    <p className="toggle-row__title">Total déclaré dans le document</p>
                    <span className="cell-num">{declaredTotal}</span>
                  </div>
                )}
                {recomputedTotal && (
                  <div className="toggle-row" style={{ alignItems: 'center' }}>
                    <p className="toggle-row__title">Total recomputé (quantité × prix unitaire)</p>
                    <span className="cell-num">{recomputedTotal}</span>
                  </div>
                )}
                {detectedTotals && (
                  <div className="toggle-row" style={{ alignItems: 'center' }}>
                    <p className="toggle-row__title">Somme des totaux de ligne lus</p>
                    <span className="cell-num">{detectedTotals}</span>
                  </div>
                )}
              </div>
              {(summary.total_mismatch === true || summary.has_mismatches === true) && (
                <p role="status" style={{ marginTop: 12, fontSize: 13, fontWeight: 600 }}>
                  Écart de totaux détecté : vérifiez les lignes signalées avant de confirmer.
                </p>
              )}
              {(summary.truncated === true || preview.truncated === true) && (
                <p className="tiny" role="status" style={{ marginTop: 8 }}>
                  Document tronqué à l’analyse : toutes les lignes n’ont peut-être pas été lues.
                </p>
              )}
            </section>
          )}

          {Array.isArray(preview.errors) && preview.errors.length > 0 && (
            <div className="mode-banner mode-banner--error mt-gap" role="alert">
              <span className="badge badge--danger">Points à vérifier</span>
              <p>{preview.errors.join(' · ')}</p>
            </div>
          )}

          {mappedEntries.length > 0 && (
            <p className="tiny mt-gap">
              Colonnes reconnues :{' '}
              {mappedEntries
                .map(([canonical, original]) => `${original} → ${COLUMN_LABELS_FR[canonical] || canonical}`)
                .join(' · ')}
            </p>
          )}

          <section className="card mt-gap" aria-labelledby="doc-rows-title" aria-busy={importBusy}>
            <h2 className="card-title" id="doc-rows-title">
              2. Relire et corriger les lignes.
            </h2>
            <p className="card-sub">
              Décochez une ligne pour l’exclure de l’import. La quantité est lue dans le document
              mais n’est jamais importée : aucun stock ne sera créé.
            </p>

            {editableRows.length === 0 ? (
              <p className="tiny" style={{ marginTop: 14 }}>
                Aucune ligne acceptée dans ce document.
              </p>
            ) : (
              <>
                <div className="table-wrap" style={{ marginTop: 14 }}>
                  <table className="table" style={{ minWidth: 760 }}>
                    <thead>
                      <tr>
                        <th style={{ width: 48 }}>
                          <input
                            type="checkbox"
                            checked={allSelected}
                            onChange={(e) => toggleAll(e.target.checked)}
                            disabled={importBusy}
                            aria-label="Inclure toutes les lignes"
                          />
                        </th>
                        <th>Produit</th>
                        <th>Qté</th>
                        <th>Prix d’achat</th>
                        <th>Prix de vente</th>
                        <th>Catégorie</th>
                        <th>Unité</th>
                      </tr>
                    </thead>
                    <tbody>
                      {editableRows.map((row) => {
                        const label = row.product_name.trim() || 'cette ligne'
                        const purchaseInvalid =
                          row.purchase_price !== '' && !isValidPriceInput(row.purchase_price)
                        const saleInvalid =
                          row.sale_price !== '' && !isValidPriceInput(row.sale_price)
                        return (
                          <tr key={row.key} style={row.selected ? undefined : { opacity: 0.55 }}>
                            <td>
                              <input
                                type="checkbox"
                                checked={row.selected}
                                onChange={(e) => updateRow(row.key, 'selected', e.target.checked)}
                                disabled={importBusy}
                                aria-label={`Inclure ${label} dans l’import`}
                              />
                            </td>
                            <td>
                              <input
                                className="input"
                                style={{ minWidth: 170 }}
                                value={row.product_name}
                                onChange={(e) => updateRow(row.key, 'product_name', e.target.value)}
                                disabled={importBusy}
                                maxLength={160}
                                placeholder="Nom du produit"
                                aria-label={`Produit — ligne ${label}`}
                              />
                              {row.is_duplicate && (
                                <div style={{ marginTop: 6 }}>
                                  <span className="badge badge--warn">Doublon dans le document</span>
                                  {row.duplicate_of_row_number !== null && (
                                    <div className="cell-sub">
                                      Même ligne qu’en n° {row.duplicate_of_row_number}
                                    </div>
                                  )}
                                </div>
                              )}
                              {row.total_mismatch === true && (
                                <div className="cell-sub" role="status">
                                  Écart de total sur cette ligne
                                  {row.total_variance !== null && row.total_variance !== undefined
                                    ? ` (écart : ${row.total_variance})`
                                    : ''}
                                </div>
                              )}
                              {row.selected && !row.product_name.trim() && (
                                <div className="cell-sub" role="status">
                                  Sans nom : exclue de l’import.
                                </div>
                              )}
                            </td>
                            <td className="muted" aria-label={`Quantité lue dans le document : ${row.quantity ?? '·'}`}>
                              {row.quantity ?? '·'}
                            </td>
                            <td>
                              <input
                                className="input"
                                style={{ minWidth: 110 }}
                                inputMode="numeric"
                                value={row.purchase_price}
                                onChange={(e) => updateRow(row.key, 'purchase_price', e.target.value)}
                                disabled={importBusy}
                                placeholder="Facultatif"
                                aria-label={`Prix d’achat de ${label}`}
                                aria-invalid={purchaseInvalid || undefined}
                              />
                              {purchaseInvalid && (
                                <div className="cell-sub" role="status">
                                  Prix invalide : traité comme absent.
                                </div>
                              )}
                            </td>
                            <td>
                              <input
                                className="input"
                                style={{ minWidth: 110 }}
                                inputMode="numeric"
                                value={row.sale_price}
                                onChange={(e) => updateRow(row.key, 'sale_price', e.target.value)}
                                disabled={importBusy}
                                placeholder="Facultatif"
                                aria-label={`Prix de vente de ${label}`}
                                aria-invalid={saleInvalid || undefined}
                              />
                              {saleInvalid && (
                                <div className="cell-sub" role="status">
                                  Prix invalide : traité comme absent.
                                </div>
                              )}
                              {!saleInvalid &&
                                row.sale_price === '' &&
                                row.unit_price !== '' && (
                                  <div className="cell-sub">
                                    Prix unitaire du document : {row.unit_price}
                                  </div>
                                )}
                            </td>
                            <td>
                              <input
                                className="input"
                                style={{ minWidth: 130 }}
                                value={row.category}
                                onChange={(e) => updateRow(row.key, 'category', e.target.value)}
                                disabled={importBusy}
                                placeholder="Sans catégorie"
                                aria-label={`Catégorie de ${label}`}
                              />
                            </td>
                            <td>
                              <input
                                className="input"
                                style={{ minWidth: 90 }}
                                value={row.unit}
                                onChange={(e) => updateRow(row.key, 'unit', e.target.value)}
                                disabled={importBusy}
                                placeholder="pièce"
                                maxLength={32}
                                aria-label={`Unité de ${label}`}
                              />
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>

                {importError && (
                  <div className="mode-banner mode-banner--error" role="alert" style={{ marginTop: 16 }}>
                    <span className="badge badge--danger">Import impossible</span>
                    <p>{importError}</p>
                  </div>
                )}

                <div style={{ marginTop: 18 }}>
                  <h3 style={{ fontSize: 15, margin: 0 }}>3. Confirmer l’import.</h3>
                  <p className="tiny" style={{ marginTop: 6 }}>
                    {payloadRows.length} ligne{payloadRows.length > 1 ? 's' : ''} prête
                    {payloadRows.length > 1 ? 's' : ''} à importer
                    {unnamedSelectedRows > 0
                      ? ` — ${unnamedSelectedRows} ligne${unnamedSelectedRows > 1 ? 's' : ''} sans nom sera${unnamedSelectedRows > 1 ? 'ront' : ''} exclue${unnamedSelectedRows > 1 ? 's' : ''}.`
                      : '.'}
                  </p>

                  {!confirming ? (
                    <button
                      type="button"
                      className="btn btn--primary"
                      style={{ marginTop: 12 }}
                      disabled={payloadRows.length === 0 || importBusy}
                      onClick={() => setConfirming(true)}
                    >
                      Importer les produits sélectionnés
                    </button>
                  ) : (
                    <div role="group" aria-label="Confirmation de l’import" style={{ marginTop: 12 }}>
                      <p role="status" style={{ fontSize: 13.5 }}>
                        Confirmer l’import de <strong>{payloadRows.length} produit{payloadRows.length > 1 ? 's' : ''}</strong>{' '}
                        dans votre catalogue ? Aucune quantité ne sera importée et aucun stock ne
                        sera créé. Les doublons exacts seront sautés par le serveur.
                      </p>
                      {invalidPriceRows > 0 && (
                        <p className="tiny" role="status" style={{ marginTop: 6 }}>
                          {invalidPriceRows} ligne{invalidPriceRows > 1 ? 's' : ''} comporte un prix
                          invalide : il sera traité comme absent.
                        </p>
                      )}
                      <div className="row" style={{ gap: 10, marginTop: 12, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn--primary"
                          disabled={importBusy || payloadRows.length === 0}
                          onClick={confirmImport}
                        >
                          {importBusy ? 'Import en cours…' : 'Confirmer l’import'}
                        </button>
                        <button
                          type="button"
                          className="btn btn--soft"
                          disabled={importBusy}
                          onClick={() => setConfirming(false)}
                        >
                          Annuler
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </>
            )}
          </section>

          {rejectedRows.length > 0 && (
            <section className="card mt-gap" aria-labelledby="doc-rejected-title">
              <h2 className="card-title" id="doc-rejected-title">
                Lignes rejetées par l’aperçu.
              </h2>
              <p className="card-sub">Ces lignes ne seront pas importées. Elles sont affichées pour contrôle.</p>
              <div className="table-wrap" style={{ marginTop: 12 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Ligne</th>
                      <th>Contenu lu</th>
                      <th>Raison</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rejectedRows.map((row, index) => (
                      <tr key={`${row.sheet ?? 'rejetée'}-${row.source_row_number ?? index}`}>
                        <td className="muted">{row.source_row_number ?? '·'}</td>
                        <td>{rejectedRowLabel(row.raw)}</td>
                        <td className="muted">
                          {Array.isArray(row.reasons) && row.reasons.length
                            ? row.reasons.join(', ')
                            : '·'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}

      {importResult && importSummary && (
        <section className="card mt-gap" aria-labelledby="doc-results-title">
          <div className="row row--between" style={{ alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
            <div>
              <h2 className="card-title" id="doc-results-title">
                Résultat de l’import.
              </h2>
              <p className="card-sub">
                {importSummary.total} ligne{importSummary.total > 1 ? 's' : ''} traitée
                {importSummary.total > 1 ? 's' : ''} par le serveur.
              </p>
            </div>
            <button type="button" className="btn btn--primary" onClick={() => navigate('/catalogue')}>
              Voir le catalogue
            </button>
          </div>

          <div className="grid grid--4 mt-gap">
            {importSummary.counts.slice(0, 4).map((count) => (
              <Stat key={count.status} label={count.label} value={count.count} />
            ))}
          </div>

          <div className="table-wrap" style={{ marginTop: 16 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Ligne</th>
                  <th>Produit</th>
                  <th>Statut</th>
                  <th>Détail</th>
                </tr>
              </thead>
              <tbody>
                {importSummary.items.map((item) => (
                  <tr key={`${item.row}-${item.status}`}>
                    <td className="muted">{item.row}</td>
                    <td className="cell-strong">{item.name || '·'}</td>
                    <td>
                      <span className={resultBadgeClass(item.status)}>{item.label}</span>
                    </td>
                    <td className="muted">
                      {resultReasonText(item)}
                      {item.category_unresolved && item.category_requested && (
                        <span>
                          {' '}
                          Catégorie « {item.category_requested} » introuvable : produit créé sans
                          catégorie (aucune catégorie n’a été créée).
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  )
}
