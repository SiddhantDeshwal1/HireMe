"""
HireMe Resume Analysis & Skill Extraction Engine
================================================
Extracts programming languages, frameworks, infrastructure tools, databases,
experience years, and target roles from PDF and text resumes using pypdf and
specialized technical taxonomy pattern matchers.
"""
from __future__ import annotations

import io
import logging
import re
from typing import Any

from app.services.skill_extractor import extract_categorized_skills, extract_skills_from_text

try:
    import pypdf
except ImportError:
    pypdf = None

log = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

_PHONE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\+\d{1,3}[\s.-]?(?:\(\d{1,4}\)[\s.-]?)?(?:\d[\s.-]?){7,13}\d"
    r"|\(\d{2,4}\)[\s.-]?\d{3,5}[\s.-]?\d{3,5}"
    r"|\d{3}[\s.-]\d{3}[\s.-]\d{4}"
    r"|\d{5}[\s.-]\d{5}"
    r")(?!\d)"
)

_FULL_URL_RE = re.compile(r"https?://[^\s<>\"')\]}|,]+", re.IGNORECASE)
_DOMAIN_URL_RE = re.compile(
    r"(?<![@\w.-])(?:www\.)?(?:"
    r"linkedin\.com/in/[A-Za-z0-9_.-]+/?"
    r"|github\.com/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?/?"
    r"|leetcode\.com/(?:u/)?[A-Za-z0-9_.-]+/?"
    r"|codeforces\.com/profile/[A-Za-z0-9_.-]+/?"
    r")",
    re.IGNORECASE,
)
_LABELED_PORTFOLIO_RE = re.compile(
    r"\b(?:portfolio|website|site|blog)\s*:\s*((?:https?://)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s,|]*)?)",
    re.IGNORECASE,
)

_NON_NAME_WORDS = {
    "resume", "curriculum", "vitae", "cv", "summary", "objective", "profile",
    "contact", "experience", "work", "education", "skills", "technical",
    "projects", "personal", "selected", "key", "featured", "academic", "page",
    "portfolio", "email", "phone", "location", "address", "linkedin", "github",
    "leetcode", "codeforces", "references", "certifications", "certificates",
    "awards", "publications", "languages", "interests", "about", "overview",
    "highlights", "core", "competencies", "achievements",
    "software", "engineer", "developer", "programmer", "architect", "manager",
    "director", "lead", "senior", "junior", "staff", "principal", "intern",
    "internship", "analyst", "scientist", "designer", "consultant",
    "specialist", "coordinator", "administrator", "full", "stack", "frontend",
    "backend", "devops", "cloud", "data", "machine", "learning", "deep",
    "artificial", "intelligence", "web", "mobile", "systems", "platform",
    "product", "project", "research", "security", "quality", "assurance",
    "site", "reliability", "retail", "operations", "customer", "accounts",
    "managed", "built", "python", "java", "javascript", "typescript", "react",
    "node", "aws", "docker", "kubernetes",
    "university", "college", "institute", "school", "academy", "bachelor",
    "master", "doctor", "phd", "degree", "computer", "science", "engineering",
    "technology", "san", "francisco", "new", "york", "los", "angeles",
    "united", "states", "kingdom", "india", "canada", "california", "texas",
    "karnataka", "maharashtra", "bengaluru", "bangalore", "hyderabad",
    "mumbai", "chennai", "delhi", "london", "seattle", "austin", "boston",
    "chicago", "toronto", "berlin", "singapore",
}

_LOCATION_LABEL_RE = re.compile(
    r"\b(?:location|address|based\s+in|city)\s*:\s*([^|\n•·;]+)",
    re.IGNORECASE,
)

_LOCATION_CITY_REGION_RE = re.compile(
    r"\b([A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){0,2},\s*"
    r"(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|"
    r"MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|"
    r"VA|WA|WV|WI|WY|DC|UK|US|ON|BC|QC|AB|NSW|VIC|KA|MH|TS|TG|DL|HR|UP|GJ|WB|KL|"
    r"India|USA|U\.S\.A?\.|United\s+States|U\.K\.|United\s+Kingdom|Canada|"
    r"Germany|France|Australia|Singapore|Netherlands|Ireland|Japan|Switzerland|"
    r"Sweden|Spain|Italy|Brazil|UAE|Remote|California|New\s+York|Texas|"
    r"Washington|Massachusetts|Illinois|Karnataka|Maharashtra|Telangana|"
    r"Tamil\s+Nadu|Delhi|Haryana|Uttar\s+Pradesh|Gujarat|Kerala|West\s+Bengal))\b"
)

