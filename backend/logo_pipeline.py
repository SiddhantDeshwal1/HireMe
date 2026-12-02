"""
HireMe Company Logo Scraping & Caching Pipeline
================================================
Scrapes, validates, caches, and syncs company logos from ATS boards
(Greenhouse, Lever, Ashby), company career sites, and high-res favicon
providers into backend/media/logos and frontend/public/logos.
"""
from __future__ import annotations

import asyncio
from html.parser import HTMLParser
import json
import logging
import os
from pathlib import Path
import re
import threading
from typing import Any
from urllib.parse import urljoin, urlparse
import uuid

from curl_cffi import requests as curl_requests
import httpx

log = logging.getLogger(__name__)

MEDIA_LOGOS_DIR = Path(__file__).parent / "media" / "logos"
FRONTEND_LOGOS_DIR = Path(__file__).resolve().parent.parent / "frontend" / "public" / "logos"
MANIFEST_PATH = MEDIA_LOGOS_DIR / "manifest.json"

MAX_HTML_BYTES = 512 * 1024
MIN_IMAGE_BYTES = 100
MAX_IMAGE_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_SECS = 5.0

SUPPORTED_EXTENSIONS = ("png", "svg", "webp", "jpg", "jpeg", "ico", "gif")

_MANIFEST_LOCK = threading.Lock()

_SAFE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/*;q=0.8,*/*;q=0.5",
    "Accept-Language": "en-US,en;q=0.9",
}

CURATED_COMPANY_DOMAINS: dict[str, str] = {
    "amazon": "amazon.com",
    "amazon web services": "amazon.com",
    "aws": "amazon.com",
    "spotify": "spotify.com",
    "google": "google.com",
    "alphabet": "google.com",
    "microsoft": "microsoft.com",
    "netflix": "netflix.com",
    "meta": "meta.com",
    "facebook": "meta.com",
    "uber": "uber.com",
    "rubrik": "rubrik.com",
    "stripe": "stripe.com",
    "figma": "figma.com",
    "linear": "linear.app",
    "supabase": "supabase.com",
    "vercel": "vercel.com",
    "airbnb": "airbnb.com",
    "razorpay": "razorpay.com",
    "swiggy": "swiggy.com",
    "zomato": "zomato.com",
    "postman": "postman.com",
    "datadog": "datadoghq.com",
    "openai": "openai.com",
    "anthropic": "anthropic.com",
    "cred": "cred.club",
    "phonepe": "phonepe.com",
    "browserstack": "browserstack.com",
    "meesho": "meesho.com",
    "urban company": "urbancompany.com",
    "urbancompany": "urbancompany.com",
    "zepto": "zeptonow.com",
    "groww": "groww.in",
    "inmobi": "inmobi.com",
    "juspay": "juspay.in",
    "dream11": "dream11.com",
    "khatabook": "khatabook.com",
    "lenskart": "lenskart.com",
    "cleartax": "cleartax.in",
    "classplus": "classplusapp.com",
    "shiprocket": "shiprocket.in",
    "cars24": "cars24.com",
    "bharatpe": "bharatpe.com",
    "coindcx": "coindcx.com",
    "slice": "sliceit.com",
    "navi": "navi.com",
    "upstox": "upstox.com",
    "darwinbox": "darwinbox.com",
    "leadsquared": "leadsquared.com",
    "druva": "druva.com",
    "freshworks": "freshworks.com",
    "chargebee": "chargebee.com",
    "hackerrank": "hackerrank.com",
    "hasura": "hasura.io",
    "zeta": "zeta.tech",
    "mpl": "mpl.live",
    "sprinklr": "sprinklr.com",
    "pocket aces": "pocketaces.in",
    "pocketaces": "pocketaces.in",
    "apna": "apna.co",
    "porter": "porter.in",
    "coinswitch": "coinswitch.co",
    "sharechat": "sharechat.com",
    "moj": "sharechat.com",
    "cuemath": "cuemath.com",
    "spinny": "spinny.com",
    "practo": "practo.com",
    "unacademy": "unacademy.com",
    "shadowfax": "shadowfax.in",
    "pinterest": "pinterest.com",
    "reddit": "reddit.com",
    "twitch": "twitch.tv",
    "github": "github.com",
    "gitlab": "gitlab.com",
    "discord": "discord.com",
    "doordash": "doordash.com",
    "instacart": "instacart.com",
    "robinhood": "robinhood.com",
    "coinbase": "coinbase.com",
    "block": "block.xyz",
    "square": "squareup.com",
    "brex": "brex.com",
    "gusto": "gusto.com",
    "affirm": "affirm.com",
    "samsara": "samsara.com",
    "snowflake": "snowflake.com",
    "palantir": "palantir.com",
    "databricks": "databricks.com",
    "mongodb": "mongodb.com",
    "elastic": "elastic.co",
    "twilio": "twilio.com",
    "hashicorp": "hashicorp.com",
    "okta": "okta.com",
    "atlassian": "atlassian.com",
    "zoom": "zoom.us",
    "box": "box.com",
    "asana": "asana.com",
    "plaid": "plaid.com",
    "retool": "retool.com",
    "scale ai": "scale.com",
    "scaleai": "scale.com",
    "anduril": "anduril.com",
    "andurilindustries": "anduril.com",
    "ramp": "ramp.com",
    "notion": "notion.so",
    "netlify": "netlify.com",
    "deel": "deel.com",
    "remote": "remote.com",
    "vanta": "vanta.com",
    "cloudflare": "cloudflare.com",
}

