"""Taxonomy, value normalization, encoding and prompt building from StoryScope.

The functions below are adapted from the StoryScope code release
(https://github.com/jenna-russell/storyscope, commit b82d935, MIT License,
Copyright (c) 2026 Jenna Russell). See ../data/STORYSCOPE_LICENSE.

The encoder must stay byte-for-byte compatible with the released XGBoost
models: they store their encoded column names, and a mismatch raises an
error at predict time.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

SKILL_DIR = Path(__file__).resolve().parents[1]
TAXONOMY_PATH = SKILL_DIR / "data" / "taxonomy.json"
PROMPT_DIR = SKILL_DIR / "prompts"

# NarraBench dimension order used in reports.
DIMENSION_ORDER = [
    "agents", "social_networks", "events", "plot", "setting",
    "temporal_structure", "revelation", "perspective", "situatedness", "style",
]
DIMENSION_LABEL = {
    "agents": "Agents", "social_networks": "Social networks", "events": "Events",
    "plot": "Plot", "setting": "Setting", "temporal_structure": "Time",
    "revelation": "Revelation", "perspective": "Perspective",
    "situatedness": "Situatedness", "style": "Style",
}

FEATURE_SETS = {"full": (), "narrative": ("style",)}
NA_CODE = -1


# ---------------------------------------------------------------------------
# Taxonomy
# ---------------------------------------------------------------------------

def load_taxonomy(path: Path = TAXONOMY_PATH) -> dict:
    with open(path) as f:
        data = json.load(f)
    return data.get("feature_taxonomy", data)


def build_feature_type_map(taxonomy: dict) -> Dict[str, dict]:
    fmap = {}
    for dim_key, dim_data in taxonomy.items():
        for asp_data in dim_data.get("aspects", {}).values():
            for feat in asp_data.get("features", []):
                fmap[feat["id"]] = {
                    "type": feat.get("type", "categorical"),
                    "name": feat.get("name", feat["id"]),
                    "question": feat.get("question", ""),
                    "values": feat.get("values", []),
                    "dimension": dim_key,
                }
    return fmap


def get_taxonomy_feature_ids(taxonomy: dict, feature_set: str = "full") -> List[str]:
    excluded = FEATURE_SETS[feature_set]
    ids = []
    for dim_key, dim_data in taxonomy.items():
        if dim_key in excluded:
            continue
        for asp_data in dim_data.get("aspects", {}).values():
            for feat in asp_data.get("features", []):
                ids.append(feat["id"])
    return ids


def dimension_features(taxonomy: dict, dim_key: str) -> List[dict]:
    out = []
    for asp in taxonomy[dim_key].get("aspects", {}).values():
        out.extend(asp.get("features", []))
    return out


# ---------------------------------------------------------------------------
# Value normalization (stage 5 of the release)
# ---------------------------------------------------------------------------

def _normalize_str(s: str) -> str:
    s = str(s).strip().lower()
    s = re.sub(r'\s*\([^)]*\)', '', s)
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return s


def _best_match(raw_value: str, allowed: List[str], threshold: float = 0.33) -> str:
    if not allowed:
        return raw_value
    raw_norm = _normalize_str(raw_value)
    for canonical in allowed:
        if _normalize_str(canonical) == raw_norm:
            return canonical
    raw_num = re.match(r'^(\d+)', raw_norm)
    if raw_num:
        num = raw_num.group(1)
        for canonical in allowed:
            c_num = re.match(r'^(\d+)', _normalize_str(canonical))
            if c_num and c_num.group(1) == num:
                return canonical
    for canonical in allowed:
        c_norm = _normalize_str(canonical)
        if raw_norm.startswith(c_norm) or c_norm.startswith(raw_norm):
            return canonical
    raw_tokens = set(raw_norm.split('_'))
    best_score, best_canonical = 0, None
    for canonical in allowed:
        c_tokens = set(_normalize_str(canonical).split('_'))
        if not c_tokens:
            continue
        overlap = len(raw_tokens & c_tokens)
        score = overlap / max(len(raw_tokens), len(c_tokens))
        if score > best_score:
            best_score, best_canonical = score, canonical
    if best_score >= threshold and best_canonical is not None:
        return best_canonical
    return raw_value


def normalize_features(features: Dict[str, Any], fmap: Dict[str, dict]) -> Tuple[Dict[str, Any], List[str]]:
    """Map raw answers onto canonical taxonomy values.

    Returns the normalized dict and a list of problems (unknown IDs, values
    that do not match any allowed option).
    """
    normalized: Dict[str, Any] = {}
    problems: List[str] = []
    for fid, raw_val in features.items():
        if fid.startswith("_"):
            continue
        if fid not in fmap:
            problems.append(f"{fid}: not a taxonomy feature")
            continue
        ftype = fmap[fid]["type"]
        allowed = [str(v) for v in fmap[fid]["values"]]
        if raw_val == "n/a" or raw_val is None:
            normalized[fid] = "n/a"
        elif ftype == "multi_select":
            vals = raw_val if isinstance(raw_val, list) else [raw_val]
            out, seen = [], set()
            for v in vals:
                m = _best_match(str(v), allowed, 0.5)
                if m not in allowed:
                    problems.append(f"{fid}: {v!r} is not an allowed value")
                    continue
                if m not in seen:
                    seen.add(m)
                    out.append(m)
            normalized[fid] = out
        elif ftype == "scale":
            m = re.match(r'^(\d+)', str(raw_val).strip())
            if not m:
                problems.append(f"{fid}: {raw_val!r} is not an integer")
            normalized[fid] = int(m.group(1)) if m else raw_val
        else:
            m = _best_match(str(raw_val), allowed, 0.5)
            if m not in allowed:
                problems.append(f"{fid}: {raw_val!r} is not an allowed value")
            normalized[fid] = m
    return normalized, problems


# ---------------------------------------------------------------------------
# Encoding (utils/feature_encoder.py of the release)
# ---------------------------------------------------------------------------

def _value_set_fn(allowed: List[str], split_pipes: bool):
    cache: Dict[str, Optional[str]] = {}

    def canonical(raw: str) -> Optional[str]:
        if raw not in cache:
            match = raw if raw in allowed else _best_match(raw, allowed)
            cache[raw] = match if match in allowed else None
        return cache[raw]

    def to_set(x):
        if isinstance(x, (list, tuple, np.ndarray)):
            parts = [str(v) for v in x]
        elif x is None or (isinstance(x, float) and np.isnan(x)):
            return None
        else:
            s = str(x)
            parts = s.split("|") if split_pipes else [s]
        if parts == ["n/a"]:
            return "n/a"
        parts = [p for p in parts if p and p != "n/a"]
        return frozenset(c for c in map(canonical, parts) if c is not None)

    return to_set


def encode_features(df: pd.DataFrame, feature_ids: List[str], fmap: Dict[str, dict],
                    mode: str = "multi_hot") -> Tuple[np.ndarray, List[str]]:
    encoded_cols, col_names = [], []
    for fid in feature_ids:
        finfo = fmap.get(fid, {})
        ftype = finfo.get("type", "categorical")
        allowed = [str(v) for v in finfo.get("values", [])]
        col = df[fid] if fid in df.columns else pd.Series([None] * len(df), index=df.index)
        value_sets = col.apply(_value_set_fn(allowed, split_pipes=ftype == "multi_select"))
        if ftype == "multi_select" and mode in ("multi_hot", "multi_hot_count"):
            value_sets = value_sets.apply(lambda s: frozenset() if s == "n/a" else s)
            for val in allowed:
                encoded_cols.append(value_sets.apply(
                    lambda s, v=val: np.nan if s is None else float(v in s)).values)
                col_names.append(f"{fid}__{val}")
        else:
            index = {v: i for i, v in enumerate(allowed)}

            def _code(s):
                if s is None:
                    return np.nan
                if s == "n/a":
                    return NA_CODE
                first = next((v for v in allowed if v in s), None)
                return np.nan if first is None else index[first]

            encoded_cols.append(value_sets.apply(_code).values)
            col_names.append(fid)
    X = np.column_stack(encoded_cols).astype(np.float32)
    return X, col_names


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

NONFICTION_NOTE = """
# READING NON-FICTION (adaptation, not part of the original StoryScope prompt)