_JOB_TITLE_RE = re.compile(
    r"^(?:(?:Senior|Sr\.?|Staff|Principal|Lead|Junior|Jr\.?|Associate|Entry[- ]Level|"
    r"Founding|Chief|Head\s+of|VP\s+of)\s+)?"
    r"(?:(?:Full[- ]?Stack|Back[- ]?End|Backend|Front[- ]?End|Frontend|Software|"
    r"Web|Mobile|iOS|Android|Cloud|DevOps|Site\s+Reliability|Platform|"
    r"Infrastructure|Systems|Embedded|Firmware|Data|Machine\s+Learning|ML|AI|"
    r"Deep\s+Learning|NLP|Computer\s+Vision|Security|Application\s+Security|"
    r"QA|Test|Automation|Product|Technical|Solutions|Research|"
    r"Distributed\s+Systems|Python|Java|Go|Golang|React|Node\.?js|Rust|C\+\+)\s+)*"
    r"(?:Software\s+Engineer|Engineer|Developer|Architect|Programmer|"
    r"Data\s+Scientist|Machine\s+Learning\s+Scientist|Research\s+Scientist|"
    r"Product\s+Manager|Engineering\s+Manager|Tech\s+Lead|Technical\s+Lead|"
    r"SRE|DevOps\s+Engineer|Analyst|Consultant|Intern)"
    r"(?:\s*(?:I{1,3}|IV|V|\d))?$",
    re.IGNORECASE,
)

_PROJECT_HEADING_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:key\s+|personal\s+|selected\s+|featured\s+|academic\s+|side\s+|notable\s+|major\s+)?projects\s*(?:\([^)]*\))?\s*:?\s*$",
    re.IGNORECASE,
)

_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:work\s+experience|professional\s+experience|experience|"
    r"employment(?:\s+history)?|education|academic\s+background|skills|"
    r"technical\s+skills|core\s+skills|technologies|certifications|certificates|"
    r"awards|honors|publications|achievements|languages|interests|hobbies|"
    r"summary|profile|objective|references|volunteer(?:ing)?)\s*:?\s*$",
    re.IGNORECASE,
)

_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•◦▪‣]|(?:\d{1,2}[.)]))\s+")

# ── Skill Taxonomies ──────────────────────────────────────────────────────────

LANGUAGES = [
    ("Python", r"\bpython(?:\d)?\b"),
    ("TypeScript", r"\btypescript\b"),
    ("JavaScript", r"\bjavascript\b|\bjs\b"),
    ("Go", r"\b(?:golang|go)\b"),
    ("Rust", r"\brust\b"),
    ("Java", r"\bjava\b(?!script)"),
    ("C++", r"(?:^|[^a-zA-Z0-9#+])c\+\+(?:[^a-zA-Z0-9#+]|$)"),
    ("C#", r"(?:^|[^a-zA-Z0-9#+])c#(?:[^a-zA-Z0-9#+]|$)"),
    ("Ruby", r"\bruby\b"),
    ("PHP", r"\bphp\b"),
    ("Swift", r"\bswift\b"),
    ("Kotlin", r"\bkotlin\b"),
    ("SQL", r"\bsql\b"),
    ("Scala", r"\bscala\b"),
    ("Shell/Bash", r"\b(?:bash|shell scripting|sh)\b"),
]