_ATS_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "boards-api.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "api.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "api.ashbyhq.com": "ashby",
}


def _clean_domain(domain: str) -> str:
    raw = (domain or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        raw = urlparse(raw).netloc.lower()
    else:
        raw = raw.split("/")[0].split("?")[0]
    raw = raw.split(":")[0]
    if raw.startswith("www."):
        raw = raw[4:]
    return raw if "." in raw else ""


def _slugify(name_or_domain: str) -> str:
    raw = (name_or_domain or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        raw = urlparse(raw).netloc.lower()
    if raw.startswith("www."):
        raw = raw[4:]
    if "." in raw and " " not in raw:
        raw = raw.split(".")[0]
    slug = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return slug[:64]


def _extract_ats_info(board_url: str) -> tuple[str | None, str]:
    """Return (ats_type, token) from a Greenhouse, Lever, or Ashby board URL."""
    if not board_url:
        return None, ""
    parsed = urlparse(board_url.strip())
    host = parsed.netloc.lower().split(":")[0]
    parts = [p for p in parsed.path.split("/") if p]
    ats_type = _ATS_HOSTS.get(host)
    if not ats_type:
        return None, ""
    if ats_type == "greenhouse":
        if "boards" in parts:
            idx = parts.index("boards")
            if idx + 1 < len(parts):
                return ats_type, parts[idx + 1].lower()
        return ats_type, (parts[0].lower() if parts else "")
    if ats_type == "ashby" and len(parts) >= 3 and parts[:2] == ["posting-api", "job-board"]:
        return ats_type, parts[2].lower()
    return ats_type, (parts[0].lower() if parts else "")


def _resolve_company_identity(
    company_name: str,
    domain: str = "",
    board_url: str = "",
) -> tuple[str, str, str | None, str]:
    """Resolve (slug, resolved_domain, ats_type, ats_token)."""
    ats_type, ats_token = _extract_ats_info(board_url)
    clean_name = (company_name or "").strip()
    name_key = re.sub(r"\s+", " ", clean_name.lower())

    resolved_domain = _clean_domain(domain)
    if not resolved_domain and name_key in CURATED_COMPANY_DOMAINS:
        resolved_domain = CURATED_COMPANY_DOMAINS[name_key]
    if not resolved_domain and ats_token and ats_token in CURATED_COMPANY_DOMAINS:
        resolved_domain = CURATED_COMPANY_DOMAINS[ats_token]
    if not resolved_domain and board_url and not ats_type:
        host = _clean_domain(board_url)
        if host and host not in _ATS_HOSTS:
            # Map known career hosts (e.g. amazon.jobs, jobs.uber.com)
            if "amazon.jobs" in host:
                resolved_domain = "amazon.com"
            elif "netflix.net" in host:
                resolved_domain = "netflix.com"
            elif "metacareers.com" in host:
                resolved_domain = "meta.com"
            elif host.startswith(("jobs.", "careers.", "apply.")):
                parts = host.split(".")
                resolved_domain = ".".join(parts[1:]) if len(parts) >= 3 else host
            else:
                resolved_domain = host
    if not resolved_domain and ats_token:
        clean_token = re.sub(r"[^a-z0-9]", "", ats_token)
        if clean_token:
            resolved_domain = f"{clean_token}.com"

    slug = _slugify(clean_name) or _slugify(ats_token) or _slugify(resolved_domain)
    return slug, resolved_domain, ats_type, ats_token


class _LogoHTMLParser(HTMLParser):
    """Lightweight HTML parser extracting ATS/site logo, og:image, and icon candidates."""

    def __init__(self) -> None:
        super().__init__()
        self.logo_imgs: list[str] = []
        self.og_images: list[str] = []
        self.apple_icons: list[str] = []
        self.favicons: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        t = tag.lower()
        if t == "img":
            src = attr_map.get("src") or attr_map.get("data-src") or ""
            if not src:
                return
            hint = " ".join([
                attr_map.get("class", ""),
                attr_map.get("id", ""),
                attr_map.get("alt", ""),
                src,
            ]).lower()
            if "logo" in hint or "brand" in hint:
                self.logo_imgs.append(src)
        elif t == "meta":
            prop = (attr_map.get("property") or attr_map.get("name") or "").lower()
            if prop in {"og:image", "og:image:url", "twitter:image"}:
                content = attr_map.get("content", "")
                if content:
                    self.og_images.append(content)
        elif t == "link":
            rel = attr_map.get("rel", "").lower()
            href = attr_map.get("href", "")
            if not href:
                return
            rel_tokens = set(rel.split())
            if "apple-touch-icon" in rel_tokens or "apple-touch-icon-precomposed" in rel_tokens:
                self.apple_icons.append(href)
            elif "icon" in rel_tokens or rel == "shortcut icon":
                self.favicons.append(href)


def _extract_candidates_from_html(html: str, base_url: str) -> list[str]:
    parser = _LogoHTMLParser()
    try:
        parser.feed(html[:MAX_HTML_BYTES])
        parser.close()
    except Exception:
        pass

    ordered = (
        parser.logo_imgs
        + parser.apple_icons
        + parser.og_images
        + parser.favicons
    )
    results: list[str] = []
    seen: set[str] = set()
    for raw_url in ordered:
        if not raw_url or raw_url.startswith("data:"):
            continue
        abs_url = urljoin(base_url, raw_url)
        parsed = urlparse(abs_url)
        if parsed.scheme not in {"http", "https"}:
            continue
        if abs_url not in seen:
            seen.add(abs_url)
            results.append(abs_url)
    return results


def _http_get(url: str, *, max_bytes: int = MAX_IMAGE_BYTES) -> tuple[int, bytes, str]:
    """Fetch URL bytes with short timeout and bounded size using curl_cffi then httpx."""
    try:
        resp = curl_requests.get(
            url,
            headers=_SAFE_HEADERS,
            timeout=REQUEST_TIMEOUT_SECS,
            allow_redirects=True,
            impersonate="chrome120",
        )
        content = resp.content[: max_bytes + 1] if resp.content else b""
        ctype = (resp.headers.get("content-type") or "").lower()
        return resp.status_code, content, ctype
    except Exception as exc:
        log.debug("curl_cffi GET failed for %s (%s); trying httpx", url, exc)

    try:
        with httpx.Client(
            timeout=REQUEST_TIMEOUT_SECS,
            follow_redirects=True,
            headers=_SAFE_HEADERS,
        ) as client:
            resp = client.get(url)
            content = resp.content[: max_bytes + 1] if resp.content else b""
            ctype = (resp.headers.get("content-type") or "").lower()
            return resp.status_code, content, ctype
    except Exception as exc:
        log.debug("httpx GET failed for %s: %s", url, exc)
        return 0, b"", ""


def _detect_image_extension(data: bytes, content_type: str = "", url: str = "") -> str | None:
    """Validate image payload size and magic bytes/SVG content. Returns extension or None."""
    if not data or len(data) < MIN_IMAGE_BYTES or len(data) > MAX_IMAGE_BYTES:
        return None

    head = data[:1024].lstrip()
    head_lower = head.lower()

    # Reject HTML error pages masquerading as images
    if head_lower.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return None

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"\x00\x00\x01\x00", b"\x00\x00\x02\x00")):
        return "ico"
    if b"<svg" in head_lower:
        return "svg"

    # Content-type fallback only for known non-HTML image MIME types when magic bytes weren't matched
    ctype = (content_type or "").split(";")[0].strip().lower()
    mime_map = {
        "image/png": "png",
        "image/svg+xml": "svg",
        "image/jpeg": "jpg",
        "image/jpg": "jpg",
        "image/webp": "webp",
        "image/x-icon": "ico",
        "image/vnd.microsoft.icon": "ico",
        "image/gif": "gif",
    }
    if ctype in mime_map and b"<html" not in head_lower:
        return mime_map[ctype]

    return None


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _sync_to_frontend(src_file: Path) -> None:
    try:
        if FRONTEND_LOGOS_DIR.parent.exists():
            dest_file = FRONTEND_LOGOS_DIR / src_file.name
            if not dest_file.exists() or dest_file.stat().st_size == 0:
                _atomic_write_bytes(dest_file, src_file.read_bytes())
    except Exception as exc:
        log.debug("Failed syncing logo %s to frontend: %s", src_file.name, exc)


