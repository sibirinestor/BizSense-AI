import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiError } from '../../lib/apiClient.js'
import {
  AdminMerchantValidationError,
  buildMerchantQuery,
  cleanMerchantReason,
  formatMerchantDate,
  isValidMerchantId,
  merchantDetailHref,
  merchantErrorMessage,
  merchantHref,
  merchantRoleLabel,
  merchantsErrorMessage,
  merchantStatusLabel,
  merchantStatusTone,
  parseMerchantQuery,
  statusActionErrorMessage,
  normalizeAuditPage,
  normalizeMerchant,
  normalizeMerchantDetail,
  normalizeMerchantList,
} from '../lib/adminMerchants.js'
import { ADMIN_MERCHANTS_PATH } from '../router/adminRoutes.js'

const MERCHANT = {
  id: 'usr_merchant_1',
  email: 'boutique@example.test',
  display_name: 'Boutique Test',
  phone_number: '••••3456',
  phone_e164: '••••3456',
  phone_verified: false,
  is_active: true,
  is_verified: true,
  role: 'merchant_owner',
  created_at: '2026-11-20T10:00:00',
  last_activity_at: null,
  business_count: 1,
  operations_count: 4,
}

const LIST = {
  items: [MERCHANT],
  pagination: { page: 1, page_size: 25, total: 1, pages: 1 },
}

const DETAIL = {
  ...MERCHANT,
  businesses: [
    { id: 'biz_1', name: 'Boutique Test', city: 'Lomé', currency: 'XOF', created_at: '2026-11-20T10:00:00' },
  ],
  whatsapp_identities: [
    {
      id: 'wa_1',
      wa_id_e164: '••••3456',
      display_phone_number: '••••3456',
      verification_method: 'whatsapp',
      verified_at: null,
      business_id: 'biz_1',
    },
  ],
}

function rejectsInvalid(fn) {
  assert.throws(fn, (error) => {
    assert.equal(error instanceof ApiError, true)
    assert.equal(error.status, 502)
    return true
  })
}

test('une liste de commerçants valide est normalisée sans enrichissement', () => {
  const result = normalizeMerchantList(LIST)
  assert.equal(result.items.length, 1)
  assert.equal(result.items[0].id, 'usr_merchant_1')
  assert.equal(result.items[0].is_active, true)
  assert.deepEqual(result.pagination, { page: 1, page_size: 25, total: 1, pages: 1 })
})

test('une fiche valide conserve les champs masqués et les sous-listes', () => {
  const result = normalizeMerchantDetail(DETAIL)
  assert.equal(result.businesses[0].name, 'Boutique Test')
  assert.equal(result.whatsapp_identities[0].wa_id_e164, '••••3456')
  assert.equal(result.phone_number, '••••3456')
})

test('une réponse incomplète ou non numérique est rejetée', () => {
  rejectsInvalid(() => normalizeMerchantList({ items: [MERCHANT], pagination: undefined }))
  rejectsInvalid(() => normalizeMerchant({ ...MERCHANT, is_active: 'true' }))
  rejectsInvalid(() => normalizeMerchantDetail({ ...DETAIL, businesses: undefined }))
  rejectsInvalid(() => normalizeMerchantDetail({ ...DETAIL, whatsapp_identities: [{}] }))
  rejectsInvalid(() => normalizeAuditPage({ items: [{ id: '1', action: 'x' }] }))
})

test('un motif administratif exige 15 caractères significatifs', () => {
  assert.equal(cleanMerchantReason('  Suspension pour fraude avérée  '), 'Suspension pour fraude avérée')
  for (const value of ['abc', '         ', 'aaaaaaaaaaaaaaa', '123456789012345', 'test', 'contrôle']) {
    assert.throws(() => cleanMerchantReason(value), AdminMerchantValidationError, value)
  }
})

test('les libellés de statut et la date sont cohérents', () => {
  assert.equal(merchantStatusLabel('active'), 'Actif')
  assert.equal(merchantStatusLabel('suspended'), 'Suspendu')
  assert.equal(merchantStatusLabel('inconnu'), 'Statut inconnu')
  assert.equal(merchantStatusTone('active'), 'ok')
  assert.equal(merchantStatusTone('suspended'), 'warn')
  assert.match(formatMerchantDate('2026-11-20'), /20\s+nov\./)
  assert.equal(formatMerchantDate(null), '·')
})

test('la query de liste ne retient que les paramètres autorisés', () => {
  assert.equal(
    buildMerchantQuery({ search: 'Boutique Test', status: 'active', page: 2, page_size: 50, secret: 'x' }),
    'search=Boutique+Test&status=active&page=2&page_size=50',
  )
  assert.equal(buildMerchantQuery({ search: '' }), '')
})

