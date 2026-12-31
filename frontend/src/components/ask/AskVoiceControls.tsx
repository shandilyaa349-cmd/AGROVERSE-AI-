"use client";

import React, { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Mic, MicOff, Volume2, VolumeX } from "lucide-react";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}
interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}
interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}
interface SpeechRecognitionErrorEventLike {
  error?: string;
}
interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechWindow = Window & {
  SpeechRecognition?: new () => SpeechRecognitionLike;
  webkitSpeechRecognition?: new () => SpeechRecognitionLike;
};

const subscribeNoop = () => () => {};

function getSpeechLang(locale: string): string {
  const code = (locale || "en").toLowerCase();
  if (code.startsWith("hi")) return "hi-IN";
  if (code.startsWith("ar")) return "ar-AE";
  if (code.startsWith("fr")) return "fr-FR";
  if (code.startsWith("es")) return "es-ES";
  if (code.startsWith("pt")) return "pt-BR";
  return "en-IN";
}

function checkSpeechRecognition(): boolean {
  if (typeof window === "undefined") return false;
  const win = window as SpeechWindow;
  return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
}

function checkSpeechSynthesis(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " Code block omitted. ")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, "$1")
    .replace(/\[\d+\]/g, "")
    .replace(/[#*`_~>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

// Track active TTS utterance owner so multiple AskSpeakButton instances stay synced.
let activeSpeakerId: string | null = null;
const speakerListeners = new Set<() => void>();
function setActiveSpeaker(id: string | null) {
  activeSpeakerId = id;
  speakerListeners.forEach((cb) => cb());
}
function subscribeSpeaker(cb: () => void) {
  speakerListeners.add(cb);
  return () => {
    speakerListeners.delete(cb);
  };
}

/** Optional browser-native voice dictation (zero cloud cost, multilingual). */
export function AskVoiceInputButton({
  locale,
  disabled,
  onTranscript,
}: {
  locale: string;
  disabled?: boolean;
  onTranscript: (text: string) => void;
}) {
  const supported = useSyncExternalStore(subscribeNoop, checkSpeechRecognition, () => false);
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const recRef = useRef<SpeechRecognitionLike | null>(null);

  const stopActive = () => {
    const cur = recRef.current;
    recRef.current = null;
    if (cur) {
      cur.onresult = null;
      cur.onerror = null;
      cur.onend = null;
      try {
        cur.stop();
      } catch {
        // Ignore stop errors if recognition already ended
      }
    }
    setListening(false);
  };

  useEffect(() => {
    if (disabled && recRef.current) {
      const cur = recRef.current;
      recRef.current = null;
      cur.onresult = null;
      cur.onerror = null;
      cur.onend = null;
      try { cur.stop(); } catch { /* ignore */ }
    }
  }, [disabled]);

  useEffect(() => () => {
    const cur = recRef.current;
    recRef.current = null;
    if (cur) {
      cur.onresult = null;
      cur.onerror = null;
      cur.onend = null;
      try { cur.stop(); } catch { /* ignore */ }
    }
  }, []);

  if (!supported) {
    return (
      <span className="text-[11px] text-muted" aria-label="Voice input is unavailable in this browser">
        Voice unavailable
      </span>
    );
  }

  const toggle = () => {
    if (listening) {
      stopActive();
      return;
    }
    setVoiceError("");
    const win = window as SpeechWindow;
    const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = getSpeechLang(locale);
    rec.interimResults = false;
    rec.continuous = false;
    rec.onresult = (event) => {
      if (recRef.current !== rec) return;
      const parts: string[] = [];
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        if (res?.isFinal && res[0]?.transcript) {
          parts.push(res[0].transcript.trim());
        }
      }
      const combined = parts.join(" ").trim();
      if (combined) onTranscript(combined);
    };
    rec.onerror = (ev) => {
      if (recRef.current !== rec) return;
      recRef.current = null;
      setListening(false);
      if (ev?.error === "not-allowed") {
        setVoiceError("Microphone permission denied.");
      } else if (ev?.error && ev.error !== "no-speech" && ev.error !== "aborted") {
        setVoiceError("Voice input error.");
      }
    };
    rec.onend = () => {
      if (recRef.current !== rec) return;
      recRef.current = null;
      setListening(false);
    };
    recRef.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch {
      recRef.current = null;
      setListening(false);
      setVoiceError("Could not start voice input.");
    }
  };

  return (
    <span className="inline-flex items-center gap-1.5">
      <button
        type="button"
        className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-xs"
        disabled={disabled}
        onClick={toggle}
        aria-pressed={listening}
        aria-label={listening ? "Stop voice input" : "Start voice input"}
      >
        {listening ? <MicOff size={14} aria-hidden="true" /> : <Mic size={14} aria-hidden="true" />}
        {listening ? "Listening…" : "Voice"}
      </button>
      {voiceError && <span role="alert" className="text-[11px] text-danger">{voiceError}</span>}
    </span>
  );
}

/** Optional local browser text-to-speech button for reading an assistant reply aloud. */
export function AskSpeakButton({ id, text, locale }: { id: string; text: string; locale: string }) {
  const supported = useSyncExternalStore(subscribeNoop, checkSpeechSynthesis, () => false);
  const currentSpeaker = useSyncExternalStore(subscribeSpeaker, () => activeSpeakerId, () => null);
  const speaking = currentSpeaker === id;

  useEffect(() => () => {
    if (activeSpeakerId === id && typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      setActiveSpeaker(null);
    }
  }, [id]);

  if (!supported || !text.trim()) return null;

  const toggle = () => {
    if (speaking) {
      window.speechSynthesis.cancel();
      setActiveSpeaker(null);
      return;
    }
    window.speechSynthesis.cancel();
    const cleaned = stripMarkdownForSpeech(text).slice(0, 4000);
    if (!cleaned) return;
    const utter = new SpeechSynthesisUtterance(cleaned);
    utter.lang = getSpeechLang(locale);
    utter.onend = () => {
      if (activeSpeakerId === id) setActiveSpeaker(null);
    };
    utter.onerror = () => {
      if (activeSpeakerId === id) setActiveSpeaker(null);
    };
    setActiveSpeaker(id);
    window.speechSynthesis.speak(utter);
  };

  return (
    <button
      type="button"
      className="inline-flex min-h-[32px] items-center gap-1 px-1 hover:text-ink underline-offset-2 hover:underline"
      onClick={toggle}
      aria-pressed={speaking}
      aria-label={speaking ? "Stop reading aloud" : "Read answer aloud"}
    >
      {speaking ? <VolumeX size={13} aria-hidden="true" /> : <Volume2 size={13} aria-hidden="true" />}
      {speaking ? "Stop audio" : "Listen"}
    </button>
  );
}
