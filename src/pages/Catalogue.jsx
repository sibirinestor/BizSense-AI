import { useMemo, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import ShopPhoto from '../components/ShopPhoto.jsx'
import { EmptyState, Modal, PageHeader, SearchField, Stat } from '../components/ui.jsx'
import { useStore } from '../lib/store.jsx'
import { useRouter } from '../lib/router.jsx'
import { buildProductPayload } from '../lib/productPayload.js'
import { formatFCFA } from '../lib/format.js'
import { catalogApi } from '../lib/api.js'
import {
  STOCK_MOVEMENT_KINDS,
  buildStockMovementPayload,
  stockMovementErrorMessage,
  validateStockMovementInput,
} from '../lib/stockMovement.js'

const UNITS = [
  'pièce', 'kg', 'g', 'gramme', 'litre', 'cl', 'sac', 'carton', 'bidon', 'paquet', 'botte',
  'bouteille', 'bassine', 'panier', 'tas', 'mesure', 'portion', 'lot', 'mètre', 'yard', 'rouleau',
]

const EMPTY_FORM = {
  name: '',
  category_id: '',
  unit: 'pièce',
  purchase_price: '',
  sale_price: '',
  image_url: '',
  track_stock: false,
  quantity: '',
  purchase_unit: '',
  sale_unit: '',
  units_per_package: '',
}

function formatQuantity(value) {
  const number = Number(value)
  return Number.isFinite(number)
    ? number.toLocaleString('fr-FR', { maximumFractionDigits: 3 })
    : '·'
}

const EMPTY_STOCK_FORM = { kind: 'perte', quantity: '', reason: '' }

const STOCK_KIND_HINTS = {
  perte: 'La quantité sera retirée du stock.',
  casse: 'La quantité sera retirée du stock.',
  reception: 'La quantité sera ajoutée au stock.',
  inventaire: 'Indiquez la quantité réellement présente dans la boutique.',
}

function productInitials(name) {
  const words = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (!words.length) return '·'
  return words
    .slice(0, 2)
    .map((word) => word[0])
    .join('')
    .toUpperCase()
}

function ProductThumb({ product }) {
  const [failed, setFailed] = useState(false)
  if (product.imageUrl && !failed) {
    return (
      <img
        className="prod-thumb"
        src={product.imageUrl}
        alt=""
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
      />
    )
  }
  return (
    <span className="prod-thumb prod-thumb--fallback" aria-hidden="true">
      {productInitials(product.name)}
    </span>
  )
}

export default function Catalogue() {
  const {
    products,
    categories,
    dataStatus,
    dataError,
    isLive,
    businessId,
    dispatch,
    refresh,
    createProduct,
    updateProduct,
    toggleProduct,
    createCategory,
    renameCategory,
    deleteCategory,
    notify,
  } = useStore()
  const { navigate } = useRouter()

  const [query, setQuery] = useState('')
  const [onlyActive, setOnlyActive] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)
  const [categoryName, setCategoryName] = useState('')
  const [renaming, setRenaming] = useState(null)
  const [renameValue, setRenameValue] = useState('')
  const [stockProduct, setStockProduct] = useState(null)
  const [stockForm, setStockForm] = useState(EMPTY_STOCK_FORM)
  const [stockError, setStockError] = useState('')
  const [stockBusy, setStockBusy] = useState(false)

  const categoryNameById = useMemo(
    () => Object.fromEntries(categories.map((c) => [c.id, c.name])),
    [categories],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return products
      .filter((p) => (onlyActive ? p.isActive : true))
      .filter((p) => (q ? `${p.name} ${categoryNameById[p.categoryId] || ''}`.toLowerCase().includes(q) : true))
  }, [products, query, onlyActive, categoryNameById])

  const activeCount = products.filter((p) => p.isActive).length
  const loading = dataStatus === 'loading' && !products.length

  function openCreate() {
    setEditing('new')
    setForm(EMPTY_FORM)
    setFormError('')
  }

  function openEdit(product) {
    setEditing(product.id)
    setForm({
      name: product.name,
      category_id: product.categoryId || '',
      unit: product.unit,
      purchase_price: product.purchasePrice === null ? '' : String(product.purchasePrice),
      sale_price: product.salePrice === null ? '' : String(product.salePrice),
      image_url: product.imageUrl || '',
      track_stock: Boolean(product.trackStock),
      quantity: product.quantity === null || product.quantity === undefined ? '' : String(product.quantity),
      purchase_unit: product.purchaseUnit || '',
      sale_unit: product.saleUnit || '',
      units_per_package:
        product.unitsPerPackage === null || product.unitsPerPackage === undefined
          ? ''
          : String(product.unitsPerPackage),
    })
    setFormError('')
  }

  async function submitProduct(event) {
    event.preventDefault()
    const name = form.name.trim()
    if (!name) {
      setFormError('Le nom du produit est obligatoire.')
      return
    }
    if (!form.unit.trim()) {
      setFormError('Indiquez une unité (pièce, kg, litre…).')
      return
    }

    // Création : `initial_quantity` autorisé. Modification : jamais
    // `quantity` (rejetée par le backend) — seul `track_stock` est envoyé.
    const payload = buildProductPayload(form, { isNew: editing === 'new' })

    setBusy(true)
    setFormError('')
    try {
      if (editing === 'new') {
        await createProduct(payload)
        notify('Produit créé', `${name} rejoint votre catalogue.`)
      } else {
        await updateProduct(editing, payload)
        notify('Produit mis à jour', `${name} a été enregistré.`)
      }
      setEditing(null)
    } catch (error) {
      setFormError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function toggle(product) {
    try {
      await toggleProduct(product.id, !product.isActive)
      notify(
        product.isActive ? 'Produit désactivé' : 'Produit réactivé',
        `${product.name} ${product.isActive ? 'ne sera plus proposé' : 'est de nouveau disponible'}.`,
      )
    } catch (error) {
      notify('Action impossible', error.message)
    }
  }

  function openStockAdjustment(product) {
    setStockProduct(product)
    setStockForm(EMPTY_STOCK_FORM)
    setStockError('')
  }

  async function submitStockMovement(event) {
    event.preventDefault()
    if (!stockProduct) return
    const isCount = stockForm.kind === 'inventaire'
    const input = {
      kind: stockForm.kind,
      quantity: isCount ? undefined : stockForm.quantity,
      setQuantityTo: isCount ? stockForm.quantity : undefined,
      reason: stockForm.reason,
    }
    const validationError = validateStockMovementInput(input)
    if (validationError) {
      setStockError(validationError)
      return
    }
    let payload
    try {
      payload = buildStockMovementPayload(input)
    } catch (error) {
      setStockError(error.message)
      return
    }

    const currentQuantity = Number(stockProduct.quantity ?? 0)
    if (payload.set_quantity_to !== undefined && payload.set_quantity_to === currentQuantity) {
      setStockError(
        'La quantité comptée est identique au stock actuel : aucun ajustement à enregistrer.',
      )
      return
    }

    // Démo : aucun appel API. Même pattern local que toggleProduct dans le
    // store — le reducer demo-update-product applique le patch à l’état local.
    if (!isLive) {
      let nextQuantity
      if (payload.set_quantity_to !== undefined) {
        nextQuantity = payload.set_quantity_to
      } else if (payload.movement_type === 'in') {
        nextQuantity = currentQuantity + payload.quantity
      } else {
        if (payload.quantity > currentQuantity) {
          setStockError(
            `Stock insuffisant : il ne reste que ${formatQuantity(currentQuantity)} ${stockProduct.unit}.`,
          )
          return
        }
        nextQuantity = currentQuantity - payload.quantity
      }
      dispatch({
        type: 'demo-update-product',
        payload: { id: stockProduct.id, patch: { quantity: nextQuantity } },
      })
      notify(
        'Stock ajusté',
        `${stockProduct.name} : nouveau stock ${formatQuantity(nextQuantity)} ${stockProduct.unit}.`,
      )
      setStockProduct(null)
      return
    }

    setStockBusy(true)
    setStockError('')
    try {
      const result = await catalogApi.createStockMovement(businessId, stockProduct.id, payload)
      await refresh()
      const quantityAfter = result?.quantity_after
      notify(
        'Stock ajusté',
        quantityAfter !== undefined && quantityAfter !== null
          ? `${stockProduct.name} : nouveau stock ${formatQuantity(quantityAfter)} ${stockProduct.unit}.`
          : `${stockProduct.name} a été mis à jour.`,
      )
      setStockProduct(null)
    } catch (error) {
      setStockError(stockMovementErrorMessage(error))
    } finally {
      setStockBusy(false)
    }
  }

  async function addCategory(event) {
    event.preventDefault()
    const name = categoryName.trim()
    if (!name) return
    try {
      await createCategory(name)
      setCategoryName('')
      notify('Catégorie créée', name)
    } catch (error) {
      notify('Catégorie refusée', error.message)
    }
  }

  async function saveRename(category) {
    const name = renameValue.trim()
    if (!name) return
    try {
      await renameCategory(category.id, name)
      setRenaming(null)
      notify('Catégorie renommée', name)
    } catch (error) {
      notify('Renommage impossible', error.message)
    }
  }

  async function removeCategory(category) {
    try {
      await deleteCategory(category.id)
      notify('Catégorie désactivée', category.name)
    } catch (error) {
      notify('Désactivation impossible', error.message)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Produits"
        title="Vos produits, tels que l’assistant les connaît."
        subtitle="Les produits que votre assistant reconnaît et les prix qu’il propose."
        actions={
          isLive && (
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => navigate('/documents')}
            >
              <Icon name="download" size={14} />
              Importer un fichier
            </button>
          )
        }
      />

      {dataError && (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Erreur</span>
          <p>{dataError}</p>
          <button type="button" className="btn btn--soft" onClick={refresh}>
            Réessayer
          </button>
        </div>
      )}

      <div className="grid grid--3 mt-gap">
        <Stat label="Produits actifs" value={activeCount} foot={`${products.length} produits au total`} />
        <Stat label="Catégories" value={categories.length} foot="Rangement du catalogue" />
        <Stat
          label="Prix de vente"
          value={products.filter((p) => p.salePrice !== null).length}
          foot="Produits avec un prix de vente"
        />
      </div>

      <div className="grid grid--main mt-gap" style={{ alignItems: 'start' }}>
        <section className="card" aria-label="Produits">
          <div className="card-head card-head--stack">
            <div>
              <h2 className="card-title">Votre catalogue.</h2>
              <p className="card-sub">
                Ces produits sont ceux que l’assistant peut reconnaître dans une vente.
              </p>
            </div>
            <button type="button" className="btn btn--primary" onClick={openCreate}>
              <Icon name="plus" size={13} strokeWidth={2.4} />
              Nouveau produit
            </button>
          </div>

          <div className="filter-bar" style={{ marginTop: 12 }}>
            <SearchField value={query} onChange={setQuery} placeholder="Rechercher un produit" label="Rechercher un produit" />
            <button
              type="button"
              className={`btn ${onlyActive ? 'btn--primary' : 'btn--soft'}`}
              onClick={() => setOnlyActive((v) => !v)}
              aria-pressed={onlyActive}
            >
              Actifs seulement
            </button>
          </div>

          {loading ? (
            <p className="tiny" style={{ marginTop: 16 }}>Chargement du catalogue…</p>
          ) : filtered.length === 0 ? (
            <EmptyState
              icon="store"
              title={products.length ? 'Aucun produit ne correspond' : 'Votre catalogue est vide'}
              text={
                products.length
                  ? 'Ajustez la recherche ou affichez aussi les produits désactivés.'
                  : 'Créez un premier produit : il sera reconnu par l’assistant lors des ventes.'
              }
              action={
                <button type="button" className="btn btn--primary" onClick={openCreate}>
                  Créer un produit
                </button>
              }
            />
          ) : (
            <div className="table-wrap" style={{ marginTop: 10 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Produit</th>
                    <th>Catégorie</th>
                    <th style={{ width: 90 }}>Unité</th>
                    <th style={{ textAlign: 'right' }}>Achat</th>
                    <th style={{ textAlign: 'right' }}>Vente</th>
                    <th style={{ width: 110 }}>Stock</th>
                    <th style={{ width: 110 }}>Statut</th>
                    <th style={{ width: 240 }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((product) => (
                    <tr key={product.id}>
                      <td>
                        <span className="prod-cell">
                          <ProductThumb product={product} />
                          <span>
                            <span className="cell-strong">{product.name}</span>
                            {product.purchaseUnit && product.saleUnit && product.unitsPerPackage ? (
                              <span className="tiny muted" style={{ display: 'block' }}>
                                1 {product.purchaseUnit} = {formatQuantity(product.unitsPerPackage)}{' '}
                                {product.saleUnit}
                              </span>
                            ) : null}
                          </span>
                        </span>
                      </td>
                      <td className="muted">{categoryNameById[product.categoryId] || '·'}</td>
                      <td className="muted">{product.unit}</td>
                      <td className="cell-num">{product.purchasePrice === null ? '·' : formatFCFA(product.purchasePrice)}</td>
                      <td className="cell-num">{product.salePrice === null ? '·' : formatFCFA(product.salePrice)}</td>
                      <td className="cell-num">
                        {product.trackStock
                          ? `${formatQuantity(product.quantity)} ${product.unit}`
                          : '·'}
                      </td>
                      <td>
                        <span className={`badge ${product.isActive ? 'badge--ok' : 'badge--neutral'}`}>
                          {product.isActive ? 'Actif' : 'Inactif'}
                        </span>
                      </td>
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          <button type="button" className="btn--link" onClick={() => openEdit(product)}>
                            Modifier
                          </button>
                          {product.trackStock && product.isActive && (
                            <button
                              type="button"
                              className="btn--link"
                              onClick={() => openStockAdjustment(product)}
                            >
                              Ajuster le stock
                            </button>
                          )}
                          <button type="button" className="btn--link" onClick={() => toggle(product)}>
                            {product.isActive ? 'Désactiver' : 'Réactiver'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card" aria-labelledby="cat-title">
          <h2 className="card-title" id="cat-title">
            Catégories.
          </h2>
          <p className="card-sub">Un rangement simple, partagé avec l’assistant.</p>

          <figure className="cat-photo">
            <ShopPhoto
              src="/media/about-commercante.jpg"
              width={1200}
              height={1800}
              alt="Commerçante souriante derrière son étal de fruits au marché."
              className="cat-photo__img"
            />
            <figcaption>L’étal de tous les jours, rangé par catégorie.</figcaption>
          </figure>

          <form onSubmit={addCategory} className="row" style={{ gap: 8, marginTop: 14 }}>
            <input
              className="input"
              value={categoryName}
              onChange={(e) => setCategoryName(e.target.value)}
              placeholder="Nouvelle catégorie"
              aria-label="Nom de la nouvelle catégorie"
            />
            <button type="submit" className="btn btn--soft" disabled={!categoryName.trim()}>
              Ajouter
            </button>
          </form>

          <div style={{ marginTop: 14 }}>
            {categories.length === 0 && <p className="tiny">Aucune catégorie pour le moment.</p>}
            {categories.map((category) => (
              <div className="toggle-row" key={category.id} style={{ alignItems: 'center' }}>
                {renaming === category.id ? (
                  <div className="row" style={{ gap: 8, flex: 1 }}>
                    <input
                      className="input"
                      value={renameValue}
                      onChange={(e) => setRenameValue(e.target.value)}
                      aria-label={`Renommer ${category.name}`}
                    />
                    <button type="button" className="btn--link" onClick={() => saveRename(category)}>
                      Enregistrer
                    </button>
                    <button type="button" className="btn--link" onClick={() => setRenaming(null)}>
                      Annuler
                    </button>
                  </div>
                ) : (
                  <>
                    <div>
                      <p className="toggle-row__title">
                        {category.name}
                        {category.isActive === false ? ' · inactive' : ''}
                      </p>
                      <p className="toggle-row__text">
                        {products.filter((p) => p.categoryId === category.id).length} produit(s)
                      </p>
                    </div>
                    <div className="row" style={{ gap: 6 }}>
                      <button
                        type="button"
                        className="btn--link"
                        onClick={() => {
                          setRenaming(category.id)
                          setRenameValue(category.name)
                        }}
                      >
                        Renommer
                      </button>
                      <button type="button" className="btn--link" onClick={() => removeCategory(category)}>
                        Désactiver
                      </button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>

      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'Un nouveau produit.' : 'Mettre le produit à jour.'}
        subtitle="Nom, unité et prix : l’assistant utilisera ces informations pour vos ventes."
        footer={
          <>
            <button type="submit" form="form-product" className="btn btn--primary btn--lg btn--block" disabled={busy}>
              {busy ? 'Enregistrement…' : editing === 'new' ? 'Créer le produit' : 'Enregistrer les modifications'}
            </button>
            <p className="modal__hint">Seuls les champs que vous remplissez sont enregistrés.</p>
          </>
        }
      >
        <form id="form-product" className="form-stack" onSubmit={submitProduct}>
          <div className="field">
            <label htmlFor="product-name">Nom du produit</label>
            <input
              id="product-name"
              className="input"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              placeholder="Ex. : Riz local 25 kg"
              maxLength={160}
            />
          </div>

          <div className="field">
            <label htmlFor="product-category">Catégorie</label>
            <select
              id="product-category"
              className="select"
              value={form.category_id}
              onChange={(e) => setForm((f) => ({ ...f, category_id: e.target.value }))}
            >
              <option value="">Sans catégorie</option>
              {categories.filter((c) => c.isActive !== false).map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="product-image">Photo du produit (facultatif)</label>
            <input
              id="product-image"
              className="input"
              type="url"
              inputMode="url"
              value={form.image_url}
              onChange={(e) => setForm((f) => ({ ...f, image_url: e.target.value }))}
              placeholder="Lien vers la photo du produit"
              maxLength={1024}
            />
            <p className="tiny muted">Collez le lien d’une photo. Sans lien, le produit affiche ses initiales.</p>
          </div>

          <div className="field">
            <label htmlFor="product-unit">Unité</label>
            <input
              id="product-unit"
              className="input"
              list="product-units"
              value={form.unit}
              onChange={(e) => setForm((f) => ({ ...f, unit: e.target.value }))}
              maxLength={32}
            />
            <datalist id="product-units">
              {UNITS.map((u) => <option key={u} value={u} />)}
            </datalist>
          </div>

          <div className="form-grid">
            <div className="field">
              <label htmlFor="product-purchase-unit">Vous achetez par (facultatif)</label>
              <input
                id="product-purchase-unit"
                className="input"
                list="product-units"
                value={form.purchase_unit}
                onChange={(e) => setForm((f) => ({ ...f, purchase_unit: e.target.value }))}
                placeholder="Ex. : carton"
                maxLength={32}
              />
            </div>
            <div className="field">
              <label htmlFor="product-sale-unit">Vous vendez par (facultatif)</label>
              <input
                id="product-sale-unit"
                className="input"
                list="product-units"
                value={form.sale_unit}
                onChange={(e) => setForm((f) => ({ ...f, sale_unit: e.target.value }))}
                placeholder="Ex. : bouteille"
                maxLength={32}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="product-package-size">Unités de vente par conditionnement d’achat</label>
            <input
              id="product-package-size"
              className="input"
              inputMode="decimal"
              value={form.units_per_package}
              onChange={(e) => setForm((f) => ({ ...f, units_per_package: e.target.value }))}
              placeholder="Ex. : 12 bouteilles dans un carton"
            />
            <p className="tiny muted">
              À remplir seulement si vous achetez dans une unité et vendez dans une autre :
              indiquez les trois valeurs ensemble, ou laissez-les vides.
            </p>
          </div>

          <div className="form-grid">
            <div className="field">
              <label htmlFor="product-purchase">Prix d’achat (FCFA)</label>
              <input
                id="product-purchase"
                className="input"
                inputMode="numeric"
                value={form.purchase_price ? Number(form.purchase_price).toLocaleString('fr-FR') : ''}
                onChange={(e) => setForm((f) => ({ ...f, purchase_price: e.target.value.replace(/[^\d]/g, '') }))}
                placeholder="Facultatif"
              />
            </div>
            <div className="field">
              <label htmlFor="product-sale">Prix de vente (FCFA)</label>
              <input
                id="product-sale"
                className="input"
                inputMode="numeric"
                value={form.sale_price ? Number(form.sale_price).toLocaleString('fr-FR') : ''}
                onChange={(e) => setForm((f) => ({ ...f, sale_price: e.target.value.replace(/[^\d]/g, '') }))}
                placeholder="Facultatif"
              />
            </div>
          </div>

          <div className="field">
            <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <input
                type="checkbox"
                checked={Boolean(form.track_stock)}
                onChange={(e) => setForm((f) => ({ ...f, track_stock: e.target.checked }))}
              />
              Suivre le stock de ce produit
            </label>
          </div>
          {form.track_stock && editing === 'new' && (
            <div className="field">
              <label htmlFor="product-quantity">Quantité en stock</label>
              <input
                id="product-quantity"
                className="input"
                inputMode="decimal"
                value={form.quantity}
                onChange={(e) => setForm((f) => ({ ...f, quantity: e.target.value }))}
                placeholder="0"
              />
            </div>
          )}
          {form.track_stock && editing !== 'new' && (
            <p className="tiny muted">
              La quantité en stock n’est pas modifiable ici : elle est conservée telle quelle.
            </p>
          )}

          {formError && (
            <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
              {formError}
            </p>
          )}
        </form>
      </Modal>

      <Modal
        open={Boolean(stockProduct)}
        onClose={() => {
          if (!stockBusy) setStockProduct(null)
        }}
        title="Ajuster le stock."
        subtitle={
          stockProduct
            ? `${stockProduct.name} — stock actuel : ${formatQuantity(stockProduct.quantity)} ${stockProduct.unit}. Chaque ajustement est enregistré avec son motif.`
            : ''
        }
        footer={
          <>
            <button
              type="submit"
              form="form-stock"
              className="btn btn--primary btn--lg btn--block"
              disabled={stockBusy || !stockForm.quantity.trim() || !stockForm.reason.trim()}
            >
              {stockBusy ? 'Enregistrement…' : 'Enregistrer l’ajustement'}
            </button>
            <p className="modal__hint">La quantité sera mise à jour dans votre catalogue.</p>
          </>
        }
      >
        <form id="form-stock" className="form-stack" onSubmit={submitStockMovement}>
          <div className="field">
            <label htmlFor="stock-kind">Que s’est-il passé ?</label>
            <select
              id="stock-kind"
              className="select"
              value={stockForm.kind}
              onChange={(e) => setStockForm((f) => ({ ...f, kind: e.target.value }))}
            >
              {STOCK_MOVEMENT_KINDS.map((kind) => (
                <option key={kind.value} value={kind.value}>
                  {kind.label}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="stock-quantity">
              {stockForm.kind === 'inventaire'
                ? 'Quantité réelle constatée'
                : 'Quantité concernée'}
              {stockProduct ? ` (${stockProduct.unit})` : ''}
            </label>
            <input
              id="stock-quantity"
              className="input"
              inputMode="decimal"
              value={stockForm.quantity}
              onChange={(e) => setStockForm((f) => ({ ...f, quantity: e.target.value }))}
              placeholder="0"
              aria-describedby="stock-quantity-hint"
            />
            <p className="tiny muted" id="stock-quantity-hint">
              {STOCK_KIND_HINTS[stockForm.kind]}
            </p>
          </div>

          <div className="field">
            <label htmlFor="stock-reason">Motif</label>
            <input
              id="stock-reason"
              className="input"
              value={stockForm.reason}
              onChange={(e) => setStockForm((f) => ({ ...f, reason: e.target.value }))}
              placeholder={
                stockForm.kind === 'inventaire'
                  ? 'Ex. : comptage du samedi'
                  : 'Ex. : sachets percés après le transport'
              }
              maxLength={255}
            />
          </div>

          {stockError && (
            <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
              {stockError}
            </p>
          )}
        </form>
      </Modal>
    </>
  )
}
