import React, { useEffect, useRef, useState } from "react";
import { Alert, AppState, FlatList, KeyboardAvoidingView, Linking, Platform, Text, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { useRouter } from "expo-router";
import { Button, Card, Field, Gate, Heading, Label, Screen, State, errorText, useResource } from "../components/ui";
import { trade } from "../lib/api";
import { externalUrl, formatDate, validateFile } from "../lib/core";
import { uploadWithProgress } from "../lib/session";
import { useApp } from "../state/AppState";
import type { Message } from "../lib/types";
function Citation({ item }: { item: Record<string, unknown> }) {
  const { locale } = useApp(); const router = useRouter();
  const url = typeof item.url === "string" ? externalUrl(item.url) : null;
  const title = String(item.title || item.source_title || "Source");
  if (item.source_type === "uploaded_document" && typeof item.document_id === "string") {
    const id = item.document_id;
    return <Button secondary label={"Open document · " + title} onPress={() => router.push({
      pathname: "/record/[kind]/[id]", params: { kind: "document", id,
        chunk: typeof item.chunk_index === "number" ? String(item.chunk_index) : "" }
    })} />;
  }
  return <Text accessibilityRole={url ? "link" : "text"} onPress={url ? () => void Linking.openURL(url).catch(() => undefined) : undefined}
    style={{ color: "#568b64", paddingVertical: 5, textDecorationLine: url ? "underline" : "none" }}>
    {title} · {formatDate(String(item.retrieved_at || item.checked_at || ""), locale)}{!url ? " · Link unavailable" : ""}
  </Text>;
}
const ChatMessage = React.memo(function ChatMessage({ message }: { message: Message }) {
  return <Card><Heading>{message.role === "user" ? "You" : "ASK AI"}</Heading><Label>{message.content}</Label>
    {message.citations_json?.map((c, i) => <Citation key={i} item={c} />)}
    {message.role === "assistant" && <Button secondary label="Report offensive content" onPress={() =>
      Alert.alert("Report offensive content?", "The answer excerpt will be shared with authorized support staff for review.", [
        { text: "Cancel", style: "cancel" }, { text: "Report", onPress: () => {
          void trade.reportAnswer(message.id, message.content)
            .then(() => Alert.alert("Report submitted", "Support can review your report."))
            .catch(() => Alert.alert("Report failed", "Please try again later."));
        } }
      ])} />}</Card>;
});
const renderChatMessage = ({ item }: { item: Message }) => <ChatMessage message={item} />;

function Chat() {
  const { colors } = useApp();
  const [historyInput, setHistoryInput] = useState(""); const [historyQuery, setHistoryQuery] = useState(""); const [historyOffset, setHistoryOffset] = useState(0);
  const history = useResource(() => trade.conversations(historyQuery, historyOffset), [historyQuery, historyOffset]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasOlder, setHasOlder] = useState(false); const [olderBusy, setOlderBusy] = useState(false);
  const [text, setText] = useState(""); const [mode, setMode] = useState("auto");
  const [showHistory, setShowHistory] = useState(false); const [job, setJob] = useState<{ id: string; status: string } | null>(null);
  const [attachment, setAttachment] = useState<{ id: string; name: string } | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const [pollError, setPollError] = useState("");
  const lock = useRef(false); const key = useRef<string | null>(null);
  const selection = useRef(0);
  async function open(id: string) {
    const version = ++selection.current;
    setError(""); setPollError(""); setShowHistory(false); setConversation(id); setMessages([]); setHasOlder(false); setJob(null); setAttachment(null);
    try {
      const rows = await trade.messages(id);
      if (version !== selection.current) return;
      setMessages(rows); setHasOlder(rows.length === 50);
      const pending = [...rows].reverse().find(m => m.job_id);
      if (pending?.job_id) {
        const j = await trade.job(pending.job_id);
        if (version === selection.current) setJob(j);
      }
    } catch (e) { if (version === selection.current) setError(errorText(e)); }
  }
  function fresh() { selection.current++; setConversation(null); setMessages([]); setHasOlder(false); setJob(null); setShowHistory(false); setError(""); setPollError(""); setAttachment(null); setText(""); key.current = null; }
  async function older() {
    const first = messages[0]; if (!conversation || !first || olderBusy) return;
    const version = selection.current; setOlderBusy(true);
    try {
      const rows = await trade.messages(conversation, first.id);
      if (version === selection.current) { setMessages(prev => [...rows, ...prev]); setHasOlder(rows.length === 50); }
    } catch (e) { setError(errorText(e)); } finally { setOlderBusy(false); }
  }
  const jobId = job?.id; const jobStatus = job?.status;
  useEffect(() => {
    if (!jobId || !conversation || !jobStatus || !["queued", "running", "validating", "processing", "pending"].includes(jobStatus)) return;
    let live = true; let running = false; let failures = 0; let complete = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const schedule = () => {
      if (live && !complete && AppState.currentState === "active") {
        clearTimeout(timer);
        timer = setTimeout(() => void tick(), Math.min(5000 * 2 ** failures, 30000));
      }
    };
    const tick = async () => {
      if (running || !live || AppState.currentState !== "active") return;
      running = true;
      try {
        const next = await trade.job(jobId);
        if (!live) return;
        if (!["queued", "running", "validating", "processing", "pending"].includes(next.status)) {
          const rows = await trade.messages(conversation);
          if (live) setMessages(prev => {
            const ids = new Set(rows.map(m => m.id));
            return [...prev.filter(m => !ids.has(m.id)), ...rows];
          });
          if (live) { complete = true; setPollError(""); setJob(next); }
          return;
        }
        failures = 0;
        setPollError("");
        setJob(previous => previous?.id === next.id && previous.status === next.status ? previous : next);
      } catch (e) {
        failures = Math.min(failures + 1, 3);
        if (live) setPollError(errorText(e));
      } finally {
        running = false;
        schedule();
      }
    };
    const subscription = AppState.addEventListener("change", state => {
      clearTimeout(timer);
      if (state === "active") void tick();
    });
    void tick();
    return () => { live = false; clearTimeout(timer); subscription.remove(); };
  }, [jobId, jobStatus, conversation]);
  async function send() {
    if (lock.current || !text.trim()) return;
    lock.current = true; setBusy(true); setError("");
    try {
      let id = conversation;
      if (!id) { id = (await trade.createConversation(text.trim())).id; setConversation(id); history.retry(); }
      if (!key.current) key.current = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
      const result = await trade.send(id, text.trim(), mode, key.current, attachment?.id);
      setMessages(prev => [...prev, result.message]); setJob(result.job); setText(""); setAttachment(null); key.current = null;
    } catch (e) { setError(errorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  async function attach() {
    if (lock.current) return;
    const picked = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: false, type: ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain", "text/csv"] });
    if (picked.canceled) return;
    const file = picked.assets[0]; if (!file) return;
    const invalid = validateFile(file.name, file.size);
    if (invalid) { setError(invalid); return; }
    lock.current = true; setBusy(true); setError(""); setProgress(0);
    try {
      const body = new FormData();
      body.append("file", { uri: file.uri, name: file.name, type: file.mimeType || "application/octet-stream" } as unknown as Blob);
      const doc = await uploadWithProgress<{ id: string; status: string } >("/api/ask/documents", body, setProgress);
      if (doc.status !== "ready") setError("Document status: " + doc.status + ". Check the document library before using it.");
      else setAttachment({ id: doc.id, name: file.name });
    } catch (e) { setError(errorText(e)); } finally { lock.current = false; setBusy(false); setProgress(null); }
  }
  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
    <View style={{ paddingHorizontal: 16, paddingTop: 10, gap: 8, backgroundColor: colors.bg }}>
      <Heading>ASK AI</Heading><View style={{ flexDirection: "row", gap: 8 }}>
        <Button secondary label="History" onPress={() => setShowHistory(v => !v)} /><Button secondary label="New chat" onPress={fresh} /></View>
      {showHistory && <Card><Field label="Search history" value={historyInput} onChangeText={setHistoryInput} onSubmitEditing={() => { setHistoryOffset(0); setHistoryQuery(historyInput); }} />
        <Button secondary label="Search" onPress={() => { setHistoryOffset(0); setHistoryQuery(historyInput); }} />
        <State loading={history.loading} error={history.error} retry={history.retry} empty={history.data?.length === 0 ? "No conversations yet." : undefined} />
        {history.data?.map(c => <Button key={c.id} secondary label={c.title} onPress={() => void open(c.id)} />)}
        <Button secondary label="Previous" disabled={!historyOffset} onPress={() => setHistoryOffset(n => Math.max(0, n - 50))} />
        <Button secondary label="Next" disabled={history.data?.length !== 50} onPress={() => setHistoryOffset(n => n + 50)} /></Card>}
    </View>
    <FlatList style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ padding: 16, gap: 12 }}
      keyboardShouldPersistTaps="handled" data={messages} keyExtractor={item => item.id} renderItem={renderChatMessage}
      initialNumToRender={8} maxToRenderPerBatch={8} windowSize={7}
      ListHeaderComponent={<>
      {hasOlder && <Button secondary label="Load older messages" disabled={olderBusy} onPress={() => void older()} />}
      {!messages.length && <Card><Heading>Research agricultural trade</Heading><Label muted>Ask a question and review the evidence returned by your workspace.</Label>
        {["Find UAE buyers for Indian basmati rice", "Compare turmeric suppliers in India", "Research agricultural export requirements"].map(p =>
          <Button key={p} secondary label={p} onPress={() => { setText(p); key.current = null; }} />)}</Card>}
      </>}
      ListFooterComponent={<>
      {job && <Card><Label muted>Research job · {job.status}</Label>
        {["queued", "running", "validating", "processing", "pending"].includes(job.status) && <Button secondary label="Cancel research" onPress={() => void trade.cancelJob(job.id).then(setJob).catch(e => setError(errorText(e)))} />}</Card>}
      <State error={error || pollError} retry={conversation ? () => void open(conversation) : undefined} />
      </>} />
    <View style={{ backgroundColor: colors.surface, padding: 12, gap: 8, borderTopWidth: 1, borderColor: colors.line }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
        {["auto", "search", "research"].map(m => <Button key={m} secondary={mode !== m} label={m} onPress={() => { setMode(m); key.current = null; }} />)}
      </View>
      <Field label="Message" value={text} onChangeText={v => { setText(v); key.current = null; }} multiline maxLength={4000} />
      {attachment && <Label muted>Attached · {attachment.name}</Label>}
      {progress !== null && <Label>Uploading · {progress}%</Label>}
      <View style={{ flexDirection: "row", gap: 8 }}><Button secondary label="Attach file" disabled={busy} onPress={() => void attach()} />
        <Button label={busy ? "Working…" : "Send"} disabled={busy || !text.trim()} onPress={() => void send()} /></View>
    </View>
  </KeyboardAvoidingView>;
}
export function AskScreen() { return <Screen scroll={false}><Gate><Chat /></Gate></Screen>; }
