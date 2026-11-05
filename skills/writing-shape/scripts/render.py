"""Render scored texts (shape.json) as one self-contained HTML report.

All charts are inline SVG built here; the page needs no network access except
optional Google Fonts (with system fallbacks).
"""

from __future__ import annotations

import html
import json
import math

import storyscope_core as sc

NARR_DIMS = [d for d in sc.DIMENSION_ORDER if d != "style"]
SOURCE_LABEL = {"human": "Human", "claude": "Claude", "gpt": "GPT", "gemini": "Gemini",
                "deepseek": "DeepSeek", "kimi": "Kimi"}


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def pct(x, digits=0) -> str:
    return f"{x * 100:.{digits}f}%"


def fmt(v) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float) and abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}" if isinstance(v, float) else str(v)


# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------

def shape_glyph(axis: dict, size=360) -> str:
    """Radial profile. Each spoke is a narrative dimension; the radius is the percentile, among all corpus
    stories, of the text's projection onto the line from the AI centroid to the human centroid."""
    cx = cy = size / 2
    r0, r1 = 26, size / 2 - 62
    n = len(NARR_DIMS)
    ang = [(-math.pi / 2) + i * 2 * math.pi / n for i in range(n)]

    def pt(i, p):
        r = r0 + max(0.0, min(1.0, p)) * (r1 - r0)
        return cx + r * math.cos(ang[i]), cy + r * math.sin(ang[i])

    def poly(key, cls, tip):
        pts = " ".join("%.1f,%.1f" % pt(i, axis[d][key]) for i, d in enumerate(NARR_DIMS))
        return f'<polygon points="{pts}" class="{cls}" data-tip="{tip}"/>'

    parts = [f'<svg viewBox="-56 -6 {size + 112} {size + 12}" class="chart glyph" role="img" '
             f'aria-label="Shape profile across nine narrative dimensions">']
    for p in (0.25, 0.5, 0.75, 1.0):
        pts = " ".join("%.1f,%.1f" % pt(i, p) for i in range(n))
        parts.append(f'<polygon points="{pts}" class="web"/>')
    for i in range(n):
        x0, y0 = pt(i, 0)
        x1, y1 = pt(i, 1)
        parts.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" class="spoke"/>')
    parts.append(poly("ai_median", "ring-ai", "Median AI story"))
    parts.append(poly("human_median", "ring-human", "Median human story"))
    parts.append(poly("pct", "doc-shape", "This text"))
    for i, d in enumerate(NARR_DIMS):
        a = axis[d]
        x, y = pt(i, a["pct"])
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" class="doc-dot" '
                     f'data-tip="{esc(sc.DIMENSION_LABEL[d])}: {a["pct"]:.2f} (median human {a["human_median"]:.2f}, '
                     f'median AI {a["ai_median"]:.2f})"/>')
        lx, ly = cx + (r1 + 24) * math.cos(ang[i]), cy + (r1 + 24) * math.sin(ang[i])
        if math.sin(ang[i]) < -0.9:
            ly -= 12
        c = math.cos(ang[i])
        anchor = "middle" if abs(c) < 0.3 else ("start" if c > 0 else "end")
        parts.append(f'<text x="{lx:.1f}" y="{ly + 2:.1f}" text-anchor="{anchor}" class="axis-label">'
                     f'{esc(sc.DIMENSION_LABEL[d])}</text>')
        parts.append(f'<text x="{lx:.1f}" y="{ly + 15:.1f}" text-anchor="{anchor}" class="axis-value">{a["pct"]:.2f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def lda_map(view: dict, docs: list[tuple[str, dict]], w=520, h=400) -> str:
    pts = view["lda_points"]
    cents = view["lda_centroids"]
    xs = [p[0] for p in pts] + [c[0] for c in cents.values()] + [d["x"] for _, d in docs]
    ys = [p[1] for p in pts] + [c[1] for c in cents.values()] + [d["y"] for _, d in docs]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    padx, pady = (x1 - x0) * 0.06, (y1 - y0) * 0.08
    x0, x1, y0, y1 = x0 - padx, x1 + padx, y0 - pady, y1 + pady
    L, R, T, B = 40, 16, 14, 40

    def X(v):
        return L + (v - x0) / (x1 - x0) * (w - L - R)

    def Y(v):
        return T + (y1 - v) / (y1 - y0) * (h - T - B)

    ev = view.get("lda_explained", [0, 0])
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart lda" role="img" '
           f'aria-label="Linear discriminant map of the StoryScope corpus with the text placed on it">']
    for gx in _ticks(x0, x1, 5):
        out.append(f'<line x1="{X(gx):.1f}" x2="{X(gx):.1f}" y1="{T}" y2="{h - B}" class="grid"/>'
                   f'<text x="{X(gx):.1f}" y="{h - B + 14}" text-anchor="middle" class="tick">{gx:g}</text>')
    for gy in _ticks(y0, y1, 5):
        out.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(gy):.1f}" y2="{Y(gy):.1f}" class="grid"/>'
                   f'<text x="{L - 6}" y="{Y(gy) + 3:.1f}" text-anchor="end" class="tick">{gy:g}</text>')
    out.append(f'<text x="{(L + w - R) / 2}" y="{h - 6}" text-anchor="middle" class="axis-title">'
               f'LD1 ({pct(ev[0])} of between-source variance)</text>')
    out.append(f'<text transform="translate(11 {(T + h - B) / 2}) rotate(-90)" text-anchor="middle" '
               f'class="axis-title">LD2 ({pct(ev[1])})</text>')
    for x, y, s in pts:
        cls = "pt-human" if s == "human" else "pt-ai"
        out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="1.8" class="{cls}"/>')
    labels = []
    for s, (cx, cy) in cents.items():
        cls = "c-human" if s == "human" else "c-ai"
        out.append(f'<circle cx="{X(cx):.1f}" cy="{Y(cy):.1f}" r="6" class="centroid {cls}" '
                   f'data-tip="{SOURCE_LABEL[s]} centroid"/>')
        labels.append([X(cx), Y(cy), SOURCE_LABEL[s], s == "human"])
    # stack AI labels to the right of the cluster, 13px apart, with leader lines
    ai = sorted([l for l in labels if not l[3]], key=lambda l: l[1])
    lx = max(l[0] for l in ai) + 26
    y_prev = -1e9
    for l in ai:
        ly = max(l[1], y_prev + 13)
        y_prev = ly
        out.append(f'<line x1="{l[0] + 6:.1f}" y1="{l[1]:.1f}" x2="{lx - 3:.1f}" y2="{ly - 3:.1f}" class="leader"/>'
                   f'<text x="{lx:.1f}" y="{ly + 1:.1f}" class="c-label">{l[2]}</text>')
    for l in labels:
        if l[3]:
            out.append(f'<text x="{l[0]:.1f}" y="{l[1] - 10:.1f}" text-anchor="middle" class="c-label">{l[2]}</text>')
    for label, d in docs:
        x, y = X(d["x"]), Y(d["y"])
        out.append(f'<path d="M{x:.1f},{y - 9:.1f} L{x + 9:.1f},{y:.1f} L{x:.1f},{y + 9:.1f} L{x - 9:.1f},{y:.1f}Z" '
                   f'class="doc-mark" data-tip="{esc(label)}: LD1 {d["x"]:.2f}, LD2 {d["y"]:.2f}"/>')
        out.append(f'<text x="{x:.1f}" y="{y + 24:.1f}" text-anchor="middle" class="doc-label">{esc(_short(label, 26))}</text>')
    out.append("</svg>")
    return "".join(out)