This text may be non-fiction (an essay, post, report or memoir). Read the
taxonomy through that lens: "story" means the whole text; "characters" are the
people, groups, or personas the text follows (including the author-narrator
and the reader when addressed); "events" are the incidents, anecdotes and case
studies it recounts; "setting" is where those happen; "resolution" is how the
argument or account closes. Answer every feature. Pick the closest value when a
feature fits loosely. Pick the lowest/"none"-style value when a feature is
simply absent.
"""


def build_dimension_prompt(taxonomy: dict, dim_key: str, story_text: Optional[str] = None,
                           nonfiction: bool = False) -> str:
    """The release's per-dimension application prompt (10 calls per text).

    Differences from the release: every allowed value is listed (the release
    truncates lists longer than 10, which none of the 304 features hit), and an
    optional non-fiction reading note is appended.
    """
    dim = taxonomy[dim_key]
    name = dim.get("dimension_name", dim_key)
    desc = dim.get("dimension_description", "")
    specs = []
    for f in dimension_features(taxonomy, dim_key):
        specs.append(f"**{f['id']}** [{f['type']}]: {f['question']}")
        specs.append(f"  → Values: {', '.join(str(v) for v in f['values'])}")
        if f.get("condition"):
            specs.append(f"  → Condition: {f['condition']}")
    block = "\n".join(specs)
    story = story_text if story_text is not None else "(Read the text from the document file named in the task.)"
    return f"""You are a literary analyst specializing in {name.lower()}.

Extract structured features about **{name}** from the story below.
Focus area: {desc}

# FEATURES TO EXTRACT

For each feature, select the appropriate value(s) from the allowed options.

**Response format rules:**
- For "binary" features: respond with exactly "yes" or "no" (or one of the two listed values when they are not yes/no)
- For "categorical" features: respond with exactly ONE value from the list
- For "ordinal" features: respond with exactly ONE value from the list
- For "multi_select" features: respond with a JSON array of ALL applicable values
- For "scale" features: respond with an integer within the specified range
- ONLY use values from the provided lists
- If a feature has a condition that is not met, use "n/a"
- **Never use null or omit a key** — every feature must have a value
{NONFICTION_NOTE if nonfiction else ''}
{block}

# STORY TO ANALYZE

<story>
{story}
</story>

# OUTPUT

Return a single JSON object with feature IDs as keys.
"""


def build_template_prompt(story_text: Optional[str] = None) -> str:
    tpl = (PROMPT_DIR / "template_extraction.md").read_text()
    story = story_text if story_text is not None else "(Read the text from the document file named in the task.)"
    return tpl.replace("{narrative_text}", story)
