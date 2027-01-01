"""Full-coverage Minecraft Java Edition patch notes (Mojang v2 official API + Minecraft Wiki fallback for all historical versions)."""

from __future__ import annotations

import re
from typing import Any

import requests

from hmzlauncher import APP_NAME, APP_VERSION


MOJANG_V2_BASE = "https://launchercontent.mojang.com/v2/"
MOJANG_V2_INDEX_URL = f"{MOJANG_V2_BASE}javaPatchNotes.json"
WIKI_API_URL = "https://minecraft.wiki/api.php"
USER_AGENT = f"{APP_NAME}/{APP_VERSION} (https://hmzstudios98.github.io/)"

_v2_index_cache: dict[str, dict[str, Any]] | None = None
_detail_cache: dict[str, tuple[str, str, str]] = {}


def fetch_mojang_v2_patch_index(force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    """Fetch official Mojang v2 javaPatchNotes index mapped by version ID (430+ modern releases/snapshots)."""
    global _v2_index_cache
    if _v2_index_cache is not None and not force_refresh:
        return _v2_index_cache

    resp = requests.get(MOJANG_V2_INDEX_URL, headers={"User-Agent": USER_AGENT}, timeout=15)
    resp.raise_for_status()
    entries = resp.json().get("entries", [])
    index: dict[str, dict[str, Any]] = {}
    for entry in entries:
        ver = str(entry.get("version", "")).strip()
        if ver and ver not in index:
            index[ver] = entry
    _v2_index_cache = index
    return index


def _candidate_wiki_titles(version_id: str, version_type: str) -> list[str]:
    """Build candidate Minecraft Wiki article titles for any historical Java Edition version."""
    vid = version_id.strip()
    candidates: list[str] = []

    if "infinite" in vid.lower():
        candidates.append(f"Java_Edition_{vid.lower().replace('infinite', '∞')}")
    if vid == "1.0":
        candidates.append("Java_Edition_1.0.0")
    if "_" in vid:
        candidates.append(f"Java_Edition_{vid.replace('_', ' ')}")

    if vid.startswith("b") and len(vid) > 1 and vid[1].isdigit():
        candidates.append(f"Java_Edition_Beta_{vid[1:]}")
    elif vid.startswith("a") and len(vid) > 1 and vid[1].isdigit():
        candidates.append(f"Java_Edition_Alpha_v{vid[1:]}")
        candidates.append(f"Java_Edition_Alpha_{vid[1:]}")
    elif vid.startswith("c0."):
        base = vid.split("_")[0][1:]
        candidates.append(f"Java_Edition_Classic_{base}")
    elif vid.startswith("rd-"):
        candidates.append(f"Java_Edition_pre-Classic_{vid}")
    elif vid.startswith("inf-"):
        candidates.append(f"Java_Edition_Infdev_{vid[4:]}")

    candidates.append(f"Java_Edition_{vid}")
    if version_type == "old_beta":
        candidates.append(f"Java_Edition_Beta_{vid}")
    elif version_type == "old_alpha":
        candidates.append(f"Java_Edition_Alpha_{vid}")

    return candidates


def _fetch_wiki_page_html(wiki_title: str, version_id: str) -> tuple[str, str, str] | None:
    """Parse a single Minecraft Wiki page into (title, subtitle, cleaned_html)."""
    r = requests.get(
        WIKI_API_URL,
        params={
            "action": "parse",
            "page": wiki_title,
            "prop": "text",
            "disableeditsection": 1,
            "format": "json",
            "redirects": 1,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=15,
    )
    if not r.ok:
        return None
    payload = r.json()
    if "parse" not in payload:
        return None
    resolved_title = str(payload["parse"].get("title", wiki_title))
    raw_html = str(payload["parse"].get("text", {}).get("*", ""))
    if not raw_html:
        return None
    cleaned = _clean_wiki_html(raw_html)
    wiki_url = f"https://minecraft.wiki/w/{resolved_title.replace(' ', '_')}"
    header_link = (
        f"<p style='margin-bottom:10px;'>"
        f"<a style='color:#c084fc;' href='{wiki_url}'>Minecraft Wiki'de tam sayfayı aç →</a></p>"
    )
    return (resolved_title, f"Minecraft Wiki Arşivi • {version_id}", header_link + cleaned)


def _search_wiki_title(version_id: str) -> str | None:
    """Use Minecraft Wiki search API to resolve April Fools, Classic, Infdev, and special version names."""
    try:
        r = requests.get(
            WIKI_API_URL,
            params={
                "action": "query",
                "list": "search",
                "srsearch": f"Java Edition {version_id}",
                "srlimit": 5,
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        if not r.ok:
            return None
        hits = r.json().get("query", {}).get("search", [])
        for h in hits:
            t = str(h.get("title", ""))
            if t.startswith("Java Edition "):
                return t
        if hits:
            return str(hits[0].get("title", "")) or None
    except Exception:
        return None
    return None


def _clean_wiki_html(raw_html: str) -> str:
    """Strip infoboxes, style/script blocks, event handlers, and unsafe URLs for safe QTextBrowser rendering."""
    cleaned = re.sub(r"<(script|style|iframe|object|embed)[^>]*>.*?</\1>", "", raw_html, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<table[^>]*class=[\"'][^\"']*infobox[^\"']*[\"'][^>]*>.*?</table>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<table[^>]*>.*?</table>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<img[^>]*>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+on[a-z]+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'href\s*=\s*["\']\s*javascript:[^"\']*["\']', 'href="#"', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'href="/w/', 'href="https://minecraft.wiki/w/', cleaned)
    return cleaned.strip()


def fetch_patch_note_detail(
    version_id: str,
    version_type: str = "",
    v2_index: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, str, str]:
    """Return (title, subtitle_source, html_body) for ANY Minecraft Java Edition version."""
    cache_key = version_id.strip()
    if cache_key in _detail_cache:
        return _detail_cache[cache_key]

    # 1. Official Mojang v2 API (exact match)
    index = v2_index if v2_index is not None else (_v2_index_cache or {})
    entry = index.get(cache_key)
    if entry and entry.get("contentPath"):
        content_url = f"{MOJANG_V2_BASE}{entry['contentPath'].lstrip('/')}"
        resp = requests.get(content_url, headers={"User-Agent": USER_AGENT}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        title = str(data.get("title") or f"Minecraft {cache_key}")
        date_str = str(data.get("date", ""))[:10]
        subtitle = f"Resmi Mojang Sürüm Notları • {cache_key}" + (f" • {date_str}" if date_str else "")
        body = str(data.get("body", ""))
        result = (title, subtitle, body)
        _detail_cache[cache_key] = result
        return result

    # 2. Historical versions fallback via Minecraft Wiki API (direct match first)
    for wiki_title in _candidate_wiki_titles(cache_key, version_type):
        try:
            result = _fetch_wiki_page_html(wiki_title, cache_key)
            if result is not None:
                _detail_cache[cache_key] = result
                return result
        except Exception:
            continue

    # 3. Smart Minecraft Wiki Search fallback (handles April Fools like 20w14infinite -> 20w14∞, Classic, Pre-Classic, etc.)
    found_title = _search_wiki_title(cache_key)
    if found_title:
        try:
            result = _fetch_wiki_page_html(found_title, cache_key)
            if result is not None:
                _detail_cache[cache_key] = result
                return result
        except Exception:
            pass

    raise RuntimeError(f"'{cache_key}' için sürüm notu bulunamadı.")
