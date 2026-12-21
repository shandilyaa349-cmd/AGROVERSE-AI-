const variant = process.env.APP_VARIANT || "development";
const dev = variant === "development";
if (!["development", "preview", "production"].includes(variant)) {
  throw new Error("Unknown APP_VARIANT.");
}
if (variant !== "development") {
  let origin;
  try { origin = new URL(process.env.EXPO_PUBLIC_API_ORIGIN || ""); } catch { /* Validated below. */ }
  if (!origin || origin.protocol !== "https:" || origin.username || origin.password ||
      origin.pathname !== "/" || origin.search || origin.hash || !origin.hostname.includes(".") || origin.hostname.endsWith(".") ||
      /(^|\.)(localhost|local|internal|test|invalid|example)$/.test(origin.hostname) ||
      /(^|\.)example\.(com|org|net)$/.test(origin.hostname) || /^\d+\.\d+\.\d+\.\d+$/.test(origin.hostname)) {
    throw new Error("Preview and production builds require a public HTTPS EXPO_PUBLIC_API_ORIGIN.");
  }
}
module.exports = {
  expo: {
    name: "AGROVERSE AI", slug: "agroverse-ai", version: "0.1.0",
    scheme: "agroverse", orientation: "default", userInterfaceStyle: "automatic",
    icon: "./assets/ios-icon.png",
    ios: { bundleIdentifier: "com.agroverse.mobile", buildNumber: "1", supportsTablet: true,
      infoPlist: { NSAppTransportSecurity: dev
        ? { NSAllowsLocalNetworking: true, NSAllowsArbitraryLoads: true }
        : { NSAllowsLocalNetworking: false, NSAllowsArbitraryLoads: false } } },
    android: { package: "com.agroverse.mobile", versionCode: 1,
      blockedPermissions: ["android.permission.CAMERA", "android.permission.RECORD_AUDIO",
        "android.permission.ACCESS_FINE_LOCATION", "android.permission.ACCESS_COARSE_LOCATION",
        "android.permission.READ_MEDIA_IMAGES", "android.permission.READ_MEDIA_VIDEO",
        "android.permission.MANAGE_EXTERNAL_STORAGE",
        "android.permission.READ_EXTERNAL_STORAGE", "android.permission.WRITE_EXTERNAL_STORAGE",
        ...(dev ? [] : ["android.permission.SYSTEM_ALERT_WINDOW"])],
      adaptiveIcon: { foregroundImage: "./assets/android-icon-foreground.png", backgroundColor: "#254B35" } },
    plugins: ["expo-router", "expo-secure-store", "expo-document-picker", "expo-notifications",
      ["expo-splash-screen", { image: "./assets/splash-mark.png", imageWidth: 160, backgroundColor: "#254B35" }],
      ["expo-image-picker", { photosPermission: "Select a document image to upload.", cameraPermission: false, microphonePermission: false }],
      "./plugins/cleartext", "./plugins/upload-signing"],
    experiments: { typedRoutes: false }
  }
};
