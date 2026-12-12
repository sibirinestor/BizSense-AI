/**
 * Adaptateurs backend → formes utilisées par les vues existantes.
 * Aucune règle métier n'est recalculée ici : uniquement du mapping et du formatage.
 */

const TX_TYPE_MAP = {
  cash_sale: 'sale',
  mobile_money_sale: 'sale',
  credit_sale: 'credit',
  expense: 'expense',
  stock_purchase: 'expense',
  supplier_payment: 'expense',
  personal_withdrawal: 'withdrawal',
  customer_repayment: 'repayment',
  internal_transfer: 'transfer',
  owner_contribution: 'contribution',
  cash_balance_declaration: 'adjustment',
  mobile_money_balance_declaration: 'adjustment',
}

const TX_METHOD_MAP = {
  cash: 'cash',
  mobile_money: 'momo',
  unknown: null,
}

const TX_STATUS_MAP = {
  confirmed: 'recorded',
  pending_confirmation: 'pending',
  cancelled: 'cancelled',
  corrected: 'corrected',
}

export const TX_TYPE_LABELS = {
  sale: 'Vente',
  expense: 'Dépense',
  repayment: 'Remboursement',
  credit: 'Crédit',
  withdrawal: 'Retrait personnel',
  transfer: 'Transfert',
  adjustment: 'Mise à jour de solde',
  contribution: 'Apport du propriétaire',
}

export const STATUS_LABELS = {
  recorded: 'Enregistrée',
  pending: 'En attente',
  cancelled: 'Annulée',
  corrected: 'Corrigée',
}

export function splitDateTime(iso) {
  if (!iso || typeof iso !== 'string') return { date: '', time: '' }
  return { date: iso.slice(0, 10), time: iso.slice(11, 16) }
}

export function toInt(value) {
  const n = Number(value)
  return Number.isFinite(n) ? Math.round(n) : 0
}

export function adaptTransaction(tx) {
  const { date, time } = splitDateTime(tx.occurred_at)
  const type = TX_TYPE_MAP[tx.type] || 'adjustment'
  return {
    id: tx.id,
    date,
    time,
    description: tx.description || tx.category || TX_TYPE_LABELS[type] || 'Opération',
    type,
    method: TX_METHOD_MAP[tx.payment_method] ?? null,
    amount: toInt(tx.amount),
    status: TX_STATUS_MAP[tx.status] || tx.status,
    backendType: tx.type,
    // Type backend conservé tel quel : expense, stock_purchase, supplier_payment,
    // personal_withdrawal, internal_transfer, etc. Le champ `type` reste le type
    // d'affichage historique pour ne pas casser les vues existantes.
    financialType: tx.type || null,
    category: tx.category || null,
    saleId: tx.sale_id || null,
    receivableId: tx.related_receivable_id || null,
    reversalOfId: tx.reversal_of_id || null,
    occurredAt: tx.occurred_at,
  }
}

export function adaptNotification(notification) {
  const createdAt = notification?.created_at || notification?.scheduled_for || null
  const { date, time } = splitDateTime(createdAt)
  return {
    id: notification?.id,
    businessId: notification?.business_id || null,
    category: notification?.category || 'report',
    priority: notification?.priority || 'normal',
    title: notification?.title || 'Notification',
    text: notification?.body || '',
    status: notification?.status || 'unread',
    read: notification?.status === 'read',
    scheduledFor: notification?.scheduled_for || null,
    createdAt: createdAt,
    readAt: notification?.read_at || null,
    data: notification?.data && typeof notification.data === 'object' ? notification.data : {},
    time: time ? `${date} ${time}` : date,
    to: null,
  }
}

export function adaptSale(sale) {
  const { date, time } = splitDateTime(sale.sale_date)
  return {
    id: sale.id,
    number: sale.sale_number || sale.id.slice(0, 8),
    status: sale.status,
    date,
    time,
    customerId: sale.customer_id,
    subtotal: toInt(sale.subtotal),
    discount: toInt(sale.discount_total),
    total: toInt(sale.total_amount),
    amountPaid: toInt(sale.amount_paid),
    amountDue: toInt(sale.amount_due),
    paymentMethod: sale.payment_method,
    currency: sale.currency,
    sourceChannel: sale.source_channel,
    lines: (sale.lines || []).map((line) => ({
      id: line.id,
      description: line.description,
      quantity: Number(line.quantity),
      unit: line.unit,
      unitPrice: toInt(line.unit_price),
      total: toInt(line.line_total),
    })),
  }
}

export function adaptReceivable(receivable) {
  const createdAt = splitDateTime(receivable.created_at).date
  const dueDate = receivable.due_date ? splitDateTime(receivable.due_date).date : null
  const outstanding = toInt(receivable.outstanding_amount)
  return {
    id: receivable.id,
    customerId: receivable.customer_id,
    saleId: receivable.sale_id || null,
    name: receivable.customer_name || 'Client',
    // L6-7 : le backend expose le numéro du client (`phone_number`) ; on le
    // mappe vers `phone` (forme des vues). Sans numéro transmis, on garde
    // le repli neutre historique plutôt qu'un numéro inventé.
    phone:
      receivable.phone_number ||
      receivable.customer_phone_number ||
      receivable.customer_phone ||
      receivable.phone ||
      '·',
    neighborhood: '·',
    balance: outstanding,
    originalAmount: toInt(receivable.original_amount),
    paidAmount: toInt(receivable.original_amount) - outstanding,
    dueDate,
    // D3/G2 : l’ouverture est déterminée par le backend (`is_open`) ; le
    // frontend ne réimplémente pas la règle de statut. `backendStatus`
    // n’est conservé qu’à titre d’information.
    backendStatus: receivable.status || null,
    isOpen: typeof receivable.is_open === 'boolean' ? receivable.is_open : null,
    status: outstanding <= 0 ? 'settled' : receivable.is_overdue ? 'overdue' : 'upcoming',
    isOverdue: Boolean(receivable.is_overdue),
    createdAt,
    reminded: false,
    activity: [{ date: createdAt, label: 'Vente à crédit', amount: toInt(receivable.original_amount) }],
  }
}

