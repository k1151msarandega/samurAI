import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { J, post, useGet } from "../lib/api";
import { IconSend } from "../components/ui";
import { ROLES, chosenRole, useRole } from "../lib/persona";
import Cards, { Card } from "../components/Cards";
import { LANGS, canDictate, canSpeak, dictate, langLabel, speak, stopSpeaking } from "../lib/voice";

// Per-visitor conveniences kept in this browser only; every read and write is guarded because storage can be unavailable.
const pref = (k: string, d: string) => { try { return localStorage.getItem("atlas.ask." + k) || d; } catch { return d; } };
const setPref = (k: string, v: string) => { try { localStorage.setItem("atlas.ask." + k, v); } catch { /* ignore */ } };

type Msg = { role: "user" | "assistant"; content: string; how?: string; tools?: string[]; cards?: Card[]; variant?: string; lang?: string };
type Mode = "chat" | "symptoms";

const STARTERS: Record<Mode, string[]> = {
  chat: [
    "We have a diagnosis of Gaucher disease. What existing research or shared pathways could we build on?",
    "Explain Pompe disease in plain language, in three short cards.",
    "Which diseases bridge different mechanism groups?",
    "Are there active trials for Fabry disease near Harare, Zimbabwe?",
  ],
  symptoms: ["My child has a swollen belly and bone pain", "She keeps stumbling and seems to be losing skills she had", "A doctor mentioned a cherry red spot in his eye"],
};

