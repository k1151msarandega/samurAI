import { ReactNode } from "react";
import { CLUSTER_VAR } from "../lib/evidence";

const I = (d: ReactNode, size = 20) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
export const IconSearch = ({ size }: { size?: number }) => I(<><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>, size);
export const IconSun = () => I(<><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>);
export const IconMoon = () => I(<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />);
export const IconMenu = () => I(<path d="M4 7h16M4 12h16M4 17h16" />);
export const IconArrow = ({ size = 16 }: { size?: number }) => I(<path d="M5 12h14M13 6l6 6-6 6" />, size);
export const IconExt = () => I(<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />, 14);
export const IconSend = () => I(<path d="m4 12 16-8-6 16-3-7z" />, 18);

export function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
      <g stroke="var(--ink)" strokeWidth="2" fill="none"><path d="M16 16 6 8M16 16l10-4M16 16l-6 10M16 16l9 9" /></g>
      <circle cx="16" cy="16" r="5.5" fill="var(--ink)" />
      <circle cx="6" cy="8" r="3" fill="var(--cl1)" /><circle cx="26" cy="12" r="3" fill="var(--cl4)" />
      <circle cx="10" cy="26" r="3" fill="var(--cl3)" /><circle cx="25" cy="25" r="3" fill="var(--cl2)" />
    </svg>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="loading" role="status">{label}</div>;
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="wrap section tight">
      <div className="callout warn" role="alert"><div><b>Couldn't load this.</b> {error}. Check your connection and try again; nothing on this page has been changed.</div></div>
    </div>
  );
}

export function Dot({ cluster }: { cluster?: string | null }) {
  return <span className="dot" style={{ background: CLUSTER_VAR(cluster) }} aria-hidden="true" />;
}

export function Sec({ eyebrow, title, children, lead }: { eyebrow?: string; title: string; lead?: ReactNode; children?: ReactNode }) {
  return (
    <>
      <div className="sec-head">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h2>{title}</h2>
        {lead && <p>{lead}</p>}
      </div>
      {children}
    </>
  );
}

export function Bar({ value, max = 1, color }: { value: number; max?: number; color?: string }) {
  return <div className="bar" role="presentation"><i style={{ width: `${Math.max(3, Math.min(100, (value / max) * 100))}%`, background: color }} /></div>;
}

export function NotLoaded({ children }: { children: ReactNode }) {
  return <p className="fine" style={{ margin: "6px 0" }}>Not loaded yet: {children}</p>;
}
