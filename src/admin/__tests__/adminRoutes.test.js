import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ADMIN_BASE_PATH,
  ADMIN_DASHBOARD_PATH,
  ADMIN_LOGIN_PATH,
  ADMIN_MERCHANTS_PATH,
  ADMIN_ROOT,
  adminLoginHref,
  adminPath,
  isAdminPathname,
  matchAdminRoute,
  normalizeAdminBasePath,
  normalizeAdminPathname,
  readAdminLocation,
  safeAdminNext,
} from '../router/adminRoutes.js'

test('le back-office n’est plus monté sur /admin et reste configurable', () => {
  assert.equal(ADMIN_ROOT, ADMIN_BASE_PATH)
  assert.notEqual(ADMIN_ROOT, '/admin')
  assert.equal(ADMIN_ROOT, '/espace-pilotage')
  assert.equal(ADMIN_LOGIN_PATH, '/espace-pilotage/login')
  assert.equal(ADMIN_DASHBOARD_PATH, '/espace-pilotage/dashboard')

  // Une base mal formée retombe sur la valeur par défaut, jamais sur /admin.
  assert.equal(normalizeAdminBasePath(''), '/espace-pilotage')
  assert.equal(normalizeAdminBasePath('/'), '/espace-pilotage')
  assert.equal(normalizeAdminBasePath('/api'), '/espace-pilotage')
  assert.equal(normalizeAdminBasePath('pilotage/'), '/pilotage')
  assert.equal(normalizeAdminBasePath('/pilotage//interne/'), '/pilotage/interne')
  assert.equal(normalizeAdminBasePath('/a/../b'), '/b')
})

test('adminPath construit des chemins internes à la base', () => {
  assert.equal(adminPath(), ADMIN_ROOT)
  assert.equal(adminPath('merchants'), ADMIN_MERCHANTS_PATH)
  assert.equal(adminPath('/merchants'), ADMIN_MERCHANTS_PATH)
  assert.equal(adminPath('merchants?page=2'), `${ADMIN_MERCHANTS_PATH}?page=2`)
})

test('le sous-arbre du back-office est reconnu sans capter les chemins voisins', () => {
  assert.equal(isAdminPathname(ADMIN_ROOT), true)
  assert.equal(isAdminPathname(`${ADMIN_ROOT}/`), true)
  assert.equal(isAdminPathname(ADMIN_DASHBOARD_PATH), true)
  assert.equal(isAdminPathname(`${ADMIN_ROOT}/inconnu`), true)
  assert.equal(isAdminPathname('/'), false)
  assert.equal(isAdminPathname('/administrateur'), false)
  assert.equal(isAdminPathname(`${ADMIN_ROOT}-other`), false)
  assert.equal(isAdminPathname(ADMIN_ROOT.toUpperCase()), false)
  assert.equal(isAdminPathname(`${ADMIN_ROOT}/../marchand`), false)
  // L'ancienne route ne monte plus l'administration.
  assert.equal(isAdminPathname('/admin'), false)
  assert.equal(isAdminPathname('/admin/dashboard'), false)
})

test('les chemins du back-office sont normalisés', () => {
  assert.equal(normalizeAdminPathname(`${ADMIN_DASHBOARD_PATH}/`), ADMIN_DASHBOARD_PATH)
  assert.equal(normalizeAdminPathname(`${ADMIN_ROOT}//dashboard`), ADMIN_DASHBOARD_PATH)
  assert.equal(normalizeAdminPathname(`${ADMIN_ROOT.slice(1)}/dashboard?x=1`), ADMIN_DASHBOARD_PATH)
  assert.equal(normalizeAdminPathname(`${ADMIN_ROOT}/%2e%2e/marchand`), '/marchand')
})

test('les routes du back-office sont résolues', () => {
  assert.deepEqual(matchAdminRoute(ADMIN_LOGIN_PATH), {
    kind: 'page',
    page: 'login',
    path: ADMIN_LOGIN_PATH,
    title: 'Connexion',
    permission: null,
  })

  assert.deepEqual(matchAdminRoute(ADMIN_DASHBOARD_PATH), {
    kind: 'page',
    page: 'dashboard',
    path: ADMIN_DASHBOARD_PATH,
    title: 'Vue d’ensemble',
    permission: 'admin:dashboard:read',
  })

  assert.equal(matchAdminRoute(adminPath('forbidden')).page, 'forbidden')
  assert.equal(matchAdminRoute(ADMIN_ROOT).kind, 'redirect')
  assert.equal(matchAdminRoute(ADMIN_ROOT).to, ADMIN_DASHBOARD_PATH)
  assert.equal(matchAdminRoute(`${ADMIN_ROOT}/inconnu`).kind, 'notfound')
  assert.equal(matchAdminRoute(`${ADMIN_ROOT}/inconnu`).page, 'notfound')
  // L'ancienne route est désormais une page introuvable, pas l'administration.
  assert.equal(matchAdminRoute('/admin/dashboard').kind, 'notfound')
})

