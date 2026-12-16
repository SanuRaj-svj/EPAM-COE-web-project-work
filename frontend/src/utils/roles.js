export function defaultHomeForRole(role) {
  if (role === 'REVIEWER') {
    return '/reviewer'
  }
  return '/dashboard'
}
