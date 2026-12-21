const { withAppBuildGradle } = require("expo/config-plugins");

// Expo's generated release build otherwise uses the debug keystore.
function configureUploadSigning(contents, development = false) {
  const releaseSigning = /(release\s*\{[\s\S]*?)signingConfig signingConfigs\.debug/;
  if (!contents.includes("signingConfigs {") || !releaseSigning.test(contents)) {
    throw new Error("Android Gradle template changed. Review release signing before building.");
  }
  const configured = contents.replace("signingConfigs {", `signingConfigs {
        def uploadPath = System.getenv("AGROVERSE_UPLOAD_STORE_FILE")
        def uploadStorePassword = System.getenv("AGROVERSE_UPLOAD_STORE_PASSWORD")
        def uploadAlias = System.getenv("AGROVERSE_UPLOAD_KEY_ALIAS")
        def uploadKeyPassword = System.getenv("AGROVERSE_UPLOAD_KEY_PASSWORD")
        if (uploadPath && uploadStorePassword && uploadAlias && uploadKeyPassword) {
            upload {
                storeFile file(uploadPath)
                storePassword uploadStorePassword
                keyAlias uploadAlias
                keyPassword uploadKeyPassword
            }
        }`);
  return configured.replace(releaseSigning, '$1signingConfig signingConfigs.findByName("upload")') + `
// Refuse release artifacts without an explicitly configured upload key.
gradle.taskGraph.whenReady { graph ->
    if (graph.allTasks.any { it.name in ["bundleRelease", "assembleRelease"] } && ${development ? "true" : "false"}) {
        throw new GradleException("Set APP_VARIANT=production or preview and regenerate Android before building a release.")
    }
    if (graph.allTasks.any { it.name in ["bundleRelease", "assembleRelease"] } &&
        signingConfigsForReleaseMissing()) {
        throw new GradleException("Configure the AGROVERSE_UPLOAD_* environment variables for release signing.")
    }
}
def signingConfigsForReleaseMissing() {
    return android.signingConfigs.findByName("upload") == null
}
`;
}

module.exports = function withUploadSigning(config) {
  // EAS manages its own signing injection. Local release builds use the upload key.
  if (process.env.EAS_BUILD === "true") return config;
  const development = (process.env.APP_VARIANT || "development") === "development";
  return withAppBuildGradle(config, mod => {
    if (mod.modResults.language !== "groovy") throw new Error("Unsupported Android Gradle format.");
    mod.modResults.contents = configureUploadSigning(mod.modResults.contents, development);
    return mod;
  });
};
module.exports.configureUploadSigning = configureUploadSigning;
