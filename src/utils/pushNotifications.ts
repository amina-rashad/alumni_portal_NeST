import { notificationsApi } from '../services/api';

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

/**
 * Registers /sw.js, requests browser notification permission, and subscribes
 * the applicant browser to Web Push so notifications still pop up when the
 * user is logged out or not actively using the app.
 */
export async function initApplicantPushNotifications(): Promise<void> {
  if (typeof window === 'undefined' || !('Notification' in window)) return;

  try {
    let permission = Notification.permission;
    if (permission === 'default') {
      permission = await Notification.requestPermission();
    }
    if (permission !== 'granted') return;

    if (!('serviceWorker' in navigator)) return;
    const registration = await navigator.serviceWorker.register('/sw.js');
    await navigator.serviceWorker.ready;

    if (!('PushManager' in window)) return;

    const vapidRes = await notificationsApi.getVapidPublicKey();
    const publicKey = vapidRes.data?.public_key;
    if (!publicKey) return;

    let subscription = await registration.pushManager.getSubscription();
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey) as unknown as BufferSource,
      });
    }

    await notificationsApi.subscribePush(subscription.toJSON());
  } catch (err) {
    console.warn('Push notification setup skipped:', err);
  }
}

/**
 * Displays a native OS/browser popup notification (via Service Worker if
 * available, falling back to the standard Notification constructor).
 */
export async function showBrowserNotificationPopup(
  title: string,
  body: string,
  link = '/notifications',
  tag?: string
): Promise<void> {
  if (typeof window === 'undefined' || !('Notification' in window)) return;
  if (Notification.permission !== 'granted') return;

  const options: NotificationOptions = {
    body,
    icon: '/nest_icon.png',
    badge: '/nest_icon.png',
    tag: tag || `nda-notif-${Date.now()}`,
    data: { url: link },
  };

  try {
    if ('serviceWorker' in navigator) {
      const reg = await navigator.serviceWorker.getRegistration('/sw.js');
      if (reg) {
        await reg.showNotification(title, options);
        return;
      }
    }
    const notif = new Notification(title, options);
    notif.onclick = () => {
      window.focus();
      if (link) window.location.href = link;
      notif.close();
    };
  } catch (err) {
    console.warn('Failed to show browser notification:', err);
  }
}