/* ---------------- Identité réelle (L6-9) ----------------
 * Le nom du commerce et le rôle viennent du payload backend quand il les
 * expose (objet business / adhésion). Jamais le préfixe de l'e-mail comme
 * nom de commerce, jamais « Propriétaire » déduit du rôle plateforme global
 * (`user.role`, qui ne dit rien du rôle dans CE commerce). Replis neutres :
 * « Mon commerce » et « Membre ». */

export const MEMBERSHIP_ROLE_LABELS = {
  owner: 'Propriétaire',
  admin: 'Administrateur',
  manager: 'Manager',
  collaborator: 'Collaborateur',
  viewer: 'Lecture seule',
}

function cleanText(value) {
  const text = String(value ?? '').trim()
  return text || null
}

function pickBusiness(source) {
  const list = Array.isArray(source?.businesses) ? source.businesses : []
  const businessId = source?.businessId || source?.businessIds?.[0] || null
  const byId = businessId ? list.find((b) => b?.id === businessId) : null
  return byId || source?.business || source?.current_business || list[0] || null
}

function pickMembershipRole(source, business) {
  const businessId = business?.id || source?.businessId || source?.businessIds?.[0] || null
  const memberships = source?.memberships || source?.business_memberships || null
  if (Array.isArray(memberships)) {
    const match = businessId
      ? memberships.find((m) => (m?.business_id || m?.businessId) === businessId)
      : memberships[0]
    if (cleanText(match?.role)) return cleanText(match.role)
  }
  return (
    cleanText(source?.your_role) ||
    cleanText(source?.business_role) ||
    cleanText(source?.membership?.role) ||
    cleanText(business?.membership?.role) ||
    cleanText(business?.your_role) ||
    null
  )
}

/**
 * Dérive { businessName, userName, roleLabel, business } d'une session
 * backend (`/auth/me` ou forme équivalente), sans rien inventer :
 * - businessName : nom de l'objet business exposé, sinon « Mon commerce » ;
 * - roleLabel : rôle d'adhésion au commerce, ou « Propriétaire » seulement
 *   si cet utilisateur est le propriétaire déclaré du commerce exposé,
 *   sinon « Membre » ;
 * - userName : `display_name` s'il existe, sinon le nom du commerce neutre.
 */
export function resolveLiveIdentity(source = {}) {
  const business = pickBusiness(source)
  const businessName =
    cleanText(business?.name) || cleanText(source?.business_name) || cleanText(source?.businessName) || 'Mon commerce'
  const user = source?.user || {}
  const isDeclaredOwner =
    Boolean(business?.owner_user_id) && Boolean(user?.id) && business.owner_user_id === user.id
  const membershipRole = pickMembershipRole(source, business)
  const roleLabel =
    MEMBERSHIP_ROLE_LABELS[membershipRole] || (isDeclaredOwner ? 'Propriétaire' : 'Membre')
  const userName = cleanText(user?.display_name) || businessName
  // REG-M35 : prénom de salutation seulement si un vrai display_name existe ;
  // jamais « Mon » (repli businessName) déguisé en prénom.
  const greetingName = cleanText(user?.display_name)?.split(/\s+/)[0] || null
  return { businessName, userName, roleLabel, greetingName, business: business || null }
}

export function adaptFinancialAccount(account) {
  return {
    id: account.id,
    name: account.name,
    accountType: account.account_type,
    provider: account.provider,
    currency: account.currency,
    openingBalance: toInt(account.opening_balance),
    currentBalance: toInt(account.current_balance),
    theoreticalBalance: toInt(account.theoretical_balance),
    difference: toInt(account.difference),
  }
}

export function adaptClose(close) {
  return {
    id: close.id,
    accountId: close.account_id,
    accountName: close.account_name,
    accountType: close.account_type,
    date: close.close_date,
    theoreticalBalance: toInt(close.theoretical_balance),
    declaredBalance: toInt(close.declared_balance),
    difference: toInt(close.difference),
    status: close.status,
    note: close.note || '',
    closedAt: close.closed_at,
  }
}

export function adaptProduct(product) {
  return {
    id: product.id,
    name: product.name,
    categoryId: product.category_id,
    unit: product.unit,
    purchasePrice: product.purchase_price,
    salePrice: product.sale_price,
    imageUrl: product.image_url || null,
    // REG-H6: sans ces champs, l'édition catalogue envoyait track_stock:false
    // et désactivait silencieusement le suivi d'un produit suivi.
    trackStock: Boolean(product.track_stock),
    quantity: product.quantity ?? null,
    purchaseUnit: product.purchase_unit ?? null,
    saleUnit: product.sale_unit ?? null,
    unitsPerPackage: product.units_per_package ?? null,
    isActive: product.is_active,
    updatedAt: product.updated_at,
  }
}

export function adaptCategory(category) {
  return {
    id: category.id,
    name: category.name,
    isActive: category.is_active,
  }
}

export function initials(name) {
  const parts = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (!parts.length) return 'BI'
  return parts
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')
}
