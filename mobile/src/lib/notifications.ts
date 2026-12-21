import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import { api } from "./session";
const KEY = "agroverse.local-notifications";
export async function localNotificationsEnabled() { return (await SecureStore.getItemAsync(KEY)) === "enabled"; }
export async function enableLocalNotifications() {
  // Expo re-exports AndroidImportance through its TypeScript declarations.
  // eslint-disable-next-line import/namespace
  if (Platform.OS === "android") await Notifications.setNotificationChannelAsync("workspace", { name: "Workspace", importance: Notifications.AndroidImportance.DEFAULT });
  const result = await Notifications.requestPermissionsAsync();
  if (!result.granted) throw new Error("Notification permission was not granted.");
  await SecureStore.setItemAsync(KEY, "enabled");
}
export async function disableLocalNotifications() { await SecureStore.deleteItemAsync(KEY); }
export async function testLocalNotification() {
  if (!(await localNotificationsEnabled())) throw new Error("Enable local notifications first.");
  const preference = await api<{ enabled: boolean }>("/api/v1/trade-operations/notification-preference");
  if (!preference.enabled) throw new Error("Trade notifications are disabled in your workspace.");
  Notifications.setNotificationHandler({ handleNotification: async () => ({
    shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false
  }) });
  await Notifications.scheduleNotificationAsync({
    content: { title: "AGROVERSE AI", body: "Local notification test" },
    trigger: Platform.OS === "android" ? { channelId: "workspace" } : null
  });
}
// A remote provider must be explicitly implemented and authorized before registration.
// No device tokens are collected or sent by this build.
export interface RemotePushAdapter {
  register(): Promise<void>;
  revoke(): Promise<void>;
}
export const remotePush: RemotePushAdapter | null = null;
