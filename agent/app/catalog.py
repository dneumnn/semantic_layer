"""Meta-Katalog: normalisiert Cube /meta zu einer stabilen Struktur für Client und Agent."""

import re
import time
from typing import Any

from .cube_client import cube

_CACHE_TTL_S = 30.0
_cache: tuple[float, dict[str, Any]] | None = None


def _clean_sql(sql: str | None) -> str | None:
    if not sql:
        return None
    return sql.strip().strip("`").strip()


def _member(m: dict[str, Any], kind: str) -> dict[str, Any]:
    return {
        "name": m["name"],
        "kind": kind,
        "title": m.get("shortTitle") or m.get("title"),
        "type": m.get("type"),
        "agg_type": m.get("aggType"),
        "description": m.get("description"),
        "sql": _clean_sql(m.get("sql")),
        "primary_key": m.get("primaryKey", False),
        "visible": m.get("isVisible", True),
    }


def _join(j: dict[str, Any]) -> dict[str, Any]:
    sql = _clean_sql(j.get("sql")) or ""
    return {
        "target": j["name"],
        "relationship": j.get("relationship"),
        "sql": re.sub(r"\$\{(\w+)\}", r"{\1}", sql),
    }


def build_catalog(meta: dict[str, Any]) -> dict[str, Any]:
    cubes = []
    for c in meta.get("cubes", []):
        cubes.append({
            "name": c["name"],
            "title": c.get("title"),
            "description": c.get("description"),
            "type": c.get("type"),
            "source_sql": _clean_sql(c.get("sql")),
            "file": c.get("fileName"),
            "joins": [_join(j) for j in c.get("joins", [])],
            "measures": [_member(m, "measure") for m in c.get("measures", [])],
            "dimensions": [_member(d, "dimension") for d in c.get("dimensions", [])],
            "segments": [_member(s, "segment") for s in c.get("segments", [])],
        })
    return {"cubes": cubes}


def get_catalog(force: bool = False) -> dict[str, Any]:
    global _cache
    now = time.monotonic()
    if force or _cache is None or now - _cache[0] > _CACHE_TTL_S:
        _cache = (now, build_catalog(cube.meta(extended=True)))
    return _cache[1]


def member_index(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """name -> member, über alle Cubes."""
    idx: dict[str, dict[str, Any]] = {}
    for c in catalog["cubes"]:
        for m in c["measures"] + c["dimensions"] + c["segments"]:
            idx[m["name"]] = m
    return idx


def catalog_as_prompt(catalog: dict[str, Any]) -> str:
    """Kompakte Textform des Katalogs für den System-Prompt."""
    lines = []
    for c in catalog["cubes"]:
        header = f"Cube {c['name']}"
        if c.get("description"):
            header += f" — {c['description']}"
        lines.append(header)
        for m in c["measures"]:
            desc = f" — {m['description']}" if m.get("description") else ""
            lines.append(f"  measure   {m['name']} ({m['agg_type']}){desc}")
        for d in c["dimensions"]:
            desc = f" — {d['description']}" if d.get("description") else ""
            lines.append(f"  dimension {d['name']} ({d['type']}){desc}")
        for j in c["joins"]:
            lines.append(f"  join      -> {j['target']} ({j['relationship']})")
    return "\n".join(lines)
