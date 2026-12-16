import React, { useCallback, useEffect, useState, type ReactNode } from "react";
import { ActivityIndicator, Alert, Pressable, ScrollView, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";
import { useRouter } from "expo-router";
import { useApp } from "../state/AppState";
import { translate } from "../lib/translations";
export function Screen({ children, title, subtitle, scroll = true }: { children: ReactNode; title?: string; subtitle?: string; scroll?: boolean }) {
  const { colors, offline, rtl, locale } = useApp();
  const content = <>{offline && <Text accessibilityRole="alert" style={{ color: colors.danger, padding: 10 }}>Offline · Connect to use live workspace features.</Text>}
    {title && <View style={{ gap: 5, marginBottom: 14 }}><Text accessibilityRole="header" style={{ color: colors.ink, fontSize: 30, fontWeight: "700", writingDirection: rtl ? "rtl" : "ltr" }}>{translate(title, locale)}</Text>
      {subtitle && <Text style={{ color: colors.muted, fontSize: 15, lineHeight: 22 }}>{translate(subtitle, locale)}</Text>}</View>}{children}</>;
  const style = { flex: 1, backgroundColor: colors.bg, direction: rtl ? "rtl" as const : "ltr" as const };
  return scroll ? <ScrollView style={style} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">{content}</ScrollView>
    : <View style={[style, styles.content]}>{content}</View>;
}
export function Card({ children }: { children: ReactNode }) {
  const { colors } = useApp();
  return <View style={{ backgroundColor: colors.surface, borderColor: colors.line, borderWidth: 1, borderRadius: 16, padding: 16, gap: 10 }}>{children}</View>;
}
export function Label({ children, muted = false }: { children: ReactNode; muted?: boolean }) {
  const { colors, locale } = useApp();
  return <Text style={{ color: muted ? colors.muted : colors.ink, fontSize: 15, lineHeight: 22 }}>{typeof children === "string" ? translate(children, locale) : children}</Text>;
}
export function Heading({ children }: { children: ReactNode }) {
  const { colors, locale } = useApp();
  return <Text accessibilityRole="header" style={{ color: colors.ink, fontWeight: "700", fontSize: 20 }}>{typeof children === "string" ? translate(children, locale) : children}</Text>;
}
export function Button({ label, onPress, secondary = false, disabled = false }: { label: string; onPress: () => void; secondary?: boolean; disabled?: boolean }) {
  const { colors, locale } = useApp();
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
    style={({ pressed }) => ({ minHeight: 46, justifyContent: "center", alignItems: "center", paddingHorizontal: 16, paddingVertical: 10,
      borderRadius: 12, borderWidth: 1, borderColor: secondary ? colors.line : colors.brand,
      backgroundColor: secondary ? colors.surface : colors.brand, opacity: disabled ? 0.5 : pressed ? 0.75 : 1 })}>
    <Text style={{ fontWeight: "700", fontSize: 15, color: secondary ? colors.ink : colors.onBrand }}>{translate(label, locale)}</Text>
  </Pressable>;
}
export function Field({ label, ...props }: TextInputProps & { label: string }) {
  const { colors, rtl, locale } = useApp();
  return <View style={{ gap: 5 }}><Text style={{ color: colors.ink, fontWeight: "600" }}>{translate(label, locale)}</Text>
    <TextInput accessibilityLabel={translate(label, locale)} placeholderTextColor={colors.muted} {...props}
      style={[{ color: colors.ink, backgroundColor: colors.surface, borderColor: colors.line, borderWidth: 1, borderRadius: 10,
        paddingHorizontal: 12, paddingVertical: 10, minHeight: 46, writingDirection: rtl ? "rtl" : "ltr" }, props.style]} /></View>;
}
export function State({ loading, error, empty, retry }: { loading?: boolean; error?: string; empty?: string; retry?: () => void }) {
  const { colors } = useApp();
  if (loading) return <View accessibilityLabel="Loading" style={{ padding: 20 }}><ActivityIndicator color={colors.brand} /></View>;
  if (error) return <Card><Text accessibilityRole="alert" style={{ color: colors.danger }}>{error}</Text>{retry && <Button label="Retry" secondary onPress={retry} />}</Card>;
  return empty ? <Card><Label muted>{empty}</Label></Card> : null;
}
export function Gate({ children }: { children: ReactNode }) {
  const { session, ready } = useApp(); const router = useRouter();
  if (!ready) return <State loading />;
  if (!session) return <Card><Heading>Sign in to your workspace</Heading><Label muted>Access is limited to your organization.</Label>
    <Button label="Sign in" onPress={() => router.push("/auth")} /></Card>;
  return <React.Fragment key={String(session.org?.id || session.access_token.slice(-8))}>{children}</React.Fragment>;
}
export function useResource<T>(load: () => Promise<T>, dependencies: React.DependencyList) {
  const [data, setData] = useState<T | null>(null); const [error, setError] = useState(""); const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const retry = useCallback(() => setRevision(n => n + 1), []);
  useEffect(() => {
    let live = true;
    Promise.resolve().then(() => {
      if (!live) return null;
      setLoading(true); setError(""); setData(null);
      return load();
    }).then(value => { if (live) setData(value); }).catch(e => { if (live) setError(e instanceof Error ? e.message : "Request failed."); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
    // The caller provides the values that define the request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...dependencies, revision]);
  return { data, error, loading, retry };
}
export function confirmAction(title: string, detail: string, action: () => void) {
  Alert.alert(title, detail, [{ text: "Cancel", style: "cancel" }, { text: "Confirm", onPress: action }]);
}
export function errorText(e: unknown) { return e instanceof Error ? e.message : "Something went wrong."; }
const styles = StyleSheet.create({ content: { padding: 16, gap: 14, paddingBottom: 24 } });
