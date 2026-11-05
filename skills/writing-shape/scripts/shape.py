#!/usr/bin/env python3
"""writing-shape: place any text in StoryScope's narrative feature space.

Subcommands
  fetch     download the StoryScope corpus features and classifiers (once)
  ingest    turn a URL or file into clean text plus metadata
  prompts   write the 10 per-dimension feature prompts and the template prompt
  merge     merge per-dimension answers into one validated features file
  score     encode features, run the released classifiers, compute rarity,
            the LDA map, the core-feature profile and fingerprints
  render    write a self-contained HTML report for one or more scored texts

Method: Russell et al., "StoryScope: Investigating idiosyncrasies in AI
fiction", arXiv:2604.03136v6. Code, taxonomy, features and models: MIT,
https://github.com/jenna-russell/storyscope (commit b82d935).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storyscope_core as sc  # noqa: E402

RELEASE_COMMIT = "b82d93534ab25dbf20dfe902c21e77d0b0602ca1"
RAW_BASE = f"https://raw.githubusercontent.com/jenna-russell/storyscope/{RELEASE_COMMIT}/data/"
FILES = {
    "storyscope_features.parquet": "storyscope_features.parquet",
    "binary_narrative.json": "models/binary_narrative.json",
    "binary_full.json": "models/binary_full.json",
    "multiclass_narrative.json": "models/multiclass_narrative.json",
}
SOURCES = ["human", "claude", "gpt", "gemini", "deepseek", "kimi"]
MULTICLASS_ORDER = ["claude", "deepseek", "gemini", "gpt", "human", "kimi"]
K_RARITY = 25
REF_VERSION = "5"
DATA = sc.SKILL_DIR / "data"


def cache_dir() -> Path:
    base = os.environ.get("WRITING_SHAPE_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "writing-shape")
    d = Path(base) / f"storyscope-{RELEASE_COMMIT[:7]}"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# fetch
# ---------------------------------------------------------------------------

def cmd_fetch(args) -> int:
    d = cache_dir()
    for name, rel in FILES.items():
        dest = d / name
        if dest.exists() and dest.stat().st_size > 0:
            print(f"ok      {dest}")
            continue
        src = Path(args.from_dir) / rel if args.from_dir else None
        if src and src.exists():
            dest.write_bytes(src.read_bytes())
            print(f"copied  {dest}")
            continue
        url = RAW_BASE + rel
        print(f"get     {url}", flush=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with urllib.request.urlopen(url, timeout=300) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.rename(dest)
    print(f"cache: {d}")
    return 0


def require_data():
    d = cache_dir()
    missing = [n for n in FILES if not (d / n).exists()]
    if missing:
        sys.exit(f"Missing StoryScope data in {d}: {', '.join(missing)}. Run: shape.py fetch")
    return d


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------

class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "button", "aside", "template"}
    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "tr", "br",
             "section", "article", "figcaption", "dd", "dt"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth_skip = 0
        self.parts: list[str] = []
        self.title = ""
        self._in_title = False
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "meta" and a.get("content"):
            key = a.get("property") or a.get("name")
            if key:
                self.meta[key] = a["content"]
        if tag in self.SKIP or a.get("aria-hidden") == "true" or "hidden" in a:
            if tag not in ("br",):
                self.depth_skip += 1
                self._skip_tag = getattr(self, "_skip_tag", []) + [tag]
            return
        if tag in self.BLOCK and not self.depth_skip:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        stack = getattr(self, "_skip_tag", [])
        if self.depth_skip and stack and stack[-1] == tag:
            stack.pop()
            self.depth_skip -= 1
            return
        if tag in self.BLOCK and not self.depth_skip:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if not self.depth_skip:
            self.parts.append(data)


def html_to_text(raw: str) -> tuple[str, dict]:
    m = re.search(r"<article\b.*?</article>", raw, flags=re.S | re.I) or \
        re.search(r"<main\b.*?</main>", raw, flags=re.S | re.I)
    body = m.group(0) if m else raw
    head = _TextExtractor()
    head.feed(raw[: raw.find("<body")] if "<body" in raw else raw[:5000])
    p = _TextExtractor()
    p.feed(body)
    text = "".join(p.parts)
    text = re.sub(r"[ \t ]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    out, blank = [], 0
    for ln in lines:
        if not ln:
            blank += 1
            if blank == 1:
                out.append("")
            continue
        blank = 0
        out.append(ln)
    meta = {"title": (head.meta.get("og:title") or head.title or "").strip(),
            "description": head.meta.get("description") or head.meta.get("og:description") or ""}
    return "\n".join(out).strip() + "\n", meta


def cmd_ingest(args) -> int:
    src = args.source
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "writing-shape/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        is_html = True
    else:
        raw = Path(src).read_text(encoding="utf-8", errors="replace")
        is_html = src.lower().endswith((".html", ".htm"))
    if is_html:
        text, meta = html_to_text(raw)
    else:
        text, meta = raw, {"title": Path(src).stem, "description": ""}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "text.txt").write_text(text, encoding="utf-8")
    meta.update({"source": src, "words": len(re.findall(r"\b\w[\w'’-]*\b", text)),
                 "genre": args.genre})
    if args.title:
        meta["title"] = args.title
    (out / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"{out/'text.txt'}: {meta['words']} words; title: {meta['title']!r}")
    return 0


# ---------------------------------------------------------------------------
# prompts / merge
# ---------------------------------------------------------------------------

def cmd_prompts(args) -> int:
    tax = sc.load_taxonomy()
    out = Path(args.workdir)
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((out / "meta.json").read_text()) if (out / "meta.json").exists() else {}
    nonfiction = args.nonfiction or meta.get("genre") == "nonfiction"
    text = (out / "text.txt").read_text() if args.inline and (out / "text.txt").exists() else None
    pdir = out / "prompts"
    pdir.mkdir(exist_ok=True)
    for dim in sc.DIMENSION_ORDER:
        (pdir / f"{dim}.md").write_text(sc.build_dimension_prompt(tax, dim, text, nonfiction))
    (pdir / "template.md").write_text(sc.build_template_prompt(text))
    counts = {d: len(sc.dimension_features(tax, d)) for d in sc.DIMENSION_ORDER}
    print(f"wrote {len(counts)} dimension prompts + template prompt to {pdir}")
    for d, n in counts.items():
        print(f"  {d:20s} {n:3d} features -> answers/{d}.json")
    return 0


def _load_json_lenient(path: Path):
    s = path.read_text(encoding="utf-8")
    m = re.search(r"```(?:json)?\s*(.*?)```", s, flags=re.S)
    if m:
        s = m.group(1)
    return json.loads(s)


def cmd_merge(args) -> int:
    tax = sc.load_taxonomy()
    fmap = sc.build_feature_type_map(tax)
    out = Path(args.workdir)
    adir = out / "answers"
    raw: dict = {}
    for dim in sc.DIMENSION_ORDER:
        p = adir / f"{dim}.json"
        if not p.exists():
            print(f"missing answers/{dim}.json")
            continue
        obj = _load_json_lenient(p)
        if isinstance(obj, list) and len(obj) == 1:
            obj = obj[0]
        raw.update({k: v for k, v in obj.items() if not k.startswith("_")})
    norm, problems = sc.normalize_features(raw, fmap)
    missing = [fid for fid in fmap if fid not in norm]
    by_dim = {d: sum(1 for f in sc.dimension_features(tax, d) if f["id"] in norm) for d in sc.DIMENSION_ORDER}
    (out / "features.json").write_text(json.dumps(
        {"features": norm, "coverage": {"answered": len(norm), "total": len(fmap),
                                        "missing": missing, "by_dimension": by_dim},
         "problems": problems}, indent=1, ensure_ascii=False))
    print(f"{len(norm)}/{len(fmap)} features answered; {len(problems)} problems")
    for pr in problems[:40]:
        print("  !", pr)
    if missing:
        print("  missing:", ", ".join(missing[:40]), "..." if len(missing) > 40 else "")
    return 1 if (problems and args.strict) else 0


# ---------------------------------------------------------------------------
# reference space (built once from the released corpus, then cached)
# ---------------------------------------------------------------------------

def _knn_mean_dist(Q, P, k, exclude_self_idx=None, chunk=256):
    import numpy as np
    Pn = (P * P).sum(1)
    out = np.empty(len(Q), dtype=np.float64)
    idx_out = []
    for s in range(0, len(Q), chunk):
        q = Q[s:s + chunk]
        d2 = (q * q).sum(1)[:, None] + Pn[None, :] - 2.0 * q @ P.T
        np.maximum(d2, 0, out=d2)
        if exclude_self_idx is not None:
            rows = np.arange(len(q))
            d2[rows, exclude_self_idx[s:s + chunk]] = np.inf
        part = np.argpartition(d2, k, axis=1)[:, :k]
        dk = np.sqrt(np.take_along_axis(d2, part, 1))
        out[s:s + chunk] = dk.mean(1)
        idx_out.append((part, dk))
    return out, idx_out


def _value_view(code, fid, fmap):
    """Encoded code -> number on the scale the paper reports (scale: 1-5; ordinal: 0-based)."""
    t = fmap[fid]["type"]
    if t == "scale":
        return code + 1
    return code


def build_reference(force=False):
    import numpy as np
    import pandas as pd
    from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

    d = require_data()
    npz, jpath = d / f"reference_v{REF_VERSION}.npz", d / f"reference_v{REF_VERSION}.json"
    if npz.exists() and jpath.exists() and not force:
        return dict(np.load(npz, allow_pickle=False)), json.loads(jpath.read_text())

    print("building reference space from the StoryScope corpus (one time, about a minute)...", flush=True)
    tax = sc.load_taxonomy()
    fmap = sc.build_feature_type_map(tax)
    df = pd.read_parquet(d / "storyscope_features.parquet")
    dev = set(json.loads((DATA / "dev_prompt_ids.json").read_text())["dev_prompt_ids"])
    df = df[~df.prompt_id.isin(dev)].reset_index(drop=True)
    full_ids = sc.get_taxonomy_feature_ids(tax, "full")
    Xf, cols_f = sc.encode_features(df, full_ids, fmap)
    narr_ids = set(sc.get_taxonomy_feature_ids(tax, "narrative"))
    narr_mask = np.array([c.split("__")[0] in narr_ids for c in cols_f])
    col_dim = [fmap[c.split("__")[0]]["dimension"] for c in cols_f]

    mean = np.nanmean(Xf, 0)
    mean = np.where(np.isnan(mean), 0, mean)
    Xi = np.where(np.isnan(Xf), mean, Xf)
    std = Xi.std(0)
    std[std == 0] = 1.0
    Z = ((Xi - mean) / std).astype(np.float32)
    Zn = Z[:, narr_mask]
    src = np.asarray(df.source.astype(str).tolist())

    rng = np.random.default_rng(0)
    sample = rng.choice(len(Zn), size=min(6000, len(Zn)), replace=False)
    ref_rarity, _ = _knn_mean_dist(Zn[sample], Zn, K_RARITY, exclude_self_idx=sample)
    dim_ref = {}
    dims = sc.DIMENSION_ORDER
    dsample = sample[:2500]
    for dim in dims:
        m = np.array([cd == dim for cd in col_dim])
        r, _ = _knn_mean_dist(Z[dsample][:, m], Z[:, m], K_RARITY, exclude_self_idx=dsample)
        dim_ref[dim] = np.sort(r)

    lda = LinearDiscriminantAnalysis(n_components=2, solver="svd")
    lda.fit(Zn, src)
    L = lda.transform(Zn)
    view_idx = np.concatenate([rng.choice(np.where(src == s)[0], 350, replace=False) for s in SOURCES])

    centroids = {s: Zn[src == s].mean(0) for s in SOURCES}
    radius = {s: float(np.linalg.norm(Zn[src == s] - centroids[s], axis=1).mean()) for s in SOURCES}
    centroid_ai = Zn[src != "human"].mean(0)
    # per-dimension projection onto the AI->human centroid line, as pooled percentiles
    narr_dims = np.array(col_dim)[narr_mask]
    axis_ref, axis_meds = {}, {}
    for dim in [d for d in sc.DIMENSION_ORDER if d != "style"] + ["all"]:
        m = np.ones(Zn.shape[1], bool) if dim == "all" else narr_dims == dim
        dvec = centroids["human"][m] - centroid_ai[m]
        proj = (Zn[:, m] - centroid_ai[m]) @ dvec / (dvec @ dvec)
        srt = np.sort(proj)
        axis_ref[dim] = srt
        q = lambda v: float(np.searchsorted(srt, v) / len(srt))
        axis_meds[dim] = {"human": q(np.median(proj[src == "human"])), "ai": q(np.median(proj[src != "human"])),
                          "human_raw": float(np.median(proj[src == "human"])), "ai_raw": float(np.median(proj[src != "human"]))}
    own_dist = np.concatenate([np.linalg.norm(Zn[src == s] - centroids[s], axis=1) for s in SOURCES])
    lda_centroids = {s: L[src == s].mean(0).tolist() for s in SOURCES}

    # rarity percentile distribution per source (Figure 5), on the reference sample
    sorted_ref = np.sort(ref_rarity)
    pct = np.searchsorted(sorted_ref, ref_rarity, side="right") / len(sorted_ref)
    rarity_by_source = {s: pct[src[sample] == s].tolist() for s in SOURCES}

    # corpus stats for core and fingerprint features
    cfg = json.loads((DATA / "core_features.json").read_text())
    col_index = {c: i for i, c in enumerate(cols_f)}

    def entry_values(e):
        fid, opt = e["id"], e.get("option")
        t = fmap[fid]["type"]
        if opt is None:
            v = Xf[:, col_index[fid]].astype(np.float64)
            v = np.where(v < 0, np.nan, v)
            return _value_view(v, fid, fmap), "numeric"
        if t == "multi_select":
            return Xf[:, col_index[f"{fid}__{opt}"]].astype(np.float64), "option"
        k = [str(x) for x in fmap[fid]["values"]].index(opt)
        v = Xf[:, col_index[fid]].astype(np.float64)
        return np.where(np.isnan(v) | (v < 0), np.nan, (v == k).astype(float)), "option"

    def stats(e):
        v, kind = entry_values(e)
        per = {s: float(np.nanmean(v[src == s])) for s in SOURCES}
        per["ai"] = float(np.nanmean(v[src != "human"]))
        return per, kind

    core_stats = []
    for e in cfg["core"]:
        per, kind = stats(e)
        core_stats.append({**e, "kind": kind, "corpus": per})
    fp_stats = {}
    for s, entries in cfg["fingerprints"].items():
        if s.startswith("_"):
            continue
        rows = []
        for e in entries:
            v, kind = entry_values(e)
            rows.append({**e, "kind": kind, "source_mean": float(np.nanmean(v[src == s])),
                         "others_mean": float(np.nanmean(v[src != s]))})
        fp_stats[s] = rows

    np.savez_compressed(
        npz, mean=mean, std=std, Zn=Zn.astype(np.float16), narr_mask=narr_mask,
        ref_rarity=sorted_ref, lda_xbar=lda.xbar_, lda_scalings=lda.scalings_[:, :2],
        view_L=L[view_idx].astype(np.float32), view_src=src[view_idx],
        **{f"dimref_{k}": v for k, v in dim_ref.items()},
        centroid_ai=centroid_ai, own_dist=np.sort(own_dist),
        **{f"axisref_{k}": v.astype(np.float32) for k, v in axis_ref.items()},
        **{f"centroid_{s}": c for s, c in centroids.items()})
    meta = {"cols_full": cols_f, "col_dim": col_dim, "n_pool": int(len(Zn)),
            "titles": df.story_title.astype(str).tolist(), "sources": src.tolist(),
            "radius": radius, "lda_centroids": lda_centroids,
            "lda_explained": lda.explained_variance_ratio_[:2].tolist(),
            "rarity_by_source": rarity_by_source, "axis_medians": axis_meds, "core": core_stats, "fingerprints": fp_stats}
    jpath.write_text(json.dumps(meta))
    print(f"reference cached in {d}")
    return dict(np.load(npz, allow_pickle=False)), meta


# ---------------------------------------------------------------------------
# score
# ---------------------------------------------------------------------------

def _load_model(name):
    from xgboost import XGBClassifier
    clf = XGBClassifier()
    clf.load_model(str(require_data() / name))
    return clf


def score_one(features: dict, ref: dict, meta: dict, models: dict) -> dict:
    import numpy as np
    import pandas as pd
    import xgboost as xgb

    tax = sc.load_taxonomy()
    fmap = sc.build_feature_type_map(tax)
    full_ids = sc.get_taxonomy_feature_ids(tax, "full")
    narr_ids = sc.get_taxonomy_feature_ids(tax, "narrative")
    row = pd.DataFrame([{fid: features.get(fid) for fid in full_ids}])
    Xf, cols_f = sc.encode_features(row, full_ids, fmap)
    Xn, cols_n = sc.encode_features(row, narr_ids, fmap)
    assert cols_f == meta["cols_full"], "encoding drifted from the cached reference"

    out: dict = {}
    # --- classifiers (released weights) ---
    p_h_n = float(models["bn"].predict_proba(pd.DataFrame(Xn, columns=cols_n))[0, 1])
    p_h_f = float(models["bf"].predict_proba(pd.DataFrame(Xf, columns=cols_f))[0, 1])
    pm = models["mn"].predict_proba(pd.DataFrame(Xn, columns=cols_n))[0]
    out["detector"] = {"p_human_narrative": p_h_n, "p_human_full": p_h_f,
                       "attribution": {s: float(pm[i]) for i, s in enumerate(MULTICLASS_ORDER)}}
    # exact TreeSHAP contributions (log-odds toward "human")
    booster = models["bf"].get_booster()
    contrib = booster.predict(xgb.DMatrix(pd.DataFrame(Xf, columns=cols_f)), pred_contribs=True)[0]
    by_dim = {d: 0.0 for d in sc.DIMENSION_ORDER}
    per_feat: dict = {}
    for c, v in zip(cols_f, contrib[:-1]):
        fid = c.split("__")[0]
        by_dim[fmap[fid]["dimension"]] += float(v)
        per_feat[fid] = per_feat.get(fid, 0.0) + float(v)

    def show(fid):
        val = features.get(fid)
        return " | ".join(map(str, val)) if isinstance(val, list) else str(val)
    ranked = sorted(per_feat.items(), key=lambda kv: kv[1])
    out["shap"] = {
        "base": float(contrib[-1]), "by_dimension": by_dim,
        "toward_ai": [{"id": f, "name": fmap[f]["name"], "dimension": fmap[f]["dimension"], "value": show(f), "shap": v}
                      for f, v in ranked[:10] if v < 0],
        "toward_human": [{"id": f, "name": fmap[f]["name"], "dimension": fmap[f]["dimension"], "value": show(f), "shap": v}
                         for f, v in ranked[::-1][:10] if v > 0]}

    # --- narrative space: z-score, rarity, LDA, centroids, neighbours ---
    mean, std = ref["mean"], ref["std"]
    xi = np.where(np.isnan(Xf[0]), mean, Xf[0])
    z = ((xi - mean) / std).astype(np.float32)
    zn = z[ref["narr_mask"]]
    Zn = ref["Zn"].astype(np.float32)
    rar, parts = _knn_mean_dist(zn[None, :], Zn, K_RARITY)
    pct = float(np.searchsorted(ref["ref_rarity"], rar[0], side="right") / len(ref["ref_rarity"]))
    part, dk = parts[0]
    order = np.argsort(dk[0])
    out["rarity"] = {"k": K_RARITY, "mean_knn_distance": float(rar[0]), "percentile": pct,
                     "neighbors": [{"title": meta["titles"][part[0][i]], "source": meta["sources"][part[0][i]],
                                    "distance": float(dk[0][i])} for i in order[:8]]}
    # composition of the 25 nearest neighbours
    comp = {s: 0 for s in SOURCES}
    for i in part[0]:
        comp[meta["sources"][i]] += 1
    out["rarity"]["neighbor_sources"] = comp
    # per-dimension rarity
    col_dim = np.array(meta["col_dim"])
    dim_pct = {}
    # style is outside the narrative space, so it gets no rarity score
    for dim in sc.DIMENSION_ORDER:
        m = col_dim == dim
        if dim == "style":
            continue
        nm = m[ref["narr_mask"]]
        r, _ = _knn_mean_dist(z[m][None, :], Zn[:, nm], K_RARITY)
        dref = ref[f"dimref_{dim}"]
        dim_pct[dim] = float(np.searchsorted(dref, r[0], side="right") / len(dref))
    out["rarity"]["by_dimension"] = dim_pct
    L = (zn - ref["lda_xbar"]) @ ref["lda_scalings"]
    out["lda"] = {"x": float(L[0]), "y": float(L[1])}
    cd = {s: float(np.linalg.norm(zn - ref[f"centroid_{s}"])) for s in SOURCES}
    near = min(cd, key=cd.get)
    out["centroids"] = {"distance": cd, "nearest": near, "radius": meta["radius"],
                        "radius_ratio": cd[near] / meta["radius"][near],
                        "farther_than_pct": float(np.searchsorted(ref["own_dist"], cd[near]) / len(ref["own_dist"]))}
    out["out_of_distribution"] = out["centroids"]["farther_than_pct"] > 0.99
    # position on the AI-centroid -> human-centroid axis, per dimension (0 = AI, 1 = human)
    h_c, a_c = ref["centroid_human"], ref["centroid_ai"]
    axis = {}
    narr_dims = col_dim[ref["narr_mask"]]
    for dim in sc.DIMENSION_ORDER + ["all"]:
        m = np.ones(len(zn), bool) if dim == "all" else narr_dims == dim
        if not m.any():
            continue
        dvec = h_c[m] - a_c[m]
        raw = float((zn[m] - a_c[m]) @ dvec / (dvec @ dvec))
        srt = ref[f"axisref_{dim}"]
        axis[dim] = {"raw": raw, "pct": float(np.searchsorted(srt, raw) / len(srt)),
                     "human_median": meta["axis_medians"][dim]["human"],
                     "ai_median": meta["axis_medians"][dim]["ai"]}
    out["axis"] = axis

    # --- core features (Table 16) ---
    col_index = {c: i for i, c in enumerate(cols_f)}
    core_rows, ts = [], []
    for e in meta["core"]:
        fid, opt = e["id"], e.get("option")
        t = fmap[fid]["type"]
        raw = Xf[0, col_index[f"{fid}__{opt}"]] if (opt and t == "multi_select") else Xf[0, col_index[fid]]
        if np.isnan(raw) or (opt is None and raw < 0):
            v = None
        elif opt is None:
            v = float(_value_view(raw, fid, fmap))
        elif t == "multi_select":
            v = float(raw)
        else:
            v = float(raw == [str(x) for x in fmap[fid]["values"]].index(opt)) if raw >= 0 else 0.0
        h, a = e["corpus"]["human"], e["corpus"]["ai"]
        if opt is None:
            n = len(fmap[fid]["values"])
            lo, hi = (1, n) if t == "scale" else (0, n - 1)
        else:
            lo, hi = 0, 1
        tpos = None if v is None or abs(h - a) < 1e-9 else (v - a) / (h - a)
        if tpos is not None:
            ts.append(max(-1.0, min(2.0, tpos)))
        core_rows.append({"label": e["label"], "theme": e["theme"], "lean": e["lean"], "id": fid,
                          "option": opt, "kind": e["kind"], "doc": v, "human": h, "ai": a,
                          "paper_human": e["paper_human"], "paper_ai": e["paper_ai"],
                          "lo": lo, "hi": hi, "t": tpos, "per_source": e["corpus"]})
    out["core"] = core_rows
    out["core_index"] = float(np.mean(ts)) if ts else None

    # --- fingerprints (Table 17) ---
    fps = {}
    for s, rows in meta["fingerprints"].items():
        res = []
        for e in rows:
            fid, opt = e["id"], e.get("option")
            t = fmap[fid]["type"]
            raw = Xf[0, col_index[f"{fid}__{opt}"]] if (opt and t == "multi_select") else Xf[0, col_index[fid]]
            if np.isnan(raw) or (opt is None and raw < 0):
                v = None
            elif opt is None:
                v = float(_value_view(raw, fid, fmap))
            elif t == "multi_select":
                v = float(raw)
            else:
                v = float(raw == [str(x) for x in fmap[fid]["values"]].index(opt)) if raw >= 0 else 0.0
            match = None if v is None else abs(v - e["source_mean"]) < abs(v - e["others_mean"])
            res.append({"label": e["label"], "id": fid, "doc": v, "source_mean": e["source_mean"],
                        "others_mean": e["others_mean"], "match": match})
        fps[s] = {"matches": sum(1 for r in res if r["match"]), "of": sum(1 for r in res if r["match"] is not None),
                  "rows": res}
    out["fingerprints"] = fps
    return out


def cmd_score(args) -> int:
    ref, meta = build_reference(force=args.rebuild)
    models = {"bn": _load_model("binary_narrative.json"), "bf": _load_model("binary_full.json"),
              "mn": _load_model("multiclass_narrative.json")}
    tax = sc.load_taxonomy()
    fmap = sc.build_feature_type_map(tax)
    for wd in args.workdirs:
        wd = Path(wd)
        fj = json.loads((wd / "features.json").read_text())
        res = score_one(fj["features"], ref, meta, models)
        dmeta = json.loads((wd / "meta.json").read_text()) if (wd / "meta.json").exists() else {}
        res["doc"] = dmeta
        res["coverage"] = fj.get("coverage")
        res["features"] = {fid: {"name": fmap[fid]["name"], "dimension": fmap[fid]["dimension"],
                                 "question": fmap[fid]["question"], "value": v}
                           for fid, v in fj["features"].items()}
        if (wd / "template.json").exists():
            try:
                res["template"] = _load_json_lenient(wd / "template.json")
            except Exception as e:  # keep scoring even if the template is malformed
                print(f"  template.json unreadable: {e}")
        (wd / "shape.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
        d = res["detector"]
        print(f"{wd.name}: axis pct={res['axis']['all']['pct']:.2f}; P(human) narrative={d['p_human_narrative']:.2f} full={d['p_human_full']:.2f}; "
              f"rarity pct={res['rarity']['percentile']:.2f}; nearest centroid={res['centroids']['nearest']}; "
              f"core index={res['core_index']:.2f}")
    view = {"lda_points": [[float(a), float(b), s] for (a, b), s in zip(ref["view_L"], ref["view_src"])],
            "lda_centroids": meta["lda_centroids"], "lda_explained": meta["lda_explained"],
            "rarity_by_source": meta["rarity_by_source"], "n_pool": meta["n_pool"]}
    (cache_dir() / "view.json").write_text(json.dumps(view))
    return 0


def cmd_validate(args) -> int:
    """Score the 100 discovery-pool prompts as an encoding smoke test, not an accuracy estimate."""
    import numpy as np
    import pandas as pd
    d = require_data()
    tax = sc.load_taxonomy()
    fmap = sc.build_feature_type_map(tax)
    df = pd.read_parquet(d / "storyscope_features.parquet")
    dev = set(json.loads((DATA / "dev_prompt_ids.json").read_text())["dev_prompt_ids"])
    df = df[df.prompt_id.isin(dev)]
    ids = sc.get_taxonomy_feature_ids(tax, "narrative")
    X, cols = sc.encode_features(df, ids, fmap)
    clf = _load_model("binary_narrative.json")
    p = clf.predict_proba(pd.DataFrame(X, columns=cols))[:, 1]
    y = (df.source == "human").values
    from sklearn.metrics import f1_score, average_precision_score
    print(f"discovery pool, encoding smoke test (the release models likely trained on it): n={len(y)} macro-F1={f1_score(y, p > 0.5, average='macro'):.3f} "
          f"AUPRC={average_precision_score(y, p):.3f}")
    mc = _load_model("multiclass_narrative.json")
    pr = np.array(MULTICLASS_ORDER)[mc.predict_proba(pd.DataFrame(X, columns=cols)).argmax(1)]
    print(f"six-way accuracy={np.mean(pr == df.source.values):.3f}")
    return 0


def cmd_render(args) -> int:
    import render
    shapes = []
    for wd in args.workdirs:
        s = json.loads((Path(wd) / "shape.json").read_text())
        s["_id"] = hashlib.sha1(str(wd).encode()).hexdigest()[:8]
        shapes.append(s)
    view = json.loads((cache_dir() / "view.json").read_text())
    Path(args.out).write_text(render.render_report(shapes, view, title=args.title, fragment=args.fragment), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fetch", help="download corpus features and classifiers")
    p.add_argument("--from-dir", help="copy from a local clone's data/ directory instead of downloading")
    p.set_defaults(fn=cmd_fetch)
    p = sub.add_parser("ingest", help="URL or file -> WORKDIR/text.txt + meta.json")
    p.add_argument("source")
    p.add_argument("--out", required=True, help="work directory for this text")
    p.add_argument("--title")
    p.add_argument("--genre", choices=["fiction", "nonfiction"], default="fiction")
    p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("prompts", help="write the per-dimension prompts")
    p.add_argument("workdir")
    p.add_argument("--nonfiction", action="store_true")
    p.add_argument("--inline", action="store_true", help="embed the text in each prompt (for API use)")
    p.set_defaults(fn=cmd_prompts)
    p = sub.add_parser("merge", help="merge WORKDIR/answers/*.json -> features.json")
    p.add_argument("workdir")
    p.add_argument("--strict", action="store_true")
    p.set_defaults(fn=cmd_merge)
    p = sub.add_parser("score", help="score one or more work directories")
    p.add_argument("workdirs", nargs="+")
    p.add_argument("--rebuild", action="store_true", help="rebuild the cached reference space")
    p.set_defaults(fn=cmd_score)
    p = sub.add_parser("validate", help="smoke-test the classifiers on the held-out discovery pool")
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("render", help="write the HTML report")
    p.add_argument("workdirs", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--title", default="Writing shape")
    p.add_argument("--fragment", action="store_true",
                   help="omit <!doctype>/<html>/<head>/<body> (for hosts that add their own skeleton)")
    p.set_defaults(fn=cmd_render)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
