// Browser voice helpers. Read-aloud (speechSynthesis) runs on the device. Dictation (SpeechRecognition) is
// provided by the browser: in Chrome it may send audio to the browser vendor's speech service, so the UI says so.
/* eslint-disable @typescript-eslint/no-explicit-any */
const W = typeof window !== "undefined" ? (window as any) : {};

export const canSpeak = !!(W.speechSynthesis && W.SpeechSynthesisUtterance);
export const Recognition: any = W.SpeechRecognition || W.webkitSpeechRecognition || null;
export const canDictate = !!Recognition;

/** Markdown and warning symbols out, so the voice reads sentences rather than punctuation. */
export function plainText(md: string): string {
  return md.replace(/```[\s\S]*?```/g, " ").replace(/`([^`]*)`/g, "$1").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_#>]+/g, "").replace(/^\s*[-•]\s+/gm, "").replace(/⚠️|↔/g, " ").replace(/\s+/g, " ").trim();
}

export function speak(text: string, lang: string | undefined, onEnd: () => void, rate = 1): void {
  if (!canSpeak) { onEnd(); return; }
  W.speechSynthesis.cancel();
  const u = new W.SpeechSynthesisUtterance(plainText(text));
  if (lang) u.lang = lang;
  u.rate = rate;
  u.onend = onEnd; u.onerror = onEnd;
  W.speechSynthesis.speak(u);
}
export function stopSpeaking(): void { if (canSpeak) W.speechSynthesis.cancel(); }

/** Start dictation. Calls onText with the best transcript so far; returns a stop function. */
export function dictate(lang: string, onText: (t: string, final: boolean) => void, onDone: (err?: string) => void): () => void {
  const r = new Recognition();
  r.lang = lang; r.interimResults = true; r.continuous = false;
  r.onresult = (e: any) => {
    let t = ""; let final = false;
    for (let i = 0; i < e.results.length; i++) { t += e.results[i][0].transcript; final = final || e.results[i].isFinal; }
    onText(t, final);
  };
  r.onerror = (e: any) => onDone(
    e.error === "not-allowed" ? "Microphone permission was denied. Allow it in the address bar, then try again."
    : e.error === "no-speech" ? "I didn't hear anything. Try again a little closer to the microphone."
    : e.error === "audio-capture" ? "No microphone was found."
    : e.error === "network" || e.error === "service-not-allowed" ? "This browser's speech service didn't respond (common in Edge, which often can't dictate on websites). Try Chrome or Safari, or use your device's own dictation (Windows: Win+H, Mac: press Fn twice), then edit and send."
    : "Dictation isn't available in this browser right now. You can type instead.");
  r.onend = () => onDone();
  try { r.start(); } catch { onDone("Dictation couldn't start."); }
  return () => { try { r.stop(); } catch { /* already stopped */ } };
}

export const LANGS: { code: string; name: string; tts: string }[] = [
  { code: "es", name: "Spanish", tts: "es-ES" }, { code: "fr", name: "French", tts: "fr-FR" }, { code: "pt", name: "Portuguese", tts: "pt-PT" },
  { code: "de", name: "German", tts: "de-DE" }, { code: "ar", name: "Arabic", tts: "ar-SA" }, { code: "sw", name: "Swahili", tts: "sw-KE" },
  { code: "hi", name: "Hindi", tts: "hi-IN" }, { code: "zh", name: "Chinese", tts: "zh-CN" },
];
/** Not on the assistant model's documented language list as far as we know: offered, but marked. */
export const WEAK_LANGS = new Set(["sw", "hi"]);
export const langLabel = (l: { code: string; name: string }) => (WEAK_LANGS.has(l.code) ? `${l.name} (less reliable)` : l.name);
