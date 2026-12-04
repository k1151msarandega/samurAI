import { useEffect, useId, useRef, useState } from "react";
import { enc, get, J } from "../lib/api";
import { go } from "../lib/router";
import { Dot, IconSearch } from "./ui";

type Item = { key: string; label: string; sub?: string; cluster?: string | null; to: string; group: string };

export default function SearchBox({ variant = "hero", autoFocus = false, initial = "" }: { variant?: "hero" | "header"; autoFocus?: boolean; initial?: string }) {
  const [q, setQ] = useState(initial);
  const [items, setItems] = useState<Item[]>([]);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(-1);
  const box = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    const s = q.trim();
    if (s.length < 2) { setItems([]); return; }
    let live = true;
    const t = setTimeout(async () => {
      try {
        const r: J = await get(`/search?q=${enc(s)}&limit=10`);
        if (!live) return;
        const out: Item[] = [];
        for (const x of r.results as J[]) {
          if (x.type === "disease") out.push({ key: x.id, label: x.label, sub: x.matched_on === "alias" ? `also called “${x.matched_text}”` : "disease", cluster: x.cluster, to: `#/disease/${enc(x.id)}`, group: "Diseases" });
          else if (x.type === "gene") out.push({ key: x.id, label: x.label, sub: "gene", to: `#/gene/${enc(x.label)}`, group: "Genes" });
          else if (x.type === "mechanism") out.push({ key: x.id, label: x.label, sub: "mechanism", to: `#/explore/mechanisms?m=${enc(x.id)}`, group: "Mechanisms" });
          else if (x.type === "phenotype") out.push({ key: x.id, label: x.label, sub: "clinical feature", to: `#/search?q=${enc(x.label)}`, group: "Features" });
        }
        out.push({ key: "sym", label: `Find conditions that mention “${s}”`, sub: "features", to: `#/search?q=${enc(s)}`, group: "More" });
        out.push({ key: "ask", label: `Ask the assistant about “${s}”`, sub: "plain language", to: `#/ask?q=${enc(s)}`, group: "More" });
        setItems(out); setSel(-1);
      } catch { if (live) setItems([]); }
    }, 180);
    return () => { live = false; clearTimeout(t); };
  }, [q]);

  useEffect(() => {
    const f = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, []);

  const choose = (to: string) => { setOpen(false); go(to); if (variant === "header") setQ(""); };
  const submit = () => {
    if (sel >= 0 && items[sel]) return choose(items[sel].to);
    if (q.trim()) choose(`#/search?q=${enc(q.trim())}`);
  };

  let lastGroup = "";
  return (
    <div className="searchbox" ref={box}>
      <IconSearch size={variant === "hero" ? 22 : 17} />
      <input
        className="input" type="search" role="combobox" aria-expanded={open && items.length > 0} aria-controls={id} aria-autocomplete="list"
        aria-activedescendant={sel >= 0 ? `${id}-${sel}` : undefined} aria-label="Search diseases, genes or symptoms" autoFocus={autoFocus}
        placeholder={variant === "hero" ? "A disease, a gene, or a symptom: “Gaucher”, “GBA1”, “enlarged spleen”" : "Search the atlas"}
        value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setSel((s) => Math.min(items.length - 1, s + 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(-1, s - 1)); }
          else if (e.key === "Enter") { e.preventDefault(); submit(); }
          else if (e.key === "Escape") setOpen(false);
        }}
      />
      {open && items.length > 0 && (
        <div className="suggest" role="listbox" id={id}>
          {items.map((it, i) => {
            const head = it.group !== lastGroup ? (lastGroup = it.group, <h5 key={"h" + it.group} role="presentation">{it.group}</h5>) : null;
            return (
              <div key={it.key + i}>
                {head}
                <a id={`${id}-${i}`} role="option" aria-selected={i === sel} href={it.to} onClick={(e) => { e.preventDefault(); choose(it.to); }} onMouseEnter={() => setSel(i)}>
                  {it.cluster && <Dot cluster={it.cluster} />}
                  <span>{it.label}</span>
                  {it.sub && <small>{it.sub}</small>}
                </a>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