FRAMEWORKS = [
    ("React", r"\breact(?:\.js)?\b"),
    ("Next.js", r"\bnext(?:\.js)?\b"),
    ("Node.js", r"\bnode(?:\.js)?\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("Django", r"\bdjango\b"),
    ("Flask", r"\bflask\b"),
    ("Express", r"\bexpress(?:\.js)?\b"),
    ("Spring Boot", r"\bspring(?:\s+boot)?\b"),
    ("Vue.js", r"\bvue(?:\.js)?\b"),
    ("Angular", r"\bangular\b"),
    ("PyTorch", r"\bpytorch\b"),
    ("TensorFlow", r"\btensorflow\b"),
    ("GraphQL", r"\bgraphql\b"),
    ("REST API", r"\brest(?:ful)?(?:\s+apis?)?\b"),
]

INFRA_AND_TOOLS = [
    ("AWS", r"\b(?:aws|amazon web services)\b"),
    ("GCP", r"\b(?:gcp|google cloud(?: platform)?)\b"),
    ("Azure", r"\b(?:azure|microsoft azure)\b"),
    ("Docker", r"\bdocker\b"),
    ("Kubernetes", r"\b(?:kubernetes|k8s)\b"),
    ("Terraform", r"\bterraform\b"),
    ("CI/CD", r"\b(?:ci\/cd|continuous integration|github actions|gitlab ci)\b"),
    ("Linux", r"\blinux\b"),
    ("Git", r"\bgit\b"),
]

DATABASES_AND_SYSTEMS = [
    ("PostgreSQL", r"\b(?:postgres|postgresql)\b"),
    ("MySQL", r"\bmysql\b"),
    ("MongoDB", r"\bmongodb\b"),
    ("Redis", r"\bredis\b"),
    ("Kafka", r"\b(?:apache\s+)?kafka\b"),
    ("Elasticsearch", r"\belasticsearch\b"),
    ("Distributed Systems", r"\bdistributed systems\b"),
    ("Microservices", r"\bmicroservices\b"),
    ("System Design", r"\bsystem design\b"),
]


def _extract_page_link_annotations(page: Any) -> list[tuple[tuple[float, float, float, float] | None, str]]:
    """Extract (rect, uri) pairs from PDF Link annotations on a page."""
    raw_annots = page.get("/Annots")
    if not raw_annots:
        return []
    try:
        annot_list = raw_annots.get_object() if hasattr(raw_annots, "get_object") else raw_annots
    except Exception:
        return []
    if not isinstance(annot_list, (list, tuple)):
        return []

    links: list[tuple[tuple[float, float, float, float] | None, str]] = []
    for ref in annot_list:
        try:
            annot = ref.get_object() if hasattr(ref, "get_object") else ref
            if not isinstance(annot, dict):
                continue
            if str(annot.get("/Subtype") or "") != "/Link":
                continue
            action = annot.get("/A")
            if action is not None and hasattr(action, "get_object"):
                action = action.get_object()
            if not isinstance(action, dict):
                continue
            uri = str(action.get("/URI") or "").strip()
            if not uri:
                continue
            rect_obj = annot.get("/Rect")
            if rect_obj is not None and hasattr(rect_obj, "get_object"):
                rect_obj = rect_obj.get_object()
            rect: tuple[float, float, float, float] | None = None
            if isinstance(rect_obj, (list, tuple)) and len(rect_obj) == 4:
                try:
                    x1, y1, x2, y2 = (float(v) for v in rect_obj)
                    rect = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                except (TypeError, ValueError):
                    rect = None
            links.append((rect, uri))
        except Exception:
            continue
    return links


def _page_text_with_annotation_links(page: Any) -> str:
    """Extract text from a PDF page and inline hyperlink annotation URIs onto matching lines."""
    page_text = page.extract_text() or ""
    annots = _extract_page_link_annotations(page)
    if not annots:
        return page_text

    # Only attach http(s) / mailto URIs not already visibly present in page text
    lower_page = page_text.lower()
    missing_annots: list[tuple[tuple[float, float, float, float] | None, str]] = []
    seen_uris: set[str] = set()
    for rect, uri in annots:
        uri_clean = uri.strip()
        if not uri_clean:
            continue
        lower_uri = uri_clean.lower()
        if not (lower_uri.startswith(("http://", "https://", "mailto:")) or "github.com/" in lower_uri or "linkedin.com/" in lower_uri or "leetcode.com/" in lower_uri):
            continue
        if lower_uri.rstrip("/") in lower_page or lower_uri in seen_uris:
            continue
        seen_uris.add(lower_uri)
        missing_annots.append((rect, uri_clean))

    if not missing_annots:
        return page_text

    lines = page_text.splitlines() if page_text else []
    # Record visual fragments with device Y/X coordinates using visitor_text
    coord_fragments: list[tuple[float, float, str]] = []
    try:
        def _visitor(text: str, cm: Any, tm: Any, _font_dict: Any, _font_size: Any) -> None:
            stripped = (text or "").strip()
            if not stripped:
                return
            try:
                tx, ty = float(tm[4]), float(tm[5])
                if cm and len(cm) >= 6:
                    px = tx * float(cm[0]) + ty * float(cm[2]) + float(cm[4])
                    py = tx * float(cm[1]) + ty * float(cm[3]) + float(cm[5])
                else:
                    px, py = tx, ty
                coord_fragments.append((py, px, stripped))
            except Exception:
                return

        page.extract_text(visitor_text=_visitor)
    except Exception:
        coord_fragments = []

    line_additions: dict[int, list[str]] = {}
    unmatched: list[str] = []

    for rect, uri in missing_annots:
        matched_line_idx: int | None = None
        if rect and coord_fragments and lines:
            rx1, ry1, rx2, ry2 = rect
            y_mid = (ry1 + ry2) / 2.0
            x_mid = (rx1 + rx2) / 2.0
            best_frag: tuple[float, str] | None = None
            for py, px, frag in coord_fragments:
                if (ry1 - 8.0) <= py <= (ry2 + 8.0):
                    x_dist = 0.0 if (rx1 - 12.0) <= px <= (rx2 + 12.0) else abs(px - x_mid)
                    score = abs(py - y_mid) * 4.0 + x_dist * 0.25
                    if best_frag is None or score < best_frag[0]:
                        best_frag = (score, frag)
            if best_frag is not None:
                # Find the line whose text best contains fragments at that same vertical band
                band_y = y_mid
                band_words = [
                    w.lower()
                    for py, _px, frag in coord_fragments
                    if abs(py - band_y) <= 8.0
                    for w in re.findall(r"[A-Za-z0-9]{2,}", frag)
                ]
                best_line_score = 0
                for idx, line in enumerate(lines):
                    line_low = line.lower()
                    hits = sum(1 for w in band_words if w in line_low)
                    if hits > best_line_score:
                        best_line_score = hits
                        matched_line_idx = idx

        # Fallback slug matching for repository URLs (e.g. github.com/user/cp-toolkit -> CP Toolkit)
        if matched_line_idx is None and "github.com/" in uri.lower() and lines:
            repo_part = uri.lower().split("github.com/", 1)[1].strip("/").split("/")
            if len(repo_part) >= 2:
                slug_tokens = [tok for tok in re.split(r"[-_.]+", repo_part[1]) if len(tok) >= 3]
                best_slug_score = 0
                for idx, line in enumerate(lines):
                    line_compact = re.sub(r"[^a-z0-9]", "", line.lower())
                    score = sum(1 for tok in slug_tokens if tok in line_compact)
                    if score > best_slug_score:
                        best_slug_score = score
                        matched_line_idx = idx

        if matched_line_idx is not None:
            line_additions.setdefault(matched_line_idx, []).append(uri)
        else:
            unmatched.append(uri)

    for idx, uris in line_additions.items():
        lines[idx] = f"{lines[idx]} {' '.join(uris)}"
    result = "\n".join(lines)
    if unmatched:
        suffix = f"Links: {' '.join(unmatched)}"
        result = f"{result}\n{suffix}" if result else suffix
    return result


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract raw text and embedded hyperlink annotations across up to 20 pages of a PDF."""
    if not pypdf or not pdf_bytes:
        return ""
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        texts = []
        for page in reader.pages[:20]:
            page_text = _page_text_with_annotation_links(page)
            if page_text:
                texts.append(page_text)
        return "\n".join(texts)
    except Exception as exc:
        log.warning("pypdf extraction failed: %s", exc)
        return ""


def _normalize_url(raw: str) -> str:
    cleaned = raw.strip().rstrip(".,;)|]>")
    if not cleaned:
        return ""
    if not cleaned.lower().startswith(("http://", "https://")):
        return f"https://{cleaned}"
    return cleaned


def _extract_email(text: str) -> str:
    match = _EMAIL_RE.search(text)
    return match.group(0).strip() if match else ""


def _extract_phone(text: str) -> str:
    for match in _PHONE_RE.finditer(text):
        candidate = match.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        if 10 <= len(digits) <= 15:
            return candidate
    return ""


def _extract_urls(text: str) -> dict[str, str]:
    urls: list[str] = []
    seen: set[str] = set()

    def add_url(raw: str) -> None:
        norm = _normalize_url(raw)
        if not norm:
            return
        key = norm.lower().rstrip("/")
        if key not in seen:
            seen.add(key)
            urls.append(norm)

    for match in _FULL_URL_RE.finditer(text):
        add_url(match.group(0))
    for match in _DOMAIN_URL_RE.finditer(text):
        add_url(match.group(0))
    for match in _LABELED_PORTFOLIO_RE.finditer(text):
        add_url(match.group(1))

    result = {
        "linkedinUrl": "",
        "githubUrl": "",
        "portfolioUrl": "",
        "leetcodeUrl": "",
        "codeforcesUrl": "",
    }
    portfolio_candidates: list[str] = []

    for url in urls:
        lower = url.lower()
        if lower.startswith("mailto:") or lower.endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
            continue
        if "linkedin.com/" in lower:
            if not result["linkedinUrl"]:
                result["linkedinUrl"] = url
        elif "github.com/" in lower:
            # Prefer a profile-level GitHub URL over a specific repository URL if present.
            path_part = lower.split("github.com/", 1)[1].strip("/")
            if not path_part or path_part.split("/")[0] in {"topics", "features", "explore", "marketplace", "settings"}:
                continue
            is_profile = "/" not in path_part
            if not result["githubUrl"] or (is_profile and "/" in result["githubUrl"].lower().split("github.com/", 1)[1].strip("/")):
                result["githubUrl"] = url
        elif "leetcode.com/" in lower:
            path_part = lower.split("leetcode.com/", 1)[1].strip("/")
            if path_part.startswith(("problems/", "problemset/", "explore/", "discuss/", "contest/")):
                continue
            if not result["leetcodeUrl"]:
                result["leetcodeUrl"] = url
        elif "codeforces.com/" in lower:
            if not result["codeforcesUrl"]:
                result["codeforcesUrl"] = url
        else:
            if any(skip in lower for skip in ("fonts.googleapis.com", "schema.org", "w3.org", "shields.io")):
                continue
            portfolio_candidates.append(url)

    if portfolio_candidates:
        result["portfolioUrl"] = portfolio_candidates[0]

    return result


def _is_valid_name_segment(segment: str) -> tuple[str, str] | None:
    cleaned = re.sub(r"^[#*•\-\s]+|[#*•\-\s]+$", "", segment).strip()
    if not cleaned or any(ch in cleaned for ch in (",", ":", "/", "@", "|")) or any(ch.isdigit() for ch in cleaned):
        return None
    words = cleaned.split()
    if not (2 <= len(words) <= 3):
        return None

    all_upper = all(w.isupper() and w.isalpha() and len(w) >= 2 for w in words)
    normalized_words: list[str] = []
    alpha_words = 0

    for idx, word in enumerate(words):
        bare = word.rstrip(".")
        if bare.lower() in _NON_NAME_WORDS:
            return None
        if all_upper:
            normalized_words.append(bare.capitalize())
            alpha_words += 1
            continue
        # Allow middle initial like "M." or "J" between first and last names
        if idx == 1 and len(words) == 3 and re.fullmatch(r"[A-Z]\.?", word):
            normalized_words.append(word)
            continue
        if not re.fullmatch(r"[A-Z][a-z'’-]{1,24}(?:-[A-Z][a-z'’-]{1,24})?", word):
            return None
        normalized_words.append(word)
        alpha_words += 1

    if alpha_words < 2:
        return None
    return normalized_words[0], " ".join(normalized_words[1:])


def _extract_name(lines: list[str]) -> tuple[str, str]:
    top_lines = lines[:10]
    for line in top_lines:
        stripped = line.strip()
        if not stripped:
            continue
        if _EMAIL_RE.search(stripped) or _FULL_URL_RE.search(stripped) or _DOMAIN_URL_RE.search(stripped) or _PHONE_RE.search(stripped):
            continue
        parsed = _is_valid_name_segment(stripped)
        if parsed:
            return parsed

    # Fallback: check the first segment of a pipe/bullet-delimited header line.
    for line in top_lines[:4]:
        for sep in ("|", "•", "·"):
            if sep in line:
                first_part = line.split(sep, 1)[0].strip()
                if not (_EMAIL_RE.search(first_part) or _FULL_URL_RE.search(first_part) or _PHONE_RE.search(first_part)):
                    parsed = _is_valid_name_segment(first_part)
                    if parsed:
                        return parsed
    return "", ""


def _extract_location(lines: list[str]) -> str:
    top_lines = lines[:15]
    for line in top_lines:
        label_match = _LOCATION_LABEL_RE.search(line)
        if label_match:
            candidate = label_match.group(1).strip().rstrip(".,;")
            if candidate and not _EMAIL_RE.search(candidate) and not _FULL_URL_RE.search(candidate):
                return candidate

    bad_city_words = {"engineer", "developer", "university", "college", "inc", "llc", "corp", "ltd", "technologies"}
    for line in top_lines:
        segments = re.split(r"[|•·;]", line)
        for seg in segments:
            seg_clean = seg.strip()
            if not seg_clean or _EMAIL_RE.search(seg_clean) or _FULL_URL_RE.search(seg_clean) or _DOMAIN_URL_RE.search(seg_clean):
                continue
            match = _LOCATION_CITY_REGION_RE.search(seg_clean)
            if match:
                loc = match.group(1).strip()
                city_part = loc.split(",", 1)[0].lower().split()
                if not any(w in bad_city_words for w in city_part):
                    return loc
    return ""


def _extract_current_title(lines: list[str], suggested_roles: list[str]) -> str:
    in_experience = False
    candidates: list[str] = []
    for idx, line in enumerate(lines[:30]):
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^\s*(?:#{1,4}\s*)?(?:work\s+experience|professional\s+experience|experience|employment)\s*:?\s*$", stripped, re.IGNORECASE):
            in_experience = True
            continue
        if _PROJECT_HEADING_RE.match(stripped) or (idx > 8 and not in_experience and _SECTION_HEADING_RE.match(stripped)):
            if in_experience:
                break
            continue
        if idx >= 10 and not in_experience:
            continue

        for raw_seg in re.split(r"[|•·]", stripped):
            seg = raw_seg.strip()
            if not seg or _EMAIL_RE.search(seg) or _FULL_URL_RE.search(seg) or _DOMAIN_URL_RE.search(seg) or _PHONE_RE.search(seg):
                continue
            # Strip trailing company/date context like "Senior Engineer at Acme (2022 - Present)"
            seg = re.split(r"\s+(?:at|@|with)\s+|\s+[—–-]\s+|\s*\(", seg, maxsplit=1, flags=re.IGNORECASE)[0].strip(" ,:-")
            if not seg or len(seg) > 65 or len(seg.split()) > 6:
                continue
            if _JOB_TITLE_RE.fullmatch(seg):
                candidates.append(seg)
        if candidates and (idx < 8 or in_experience):
            return candidates[0]

    if suggested_roles:
        return suggested_roles[0]
    return ""


def _extract_best_projects(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if _PROJECT_HEADING_RE.match(line):
            start_idx = idx + 1
            break
    if start_idx is None:
        return []

    section_lines: list[str] = []
    for line in lines[start_idx:]:
        if _SECTION_HEADING_RE.match(line):
            break
        section_lines.append(line.rstrip())

    while section_lines and not section_lines[0].strip():
        section_lines.pop(0)
    while section_lines and not section_lines[-1].strip():
        section_lines.pop()
    if not section_lines:
        return []

    has_non_bullet_headers = any(
        line.strip() and not _BULLET_PREFIX_RE.match(line)
        for line in section_lines
    )

    blocks: list[list[str]] = []
    current: list[str] = []
    saw_blank = False
    saw_bullet_in_current = False

    for line in section_lines:
        stripped = line.strip()
        if not stripped:
            saw_blank = True
            continue

        is_bullet = bool(_BULLET_PREFIX_RE.match(line))
        has_header_cue = bool(
            "|" in stripped
            or " — " in stripped
            or " – " in stripped
            or stripped.startswith("#")
            or "github.com/" in stripped.lower()
            or _FULL_URL_RE.search(stripped)
            or re.search(r"\b(?:19|20)\d{2}\b|\b(?:Present|Current)\b", stripped, re.IGNORECASE)
        )
        is_wrapped_continuation = bool(
            current
            and not is_bullet
            and not saw_blank
            and (
                stripped[0].islower()
                or current[-1].rstrip().endswith(("-", ",", "(", "/"))
                or (saw_bullet_in_current and not has_header_cue)
            )
        )

        if is_wrapped_continuation:
            starts_new = False
        elif has_non_bullet_headers:
            starts_new = (not is_bullet) and bool(
                not current or saw_blank or saw_bullet_in_current or has_header_cue
            )
        else:
            starts_new = is_bullet or not current

        if starts_new and current:
            blocks.append(current)
            current = [stripped]
            saw_bullet_in_current = is_bullet
        else:
            current.append(stripped)
            if is_bullet:
                saw_bullet_in_current = True
        saw_blank = False

    if current:
        blocks.append(current)

    projects: list[dict[str, Any]] = []
    for block in blocks:
        if len(projects) >= 6:
            break
        block_text = "\n".join(block)
        block_urls: list[str] = []
        for m in list(_FULL_URL_RE.finditer(block_text)) + list(_DOMAIN_URL_RE.finditer(block_text)):
            raw_u = m.group(0)
            norm_u = _normalize_url(raw_u)
            if norm_u and raw_u not in block_urls:
                block_urls.append(raw_u)

        github_link = ""
        for raw_u in block_urls:
            norm_u = _normalize_url(raw_u)
            low_u = norm_u.lower()
            if "github.com/" in low_u:
                path_part = low_u.split("github.com/", 1)[1].strip("/")
                if path_part and (not github_link or ("/" in path_part and "/" not in github_link.lower().split("github.com/", 1)[1].strip("/"))):
                    github_link = norm_u

        # Requirement: auto-add projects ONLY if a GitHub link is present on that project.
        if not github_link:
            continue

        link = github_link

        first_line = _BULLET_PREFIX_RE.sub("", block[0]).strip()
        first_line = re.sub(r"^[#*`\s]+|[#*`\s]+$", "", first_line)
        for raw_u in block_urls:
            first_line = first_line.replace(raw_u, "").strip()
        first_line = re.sub(r"\(\s*\)|\[\s*\]", "", first_line).strip(" |-—–:,")

        title = first_line
        desc_parts: list[str] = []

        for sep in (": ", " — ", " – ", " | "):
            if sep in first_line:
                left, right = first_line.split(sep, 1)
                left_clean = left.strip(" *`")
                right_clean = right.strip(" *`|-—–")
                if left_clean and len(left_clean) <= 80:
                    title = left_clean
                    if right_clean and len(right_clean) > 20 and not re.fullmatch(r"[\d\s\-–—/Present]+", right_clean, re.IGNORECASE):
                        desc_parts.append(right_clean)
                    break

        title = re.sub(r"\s*\((?:19|20)\d{2}\s*[-–—]\s*(?:(?:19|20)\d{2}|Present|Current)\)\s*$", "", title, flags=re.IGNORECASE).strip()
        title = title.strip("*` ")
        if not title or len(title) > 120:
            continue

        for extra_line in block[1:]:
            cleaned_line = _BULLET_PREFIX_RE.sub("", extra_line).strip()
            for raw_u in block_urls:
                cleaned_line = cleaned_line.replace(raw_u, "").strip(" |-—–:,")
            if cleaned_line:
                desc_parts.append(cleaned_line)

        description = " ".join(desc_parts).strip()[:600]
        skills = extract_skills_from_text(block_text)
        projects.append({
            "title": title,
            "description": description,
            "skills": skills,
            "link": link,
        })

    return projects


def analyze_resume_text(text: str) -> dict[str, Any]:
    """
    Deeply inspect resume text and extract languages, frameworks, cloud tools,
    years of experience, inferred seniority, and recommended roles.
    """
    text_lower = text.lower()

    # Unified Technical Taxonomy Extraction
    categorized = extract_categorized_skills(text)
    all_skills = extract_skills_from_text(text)

    # 1. Match languages
    found_languages: list[str] = categorized.get("languages", [])

    # 2. Match frameworks
    framework_candidates = set(categorized.get("frontend", []))
    backend_frameworks = [
        s for s in categorized.get("backend", [])
        if s in ("FastAPI", "Django", "Flask", "Express.js", "NestJS", "Spring Boot",
                 "ASP.NET Core", "Ruby on Rails", "Phoenix", "Gin", "Fiber",
                 "PyTorch", "TensorFlow", "GraphQL", "REST API", "Spring Framework",
                 "Quarkus", "Micronaut")
    ]
    found_frameworks: list[str] = list(dict.fromkeys(list(framework_candidates) + backend_frameworks))

    # 3. Match infra & cloud
    found_infra: list[str] = categorized.get("cloud", [])

    # 4. Match databases & architecture & security
    backend_others = [s for s in categorized.get("backend", []) if s not in found_frameworks]
    found_systems: list[str] = list(dict.fromkeys(
        categorized.get("databases", []) + backend_others + categorized.get("testing_security", [])
    ))

    # Only explicit experience statements establish a duration. A bare date range
    # may describe education, and a resume without dates does not establish zero.
    years: int | None = None
    exp_matches = re.findall(
        r"(?<![\w.])(\d{1,2})\+?\s*(?:years?|yrs?)\s+"
        r"(?:of\s+)?(?:(?:professional|industry|relevant|total|work)\s+)?(?:experience|exp)\b",
        text_lower,
    )
    exp_matches += re.findall(
        r"\b(?:professional\s+|work\s+)?experience\s*:\s*(\d{1,2})\+?\s*(?:years?|yrs?)\b",
        text_lower,
    )
    if exp_matches:
        years = max(int(value) for value in exp_matches)

    # Seniority is a suggestion only when supported by a duration or a title.
    inferred_seniority = ""
    if (years is not None and years >= 8) or re.search(r"\b(?:staff|principal|lead|director)\b", text_lower):
        inferred_seniority = "lead"
    elif (years is not None and years >= 5) or re.search(r"\b(?:senior|sr\.)\b", text_lower):
        inferred_seniority = "senior"
    elif years is not None and years >= 2:
        inferred_seniority = "mid"
    elif years is not None or re.search(r"\b(?:junior|entry[- ]level)\b", text_lower):
        inferred_seniority = "entry"

    # 7. Infer Suggested Roles
    suggested_roles: list[str] = []
    has_frontend = any(s in all_skills for s in ["React", "Next.js", "Vue.js", "Angular", "JavaScript", "TypeScript", "Tailwind CSS"])
    has_backend = any(s in all_skills for s in ["Python", "Go", "Java", "Node.js", "FastAPI", "Django", "PostgreSQL", "Apache Kafka", "Kafka"])
    has_devops = any(s in all_skills for s in ["Kubernetes", "Docker", "Terraform", "AWS", "CI/CD", "Google Cloud", "Microsoft Azure"])
    has_ml = any(s in all_skills for s in ["PyTorch", "TensorFlow", "Scikit-Learn", "LLMs", "RAG"])

    if has_frontend and has_backend:
        suggested_roles.append("Full Stack Developer")
    if has_backend:
        suggested_roles.append("Backend Engineer")
    if has_frontend:
        suggested_roles.append("Frontend Engineer")
    if has_devops:
        suggested_roles.append("DevOps / Cloud Engineer")
    if has_ml:
        suggested_roles.append("Machine Learning Engineer")

    non_empty_lines = [line.strip() for line in text.splitlines() if line.strip()]
    first_name, last_name = _extract_name(non_empty_lines)
    urls = _extract_urls(text)
    extracted_profile = {
        "firstName": first_name,
        "lastName": last_name,
        "email": _extract_email(text),
        "phone": _extract_phone(text),
        "location": _extract_location(non_empty_lines),
        "currentTitle": _extract_current_title(non_empty_lines, suggested_roles),
        "linkedinUrl": urls["linkedinUrl"],
        "githubUrl": urls["githubUrl"],
        "portfolioUrl": urls["portfolioUrl"],
        "leetcodeUrl": urls["leetcodeUrl"],
        "codeforcesUrl": urls["codeforcesUrl"],
        "bestProjects": _extract_best_projects(text),
    }

    return {
        "allSkills": all_skills,
        "languages": found_languages,
        "frameworks": found_frameworks,
        "tools": found_infra + found_systems,
        "experienceYears": years,
        "inferredSeniority": inferred_seniority,
        "suggestedRoles": suggested_roles,
        "extractedProfile": extracted_profile,
    }


RESUME_AUTOFILL_SCALAR_FIELDS = (
    "firstName",
    "lastName",
    "email",
    "phone",
    "location",
    "currentTitle",
    "linkedinUrl",
    "githubUrl",
    "portfolioUrl",
    "leetcodeUrl",
    "codeforcesUrl",
)


def merge_extracted_profile_fields(
    current_profile: dict[str, Any],
    analysis: dict[str, Any],
) -> dict[str, Any]:
    """Return update dict filling blank scalar links/contact fields and empty bestProjects from resume analysis."""
    extracted = analysis.get("extractedProfile") or {}
    updates: dict[str, Any] = {}
    for field in RESUME_AUTOFILL_SCALAR_FIELDS:
        extracted_val = str(extracted.get(field) or "").strip()
        existing_val = str(current_profile.get(field) or "").strip()
        if not existing_val and extracted_val:
            updates[field] = extracted_val

    if not current_profile.get("bestProjects") and extracted.get("bestProjects"):
        updates["bestProjects"] = extracted["bestProjects"]

    return updates
