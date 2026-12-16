import React, { useRef, useState } from "react";
import { Pressable, Text } from "react-native";
import { useRouter } from "expo-router";
import { Button, Card, Field, Label, Screen, State, errorText } from "../components/ui";
import { useApp } from "../state/AppState";
import { request } from "../lib/http";
export function AuthScreen() {
  const { signIn, startupError, colors } = useApp(); const router = useRouter();
  const [mode, setMode] = useState<"login" | "register" | "recover" | "reset">("login");
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [name, setName] = useState("");
  const [org, setOrg] = useState(""); const [country, setCountry] = useState(""); const [role, setRole] = useState<"buyer" | "supplier">("buyer");
  const [token, setToken] = useState(""); const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState(startupError); const [notice, setNotice] = useState("");
  function change(m: typeof mode) { setMode(m); setError(""); setNotice(""); setPassword(""); setToken(""); }
  async function submit() {
    if (lock.current) return;
    if (mode !== "reset" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) { setError("Enter a valid email address."); return; }
    if (mode !== "recover" && password.length < (mode === "login" ? 1 : 8)) { setError("Check your password length."); return; }
    if (mode === "register" && (name.trim().length < 2 || org.trim().length < 2 || !/^[A-Z]{2}$/.test(country))) { setError("Enter your name, company and two-letter country code."); return; }
    lock.current = true; setBusy(true); setError(""); setNotice("");
    try {
      if (mode === "recover") {
        await request("/api/v1/auth/recovery/request", { method: "POST", body: { email: email.trim() } });
        setNotice("If the account exists, recovery instructions will be sent according to the server's email configuration.");
      } else if (mode === "reset") {
        await request("/api/v1/auth/recovery/confirm", { method: "POST", body: { token: token.trim(), new_password: password } });
        change("login"); setNotice("Password updated. Sign in to continue.");
      } else {
        await signIn(mode === "register" ? { email: email.trim(), password, full_name: name.trim(), org_name: org.trim(), org_type: role, country_code: country } : { email: email.trim(), password }, mode === "register");
        if (router.canGoBack()) router.back(); else router.replace("/");
      }
    } catch (e) { setError(errorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  return <Screen title={mode === "login" ? "Welcome back" : mode === "register" ? "Create your workspace" : "Account recovery"} subtitle="Secure access to your agricultural trade workspace.">
    <Card>
      {mode !== "reset" && <Field label="Email" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoComplete="email" />}
      {mode === "register" && <><Field label="Full name" value={name} onChangeText={setName} /><Field label="Organization name" value={org} onChangeText={setOrg} />
        <Field label="Country code (e.g. IN)" value={country} onChangeText={v => setCountry(v.toUpperCase().slice(0, 2))} autoCapitalize="characters" />
        <Label>Account role</Label><Button label={role === "buyer" ? "Buyer ✓" : "Buyer"} secondary onPress={() => setRole("buyer")} />
        <Button label={role === "supplier" ? "Supplier ✓" : "Supplier"} secondary onPress={() => setRole("supplier")} /></>}
      {mode === "reset" && <Field label="Recovery token" value={token} onChangeText={setToken} autoCapitalize="none" secureTextEntry />}
      {mode !== "recover" && <><Field label="Password" value={password} onChangeText={setPassword} secureTextEntry={!visible} autoCapitalize="none" />
        <Pressable accessibilityRole="button" onPress={() => setVisible(v => !v)}><Text style={{ color: colors.brand, padding: 8 }}>{visible ? "Hide password" : "Show password"}</Text></Pressable></>}
      <State error={error} />{notice ? <Label>{notice}</Label> : null}
      <Button label={busy ? "Working…" : mode === "login" ? "Sign in" : mode === "register" ? "Create account" : mode === "recover" ? "Request recovery" : "Reset password"} disabled={busy} onPress={() => void submit()} />
      <Button secondary label={mode === "login" ? "Create account" : "Back to sign in"} onPress={() => change(mode === "login" ? "register" : "login")} />
      {mode === "login" && <Button secondary label="Forgot password?" onPress={() => change("recover")} />}
      {mode === "recover" && <Button secondary label="I have a recovery token" onPress={() => change("reset")} />}
    </Card>
  </Screen>;
}
