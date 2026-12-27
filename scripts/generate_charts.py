"""Zero-dependency SVG chart generator + docs/data.js exporter for congestion-lab v2.0."""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
RES_DIR = ROOT / "results"
OUT_CHARTS = ROOT / "docs" / "charts"
OUT_DATA_JS = ROOT / "docs" / "data.js"

AQM_COLORS = {
    "droptail": "#71717a",
    "red": "#f59e0b",
    "codel": "#38bdf8",
    "codel_ecn": "#22d3ee",
    "fq_codel": "#34d399",
}
AQM_LABELS = {
    "droptail": "DropTail",
    "red": "RED",
    "codel": "CoDel",
    "codel_ecn": "CoDel+ECN",
    "fq_codel": "FQ-CoDel",
}
CC_SHAPES = {"reno": "circle", "cubic": "rect", "bbr": "diamond"}
AQM_ORDER = ["droptail", "red", "codel", "codel_ecn", "fq_codel"]
CC_ORDER = ["reno", "cubic", "bbr"]


def read_csv(name: str) -> List[Dict[str, str]]:
    with (RES_DIR / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def shell(w: int, h: int, title: str, subtitle: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'style="background:#080c12;font-family:Inter,system-ui,-apple-system,Segoe UI,sans-serif;border-radius:12px">\n'
        f'  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="12" fill="#080c12" stroke="#1e293b"/>\n'
        f'  <text x="30" y="34" fill="#f1f5f9" font-size="16" font-weight="700">{escape(title)}</text>\n'
        f'  <text x="30" y="53" fill="#94a3b8" font-size="11.5">{escape(subtitle)}</text>\n'
        f'{body}\n'
        f'</svg>\n'
    )


def render_pareto_svg(rows: List[Dict[str, str]]) -> str:
    w, h = 840, 420
    pad_l, pad_r, pad_t, pad_b = 64, 156, 80, 56
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    sub = [r for r in rows if r["rtt_scenario"] == "heterogeneous_20_100ms"]

    max_q = max(float(r["mean_avg_q_ms"]) for r in sub) * 1.12
    y_min = max(0.3, min(float(r["mean_fairness"]) for r in sub) - 0.08)
    y_max = 1.03

    def xp(q: float) -> float:
        return pad_l + (q / max_q) * pw

    def yp(f: float) -> float:
        return pad_t + ph - ((f - y_min) / (y_max - y_min)) * ph

    parts: List[str] = []
    # Ideal zone highlight (top-left: low delay + high fairness)
    parts.append(f'  <rect x="{pad_l}" y="{pad_t}" width="{pw*0.32:.1f}" height="{ph*0.35:.1f}" fill="#34d399" fill-opacity="0.06" rx="8"/>')
    parts.append(f'  <text x="{pad_l+10}" y="{pad_t+18}" fill="#34d399" fill-opacity="0.7" font-size="10" font-weight="600">IDEAL: Low Delay + High Fairness</text>')

    for i in range(6):
        yv = y_min + (y_max - y_min) * (i / 5.0)
        yy = yp(yv)
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l+pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-dasharray="3,4"/>')
        parts.append(f'  <text x="{pad_l-10}" y="{yy+4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{yv:.2f}</text>')
    for i in range(6):
        xv = max_q * (i / 5.0)
        xx = xp(xv)
        parts.append(f'  <line x1="{xx:.1f}" y1="{pad_t}" x2="{xx:.1f}" y2="{pad_t+ph}" stroke="#151f2e"/>')
        parts.append(f'  <text x="{xx:.1f}" y="{pad_t+ph+20}" fill="#cbd5e1" font-size="10.5" text-anchor="middle">{xv:.0f} ms</text>')

    for r in sub:
        xx, yy = xp(float(r["mean_avg_q_ms"])), yp(float(r["mean_fairness"]))
        col = AQM_COLORS[r["aqm"]]
        cc = r["cc"]
        if cc == "reno":
            parts.append(f'  <circle cx="{xx:.1f}" cy="{yy:.1f}" r="6.5" fill="{col}" fill-opacity="0.88" stroke="#080c12" stroke-width="1.4"/>')
        elif cc == "cubic":
            parts.append(f'  <rect x="{xx-6:.1f}" y="{yy-6:.1f}" width="12" height="12" rx="2.5" fill="{col}" fill-opacity="0.88" stroke="#080c12" stroke-width="1.4"/>')
        else:
            parts.append(f'  <polygon points="{xx:.1f},{yy-7.5:.1f} {xx+7.5:.1f},{yy:.1f} {xx:.1f},{yy+7.5:.1f} {xx-7.5:.1f},{yy:.1f}" fill="{col}" fill-opacity="0.92" stroke="#080c12" stroke-width="1.4"/>')

    # Legend
    lx, ly = pad_l + pw + 22, pad_t + 16
    parts.append(f'  <text x="{lx}" y="{ly}" fill="#94a3b8" font-size="10" font-weight="700">AQM COLOR</text>')
    for i, aqm in enumerate(AQM_ORDER):
        yy = ly + 22 + i * 24
        parts.append(f'  <circle cx="{lx+6}" cy="{yy-4}" r="5.5" fill="{AQM_COLORS[aqm]}"/>')
        parts.append(f'  <text x="{lx+20}" y="{yy}" fill="#e2e8f0" font-size="11.5">{AQM_LABELS[aqm]}</text>')

    ly2 = ly + 165
    parts.append(f'  <text x="{lx}" y="{ly2}" fill="#94a3b8" font-size="10" font-weight="700">CC SHAPE</text>')
    parts.append(f'  <circle cx="{lx+6}" cy="{ly2+18}" r="5" fill="#cbd5e1"/><text x="{lx+20}" y="{ly2+22}" fill="#e2e8f0" font-size="11.5">Reno</text>')
    parts.append(f'  <rect x="{lx+1}" y="{ly2+36}" width="10" height="10" rx="2" fill="#cbd5e1"/><text x="{lx+20}" y="{ly2+45}" fill="#e2e8f0" font-size="11.5">CUBIC</text>')
    parts.append(f'  <polygon points="{lx+6},{ly2+58} {lx+12},{ly2+64} {lx+6},{ly2+70} {lx},{ly2+64}" fill="#cbd5e1"/><text x="{lx+20}" y="{ly2+68}" fill="#e2e8f0" font-size="11.5">BBR-like</text>')

    parts.append(f'  <text x="{pad_l+pw/2:.1f}" y="{h-16}" fill="#94a3b8" font-size="11.5" text-anchor="middle">Average Queue Delay (ms — lower is better)</text>')
    parts.append(f'  <text x="18" y="{pad_t+ph/2:.1f}" fill="#94a3b8" font-size="11.5" text-anchor="middle" transform="rotate(-90 18 {pad_t+ph/2:.1f})">Jain’s Fairness Index (higher is better)</text>')
    return shell(w, h, "Delay vs. Fairness Pareto Frontier (Heterogeneous 20/60/100 ms RTTs)", "15 CC × AQM combinations · 5 seeds mean · 1 ms tick discrete-time simulation", "\n".join(parts))


def render_fairness_bars(rows: List[Dict[str, str]]) -> str:
    w, h = 840, 390
    pad_l, pad_r, pad_t, pad_b = 64, 32, 86, 56
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    lookup = {(r["rtt_scenario"], r["cc"], r["aqm"]): float(r["mean_fairness"]) for r in rows}

    parts: List[str] = []
    for i in range(6):
        yv = i / 5.0
        yy = pad_t + ph - yv * ph
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l+pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-dasharray="3,4"/>')
        parts.append(f'  <text x="{pad_l-10}" y="{yy+4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{yv:.1f}</text>')

    gw = pw / len(AQM_ORDER)
    bw = (gw - 24) / 2.0
    for ai, aqm in enumerate(AQM_ORDER):
        gx = pad_l + ai * gw + 12
        hom = lookup.get(("homogeneous_40ms", "cubic", aqm), 0.0)
        het = lookup.get(("heterogeneous_20_100ms", "cubic", aqm), 0.0)
        col = AQM_COLORS[aqm]
        hh, he = hom * ph, het * ph
        parts.append(f'  <rect x="{gx:.1f}" y="{pad_t+ph-hh:.1f}" width="{bw-3:.1f}" height="{hh:.1f}" fill="{col}" rx="4"/>')
        parts.append(f'  <text x="{gx+(bw-3)/2:.1f}" y="{pad_t+ph-hh-5:.1f}" fill="#e2e8f0" font-size="9.5" text-anchor="middle">{hom:.2f}</text>')
        parts.append(f'  <rect x="{gx+bw:.1f}" y="{pad_t+ph-he:.1f}" width="{bw-3:.1f}" height="{he:.1f}" fill="{col}" fill-opacity="0.45" stroke="{col}" stroke-width="1" rx="4"/>')
        parts.append(f'  <text x="{gx+bw+(bw-3)/2:.1f}" y="{pad_t+ph-he-5:.1f}" fill="#cbd5e1" font-size="9.5" text-anchor="middle">{het:.2f}</text>')
        parts.append(f'  <text x="{pad_l+ai*gw+gw/2:.1f}" y="{pad_t+ph+20}" fill="#e2e8f0" font-size="11.5" font-weight="600" text-anchor="middle">{AQM_LABELS[aqm]}</text>')

    parts.append(f'  <rect x="{pad_l}" y="62" width="12" height="12" fill="#22d3ee" rx="2"/><text x="{pad_l+18}" y="72" fill="#cbd5e1" font-size="11">Homogeneous (40/40/40 ms)</text>')
    parts.append(f'  <rect x="{pad_l+210}" y="62" width="12" height="12" fill="#22d3ee" fill-opacity="0.45" stroke="#22d3ee" rx="2"/><text x="{pad_l+228}" y="72" fill="#cbd5e1" font-size="11">Heterogeneous (20/60/100 ms)</text>')
    parts.append(f'  <text x="{pad_l+pw/2:.1f}" y="{h-16}" fill="#94a3b8" font-size="11.5" text-anchor="middle">AQM Policy (CUBIC congestion control · 5 seeds mean)</text>')
    parts.append(f'  <text x="18" y="{pad_t+ph/2:.1f}" fill="#94a3b8" font-size="11.5" text-anchor="middle" transform="rotate(-90 18 {pad_t+ph/2:.1f})">Jain’s Fairness Index</text>')
    return shell(w, h, "Does FQ-CoDel Fix Persistent RTT Unfairness?", "Comparing single-queue AQMs vs. per-flow FQ-CoDel across equal and 5× disparate RTTs", "\n".join(parts))


def render_timeseries_svg(traces: Dict[str, List[Dict[str, float]]]) -> str:
    w, h = 840, 390
    pad_l, pad_r, pad_t, pad_b = 64, 34, 86, 54
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    picks = [
        ("cubic_droptail", "CUBIC + DropTail", "#71717a"),
        ("cubic_red", "CUBIC + RED", "#f59e0b"),
        ("cubic_codel", "CUBIC + CoDel", "#38bdf8"),
        ("cubic_fq_codel", "CUBIC + FQ-CoDel", "#34d399"),
        ("bbr_fq_codel", "BBR + FQ-CoDel", "#22d3ee"),
    ]
    max_t = max(p["t_ms"] for key, _, _ in picks for p in traces.get(key, [])) / 1000.0
    max_q = max(p["queue_ms"] for key, _, _ in picks for p in traces.get(key, [])) * 1.12

    parts: List[str] = []
    for i in range(6):
        yv = max_q * (i / 5.0)
        yy = pad_t + ph - (yv / max_q) * ph
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l+pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-dasharray="3,4"/>')
        parts.append(f'  <text x="{pad_l-10}" y="{yy+4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{yv:.0f}</text>')
    for i in range(7):
        tv = max_t * (i / 6.0)
        xx = pad_l + (tv / max_t) * pw
        parts.append(f'  <text x="{xx:.1f}" y="{pad_t+ph+20}" fill="#cbd5e1" font-size="10.5" text-anchor="middle">{tv:.0f}s</text>')

    for idx, (key, lbl, col) in enumerate(picks):
        pts = traces.get(key, [])
        if pts:
            coords = " ".join(
                f"{pad_l + (p['t_ms']/1000.0/max_t)*pw:.1f},{pad_t + ph - (p['queue_ms']/max_q)*ph:.1f}"
                for p in pts
            )
            sw = "2.5" if key in ("cubic_droptail", "bbr_fq_codel", "cubic_fq_codel") else "1.9"
            parts.append(f'  <polyline fill="none" stroke="{col}" stroke-width="{sw}" stroke-opacity="0.92" points="{coords}"/>')
        lx = pad_l + idx * 144
        parts.append(f'  <line x1="{lx}" y1="68" x2="{lx+16}" y2="68" stroke="{col}" stroke-width="2.6"/>')
        parts.append(f'  <text x="{lx+22}" y="72" fill="#e2e8f0" font-size="10.8">{escape(lbl)}</text>')

    parts.append(f'  <text x="{pad_l+pw/2:.1f}" y="{h-16}" fill="#94a3b8" font-size="11.5" text-anchor="middle">Simulation Time (seconds, seed=42)</text>')
    parts.append(f'  <text x="18" y="{pad_t+ph/2:.1f}" fill="#94a3b8" font-size="11.5" text-anchor="middle" transform="rotate(-90 18 {pad_t+ph/2:.1f})">Queue Sojourn Delay (ms)</text>')
    return shell(w, h, "Bufferbloat Time-Series: Queue Delay Over Time", "Heterogeneous 20/60/100 ms RTTs · 100-packet buffer · 1 ms tick resolution", "\n".join(parts))


def render_drops_ecn_svg(rows: List[Dict[str, str]]) -> str:
    w, h = 840, 380
    pad_l, pad_r, pad_t, pad_b = 64, 34, 86, 56
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    sub = {r["aqm"]: r for r in rows if r["rtt_scenario"] == "heterogeneous_20_100ms" and r["cc"] == "cubic"}
    max_v = max(max(float(r["mean_drop_rate"]), float(r["mean_ecn_rate"])) for r in sub.values()) * 1.18
    max_v = max(max_v, 0.01)

    parts: List[str] = []
    for i in range(6):
        yv = max_v * (i / 5.0)
        yy = pad_t + ph - (yv / max_v) * ph
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l+pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-dasharray="3,4"/>')
        parts.append(f'  <text x="{pad_l-10}" y="{yy+4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{yv*100:.2f}%</text>')

    gw = pw / len(AQM_ORDER)
    bw = (gw - 28) / 2.0
    for ai, aqm in enumerate(AQM_ORDER):
        r = sub[aqm]
        dr, er = float(r["mean_drop_rate"]), float(r["mean_ecn_rate"])
        gx = pad_l + ai * gw + 14
        hd = (dr / max_v) * ph
        he = (er / max_v) * ph
        parts.append(f'  <rect x="{gx:.1f}" y="{pad_t+ph-hd:.1f}" width="{bw-3:.1f}" height="{hd:.1f}" fill="#fb7185" rx="4"/>')
        parts.append(f'  <text x="{gx+(bw-3)/2:.1f}" y="{pad_t+ph-hd-5:.1f}" fill="#fda4af" font-size="9.5" text-anchor="middle">{dr*100:.2f}%</text>')
        parts.append(f'  <rect x="{gx+bw:.1f}" y="{pad_t+ph-he:.1f}" width="{bw-3:.1f}" height="{he:.1f}" fill="#22d3ee" rx="4"/>')
        if er > 0:
            parts.append(f'  <text x="{gx+bw+(bw-3)/2:.1f}" y="{pad_t+ph-he-5:.1f}" fill="#67e8f9" font-size="9.5" text-anchor="middle">{er*100:.2f}%</text>')
        parts.append(f'  <text x="{pad_l+ai*gw+gw/2:.1f}" y="{pad_t+ph+20}" fill="#e2e8f0" font-size="11.5" font-weight="600" text-anchor="middle">{AQM_LABELS[aqm]}</text>')

    parts.append(f'  <rect x="{pad_l}" y="62" width="12" height="12" fill="#fb7185" rx="2"/><text x="{pad_l+18}" y="72" fill="#cbd5e1" font-size="11">Packet Drop Rate</text>')
    parts.append(f'  <rect x="{pad_l+150}" y="62" width="12" height="12" fill="#22d3ee" rx="2"/><text x="{pad_l+168}" y="72" fill="#cbd5e1" font-size="11">ECN Mark Rate (RFC 3168)</text>')
    parts.append(f'  <text x="{pad_l+pw/2:.1f}" y="{h-16}" fill="#94a3b8" font-size="11.5" text-anchor="middle">AQM Policy (CUBIC · Heterogeneous 20/60/100 ms RTTs · 5 seeds mean)</text>')
    parts.append(f'  <text x="18" y="{pad_t+ph/2:.1f}" fill="#94a3b8" font-size="11.5" text-anchor="middle" transform="rotate(-90 18 {pad_t+ph/2:.1f})">Fraction of Offered Packets (%)</text>')
    return shell(w, h, "Packet Drops vs. ECN Congestion Marking", "CoDel+ECN signals congestion explicitly via header marking instead of dropping packets", "\n".join(parts))


def render_power_heatmap(rows: List[Dict[str, str]]) -> str:
    w, h = 840, 310
    pad_l, pad_t = 120, 86
    cw, ch = 132, 54
    lookup = {(r["cc"], r["aqm"]): r for r in rows if r["rtt_scenario"] == "heterogeneous_20_100ms"}
    vals = [float(r["mean_power"]) for r in lookup.values()]
    pmin, pmax = min(vals), max(vals)

    parts: List[str] = []
    for ai, aqm in enumerate(AQM_ORDER):
        parts.append(f'  <text x="{pad_l+ai*cw+cw/2:.1f}" y="{pad_t-12}" fill="#e2e8f0" font-size="11.5" font-weight="600" text-anchor="middle">{AQM_LABELS[aqm]}</text>')
    for ci, cc in enumerate(CC_ORDER):
        parts.append(f'  <text x="{pad_l-14}" y="{pad_t+ci*ch+ch/2+4:.1f}" fill="#e2e8f0" font-size="12" font-weight="600" text-anchor="end">{cc.upper()}</text>')
        for ai, aqm in enumerate(AQM_ORDER):
            r = lookup[(cc, aqm)]
            pv = float(r["mean_power"])
            norm = (pv - pmin) / max(1e-6, pmax - pmin)
            # Blend midnight slate -> vibrant emerald/cyan
            rr = int(20 + (34 - 20) * norm)
            gg = int(32 + (211 - 32) * norm)
            bb = int(48 + (180 - 48) * norm)
            xx, yy = pad_l + ai * cw + 3, pad_t + ci * ch + 3
            parts.append(f'  <rect x="{xx}" y="{yy}" width="{cw-6}" height="{ch-6}" rx="8" fill="rgb({rr},{gg},{bb})" fill-opacity="0.82" stroke="#1e293b"/>')
            txt_col = "#041216" if norm > 0.58 else "#f1f5f9"
            parts.append(f'  <text x="{xx+(cw-6)/2:.1f}" y="{yy+22}" fill="{txt_col}" font-size="12" font-weight="700" text-anchor="middle">{pv:.3f}</text>')
            parts.append(f'  <text x="{xx+(cw-6)/2:.1f}" y="{yy+38}" fill="{txt_col}" font-size="9.5" opacity="0.85" text-anchor="middle">q={float(r["mean_avg_q_ms"]):.1f}ms · f={float(r["mean_fairness"]):.2f}</text>')
    return shell(w, h, "Kleinrock Link Power Score (Util / (Avg Delay + 1 ms))", "Higher = more throughput per millisecond of queueing delay · Heterogeneous 20/60/100 ms RTTs", "\n".join(parts))


def main() -> None:
    OUT_CHARTS.mkdir(parents=True, exist_ok=True)
    summary = read_csv("summary_results.csv")
    traces = json.loads((RES_DIR / "timeseries.json").read_text(encoding="utf-8"))

    (OUT_CHARTS / "delay_vs_fairness.svg").write_text(render_pareto_svg(summary), encoding="utf-8")
    (OUT_CHARTS / "heterogeneous_fairness.svg").write_text(render_fairness_bars(summary), encoding="utf-8")
    (OUT_CHARTS / "bufferbloat_timeseries.svg").write_text(render_timeseries_svg(traces), encoding="utf-8")
    (OUT_CHARTS / "drops_and_ecn.svg").write_text(render_drops_ecn_svg(summary), encoding="utf-8")
    (OUT_CHARTS / "power_heatmap.svg").write_text(render_power_heatmap(summary), encoding="utf-8")

    payload = {"summary": summary, "timeseries": traces}
    OUT_DATA_JS.write_text("window.CONGESTION_DATA = " + json.dumps(payload, indent=2) + ";\n", encoding="utf-8")
    print("Generated 5 SVG charts + docs/data.js successfully.")


if __name__ == "__main__":
    main()