def _load_manifest() -> dict[str, str]:
    if not MANIFEST_PATH.exists():
        return {}
    try:
        raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _update_manifest(keys: list[str], logo_url_path: str) -> None:
    clean_keys = [k.strip().lower() for k in keys if k and k.strip()]
    if not clean_keys:
        return
    with _MANIFEST_LOCK:
        manifest = _load_manifest()
        changed = False
        for key in clean_keys:
            if manifest.get(key) != logo_url_path:
                manifest[key] = logo_url_path
                changed = True
        if changed or not MANIFEST_PATH.exists():
            payload = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
            _atomic_write_bytes(MANIFEST_PATH, payload)


def _find_cached_logo(
    slug: str,
    company_name: str = "",
    domain: str = "",
) -> Path | None:
    with _MANIFEST_LOCK:
        manifest = _load_manifest()
    lookup_keys = [
        slug.lower() if slug else "",
        company_name.strip().lower() if company_name else "",
        domain.strip().lower() if domain else "",
    ]
    for key in lookup_keys:
        if not key:
            continue
        mapped = manifest.get(key)
        if mapped and mapped.startswith("/logos/"):
            candidate = MEDIA_LOGOS_DIR / mapped.removeprefix("/logos/")
            if candidate.is_file() and candidate.stat().st_size >= MIN_IMAGE_BYTES:
                return candidate

    if slug:
        for ext in SUPPORTED_EXTENSIONS:
            candidate = MEDIA_LOGOS_DIR / f"{slug}.{ext}"
            if candidate.is_file() and candidate.stat().st_size >= MIN_IMAGE_BYTES:
                return candidate
    return None


