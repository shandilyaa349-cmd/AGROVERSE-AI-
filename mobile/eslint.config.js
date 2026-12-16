const { defineConfig } = require("eslint/config");
const expo = require("eslint-config-expo/flat");
module.exports = defineConfig([
  expo,
  { ignores: [".expo/**", "node_modules/**", "android/**", "ios/**", "assets/**"] },
  { files: ["src/lib/imagery.ts", "src/screens/Home.tsx"], rules: { "@typescript-eslint/no-require-imports": "off" } }
]);
