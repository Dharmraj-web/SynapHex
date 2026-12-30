let routesPrefetched = false

/** Preload core authenticated studio chunks while the user types credentials. */
export function prefetchStudioRoutes(): void {
  if (routesPrefetched) return
  routesPrefetched = true
  void import('../pages/DashboardPage')
  void import('../pages/WorkspacePage')
}
