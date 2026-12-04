import { useEffect, useMemo, useRef, useState } from "react";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, Simulation } from "d3-force";
import { CLUSTER_VAR, ev, evColor } from "../lib/evidence";

export type GNode = { id: string; label: string; type: string; cluster?: string | null; note?: string; size?: number; x?: number; y?: number; fx?: number | null; fy?: number | null };
export type GLink = { source: string; target: string; evidence_type: string; confidence: number; label?: string; dash?: string; color?: string; weak?: boolean };
type SimNode = GNode & { r: number };
type SimLink = { source: SimNode; target: SimNode; evidence_type: string; confidence: number; label?: string; dash?: string; color?: string; weak?: boolean };

const W = 760, H = 540;
const radius = (n: GNode, center?: string) => (n.size ? n.size : n.id === center ? 22 : n.type === "phenotype" ? 6 : n.type === "disease" ? 12 : 11);

function shape(n: SimNode, fill: string, extra: object) {
  const r = n.r;
  switch (n.type) {
    case "gene": return <rect className="shape" x={-r} y={-r} width={r * 2} height={r * 2} rx={4} fill={fill} {...extra} />;
    case "mechanism": return <polygon className="shape" points={[0, 1, 2, 3, 4, 5].map((i) => `${(Math.cos((Math.PI / 3) * i) * (r + 2)).toFixed(1)},${(Math.sin((Math.PI / 3) * i) * (r + 2)).toFixed(1)}`).join(" ")} fill={fill} {...extra} />;
    case "patient_group": return <polygon className="shape" points={`0,${-r - 2} ${r + 2},${r} ${-r - 2},${r}`} fill={fill} {...extra} />;
    default: return <circle className="shape" r={r} fill={fill} {...extra} />;
  }
}
const fillFor = (n: GNode) =>
  n.type === "disease" ? CLUSTER_VAR(n.cluster) : n.type === "gene" ? "var(--navy)" : n.type === "mechanism" ? "var(--green)" : n.type === "patient_group" ? "var(--ev-inferred)" : "var(--card)";
const TYPE_LABEL: Record<string, string> = { disease: "Disease", gene: "Gene", mechanism: "Mechanism", phenotype: "Clinical feature", patient_group: "Patient group" };

