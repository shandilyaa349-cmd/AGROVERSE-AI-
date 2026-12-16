import React from "react";
import { Text, type ColorValue } from "react-native";
import { Tabs } from "expo-router";
import { useApp } from "../state/AppState";
export function MobileTabs() {
  const { colors, words } = useApp();
  const icon = (glyph: string) => function TabIcon({ color }: { color: ColorValue }) {
    return <Text accessibilityElementsHidden importantForAccessibility="no" style={{ color, fontSize: 23, fontWeight: "600" }}>{glyph}</Text>;
  };
  return <Tabs screenOptions={{ headerShown: false, tabBarActiveTintColor: colors.brand, tabBarInactiveTintColor: colors.muted,
    tabBarStyle: { backgroundColor: colors.surface, borderTopColor: colors.line }, tabBarLabelStyle: { fontSize: 11, fontWeight: "600" } }}>
    <Tabs.Screen name="index" options={{ title: words.home, tabBarIcon: icon("⌂") }} />
    <Tabs.Screen name="marketplace" options={{ title: words.marketplace, tabBarIcon: icon("▦") }} />
    <Tabs.Screen name="ask" options={{ title: words.ask, tabBarIcon: icon("✧") }} />
    <Tabs.Screen name="rfqs" options={{ title: words.rfqs, tabBarIcon: icon("▤") }} />
    <Tabs.Screen name="more" options={{ title: words.more, tabBarIcon: icon("•••") }} />
  </Tabs>;
}