def _ticks(a, b, n):
    span = b - a
    step = 10 ** math.floor(math.log10(span / n))
    for m in (1, 2, 5, 10):
        if span / (step * m) <= n:
            step *= m
            break
    start = math.ceil(a / step) * step
    out, v = [], start
    while v <= b + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


def _short(s, n):
    return s if len(s) <= n else s[: n - 1] + "…"


def core_dumbbells(core: list, w=720) -> str:
    row_h, head_h = 24, 30
    L, R = 270, 64
    themes = []
    for r in core:
        if not themes or themes[-1][0] != r["theme"]:
            themes.append((r["theme"], r["lean"], []))
        themes[-1][2].append(r)
    h = sum(head_h + len(rows) * row_h for _, _, rows in themes) + 26
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart core" role="img" '
           f'aria-label="The 33 core features: text value against human and AI means">']
    y = 18
    out.append(f'<text x="{L}" y="10" class="tick">low</text>'
               f'<text x="{w - R}" y="10" text-anchor="end" class="tick">high</text>')
    for theme, lean, rows in themes:
        tag = "more common in human fiction" if lean == "human" else "more common in AI fiction"
        out.append(f'<text x="0" y="{y + 16}" class="theme-head">{esc(theme)}</text>'
                   f'<text x="{w}" y="{y + 16}" text-anchor="end" class="theme-tag lean-{lean}">{tag}</text>')
        y += head_h
        for r in rows:
            span = (r["hi"] - r["lo"]) or 1

            def X(v):
                return L + (v - r["lo"]) / span * (w - L - R)
            cy = y + row_h / 2
            out.append(f'<line x1="{L}" x2="{w - R}" y1="{cy}" y2="{cy}" class="track"/>')
            out.append(f'<line x1="{X(r["ai"]):.1f}" x2="{X(r["human"]):.1f}" y1="{cy}" y2="{cy}" class="gap"/>')
            unit = "share" if r["kind"] == "option" else "mean"
            out.append(f'<circle cx="{X(r["ai"]):.1f}" cy="{cy}" r="5" class="m-ai" '
                       f'data-tip="AI {unit}: {fmt(r["ai"])}"/>')
            out.append(f'<circle cx="{X(r["human"]):.1f}" cy="{cy}" r="5" class="m-human" '
                       f'data-tip="Human {unit}: {fmt(r["human"])}"/>')
            label = r["label"]
            out.append(f'<text x="{L - 10}" y="{cy + 4}" text-anchor="end" class="row-label">{esc(label)}</text>')
            if r["doc"] is not None:
                dx = X(r["doc"])
                out.append(f'<path d="M{dx:.1f},{cy - 7} L{dx + 7:.1f},{cy} L{dx:.1f},{cy + 7} L{dx - 7:.1f},{cy}Z" '
                           f'class="doc-mark" data-tip="This text: {fmt(r["doc"])} (human {fmt(r["human"])}, AI {fmt(r["ai"])})"/>')
                val = ("yes" if r["doc"] >= 0.5 else "no") if r["kind"] == "option" else fmt(r["doc"])
            else:
                val = "n/a"
            out.append(f'<text x="{w}" y="{cy + 4}" text-anchor="end" class="row-value">{esc(val)}</text>')
            y += row_h
    out.append("</svg>")
    return "".join(out)