def _collect_candidate_logo_urls(
    resolved_domain: str,
    ats_type: str | None,
    ats_token: str,
    board_url: str,
) -> list[str]:
    candidates: list[str] = []

    # 1. Greenhouse board metadata API (may expose `logo` URL directly)
    if ats_type == "greenhouse" and ats_token:
        api_url = f"https://boards-api.greenhouse.io/v1/boards/{ats_token}"
        status_code, body, _ = _http_get(api_url, max_bytes=MAX_HTML_BYTES)
        if status_code == 200 and body:
            try:
                payload = json.loads(body.decode("utf-8", errors="ignore"))
                gh_logo = payload.get("logo")
                if isinstance(gh_logo, str) and gh_logo.startswith(("http://", "https://")):
                    candidates.append(gh_logo)
            except Exception:
                pass

    # 2. ATS / career board HTML page
    if board_url and board_url.startswith(("http://", "https://")):
        status_code, html_bytes, _ = _http_get(board_url, max_bytes=MAX_HTML_BYTES)
        if 200 <= status_code < 400 and html_bytes:
            html_str = html_bytes.decode("utf-8", errors="ignore")
            candidates.extend(_extract_candidates_from_html(html_str, board_url))

    # 3. Company homepage HTML & high-res favicon services
    if resolved_domain:
        site_url = f"https://{resolved_domain}"
        status_code, html_bytes, _ = _http_get(site_url, max_bytes=MAX_HTML_BYTES)
        if 200 <= status_code < 400 and html_bytes:
            html_str = html_bytes.decode("utf-8", errors="ignore")
            candidates.extend(_extract_candidates_from_html(html_str, site_url))

        candidates.append(f"https://www.google.com/s2/favicons?domain={resolved_domain}&sz=128")
        candidates.append(f"https://icons.duckduckgo.com/ip3/{resolved_domain}.ico")

    # Deduplicate while preserving priority order
    deduped: list[str] = []
    seen: set[str] = set()
    for url in candidates:
        if url not in seen:
            seen.add(url)
            deduped.append(url)
    return deduped


