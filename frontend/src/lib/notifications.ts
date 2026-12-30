export function triggerNotificationRefresh(): void {
  window.dispatchEvent(new CustomEvent('synaphex:notifications-refresh'))
}
