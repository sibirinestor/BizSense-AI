export const ADMIN_ROLES = Object.freeze(['super_admin', 'admin', 'support'])

const ROLE_LABELS = Object.freeze({
  super_admin: 'Super administrateur',
  admin: 'Administrateur',
  support: 'Support',
})

const PERMISSION_LABELS = Object.freeze({
  'admin:dashboard:read': 'Tableau de bord',
  'admin:user:read': 'Consultation des commerçants',
  'admin:user:write': 'Modification des commerçants',
  'admin:business:read': 'Consultation des commerces',
  'admin:transaction:read': 'Consultation des transactions',
  'admin:whatsapp:read': 'Supervision WhatsApp',
  'admin:conversation:read': 'Lecture des conversations',
  'admin:integration:read': 'Consultation des intégrations',
  'admin:audit:read': 'Journaux d’audit',
  'admin:role:manage': 'Gestion des rôles',
  'admin:settings:read': 'Lecture des paramètres',
  'admin:settings:write': 'Modification des paramètres',
  'admin:pii:phone:read': 'Numéros de téléphone complets',
  'admin:subscription:read': 'Consultation des abonnements',
  'admin:subscription:write': 'Gestion des plans et abonnements',
  'admin:billing:read': 'Consultation de la facturation',
  'admin:content:write': "Gestion du contenu et des annonces",
  'admin:report:read': 'Lecture des rapports et exports',
  'admin:support:manage': 'Gestion du support',
})

export function isAdminRole(role) {
  return ADMIN_ROLES.includes(role)
}

export function roleLabel(role) {
  return ROLE_LABELS[role] || 'Administrateur'
}

export function permissionLabel(permission) {
  return PERMISSION_LABELS[permission] || permission
}

/**
 * Les permissions servent uniquement à adapter l'interface.
 * Le backend reste l'autorité pour chaque opération.
 */
export function hasPermission(permissions, permission) {
  if (!permission) return true
  return Array.isArray(permissions) && permissions.includes(permission)
}