def diverging_bars(values: dict, labels: dict, w=520, unit="log-odds") -> str:
    items = [(k, values[k]) for k in sc.DIMENSION_ORDER if k in values]
    row_h, L, R = 26, 120, 50
    h = len(items) * row_h + 34
    m = max(abs(v) for _, v in items) or 1
    m = math.ceil(m)
    mid = L + (w - L - R) / 2

    def X(v):
        return mid + v / m * (w - L - R) / 2

    out = [f'<svg viewBox="0 0 {w} {h}" class="chart div" role="img" aria-label="Classifier evidence per dimension">']
    for t in (-m, -m / 2, 0, m / 2, m):
        out.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="6" y2="{h - 28}" class="{"zero" if t == 0 else "grid"}"/>'
                   f'<text x="{X(t):.1f}" y="{h - 14}" text-anchor="middle" class="tick">{t:+g}</text>')
    out.append(f'<text x="{X(-m):.1f}" y="{h - 1}" class="tick lean-ai">← toward AI</text>'
               f'<text x="{X(m):.1f}" y="{h - 1}" text-anchor="end" class="tick lean-human">toward human →</text>')
    for i, (k, v) in enumerate(items):
        y = 8 + i * row_h
        x0, x1 = sorted((X(0), X(v)))
        cls = "bar-human" if v > 0 else "bar-ai"
        out.append(f'<text x="{L - 10}" y="{y + 13}" text-anchor="end" class="row-label">{esc(labels[k])}</text>')
        out.append(f'<rect x="{x0:.1f}" y="{y + 3}" width="{max(x1 - x0, 1):.1f}" height="14" rx="3" class="{cls}" '
                   f'data-tip="{esc(labels[k])}: {v:+.2f} {unit}"/>')
        tx = X(v) + (6 if v >= 0 else -6)
        out.append(f'<text x="{tx:.1f}" y="{y + 14}" text-anchor="{"start" if v >= 0 else "end"}" '
                   f'class="bar-value">{v:+.2f}</text>')
    out.append("</svg>")
    return "".join(out)


def rarity_chart(view: dict, docs: list[tuple[str, float]], w=520, h=230) -> str:
    rb = view["rarity_by_source"]
    human = rb["human"]
    ai = [v for s, vs in rb.items() if s != "human" for v in vs]
    bins = 20

    def hist(vals):
        c = [0] * bins
        for v in vals:
            c[min(bins - 1, int(v * bins))] += 1
        return [x / len(vals) for x in c]
    hh, ha = hist(human), hist(ai)
    m = max(hh + ha)
    L, R, T, B = 40, 14, 14, 40

    def X(v):
        return L + v * (w - L - R)

    def Y(v):
        return T + (1 - v / m) * (h - T - B)
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart rarity" role="img" aria-label="Rarity percentile distributions">']
    for t in (0, 0.25, 0.5, 0.75, 1):
        out.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{T}" y2="{h - B}" class="grid"/>'
                   f'<text x="{X(t):.1f}" y="{h - B + 14}" text-anchor="middle" class="tick">{int(t * 100)}</text>')
    out.append(f'<text x="{(L + w - R) / 2}" y="{h - 6}" text-anchor="middle" class="axis-title">'
               f'rarity percentile (mean distance to 25 nearest stories)</text>')

    def step(vals, cls):
        d = f"M{X(0):.1f},{Y(0):.1f}"
        for i, v in enumerate(vals):
            d += f" L{X(i / bins):.1f},{Y(v):.1f} L{X((i + 1) / bins):.1f},{Y(v):.1f}"
        d += f" L{X(1):.1f},{Y(0):.1f}"
        return f'<path d="{d}" class="{cls}"/>'
    out.append(step(ha, "area-ai"))
    out.append(step(hh, "area-human"))
    out.append(f'<text x="{X(0.03):.1f}" y="{Y(max(ha[:6])) - 6:.1f}" class="series-label lean-ai">AI stories</text>')
    out.append(f'<text x="{X(0.62):.1f}" y="{Y(max(hh[11:14])) - 8:.1f}" text-anchor="end" class="series-label lean-human">Human stories</text>')
    for label, p in docs:
        x = X(min(p, 1.0))
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{h - B}" class="doc-line" '
                   f'data-tip="{esc(label)}: {pct(p, 1)}"/>')
        out.append(f'<text x="{x - 6:.1f}" y="{T + 10}" text-anchor="end" class="doc-label">this text</text>')
    out.append("</svg>")
    return "".join(out)