export default function ForceGraph({ nodes, links, center, onOpen, height = H, label = "Network graph", selected, labels = "auto", highlight }: {
  nodes: GNode[]; links: GLink[]; center?: string; onOpen?: (n: GNode) => void; height?: number; label?: string; selected?: string | null; labels?: "auto" | "hover"; highlight?: ((n: GNode) => boolean) | null;
}) {
  const svg = useRef<SVGSVGElement>(null);
  const sim = useRef<Simulation<SimNode, undefined> | null>(null);
  const [, bump] = useState(0);
  const [view, setView] = useState({ k: 1, x: 0, y: 0 });
  const [hover, setHover] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const raf = useRef(0);
  const touched = useRef(false);
  const fitRef = useRef<() => void>(() => {});

  const { sn, sl } = useMemo(() => {
    const sn: SimNode[] = nodes.map((n) => ({ ...n, r: radius(n, center) }));
    const byId = new Map(sn.map((n) => [n.id, n]));
    const sl: SimLink[] = links.filter((l) => byId.has(l.source) && byId.has(l.target)).map((l) => ({ ...l, source: byId.get(l.source)!, target: byId.get(l.target)! }));
    return { sn, sl };
  }, [nodes, links, center]);

  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    touched.current = false;
    const fit = () => {
      if (touched.current || !sn.length) return;
      const xs = sn.map((n) => n.x ?? W / 2), ys = sn.map((n) => n.y ?? H / 2), r = 46;
      const x0 = Math.min(...xs) - r, x1 = Math.max(...xs) + r, y0 = Math.min(...ys) - r, y1 = Math.max(...ys) + r;
      const k = Math.min(1.8, W / (x1 - x0), H / (y1 - y0));
      setView({ k, x: W / 2 - (k * (x0 + x1)) / 2, y: H / 2 - (k * (y0 + y1)) / 2 });
    };
    fitRef.current = fit;
    let ticks = 0;
    const c = sn.find((n) => n.id === center);
    if (c) { c.fx = W / 2; c.fy = H / 2; }
    const s = forceSimulation<SimNode>(sn)
      .force("link", forceLink<SimNode, SimLink>(sl).id((d) => d.id).distance((l) => (l.weak ? 260 : l.target.type === "phenotype" || l.source.type === "phenotype" ? 90 : 130)).strength((l) => (l.weak ? 0.03 : 0.55)))
      .force("charge", forceManyBody<SimNode>().strength((d) => (d.type === "phenotype" ? -90 : -330)))
      .force("collide", forceCollide<SimNode>((d) => d.r + (d.type === "phenotype" ? 4 : 22)))
      .force("x", forceX(W / 2).strength(0.04)).force("y", forceY(H / 2).strength(0.06))
      .force("center", forceCenter(W / 2, H / 2));
    sim.current = s;
    if (reduce) { s.stop(); for (let i = 0; i < 320; i++) s.tick(); fit(); bump((x) => x + 1); }
    else s.on("tick", () => { ticks++; if (ticks === 70 || ticks === 160) fit(); if (!raf.current) raf.current = requestAnimationFrame(() => { raf.current = 0; bump((x) => x + 1); }); });
    return () => { s.stop(); if (raf.current) cancelAnimationFrame(raf.current); raf.current = 0; };
  }, [sn, sl, center]);

  // wheel zoom needs a non-passive listener to stop the page scrolling while the pointer is over the graph
  useEffect(() => {
    const el = svg.current; if (!el) return;
    const f = (e: WheelEvent) => {
      e.preventDefault(); touched.current = true;
      const b = el.getBoundingClientRect();
      const px = ((e.clientX - b.left) / b.width) * W, py = ((e.clientY - b.top) / b.height) * H;
      setView((v) => {
        const k = Math.min(3.2, Math.max(0.5, v.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
        return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k };
      });
    };
    el.addEventListener("wheel", f, { passive: false });
    return () => el.removeEventListener("wheel", f);
  }, []);

  const toGraph = (e: { clientX: number; clientY: number }) => {
    const b = svg.current!.getBoundingClientRect();
    return { x: (((e.clientX - b.left) / b.width) * W - view.x) / view.k, y: (((e.clientY - b.top) / b.height) * H - view.y) / view.k, sx: ((e.clientX - b.left) / b.width) * W, sy: ((e.clientY - b.top) / b.height) * H };
  };
  const drag = useRef<null | { id: string | null; sx: number; sy: number; vx: number; vy: number; moved: boolean }>(null);

  const down = (e: React.PointerEvent, id: string | null) => {
    e.stopPropagation();
    (svg.current as SVGSVGElement).setPointerCapture(e.pointerId);
    const g = toGraph(e);
    drag.current = { id, sx: g.sx, sy: g.sy, vx: view.x, vy: view.y, moved: false };
    setDragging(true);
  };
  const move = (e: React.PointerEvent) => {
    const d = drag.current; if (!d) return;
    const g = toGraph(e);
    if (Math.hypot(g.sx - d.sx, g.sy - d.sy) > 4) { d.moved = true; touched.current = true; }
    if (!d.moved) return;
    if (d.id) {
      const n = sn.find((x) => x.id === d.id)!; n.fx = g.x; n.fy = g.y; sim.current?.alphaTarget(0.25).restart();
    } else setView((v) => ({ ...v, x: d.vx + (g.sx - d.sx), y: d.vy + (g.sy - d.sy) }));
  };
  const up = () => {
    const d = drag.current; drag.current = null; setDragging(false);
    if (!d) return;
    if (d.id) {
      const n = sn.find((x) => x.id === d.id)!;
      if (!d.moved) onOpen?.(n);
      if (n.id !== center) { n.fx = null; n.fy = null; }
      sim.current?.alphaTarget(0);
    }
  };

  const focus = hover ?? selected ?? null;
  const hn = hover ? sn.find((n) => n.id === hover) : null;
  const nbr = new Set<string>(); if (focus) { nbr.add(focus); sl.forEach((l) => { if (l.source.id === focus) nbr.add(l.target.id); if (l.target.id === focus) nbr.add(l.source.id); }); }
  const hl = new Set(highlight ? sn.filter(highlight).map((n) => n.id) : []);
  const dim = (id: string) => (focus && !nbr.has(id) ? 0.2 : highlight && !hl.has(id) ? 0.18 : 1);
  const showLabel = (n: SimNode) => labels === "hover" ? n.id === focus || (focus != null && nbr.has(n.id)) : n.id === center || n.id === hover || (n.type !== "phenotype" && (!hover || nbr.has(n.id))) || (n.type === "phenotype" && hover != null && nbr.has(n.id) && nbr.size < 8);
  const zoom = (f: number) => { touched.current = true; setView((v) => { const k = Math.min(3.2, Math.max(0.5, v.k * f)); return { k, x: W / 2 - ((W / 2 - v.x) / v.k) * k, y: H / 2 - ((H / 2 - v.y) / v.k) * k }; }); };

  return (
    <div className="graph-wrap">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} style={{ maxHeight: height }} role="group" aria-label={label} className={dragging ? "drag" : ""}
        onPointerDown={(e) => down(e, null)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {sl.map((l, i) => {
            const on = !focus || l.source.id === focus || l.target.id === focus;
            return (
              <line key={i} x1={l.source.x} y1={l.source.y} x2={l.target.x} y2={l.target.y} stroke={l.color ?? evColor(l.evidence_type)} strokeWidth={(1 + l.confidence * 2.2) / Math.sqrt(view.k)}
                strokeDasharray={l.dash ?? ev(l.evidence_type).dash} strokeLinecap="round" opacity={on ? (focus ? 0.95 : 0.6) : 0.08}>
                <title>{l.label ?? `${ev(l.evidence_type).label} · ${Math.round(l.confidence * 100)}%`}</title>
              </line>
            );
          })}
          {sn.map((n) => (
            <g key={n.id} className="graph-node" transform={`translate(${n.x ?? W / 2} ${n.y ?? H / 2})`} opacity={dim(n.id)} tabIndex={0} role="button"
              aria-label={`${TYPE_LABEL[n.type] ?? n.type}: ${n.label}`}
              onPointerDown={(e) => down(e, n.id)} onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(n.id)} onBlur={() => setHover(null)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen?.(n); } }}>
              {shape(n, fillFor(n), { stroke: n.id === center || n.id === selected ? "var(--ink)" : n.type === "phenotype" ? "var(--ink-3)" : "var(--paper)", strokeWidth: n.id === center || n.id === selected ? 3 : n.type === "phenotype" ? 1.5 : 2 })}
              {showLabel(n) && <text y={n.r + 15} textAnchor="middle" fontSize={(n.id === center ? 14 : 13) / Math.min(1.3, Math.max(view.k, 0.1))}>{n.label.length > 30 ? n.label.slice(0, 28) + "…" : n.label}</text>}
            </g>
          ))}
        </g>
      </svg>
      <div className="gtools">
        <button type="button" onClick={() => zoom(1.25)} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => zoom(1 / 1.25)} aria-label="Zoom out">−</button>
        <button type="button" onClick={() => { touched.current = false; fitRef.current(); }} aria-label="Reset view" style={{ fontSize: 13 }}>⟲</button>
      </div>
      {hn && (
        <div className="gtip" role="status">
          <b>{hn.label}</b>
          {TYPE_LABEL[hn.type] ?? hn.type}{hn.note ? ` · ${hn.note}` : ""}{hn.type === "disease" || hn.type === "gene" ? " · click to open" : ""}
        </div>
      )}
    </div>
  );
}
