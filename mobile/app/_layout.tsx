import React from "react";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { AppProvider, useApp } from "../src/state/AppState";
function Navigation() {
  const { colors, theme } = useApp();
  return <><StatusBar style={theme === "system" ? "auto" : theme === "dark" ? "light" : "dark"} />
    <Stack screenOptions={{ headerStyle: { backgroundColor: colors.surface }, headerTintColor: colors.ink, contentStyle: { backgroundColor: colors.bg } }}>
      <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
      <Stack.Screen name="auth" options={{ title: "Account" }} />
      <Stack.Screen name="workspace/[section]" options={{ title: "Workspace" }} />
      <Stack.Screen name="record/[kind]/[id]" options={{ title: "Details" }} />
      <Stack.Screen name="rfq-editor" options={{ title: "Prepare RFQ" }} />
    </Stack></>;
}
export default function Root() { return <AppProvider><Navigation /></AppProvider>; }