def attribution_bars(attr: dict, w=520) -> str:
    items = sorted(attr.items(), key=lambda kv: -kv[1])
    row_h, L, R = 26, 90, 60
    h = len(items) * row_h + 8
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart attr" role="img" aria-label="Six-way attribution probabilities">']
    for i, (s, p) in enumerate(items):
        y = 4 + i * row_h
        bw = max(p * (w - L - R), 1.5)
        cls = "bar-human" if s == "human" else "bar-neutral"
        out.append(f'<text x="{L - 10}" y="{y + 14}" text-anchor="end" class="row-label">{SOURCE_LABEL[s]}</text>'
                   f'<rect x="{L}" y="{y + 4}" width="{w - L - R}" height="14" rx="3" class="track-bar"/>'
                   f'<rect x="{L}" y="{y + 4}" width="{bw:.1f}" height="14" rx="3" class="{cls}" '
                   f'data-tip="{SOURCE_LABEL[s]}: {pct(p, 2)}"/>'
                   f'<text x="{w - R + 8}" y="{y + 15}" class="bar-value">{pct(p, 1 if p >= 0.001 else 2)}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# page sections
# ---------------------------------------------------------------------------

def verdict(s: dict) -> str:
    ax = s["axis"]["all"]["pct"]
    if ax >= 0.8:
        pos = "sits on the human side of the corpus"
    elif ax >= 0.4:
        pos = "sits between the human and AI centres"
    else:
        pos = "sits on the AI side of the corpus"
    return pos


def doc_section(s: dict, idx: int, view: dict, single: bool = False) -> str:
    d = s.get("doc", {})
    title = d.get("title") or f"Text {idx + 1}"
    src = d.get("source", "")
    words = d.get("words")
    genre = d.get("genre", "fiction")
    det, rar, cen, ax = s["detector"], s["rarity"], s["centroids"], s["axis"]
    top_attr = max(det["attribution"], key=det["attribution"].get)
    sid = f"doc-{idx + 1}"

    meta_bits = []
    if src.startswith("http"):
        meta_bits.append(f'<a href="{esc(src)}" rel="noopener">{esc(src.split("//", 1)[-1].rstrip("/"))}</a>')
    if words:
        meta_bits.append(f"{words:,} words")
    meta_bits.append("non-fiction (read through the fiction taxonomy)" if genre == "nonfiction" else "fiction")
    cov = s.get("coverage") or {}
    if cov:
        meta_bits.append(f'{cov.get("answered")}/{cov.get("total")} features answered')

    ood = ""
    if s.get("out_of_distribution"):
        ood = (f'<div class="callout" role="note"><strong>Outside the corpus.</strong> This text is farther from '
               f'its nearest source centre ({SOURCE_LABEL[cen["nearest"]]}) than {pct(cen["farther_than_pct"], 1)} of the '
               f'61,000 corpus stories are from their own, about {cen["radius_ratio"]:.1f}× a typical story\'s distance. '
               f'The classifiers were trained on ~5,000-word fiction, so read their probabilities as "which side of '
               f'the boundary", not as a calibrated detector score. The shape and core-feature profile stay meaningful.</div>')

    stats = f"""
<div class="stats">
  <div class="stat"><span class="stat-label">Human side</span><span class="stat-value">{pct(ax["all"]["pct"])}</span>
    <span class="stat-note">median human {pct(ax["all"]["human_median"])}, median AI {pct(ax["all"]["ai_median"])}</span></div>
  <div class="stat"><span class="stat-label">Narrative classifier</span><span class="stat-value">{pct(det["p_human_narrative"], 1)}</span>
    <span class="stat-note">P(human), style excluded</span></div>
  <div class="stat"><span class="stat-label">Rarity</span><span class="stat-value">{pct(rar["percentile"], 1)}</span>
    <span class="stat-note">rarer than this share of stories</span></div>
  <div class="stat"><span class="stat-label">Closest source</span><span class="stat-value">{SOURCE_LABEL[cen["nearest"]]}</span>
    <span class="stat-note">attribution: {SOURCE_LABEL[top_attr]} {pct(det["attribution"][top_attr], 1)}</span></div>
</div>"""

    core = s["core"]
    lean_ok = sum(1 for r in core if r["t"] is not None and r["t"] >= 0.5)
    core_n = sum(1 for r in core if r["t"] is not None)

    fp_rows = []
    for src_key in ["human", "claude", "gpt", "gemini", "deepseek", "kimi"]:
        f = s["fingerprints"].get(src_key)
        if not f:
            continue
        hits = [r["label"] for r in f["rows"] if r["match"]]
        fp_rows.append(f'<tr><th scope="row">{SOURCE_LABEL[src_key]}</th><td class="num">{f["matches"]}/{f["of"]}</td>'
                       f'<td>{esc(", ".join(hits) or "none")}</td></tr>')

    def driver_list(items, cls):
        if not items:
            return '<p class="muted">None.</p>'
        li = "".join(f'<li><span class="drv-name">{esc(x["name"])}</span>'
                     f'<span class="drv-val">{esc(_short(str(x["value"]), 60))}</span>'
                     f'<span class="drv-shap {cls}">{x["shap"]:+.2f}</span></li>' for x in items[:8])
        return f'<ol class="drivers">{li}</ol>'

    neigh = "".join(f'<li><span class="src-chip src-{"human" if n["source"] == "human" else "ai"}">{SOURCE_LABEL[n["source"]]}</span>'
                    f'{esc(n["title"])}<span class="muted num"> {n["distance"]:.1f}</span></li>'
                    for n in rar["neighbors"][:8])
    comp = rar.get("neighbor_sources", {})
    comp_txt = ", ".join(f"{SOURCE_LABEL[k]} {v}" for k, v in comp.items() if v)

    skeleton = template_block(s.get("template"))
    features = features_block(s.get("features", {}))

    return f"""
<section class="doc" id="{sid}" aria-labelledby="{sid}-h">
  <header class="doc-head">
    {"" if single else f'<p class="eyebrow">Text {idx + 1}</p>'}
    <h2 id="{sid}-h" class="{'visually-hidden' if single else ''}">{esc(title)}</h2>
    <p class="doc-meta">{" · ".join(meta_bits)}</p>
  </header>
  {ood}
  {stats}
  <p class="lede">On the nine narrative dimensions this text {verdict(s)}. Projected onto the line from the
  AI-story centre to the human-story centre, it lies further toward the human end than
  <strong>{pct(ax["all"]["pct"], 1)}</strong> of the 61,000 corpus stories. {lean_ok} of {core_n} core features
  fall on the human side of the midpoint between the human and AI means.</p>

  <div class="grid2">
    <figure class="panel">
      <figcaption><h3>Shape</h3><p>For each NarraBench dimension, how far toward the human end the text sits on the
      line from the AI-story centre to the human-story centre, as a percentile of all corpus stories (centre 0,
      rim 1). <span class="key key-human">median human story</span> <span class="key key-ai">median AI story</span>
      <span class="key key-doc">this text</span></p></figcaption>
      {shape_glyph(ax)}
    </figure>
    <figure class="panel">
      <figcaption><h3>Narrative map</h3><p>The paper's Figure 2: 2,100 sampled corpus stories projected onto the first
      two linear discriminants of the six sources. <span class="key key-human">human</span>
      <span class="key key-ai">AI (five models)</span> <span class="key key-doc">this text</span></p></figcaption>
      <div class="scroll">{lda_map(view, [(title, s["lda"])])}</div>
    </figure>
  </div>

  <figure class="panel wide">
    <figcaption><h3>Core features</h3><p>The 30 core features from Table 16 that separate human from AI fiction
    (33 rows, because three features contribute two options). Each row runs from the scale's lowest to highest value.
    <span class="key key-human">human mean</span> <span class="key key-ai">AI mean</span>
    <span class="key key-doc">this text</span> Means are recomputed from the released corpus and match the paper.</p></figcaption>
    <div class="scroll">{core_dumbbells(core)}</div>
  </figure>

  <div class="grid2">
    <figure class="panel">
      <figcaption><h3>Classifier evidence by dimension</h3><p>Exact TreeSHAP contributions of the released
      human-vs-AI model (all 304 features), summed per dimension, in log-odds.</p></figcaption>
      {diverging_bars(s["shap"]["by_dimension"], sc.DIMENSION_LABEL)}
    </figure>
    <figure class="panel">
      <figcaption><h3>Rarity</h3><p>The paper's originality proxy (Figure 5): mean distance to the 25 nearest
      corpus stories, as a percentile. Human stories skew rare; AI stories cluster.</p></figcaption>
      {rarity_chart(view, [(title, rar["percentile"])])}
    </figure>
  </div>

  <div class="grid2">
    <figure class="panel">
      <figcaption><h3>Six-way attribution</h3><p>The released narrative-only attribution model (68.4% macro-F1 in
      the paper; chance is 16.7%).</p></figcaption>
      {attribution_bars(det["attribution"])}
    </figure>
    <div class="panel">
      <h3>Fingerprints</h3>
      <p class="panel-note">Table 17's top fingerprint features per source. A match means the text's value is closer
      to that source's corpus mean than to everyone else's.</p>
      <div class="scroll"><table class="fp"><thead><tr><th scope="col">Source</th><th scope="col">Match</th>
      <th scope="col">Matched features</th></tr></thead><tbody>{"".join(fp_rows)}</tbody></table></div>
    </div>
  </div>

  <div class="grid2">
    <div class="panel">
      <h3>Strongest pulls toward human</h3>
      {driver_list(s["shap"]["toward_human"], "lean-human")}
    </div>
    <div class="panel">
      <h3>Strongest pulls toward AI</h3>
      {driver_list(s["shap"]["toward_ai"], "lean-ai")}
    </div>
  </div>

  <div class="grid2">
    {skeleton}
    <div class="panel">
      <h3>Nearest stories in the corpus</h3>
      <p class="panel-note">Of the 25 nearest neighbours: {esc(comp_txt)}. Distances are in z-scored units.</p>
      <ol class="neigh">{neigh}</ol>
    </div>
  </div>

  {features}
</section>"""


def template_block(t) -> str:
    if not t:
        return ('<div class="panel"><h3>Skeleton</h3><p class="muted">No template.json was extracted for this text. '
                'Run the template prompt to add the plot skeleton.</p></div>')
    story = t.get("story", {})
    plot = story.get("plot", {})
    arc = plot.get("plot_arc") or ""
    steps = [x.strip() for x in arc.split("->") if x.strip()]
    chips = "".join(f'<li>{esc(x)}</li>' for x in steps)
    themes = ", ".join(plot.get("themes") or [])
    order = (t.get("discourse", {}).get("temporal_order", {}) or {})
    seq = story.get("events", {}).get("sequence") or []
    ev = "".join(f'<li><span class="ev-when">{esc(e.get("when", ""))}</span>{esc(e.get("what", ""))}</li>' for e in seq[:14])
    moral = plot.get("moral")
    return f"""<div class="panel skeleton">
      <h3>Skeleton</h3>
      <p class="panel-note">The paper's NarraBench template (Figure 8), extracted from the text.</p>
      <p>{esc(plot.get("summary", ""))}</p>
      {f'<p><span class="label">Moral</span> {esc(moral)}</p>' if moral else ''}
      <p><span class="label">Themes</span> {esc(themes)}</p>
      <p><span class="label">Time</span> {esc(order.get("structure", ""))}, {esc(order.get("duration", ""))}</p>
      {f'<p class="label">Plot arc</p><ol class="arc">{chips}</ol>' if chips else ''}
      {f'<p class="label">Event sequence</p><ol class="events">{ev}</ol>' if ev else ''}
    </div>"""


def features_block(features: dict) -> str:
    by_dim = {d: [] for d in sc.DIMENSION_ORDER}
    for fid, f in features.items():
        by_dim.setdefault(f["dimension"], []).append((fid, f))
    parts = ['<div class="panel wide"><h3>All 304 answers</h3><p class="panel-note">Open a dimension to see each '
             'feature question and the value chosen for this text.</p>']
    for d in sc.DIMENSION_ORDER:
        rows = by_dim.get(d) or []
        if not rows:
            continue
        trs = "".join(f'<tr><td class="fid">{esc(fid)}</td><td>{esc(f["name"])}<span class="q">{esc(f["question"])}</span></td>'
                      f'<td>{esc(", ".join(map(str, f["value"])) if isinstance(f["value"], list) else f["value"])}</td></tr>'
                      for fid, f in rows)
        parts.append(f'<details><summary>{esc(sc.DIMENSION_LABEL[d])} <span class="muted">{len(rows)} features</span>'
                     f'</summary><div class="scroll"><table class="feat"><tbody>{trs}</tbody></table></div></details>')
    parts.append("</div>")
    return "".join(parts)


def overview(shapes: list) -> str:
    if len(shapes) < 2:
        return ""
    rows = "".join(
        f'<tr><th scope="row"><a href="#doc-{i + 1}">{esc(s.get("doc", {}).get("title") or f"Text {i + 1}")}</a></th>'
        f'<td class="num">{pct(s["axis"]["all"]["pct"])}</td><td class="num">{pct(s["detector"]["p_human_narrative"], 1)}</td>'
        f'<td class="num">{pct(s["rarity"]["percentile"], 1)}</td><td>{SOURCE_LABEL[s["centroids"]["nearest"]]}</td></tr>'
        for i, s in enumerate(shapes))
    return f"""<section class="panel wide overview"><h2>All texts</h2><div class="scroll"><table class="fp">
<thead><tr><th scope="col">Text</th><th scope="col">Human side</th><th scope="col">P(human)</th><th scope="col">Rarity</th>
<th scope="col">Closest</th></tr></thead><tbody>{rows}</tbody></table></div></section>"""


CSS = r"""
/* Layout: one reading column of panels; pairs of charts sit side by side above 900px. */
:root{
  --bg:#f5f6f8; --surface:#ffffff; --fg:#15171c; --fg-2:#4a4f5c; --muted:#6b7080; --line:#dde0e6; --grid:#e7e9ee;
  --human:#2a78d6; --ai:#eb6834; --doc:#15171c; --doc-fill:rgba(21,23,28,.10); --callout:#fff4e5; --callout-line:#e8a24a;
  --neutral-bar:#8a90a0;
  --display:"Bricolage Grotesque","Avenir Next","Segoe UI",system-ui,sans-serif;
  --body:"Source Serif 4",Georgia,"Times New Roman",serif;
  --mono:"JetBrains Mono",ui-monospace,"SF Mono",Menlo,monospace;
}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
  --bg:#111318; --surface:#191c22; --fg:#eceef2; --fg-2:#b9bfcc; --muted:#8e94a3; --line:#2c313b; --grid:#252a33;
  --human:#3987e5; --ai:#d95926; --doc:#f2f3f6; --doc-fill:rgba(242,243,246,.12); --callout:#2a2116; --callout-line:#b9772a;
  --neutral-bar:#7b8191; color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#111318; --surface:#191c22; --fg:#eceef2; --fg-2:#b9bfcc; --muted:#8e94a3; --line:#2c313b; --grid:#252a33;
  --human:#3987e5; --ai:#d95926; --doc:#f2f3f6; --doc-fill:rgba(242,243,246,.12); --callout:#2a2116; --callout-line:#b9772a;
  --neutral-bar:#7b8191; color-scheme:dark}
body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--body);font-size:16px;line-height:1.55;
  padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));padding-block:0 48px}
.wrap{max-width:1120px;margin:0 auto;display:flex;flex-direction:column;gap:20px}
a{color:var(--human)}
a:focus-visible,summary:focus-visible{outline:2px solid var(--human);outline-offset:2px}
h1,h2,h3{font-family:var(--display);text-wrap:balance;margin:0;line-height:1.15}
h1{font-size:clamp(2rem,5vw,3.1rem);font-weight:700;letter-spacing:-.02em}
h2{font-size:clamp(1.5rem,3.4vw,2.1rem);font-weight:650;letter-spacing:-.01em}
h3{font-size:1.05rem;font-weight:650}
p{margin:0}
.masthead{padding-block:36px 8px;display:grid;gap:12px;max-width:72ch}
.masthead .sub{color:var(--fg-2);font-size:1.05rem}
.eyebrow,.label,.stat-label,.theme-tag{font-family:var(--mono);font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.doc{display:flex;flex-direction:column;gap:18px;padding-top:12px;border-top:1px solid var(--line)}
.doc-head{display:grid;gap:6px}
.doc-meta{color:var(--fg-2);font-size:.95rem}
.lede{max-width:72ch;font-size:1.06rem}
.callout{background:var(--callout);border:1px solid var(--callout-line);border-radius:8px;padding:12px 14px;max-width:80ch;font-size:.96rem}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:grid;gap:2px}
.stat-value{font-family:var(--display);font-size:1.7rem;font-weight:650;font-variant-numeric:tabular-nums}
.stat-note{color:var(--muted);font-size:.85rem}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
@media (max-width:900px){.grid2{grid-template-columns:minmax(0,1fr)}}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px;margin:0;display:flex;flex-direction:column;gap:10px;min-width:0}
.panel figcaption{display:grid;gap:4px}
.panel figcaption p,.panel-note{color:var(--fg-2);font-size:.9rem;max-width:70ch}
.scroll{overflow-x:auto;min-width:0}
.chart{width:100%;height:auto;display:block;font-family:var(--mono)}
.core{min-width:620px}.lda{min-width:420px}
.chart text{fill:var(--fg-2);font-size:11px}
.chart .tick{fill:var(--muted);font-size:10px}
.chart .axis-title{fill:var(--muted);font-size:10.5px}
.chart .grid{stroke:var(--grid);stroke-width:1}
.chart .zero{stroke:var(--muted);stroke-width:1}
.spoke{stroke:var(--grid);stroke-width:1}.web{fill:none;stroke:var(--grid);stroke-width:1}
.ring-ai{fill:none;stroke:var(--ai);stroke-width:2;stroke-dasharray:5 3}
.ring-human{fill:none;stroke:var(--human);stroke-width:2;stroke-dasharray:5 3}
.chart .ring-label{font-size:9.5px}
.chart .ring-ai-text{fill:var(--ai)}.chart .ring-human-text{fill:var(--human)}
.doc-shape{fill:var(--doc-fill);stroke:var(--doc);stroke-width:2;stroke-linejoin:round}
.doc-dot{fill:var(--doc);stroke:var(--surface);stroke-width:2}
.chart .axis-label{fill:var(--fg);font-family:var(--display);font-size:12px;font-weight:600}
.chart .axis-value{fill:var(--muted);font-size:10.5px}
.pt-human{fill:var(--human);opacity:.32}.pt-ai{fill:var(--ai);opacity:.22}
.centroid{stroke:var(--surface);stroke-width:2}.c-human{fill:var(--human)}.c-ai{fill:var(--ai)}
.leader{stroke:var(--muted);stroke-width:1}
.chart .c-label{fill:var(--fg);font-size:11px;font-weight:600;paint-order:stroke;stroke:var(--surface);stroke-width:3px}
.doc-mark{fill:var(--doc);stroke:var(--surface);stroke-width:2}
.chart .doc-label{fill:var(--fg);font-size:11.5px;font-weight:700;paint-order:stroke;stroke:var(--surface);stroke-width:3px}
.track{stroke:var(--grid);stroke-width:1.5}.gap{stroke:var(--muted);stroke-width:2;opacity:.45}
.m-human{fill:var(--human);stroke:var(--surface);stroke-width:2}.m-ai{fill:var(--ai);stroke:var(--surface);stroke-width:2}
.chart .row-label{fill:var(--fg);font-family:var(--body);font-size:12.5px}
.chart .row-value{fill:var(--fg-2);font-size:11px}
.chart .theme-head{fill:var(--fg);font-family:var(--display);font-size:13px;font-weight:650}
.chart .theme-tag{font-size:9.5px;letter-spacing:.06em;text-transform:uppercase}
.chart .lean-human,.lean-human{fill:var(--human);color:var(--human)}
.chart .lean-ai,.lean-ai{fill:var(--ai);color:var(--ai)}
.bar-human{fill:var(--human)}.bar-ai{fill:var(--ai)}.bar-neutral{fill:var(--neutral-bar)}.track-bar{fill:var(--grid)}
.chart .bar-value{fill:var(--fg-2);font-size:10.5px}
.area-human{fill:var(--human);fill-opacity:.22;stroke:var(--human);stroke-width:2}
.area-ai{fill:var(--ai);fill-opacity:.18;stroke:var(--ai);stroke-width:2}
.chart .series-label{font-size:11px;font-weight:600}
.doc-line{stroke:var(--doc);stroke-width:2}
.key{font-family:var(--mono);font-size:.78rem;white-space:nowrap;margin-right:8px}
.key::before{content:"";display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;vertical-align:baseline}
.key-human::before{background:var(--human)}.key-ai::before{background:var(--ai)}
.key-doc::before{background:var(--doc);border-radius:1px;transform:rotate(45deg)}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{font-family:var(--mono);font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:500}
.num{font-variant-numeric:tabular-nums;font-family:var(--mono);white-space:nowrap}
.drivers,.neigh,.events{margin:0;padding-left:1.3em;display:grid;gap:6px;font-size:.92rem}
.drivers li{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:10px}
.drv-name{font-weight:600}.drv-val{grid-column:1;color:var(--muted);font-family:var(--mono);font-size:.78rem;overflow-wrap:anywhere}
.drv-shap{grid-column:2;grid-row:1/span 2;font-family:var(--mono);font-variant-numeric:tabular-nums;align-self:center}
.src-chip{font-family:var(--mono);font-size:.7rem;border-radius:4px;padding:1px 6px;margin-right:6px;border:1px solid currentColor}
.src-human{color:var(--human)}.src-ai{color:var(--ai)}
.muted{color:var(--muted)}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.doc.single{border-top:0}
.arc{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:6px}
.arc li{font-family:var(--mono);font-size:.78rem;border:1px solid var(--line);border-radius:999px;padding:3px 10px;counter-increment:arc}
.arc li::before{content:counter(arc) " ";color:var(--muted)}
.ev-when{display:block;font-family:var(--mono);font-size:.72rem;color:var(--muted)}
.skeleton p{font-size:.95rem}
details{border-top:1px solid var(--line);padding-block:8px}
summary{cursor:pointer;font-family:var(--display);font-weight:600}
.feat td{font-size:.86rem}.fid{font-family:var(--mono);font-size:.74rem;color:var(--muted);white-space:nowrap}
.q{display:block;color:var(--muted);font-size:.8rem}
.method{display:grid;gap:10px;max-width:80ch;font-size:.95rem;color:var(--fg-2)}
.method h2{color:var(--fg)}
.method ul{margin:0;padding-left:1.2em;display:grid;gap:6px}
#tip{position:fixed;pointer-events:none;background:var(--fg);color:var(--bg);font-family:var(--mono);font-size:12px;
  padding:5px 8px;border-radius:6px;max-width:260px;z-index:20;opacity:0;transition:opacity .08s}
#tip.on{opacity:1}
[data-tip]{cursor:default}
@media (prefers-reduced-motion:reduce){#tip{transition:none}}
"""

JS = r"""
(function(){var tip=document.getElementById('tip');if(!tip)return;
function show(e){var t=e.target.closest('[data-tip]');if(!t){tip.classList.remove('on');return}
tip.textContent=t.getAttribute('data-tip');tip.classList.add('on');
var x=e.clientX+12,y=e.clientY+12,w=tip.offsetWidth,h=tip.offsetHeight;
if(x+w>innerWidth-8)x=e.clientX-w-12;if(y+h>innerHeight-8)y=e.clientY-h-12;tip.style.left=x+'px';tip.style.top=y+'px'}
document.addEventListener('pointermove',show);document.addEventListener('pointerleave',function(){tip.classList.remove('on')});})();
"""


def method_notes() -> str:
    return """<section class="method" aria-labelledby="method-h">
<h2 id="method-h">How this was made</h2>
<p>This report replicates the analysis stages of <a href="https://arxiv.org/abs/2604.03136" rel="noopener">StoryScope</a>
(Russell, Rajendhran, Pham, Iyyer and Wieting, 2026) with the authors' released taxonomy, corpus features and
classifiers (<a href="https://github.com/jenna-russell/storyscope" rel="noopener">MIT licensed</a>).</p>
<ul>
<li>An LLM answered the paper's 304 closed-form narrative questions in ten passes, one per NarraBench dimension,
with the paper's application prompt. In the paper, Gemini 3 Flash did this step; here, Claude did.</li>
<li>Answers are encoded exactly as in the release and scored with its XGBoost models: the narrative-only
human-vs-AI model, the full model (for per-dimension TreeSHAP), and the narrative-only six-way model.</li>
<li>The reference space is the release's 60,975 non-discovery corpus stories (human, Claude, GPT, Gemini, DeepSeek,
Kimi), z-scored. Rarity is the mean Euclidean distance to the 25 nearest stories, as in Appendix H. The map is a
six-class linear discriminant projection, as in Figure 2.</li>
<li>The shape is this tool's addition. Per dimension, it projects the text onto the line from the AI centroid to the
human centroid and reports that projection's percentile among all corpus stories. It follows the paper's centroid
analysis (Section 5) but is not a number the paper reports.</li>
<li>The taxonomy was induced from ~5,000-word short fiction. Non-fiction is read through it by treating the people
an essay follows as characters and its anecdotes as events. Read the classifier outputs for such texts as
position, not proof of authorship.</li>
</ul></section>"""


def render_report(shapes: list, view: dict, title: str = "Writing shape", fragment: bool = False) -> str:
    n = len(shapes)
    body = "".join(doc_section(s, i, view, single=n == 1) for i, s in enumerate(shapes))
    sub = (("This text" if n == 1 else f"{n} texts") + " placed in StoryScope's narrative feature space: 304 "
           "discourse-level features across ten NarraBench dimensions, compared with 61,000 human and AI stories.")
    head = f"""<title>{esc(title)}</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..750&family=JetBrains+Mono:wght@400;600&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap">
<style>{CSS}</style>"""
    page = f"""{head}
<div class="wrap">
<header class="masthead"><p class="eyebrow">Narrative shape · StoryScope method</p><h1>{esc(title)}</h1>
<p class="sub">{sub}</p></header>
{overview(shapes)}
{body}
{method_notes()}
</div>
<div id="tip" role="tooltip"></div>
<script>{JS}</script>"""
    if fragment:
        return page
    return f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">' \
           f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{head}</head>' \
           f'<body>{page.split("</style>", 1)[1]}</body></html>'
