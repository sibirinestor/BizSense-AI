import test from 'node:test'
import assert from 'node:assert/strict'
import {
  hasPermission,
  isAdminRole,
  permissionLabel,
  roleLabel,
} from '../lib/adminPermissions.js'

test('les rôles plateforme sont reconnus, le rôle marchand ne l’est pas', () => {
  assert.equal(isAdminRole('super_admin'), true)
  assert.equal(isAdminRole('admin'), true)
  assert.equal(isAdminRole('support'), true)
  assert.equal(isAdminRole('merchant_owner'), false)
  assert.equal(isAdminRole(undefined), false)
})

test('les libellés de rôle restent lisibles', () => {
  assert.equal(roleLabel('super_admin'), 'Super administrateur')
  assert.equal(roleLabel('admin'), 'Administrateur')
  assert.equal(roleLabel('support'), 'Support')
  assert.equal(roleLabel('inconnu'), 'Administrateur')
})

test('les permissions sont vérifiées sans élargir les droits', () => {
  assert.equal(hasPermission([], null), true)
  assert.equal(hasPermission([], 'admin:dashboard:read'), false)
  assert.equal(hasPermission(['admin:dashboard:read'], 'admin:dashboard:read'), true)
  assert.equal(hasPermission(['admin:user:read'], 'admin:dashboard:read'), false)
  assert.equal(hasPermission(null, 'admin:user:read'), false)
})

test('les libellés de permission sont traduits sans masquer l’inconnu', () => {
  assert.equal(permissionLabel('admin:pii:phone:read'), 'Numéros de téléphone complets')
  assert.equal(permissionLabel('admin:future:read'), 'admin:future:read')
})
