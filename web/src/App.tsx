import { lazy, Suspense, useEffect, useState } from "react";
import { href, useRoute } from "./lib/router";
import { J, useGet } from "./lib/api";
import { useTheme } from "./lib/util";
import { ROLES, ROLE_KEYS, Role, setRole, useRole } from "./lib/persona";
import SearchBox from "./components/SearchBox";
import { IconMenu, IconMoon, IconSun, Loading, Logo } from "./components/ui";
import Home from "./pages/Home";

const Disease = lazy(() => import("./pages/Disease"));
const Explore = lazy(() => import("./pages/Explore"));
const Search = lazy(() => import("./pages/Search"));
const Adapt = lazy(() => import("./pages/Adapt"));
const Watch = lazy(() => import("./pages/Watch"));
const Gene = lazy(() => import("./pages/Gene"));
const Ask = lazy(() => import("./pages/Ask"));
const Evidence = lazy(() => import("./pages/Evidence"));

function Header({ section }: { section: string }) {
  const [open, setOpen] = useState(false);
  const theme = useTheme();
  const role = useRole();
  const [mode, setMode] = useState(theme.read());
  useEffect(() => setOpen(false), [section]);
  const link = (to: string, label: string, key: string) => <a href={to} aria-current={section === key ? "page" : undefined}>{label}</a>;
  return (
    <header className="header">
      <div className="wrap">
        <a className="brand" href="#/"><Logo />Rare Disease Atlas</a>
        <nav className={"nav" + (open ? " open" : "")} aria-label="Main">
          {link(href("explore", "clusters"), "Explore", "explore")}
          {link(href("ask"), "Ask", "ask")}
          {link(href("watch"), "Watch", "watch")}
          {link(href("evidence"), "Evidence", "evidence")}
        </nav>
        <div className="grow" />
        {section !== "" && <div className="search"><SearchBox variant="header" /></div>}
        <label className="persona"><span>Viewing as</span>
          <select value={role} onChange={(e) => setRole(e.target.value as Role)} aria-label="Viewing as">
            {ROLE_KEYS.map((k) => <option key={k} value={k}>{ROLES[k].label}</option>)}
          </select>
        </label>
        <button className="iconbtn" type="button" aria-label={mode === "dark" ? "Switch to light theme" : "Switch to dark theme"}
          onClick={() => { const n = mode === "dark" ? "light" : "dark"; theme.set(n); setMode(n); }}>
          {mode === "dark" ? <IconSun /> : <IconMoon />}
        </button>
        <button className="iconbtn menubtn" type="button" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}><IconMenu /></button>
      </div>
    </header>
  );
}

function Footer() {
  const meta = useGet<J>("/meta");
  return (
    <footer className="footer">
      <div className="wrap">
        <div className="cols">
          <div>
            <h4>Rare Disease Atlas</h4>
            <p style={{ maxWidth: "46ch" }}>{meta.data?.notice ?? "This is a health information resource, not a diagnostic tool."}</p>
          </div>
          <div>
            <p className="fine" style={{ textTransform: "uppercase", letterSpacing: ".14em", fontWeight: 700 }}>Explore</p>
            <p><a href={href("explore", "clusters")}>Mechanism groups</a><br /><a href={href("explore", "path")}>Find a path</a><br /><a href={href("explore", "predicted")}>Predicted links</a></p>
          </div>
          <div>
            <p className="fine" style={{ textTransform: "uppercase", letterSpacing: ".14em", fontWeight: 700 }}>Data</p>
            <p>HPO release {meta.data?.hpo_release ?? "…"}<br />Built {meta.data?.built_at ?? "…"}<br /><a href={href("evidence")}>Sources and limits</a></p>
          </div>
        </div>
      </div>
    </footer>
  );
}

export default function App() {
  const { parts, query } = useRoute();
  const [root, a, b] = parts;
  const section = root ?? "";
  const nav = section === "disease" || section === "adapt" || section === "gene" || section === "search" ? "explore" : section;

  useEffect(() => { window.scrollTo({ top: 0 }); document.getElementById("main")?.focus({ preventScroll: true }); }, [parts.join("/")]);
  useEffect(() => {
    document.title = (section === "" ? "" : section.charAt(0).toUpperCase() + section.slice(1) + " · ") + "Rare Disease Atlas";
  }, [section]);

  let page;
  switch (section) {
    case "": page = <Home />; break;
    case "disease": page = <Disease id={a} />; break;
    case "adapt": page = <Adapt id={a} />; break;
    case "watch": page = <Watch add={query.get("add")} />; break;
    case "gene": page = <Gene symbol={a} />; break;
    case "search": page = <Search q={query.get("q") ?? ""} />; break;
    case "explore": page = <Explore tab={a ?? "clusters"} id={b} query={query} />; break;
    case "ask": page = <Ask initial={query.get("q") ?? ""} />; break;
    case "evidence": page = <Evidence />; break;
    default: page = <div className="wrap notfound"><h1>That page doesn't exist.</h1><p style={{ marginTop: 20 }}><a className="btn" href="#/">Back to the atlas</a></p></div>;
  }
  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to content</a>
      <Header section={nav} />
      <main id="main" tabIndex={-1} style={{ paddingBottom: ["disease", "explore", "ask", "search", "gene"].includes(section) ? 96 : 0 }}><Suspense fallback={<Loading />}>{page}</Suspense></main>
      <Footer />
    </>
  );
}
