const { withAndroidManifest } = require("expo/config-plugins");
module.exports = function withDevelopmentCleartext(config) {
  if ((process.env.APP_VARIANT || "development") !== "development") return config;
  return withAndroidManifest(config, (mod) => {
    const app = mod.modResults.manifest.application?.[0];
    if (app) app.$["android:usesCleartextTraffic"] = "true";
    return mod;
  });
};
