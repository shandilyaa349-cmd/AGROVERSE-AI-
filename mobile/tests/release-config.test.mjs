import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const requirePlugin = createRequire(import.meta.url);

function config(variant, origin) {
  const env = { ...process.env, APP_VARIANT: variant };
  if (origin === undefined) delete env.EXPO_PUBLIC_API_ORIGIN;
  else env.EXPO_PUBLIC_API_ORIGIN = origin;
  return spawnSync(process.execPath, ["-e", "process.stdout.write(JSON.stringify(require('./app.config.js')))"], {
    cwd: new URL("..", import.meta.url), env, encoding: "utf8"
  });
}
test("store variants reject missing, local, insecure and placeholder API origins", () => {
  for (const origin of [undefined, "http://api.acme-corp.com", "https://localhost", "https://127.0.0.1",
    "https://api.local", "https://example.com", "https://user:secret@api.acme-corp.com", "https://api.acme-corp.com/api"]) {
    const result = config("production", origin);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /public HTTPS/);
  }
});
test("store configuration uses distinct build numbers and blocks unused permissions", () => {
  const result = config("production", "https://api.acme-corp.com");
  assert.equal(result.status, 0);
  const { expo } = JSON.parse(result.stdout);
  assert.equal(expo.android.package, "com.agroverse.mobile");
  assert.equal(expo.ios.bundleIdentifier, "com.agroverse.mobile");
  assert.ok(expo.android.versionCode > 0);
  assert.ok(expo.ios.buildNumber);
  for (const permission of ["CAMERA", "RECORD_AUDIO", "ACCESS_FINE_LOCATION", "SYSTEM_ALERT_WINDOW",
    "READ_MEDIA_IMAGES", "READ_MEDIA_VIDEO", "MANAGE_EXTERNAL_STORAGE"]) {
    assert.ok(expo.android.blockedPermissions.includes("android.permission." + permission));
  }
  assert.equal(expo.ios.infoPlist.NSAppTransportSecurity.NSAllowsArbitraryLoads, false);
  assert.equal(expo.ios.infoPlist.NSAppTransportSecurity.NSAllowsLocalNetworking, false);
  const eas = JSON.parse(readFileSync(new URL("../eas.json", import.meta.url), "utf8"));
  assert.equal(eas.build.production.android.buildType, "app-bundle");
  assert.equal(eas.submit, undefined);
});

test("local release signing never falls back to the debug keystore", () => {
  const { configureUploadSigning } = requirePlugin("../plugins/upload-signing.js");
  const template = "signingConfigs { debug {} } buildTypes { debug {} release { signingConfig signingConfigs.debug } }";
  const result = configureUploadSigning(template);
  assert.match(result, /release\s*\{ signingConfig signingConfigs\.findByName\("upload"\)/);
  assert.match(result, /AGROVERSE_UPLOAD_STORE_FILE/);
  assert.match(result, /GradleException/);
  assert.match(configureUploadSigning(template, true), /\&\& true\)/);
  assert.throws(() => configureUploadSigning("unexpected template"), /template changed/);
});
