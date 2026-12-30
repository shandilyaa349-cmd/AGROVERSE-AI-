# Phase 6 — Android APK Build Report

Status unchanged from Phase 5 (honest local host check):
- **Not installed locally:** `java`, `javac` (JDK), Android SDK (`ANDROID_HOME`), `gradle` / `mobile/android`, `adb`, `eas`.
- **Verified passing:** Mobile TypeScript check (`mobile/node_modules/typescript/bin/tsc --noEmit` → exit `0`).
- **Build path:** Use Expo EAS cloud build (`eas build --platform android --profile preview`) or install JDK 17 + Android Studio/SDK and run `npx expo prebuild --platform android && .\gradlew.bat assembleRelease`.