def scrape_logo_for_company(
    company_name: str,
    domain: str = "",
    board_url: str = "",
) -> str | None:
    """
    Ensure a valid local logo exists for the company.
    Returns `/logos/{filename}` on success or `None` on failure.
    """
    try:
        slug, resolved_domain, ats_type, ats_token = _resolve_company_identity(
            company_name, domain=domain, board_url=board_url
        )
        if not slug:
            return None

        # 1. Reuse existing local asset & sync to frontend if needed
        existing = _find_cached_logo(slug, company_name=company_name, domain=resolved_domain)
        if existing is not None:
            _sync_to_frontend(existing)
            logo_path = f"/logos/{existing.name}"
            _update_manifest([slug, company_name, resolved_domain], logo_path)
            return logo_path

        # 2. Fetch candidate URLs and validate image bytes
        candidate_urls = _collect_candidate_logo_urls(
            resolved_domain=resolved_domain,
            ats_type=ats_type,
            ats_token=ats_token,
            board_url=board_url,
        )

        for img_url in candidate_urls:
            status_code, raw_bytes, content_type = _http_get(img_url, max_bytes=MAX_IMAGE_BYTES)
            if not (200 <= status_code < 400) or not raw_bytes:
                continue
            ext = _detect_image_extension(raw_bytes, content_type=content_type, url=img_url)
            if not ext:
                continue

            filename = f"{slug}.{ext}"
            dest_path = MEDIA_LOGOS_DIR / filename
            _atomic_write_bytes(dest_path, raw_bytes)
            _sync_to_frontend(dest_path)

            logo_path = f"/logos/{filename}"
            _update_manifest([slug, company_name, resolved_domain], logo_path)
            log.info("Cached company logo for %s -> %s", company_name or slug, logo_path)
            return logo_path

        return None
    except Exception as exc:
        log.debug("Logo scrape failed for %r (%s): %s", company_name, board_url, exc)
        return None


def ensure_company_logo(
    company_name: str,
    domain: str = "",
    board_url: str = "",
) -> str | None:
    """Alias for scrape_logo_for_company for worker integration."""
    return scrape_logo_for_company(company_name=company_name, domain=domain, board_url=board_url)


def _gather_boards_for_sync() -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    try:
        from source_registry import get_active_source_boards, infer_board_metadata, init_source_registry_db
        init_source_registry_db()
        for board in get_active_source_boards():
            targets.append({
                "company_name": board.get("employer_name") or board.get("board_identifier") or "",
                "domain": "",
                "board_url": board.get("source_url") or "",
            })
        links_file = Path(__file__).parent / "sites" / "links.txt"
        if links_file.exists():
            for line in links_file.read_text(encoding="utf-8").splitlines():
                cleaned = line.strip()
                if cleaned and not cleaned.startswith("#"):
                    meta = infer_board_metadata(cleaned)
                    targets.append({
                        "company_name": meta.get("employer_name") or meta.get("board_identifier") or "",
                        "domain": "",
                        "board_url": cleaned,
                    })
    except Exception as exc:
        log.debug("Could not read boards from source_registry: %s", exc)

    try:
        from database import get_connection
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT company_name, MAX(company_domain) AS company_domain
                FROM jobs
                WHERE is_dead = 0 AND company_name != ''
                GROUP BY LOWER(company_name)
                LIMIT 100
                """
            ).fetchall()
            for row in rows:
                targets.append({
                    "company_name": row["company_name"] or "",
                    "domain": row["company_domain"] or "",
                    "board_url": "",
                })
    except Exception as exc:
        log.debug("Could not read companies from jobs table: %s", exc)

    return targets


async def sync_board_logos(
    boards: list[dict[str, Any]] | None = None,
    max_items: int = 40,
) -> int:
    """
    Scrape and cache missing logos for active boards and indexed companies
    using a bounded semaphore so background workers are never stalled.
    """
    try:
        raw_targets = boards if boards is not None else _gather_boards_for_sync()
        pending: list[tuple[str, str, str]] = []
        seen_slugs: set[str] = set()

        for item in raw_targets:
            name = (
                item.get("company_name")
                or item.get("employer_name")
                or item.get("board_identifier")
                or ""
            ).strip()
            domain = (item.get("domain") or item.get("company_domain") or "").strip()
            board_url = (item.get("board_url") or item.get("source_url") or "").strip()

            slug, resolved_domain, _, _ = _resolve_company_identity(
                name, domain=domain, board_url=board_url
            )
            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)

            existing = _find_cached_logo(slug, company_name=name, domain=resolved_domain)
            if existing is not None:
                _sync_to_frontend(existing)
                _update_manifest([slug, name, resolved_domain], f"/logos/{existing.name}")
                continue

            pending.append((name or slug, domain, board_url))
            if len(pending) >= max(0, max_items):
                break

        if not pending:
            return 0

        loop = asyncio.get_running_loop()
        semaphore = asyncio.Semaphore(4)
        synced = 0

        async def _scrape_one(name: str, domain: str, board_url: str) -> str | None:
            async with semaphore:
                return await loop.run_in_executor(
                    None, scrape_logo_for_company, name, domain, board_url
                )

        results = await asyncio.gather(
            *(_scrape_one(n, d, u) for n, d, u in pending),
            return_exceptions=True,
        )
        for res in results:
            if isinstance(res, str) and res.startswith("/logos/"):
                synced += 1
        return synced
    except Exception as exc:
        log.warning("sync_board_logos failed: %s", exc)
        return 0
