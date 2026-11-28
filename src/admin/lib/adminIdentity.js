export function adminInitials(admin) {
  const source = (admin?.display_name || admin?.email || 'A').trim()
  const parts = source.split(/\s+/).filter(Boolean)
  if (parts.length > 1) return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  return source.slice(0, 1).toUpperCase()
}