test('la query string est lue et conservée', () => {
  const location = readAdminLocation({
    pathname: `${ADMIN_DASHBOARD_PATH}/`,
    search: '?page=2&statut=active',
  })

  assert.equal(location.pathname, ADMIN_DASHBOARD_PATH)
  assert.deepEqual(location.query, { page: '2', statut: 'active' })
})

test('next ne peut jamais sortir de la base du back-office', () => {
  assert.equal(safeAdminNext(ADMIN_DASHBOARD_PATH), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`${ADMIN_MERCHANTS_PATH}?page=2`), `${ADMIN_MERCHANTS_PATH}?page=2`)
  assert.equal(safeAdminNext(ADMIN_ROOT), ADMIN_ROOT)

  assert.equal(safeAdminNext(ADMIN_LOGIN_PATH), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`${ADMIN_LOGIN_PATH}?next=${ADMIN_DASHBOARD_PATH}`), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext('/'), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext('/marchand'), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`https://exemple.test${ADMIN_DASHBOARD_PATH}`), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`//exemple.test${ADMIN_DASHBOARD_PATH}`), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`${ADMIN_ROOT}/../marchand`), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(`${ADMIN_ROOT}/%2e%2e/marchand`), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext('/admin/dashboard'), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(null), ADMIN_DASHBOARD_PATH)
  assert.equal(safeAdminNext(ADMIN_DASHBOARD_PATH, ADMIN_LOGIN_PATH), ADMIN_DASHBOARD_PATH)
})

test('le lien de connexion encode le retour', () => {
  const next = `${ADMIN_MERCHANTS_PATH}?page=2`
  assert.equal(
    adminLoginHref(next),
    `${ADMIN_LOGIN_PATH}?next=${encodeURIComponent(next)}`,
  )
  assert.equal(
    adminLoginHref('https://exemple.test'),
    `${ADMIN_LOGIN_PATH}?next=${encodeURIComponent(ADMIN_DASHBOARD_PATH)}`,
  )
})

test('les modules de données sont résolus en routes réelles protégées', () => {
  const expected = {
    [adminPath('transactions')]: ['transactions', 'admin:transaction:read'],
    [adminPath('whatsapp')]: ['whatsapp', 'admin:whatsapp:read'],
    [adminPath('integrations')]: ['integrations', 'admin:integration:read'],
    [adminPath('audit-logs')]: ['audit', 'admin:audit:read'],
  }

  for (const [path, [page, permission]] of Object.entries(expected)) {
    const route = matchAdminRoute(path)
    assert.equal(route.kind, 'page')
    assert.equal(route.page, page)
    assert.equal(route.permission, permission)
    assert.equal(route.placeholder, false)
  }
})

test('les rôles et paramètres sont résolus en routes réelles protégées', () => {
  const expected = {
    [adminPath('roles')]: ['roles', 'admin:role:manage'],
    [adminPath('settings')]: ['settings', 'admin:settings:read'],
  }

  for (const [path, [page, permission]] of Object.entries(expected)) {
    const route = matchAdminRoute(path)
    assert.equal(route.kind, 'page')
    assert.equal(route.page, page)
    assert.equal(route.permission, permission)
    assert.equal(route.placeholder, false)
  }
})

test('la liste des commerçants est une route réelle protégée', () => {
  const route = matchAdminRoute(ADMIN_MERCHANTS_PATH)
  assert.equal(route.kind, 'page')
  assert.equal(route.page, 'merchants')
  assert.equal(route.permission, 'admin:user:read')
  assert.equal(route.placeholder, false)
})

test('Lot C : la fiche commerce est résolue avec un identifiant sûr', () => {
  const route = matchAdminRoute(`${adminPath('businesses')}/biz_1-2`)
  assert.equal(route.kind, 'page')
  assert.equal(route.page, 'business-detail')
  assert.equal(route.permission, 'admin:business:read')
  assert.equal(route.placeholder, false)
  assert.deepEqual(route.param, { name: 'business_id', value: 'biz_1-2' })
  assert.equal(matchAdminRoute(`${adminPath('businesses')}/a/b`).kind, 'notfound')
})

test('la fiche commerçant est résolue avec un identifiant sûr', () => {
  const route = matchAdminRoute(`${ADMIN_MERCHANTS_PATH}/usr_merchant-1?page=2`)
  assert.equal(route.kind, 'page')
  assert.equal(route.page, 'merchants-detail')
  assert.equal(route.permission, 'admin:user:read')
  assert.equal(route.placeholder, false)
  assert.deepEqual(route.param, { name: 'user_id', value: 'usr_merchant-1' })
  assert.equal(matchAdminRoute(`${ADMIN_MERCHANTS_PATH}/a/b`).kind, 'notfound')
  assert.notEqual(matchAdminRoute(`${ADMIN_MERCHANTS_PATH}/%2e%2e`).page, 'merchants-detail')
})