test('un identifiant de commerçant est un segment sûr', () => {
  assert.equal(isValidMerchantId('usr_merchant-1'), true)
  assert.equal(isValidMerchantId(''), false)
  assert.equal(isValidMerchantId('../admin'), false)
  assert.equal(isValidMerchantId('a/b'), false)
})

test('la query de liste est normalisée et sûre', () => {
  assert.deepEqual(
    parseMerchantQuery({ search: 'Boutique', status: 'active', page: '2', page_size: '50', date_from: '2026-11-01' }),
    { search: 'Boutique', status: 'active', date_from: '2026-11-01', date_to: '', page: 2, page_size: 50 },
  )
  assert.equal(parseMerchantQuery({ status: 'deleted', page: '-3', page_size: '999', date_from: 'x' }).status, '')
  assert.equal(parseMerchantQuery({ page: '-3', page_size: '999' }).page, 1)
  assert.equal(parseMerchantQuery({ page: '-3', page_size: '999' }).page_size, 100)
})

test('merchantHref ne garde que les filtres significatifs', () => {
  assert.equal(merchantHref({ search: 'Boutique', page: 1, page_size: 25 }), `${ADMIN_MERCHANTS_PATH}?search=Boutique`)
  assert.equal(
    merchantHref({ status: 'suspended', page: 3, page_size: 50 }),
    `${ADMIN_MERCHANTS_PATH}?status=suspended&page=3&page_size=50`,
  )
  assert.equal(merchantDetailHref('usr_1'), `${ADMIN_MERCHANTS_PATH}/usr_1`)
  assert.equal(merchantDetailHref('../admin'), ADMIN_MERCHANTS_PATH)
})

test('les messages d’erreur marchands restent génériques', () => {
  assert.match(merchantsErrorMessage({ isNetwork: true }), /Impossible de joindre/)
  assert.match(merchantsErrorMessage({ status: 401 }), /session a expiré/)
  assert.match(merchantsErrorMessage({ status: 403 }), /permissions/)
  assert.match(merchantsErrorMessage({ status: 502 }), /invalide/)
  assert.match(merchantsErrorMessage(null), /n’ont pas pu être chargés/)
})

test('les messages d’erreur de fiche distinguent 404, 403 et 502', () => {
  assert.match(merchantErrorMessage({ status: 404 }), /introuvable/)
  assert.match(merchantErrorMessage({ status: 403 }), /permissions/)
  assert.match(merchantErrorMessage({ status: 502 }), /invalide/)
  assert.match(merchantErrorMessage({ isNetwork: true }), /Impossible de joindre/)
  assert.match(merchantErrorMessage(null), /n’a pas pu être chargée/)
  assert.match(merchantsErrorMessage({ status: 404 }), /n’ont pas pu être chargés/)
})

test('les pages d’historique valident les champs autorisés', () => {
  const page = normalizeAuditPage(
    {
      items: [
        {
          id: 'log_1',
          action: 'admin.merchant.status_changed',
          status: 'success',
          created_at: '2026-11-26T10:00:00',
          actor_role: 'super_admin',
          resource_type: 'user',
          resource_id: 'usr_1',
        },
      ],
      pagination: { page: 1, page_size: 8, total: 1, pages: 1 },
    },
    ['actor_role', 'resource_type', 'resource_id'],
  )
  assert.equal(page.items[0].actor_role, 'super_admin')
  assert.equal(page.items[0].resource_id, 'usr_1')
  rejectsInvalid(() => normalizeAuditPage({ items: [{ id: 'log_2', action: 'x', status: 'success' }] }, ['actor_role']))
})

test('le rôle merchant_owner est présenté en clair sans masquer un rôle inconnu', () => {
  assert.equal(merchantRoleLabel('merchant_owner'), 'Propriétaire du commerce')
  assert.equal(merchantRoleLabel(' merchant_owner '), 'Propriétaire du commerce')
  // Le backend ne doit jamais envoyer un autre rôle de commerce, mais un rôle
  // inconnu est affiché tel quel plutôt que remplacé par un libellé trompeur.
  assert.equal(merchantRoleLabel('merchant_member'), 'merchant_member')
  assert.equal(merchantRoleLabel(''), '·')
  assert.equal(merchantRoleLabel(undefined), '·')
})

test('les erreurs d’action de statut ne promettent jamais de succès', () => {
  assert.match(statusActionErrorMessage({ status: 400 }), /demande est invalide/)
  assert.match(statusActionErrorMessage({ status: 403 }), /permission/)
  assert.match(statusActionErrorMessage({ status: 404 }), /n’est plus disponible/)
  assert.match(statusActionErrorMessage({ status: 409 }), /entre-temps/)
  assert.match(statusActionErrorMessage({ isNetwork: true }), /pas été modifié/)
  assert.match(statusActionErrorMessage(new AdminMerchantValidationError('Motif factice')), /Motif factice/)
  assert.match(statusActionErrorMessage({ status: 502 }), /invalide/)
})
