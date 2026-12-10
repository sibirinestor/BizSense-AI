import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ADMIN_NAV_GROUPS,
  breadcrumbForPath,
  isNavigationItemActive,
  navigationFor,
  navigationItemForPath,
} from '../lib/adminNavigation.js'
import { adminPath } from '../router/adminRoutes.js'

const ALL_PERMISSIONS = [
  'admin:dashboard:read',
  'admin:user:read',
  'admin:user:write',
  'admin:business:read',
  'admin:pii:phone:read',
  'admin:transaction:read',
  'admin:whatsapp:read',
  'admin:integration:read',
  'admin:audit:read',
  'admin:role:manage',
  'admin:settings:read',
  'admin:settings:write',
  'admin:conversation:read',
  'admin:subscription:read',
  'admin:subscription:write',
  'admin:billing:read',
  'admin:content:write',
  'admin:report:read',
  'admin:support:manage',
]

function visiblePaths(permissions) {
  return navigationFor(permissions).flatMap((group) => group.items.map((item) => item.path))
}

test('les groupes de navigation correspondent à l’architecture validée', () => {
  assert.deepEqual(
    ADMIN_NAV_GROUPS.map((group) => group.id),
    ['vue', 'activite', 'pilotage', 'technique', 'gestion', 'services', 'securite'],
  )
})

test('le super administrateur voit toutes les sections définies', () => {
  const paths = visiblePaths(ALL_PERMISSIONS)
  assert.deepEqual(paths, [
    adminPath('dashboard'),
    adminPath('merchants'),
    adminPath('transactions'),
    adminPath('businesses'),
    adminPath('financial'),
    adminPath('ai'),
    adminPath('languages'),
    adminPath('reports'),
    adminPath('monitoring'),
    adminPath('incidents'),
    adminPath('support'),
    adminPath('subscriptions'),
    adminPath('billing'),
    adminPath('content'),
    adminPath('whatsapp'),
    adminPath('integrations'),
    adminPath('audit-logs'),
    adminPath('roles'),
    adminPath('security'),
    adminPath('settings'),
  ])
})

test('le Support de base voit merci et Intégrations, sans Transactions, Journaux et Rôles', () => {
  const paths = visiblePaths([
    'admin:dashboard:read',
    'admin:user:read',
    'admin:business:read',
    'admin:whatsapp:read',
    'admin:integration:read',
  ])
  assert.deepEqual(paths, [adminPath('dashboard'), adminPath('merchants'), adminPath('businesses'), adminPath('ai'), adminPath('languages'), adminPath('reports'), adminPath('monitoring'), adminPath('support'), adminPath('whatsapp'), adminPath('integrations')])
  assert.equal(visiblePaths([]).length, 0)
})

test('les permissions non admin ne donnent aucune section admin', () => {
  assert.deepEqual(visiblePaths(['finance:read', 'finance:write']), [])
  assert.deepEqual(visiblePaths([undefined]), [])
})

test('l’activation de l’article utilise le préfixe admin/', () => {
  assert.equal(isNavigationItemActive(`${adminPath('merchants')}/123`, adminPath('merchants')), true)
  assert.equal(isNavigationItemActive(`${adminPath('merchants')}?page=2`, adminPath('merchants')), true)
  assert.equal(isNavigationItemActive(adminPath('merchant'), adminPath('merchants')), false)
  assert.equal(isNavigationItemActive(`${adminPath('merchants')}/123/`, adminPath('merchants')), true)
})

test('la navigation actuelle retrouve l’article depuis le chemin', () => {
  const item = navigationItemForPath(`${adminPath('audit-logs')}?page=1`, ALL_PERMISSIONS)
  assert.equal(item.path, adminPath('audit-logs'))
  assert.equal(item.title, 'Journaux d’audit')
})

test('le fil d’Ariane utilise le libellé anglais/français de la page', () => {
  assert.equal(breadcrumbForPath(adminPath('dashboard')).title, 'Vue d’ensemble')
  assert.equal(breadcrumbForPath(adminPath('merchants')).title, 'Commerçants')
  assert.equal(breadcrumbForPath(adminPath('transactions')).title, 'Transactions')
  assert.equal(breadcrumbForPath(adminPath('whatsapp')).title, 'WhatsApp')
  assert.equal(breadcrumbForPath(adminPath('integrations')).title, 'Intégrations')
  assert.equal(breadcrumbForPath(adminPath('roles')).title, 'Rôles et permissions')
  assert.equal(breadcrumbForPath(adminPath('settings')).title, 'Paramètres')
  assert.equal(breadcrumbForPath(adminPath('inconnu')), undefined)
})