export default function Ask({ initial }: { initial: string }) {
  const [mode, setMode] = useState<Mode>("chat");
  const [msgs, setMsgs] = useState<Record<Mode, Msg[]>>({ chat: [], symptoms: [] });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const status = useGet<J>("/chat/status");
  const role = useRole(); const picked = chosenRole();
  const end = useRef<HTMLDivElement>(null);
  const sent = useRef("");
  const list = msgs[mode];
  const [speaking, setSpeaking] = useState<number | null>(null);
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState("");
  const [lang, setLang] = useState("");
  const stopDictation = useRef<(() => void) | null>(null);
  const [level, setLevel] = useState(() => pref("level", "plain"));
  const [answerLang, setAnswerLang] = useState(() => pref("lang", "en"));
  const [rate, setRate] = useState(() => Number(pref("rate", "1")) || 1);
  useEffect(() => () => { stopSpeaking(); stopDictation.current?.(); }, []);

  /** Rewrite one answer (simpler / more detail / translate) and show it as a new message under it. */
  const rewrite = async (i: number, kind: "simpler" | "detail" | "translate", language?: string) => {
    if (busy) return;
    const m = list[i]; setBusy(true);
    const label = kind === "simpler" ? "Simpler version" : kind === "detail" ? "More detail" : `In ${LANGS.find((l) => l.code === language)?.name}`;
    const hist = [...list.slice(0, i), { role: "assistant", content: m.content } as Msg];
    try {
      const r = await post("/chat", { messages: hist.map(({ role, content }) => ({ role, content })), transform: { kind, language } });
      setMsgs((x) => ({ ...x, [mode]: [...x[mode], { role: "assistant", content: r.answer, how: r.how, variant: label, lang: language ? LANGS.find((l) => l.code === language)?.tts : m.lang }] }));
    } catch (e) {
      setMsgs((x) => ({ ...x, [mode]: [...x[mode], { role: "assistant", content: `I couldn't rewrite that just now (${(e as Error).message}). The original answer is unchanged.`, variant: label }] }));
    } finally { setBusy(false); }
  };

  const toggleSpeak = (i: number) => {
    if (speaking === i) { stopSpeaking(); setSpeaking(null); return; }
    setSpeaking(i); speak(list[i].content, list[i].lang ?? LANGS.find((l) => l.code === answerLang)?.tts, () => setSpeaking((c) => (c === i ? null : c)), rate);
  };

  const toggleDictate = () => {
    if (listening) { stopDictation.current?.(); return; }
    setVoiceNote(""); setListening(true);
    stopDictation.current = dictate(navigator.language || "en-US", (t) => setText(t), (err) => { setListening(false); if (err) setVoiceNote(err); });
  };

  const send = async (t: string, m: Mode = mode) => {
    t = t.trim(); if (!t || busy) return;
    const hist = [...msgs[m], { role: "user", content: t } as Msg];
    setMsgs((x) => ({ ...x, [m]: hist })); setText(""); setBusy(true);
    try {
      const r = await post("/chat", { mode: m, role: chosenRole(), reading_level: level, language: answerLang === "en" ? undefined : answerLang, messages: hist.map(({ role, content }) => ({ role, content })) });
      setMsgs((x) => ({ ...x, [m]: [...hist, { role: "assistant", content: r.answer, how: r.how, tools: r.tools, cards: r.cards }] }));
    } catch (e) {
      setMsgs((x) => ({ ...x, [m]: [...hist, { role: "assistant", content: `Sorry, I couldn't get an answer just now (${(e as Error).message}). Nothing was lost; you can try again.` }] }));
    } finally { setBusy(false); }
  };

  useEffect(() => { if (initial && sent.current !== initial) { sent.current = initial; setMode("symptoms"); send(initial, "symptoms"); } /* eslint-disable-next-line */ }, [initial]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [list.length, busy]);

  const providers: string[] = status.data?.providers ?? [];
  const names: Record<string, string> = { watsonx: "IBM Granite", openai: "OpenAI", gemini: "Gemini" };

  return (
    <div className="wrap">
      <div className="ask">
        <aside>
          <div>
            <p className="eyebrow">Assistant</p>
            <h1 style={{ fontSize: "2.2rem", marginBottom: 12 }}>Ask in your own words.</h1>
            <p className="small muted">It looks things up in the atlas before it answers, and says which evidence type backs each connection. It never diagnoses.</p>
          </div>
          <p className="small muted" role="status">{picked ? <>Answers are tuned for <b>{ROLES[role].label}</b>. Change it with “Viewing as” at the top right.</> : <>Answers use plain language. Pick who you are with “Viewing as” at the top right to tune them.</>}</p>
          <div className="seg" role="group" aria-label="Mode">
            <button type="button" aria-pressed={mode === "chat"} onClick={() => setMode("chat")}>Ask a question</button>
            <button type="button" aria-pressed={mode === "symptoms"} onClick={() => setMode("symptoms")}>Describe symptoms</button>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            <p className="fine" style={{ margin: 0 }}>Try one of these</p>
            {STARTERS[mode].map((s) => <button key={s} type="button" className="starter" onClick={() => send(s)} disabled={busy}>{s}</button>)}
          </div>
          <p className="fine">
            {providers.length ? <>AI connected: {providers.map((p) => names[p] ?? p).join(" → ")}. If one fails the next is used.</> : <>No AI key detected, so answers are built from atlas data with templates: real data, less fluent, no follow-up questions.</>}
            {status.data?.hint && <><br />{status.data.hint}</>}
          </p>
          {list.length > 0 && <button className="btn ghost sm" type="button" onClick={() => setMsgs((x) => ({ ...x, [mode]: [] }))}>Start over</button>}
        </aside>

        <section className="chat" aria-label="Conversation">
          <div className="log" role="log" aria-live="polite">
            {list.length === 0 && (
              <div className="empty">
                <h3>{mode === "chat" ? "What would you like to know?" : "What are you noticing?"}</h3>
                <p>{mode === "chat" ? "Ask about a disease, a gene, a trial or a connection." : "Say it the way you'd tell a friend. I'll find matching clinical features and ask a follow-up to narrow things down."}</p>
                <p className="fine">This is health information, not a diagnosis. In an emergency, contact your local emergency number.</p>
              </div>
            )}
            {list.map((m, i) => (
              <div key={i} className={"msg " + (m.role === "user" ? "user" : "bot")}>
                {m.role === "user" ? m.content : (
                  <>
                    <div className="md"><Markdown>{m.content}</Markdown></div>
                    {m.variant && <div className="variant">{m.variant}</div>}
                    {m.cards?.length ? <Cards cards={m.cards} /> : null}
                    {m.how && <div className="how">How this was made: {m.how}{m.tools?.length ? ` · tools: ${[...new Set(m.tools)].join(", ")}` : ""}</div>}
                    <div className="actions" role="group" aria-label="Change this answer">
                      <button type="button" className="chip" disabled={busy} onClick={() => rewrite(i, "simpler")}>Simpler</button>
                      <button type="button" className="chip" disabled={busy} onClick={() => rewrite(i, "detail")}>More detail</button>
                      <label className="chip sel">
                        <span className="sr">Translate this answer</span>
                        <select disabled={busy} value="" aria-label="Translate this answer" onChange={(e) => e.target.value && rewrite(i, "translate", e.target.value)}>
                          <option value="">Another language…</option>
                          {LANGS.map((l) => <option key={l.code} value={l.code}>{langLabel(l)}</option>)}
                        </select>
                      </label>
                      {canSpeak && <button type="button" className="chip" aria-pressed={speaking === i} onClick={() => toggleSpeak(i)}>{speaking === i ? "Stop reading" : "Read aloud"}</button>}
                    </div>
                  </>
                )}
              </div>
            ))}
            {busy && <div className="msg bot" role="status" aria-label="Thinking"><span className="typing"><i /><i /><i /></span></div>}
            <div ref={end} />
          </div>
          <div className="asksettings" role="group" aria-label="How the assistant answers">
            <label>Reading level
              <select value={level} onChange={(e) => { setLevel(e.target.value); setPref("level", e.target.value); }}>
                <option value="plain">Plain words</option><option value="standard">Standard</option><option value="clinical">Clinical</option>
              </select>
            </label>
            <label>Answer in
              <select value={answerLang} onChange={(e) => { setAnswerLang(e.target.value); setPref("lang", e.target.value); }}>
                <option value="en">English</option>{LANGS.map((l) => <option key={l.code} value={l.code}>{langLabel(l)}</option>)}
              </select>
            </label>
            {canSpeak && <label>Reading speed
              <select value={String(rate)} onChange={(e) => { setRate(Number(e.target.value)); setPref("rate", e.target.value); }}>
                <option value="0.8">Slow</option><option value="1">Normal</option><option value="1.25">Fast</option>
              </select>
            </label>}
          </div>
          <form className="composer" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            {canDictate && <button type="button" className="btn ghost" aria-pressed={listening} onClick={toggleDictate} title="Uses your browser's speech service. In Chrome the audio may be sent to Google to be turned into text.">{listening ? "Stop" : "Dictate"}</button>}
            <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={mode === "chat" ? "Ask about a disease, gene, trial or connection" : "Describe a symptom, or answer the question above"} aria-label="Your message" />
            <button className="btn" type="submit" disabled={busy || !text.trim()}><IconSend />Send</button>
          </form>
          {(voiceNote || listening) && <p className="fine" role="status" style={{ padding: "0 14px 12px", margin: 0 }}>{listening ? "Listening… Dictation uses your browser's speech service; in Chrome the audio may be sent to Google." : voiceNote}</p>}
        </section>
      </div>
    </div>
  );
}
