"""
HireMe Job Categorizer Module
==============================
Categorizes jobs post-ingestion into a small set of standardized categories:
- 'tech'
- 'hr'
- 'sales'
- 'marketing'
- 'finance'
- 'operations'

Uses title and description signals with weighted scoring and boundary matching.
"""
from __future__ import annotations

import re
from typing import Final

CATEGORIES: Final[tuple[str, ...]] = (
    "tech",
    "hr",
    "sales",
    "marketing",
    "finance",
    "operations",
    "design",
    "legal",
    "healthcare",
    "other",
)

# High-priority multi-word phrases or role titles for exact matching in title
TITLE_PATTERNS: dict[str, list[str]] = {
    "tech": [
        r"software engineer",
        r"software developer",
        r"software architect",
        r"frontend",
        r"front-end",
        r"backend",
        r"back-end",
        r"fullstack",
        r"full stack",
        r"full-stack",
        r"web developer",
        r"mobile developer",
        r"mobile engineer",
        r"ios developer",
        r"ios engineer",
        r"android developer",
        r"android engineer",
        r"devops",
        r"site reliability",
        r"\bsre\b",
        r"platform engineer",
        r"infrastructure engineer",
        r"systems engineer",
        r"systems administrator",
        r"\bsysadmin\b",
        r"cloud architect",
        r"cloud engineer",
        r"network engineer",
        r"solutions architect",
        r"data scientist",
        r"data science",
        r"data engineer",
        r"data analytics",
        r"data analyst",
        r"analytics engineer",
        r"machine learning",
        r"\bml engineer\b",
        r"\bai engineer\b",
        r"artificial intelligence",
        r"deep learning",
        r"computer vision",
        r"nlp engineer",
        r"research scientist",
        r"applied scientist",
        r"qa engineer",
        r"quality assurance",
        r"\bsdet\b",
        r"test engineer",
        r"automation engineer",
        r"cybersecurity",
        r"security engineer",
        r"security analyst",
        r"threat intelligence",
        r"soc analyst",
        r"infosec",
        r"information security",
        r"application security",
        r"database administrator",
        r"\bdba\b",
        r"database engineer",
        r"embedded software",
        r"embedded systems",
        r"firmware",
        r"hardware engineer",
        r"asic engineer",
        r"\bfpga\b",
        r"product manager",
        r"technical program manager",
        r"\btpm\b",
        r"engineering manager",
        r"vp of engineering",
        r"director of engineering",
        r"chief technology officer",
        r"\bcto\b",
        r"scrum master",
        r"agile coach",
        r"tech lead",
        r"technical lead",
    ],
    "hr": [
        r"human resources",
        r"\bhr\b",
        r"people operations",
        r"people ops",
        r"talent acquisition",
        r"talent partner",
        r"talent specialist",
        r"technical recruiter",
        r"recruiter",
        r"recruiting",
        r"recruitment",
        r"sourcer",
        r"headhunter",
        r"\bhrbp\b",
        r"hr business partner",
        r"people business partner",
        r"people partner",
        r"employee relations",
        r"total rewards",
        r"compensation and benefits",
        r"comp & benefits",
        r"benefits manager",
        r"benefits specialist",
        r"payroll specialist",
        r"payroll coordinator",
        r"people experience",
        r"culture manager",
        r"diversity and inclusion",
        r"\bdei\b",
        r"learning and development",
        r"\bl&d\b",
        r"hr generalist",
        r"hr coordinator",
        r"hr manager",
        r"hr director",
        r"vp of people",
        r"chief people officer",
        r"head of people",
    ],
    "sales": [
        r"account executive",
        r"\bae\b",
        r"sales representative",
        r"sales rep",
        r"sales development representative",
        r"\bsdr\b",
        r"business development representative",
        r"\bbdr\b",
        r"commercial sales",
        r"enterprise sales",
        r"inside sales",
        r"outside sales",
        r"field sales",
        r"territory sales",
        r"regional sales",
        r"sales manager",
        r"sales director",
        r"vp of sales",
        r"chief revenue officer",
        r"\bcro\b",
        r"head of sales",
        r"client executive",
        r"key account manager",
        r"account manager",
        r"business development manager",
        r"\bbdm\b",
        r"partnerships manager",
        r"solutions consultant",
        r"pre-sales",
        r"presales",
        r"sales engineer",
        r"sales operations",
        r"sales enablement",
        r"revenue operations",
        r"revops",
    ],
    "marketing": [
        r"marketing manager",
        r"marketing director",
        r"vp of marketing",
        r"chief marketing officer",
        r"\bcmo\b",
        r"head of marketing",
        r"digital marketing",
        r"content marketing",
        r"product marketing",
        r"\bpmm\b",
        r"brand marketing",
        r"brand manager",
        r"brand strategist",
        r"growth marketing",
        r"growth hacker",
        r"growth manager",
        r"performance marketing",
        r"demand generation",
        r"demand gen",
        r"paid media",
        r"paid search",
        r"paid social",
        r"\bseo\b",
        r"\bsem\b",
        r"search engine optimization",
        r"content writer",
        r"copywriter",
        r"content strategist",
        r"creative director",
        r"art director",
        r"social media manager",
        r"social media specialist",
        r"social media coordinator",
        r"community manager",
        r"influencer marketing",
        r"public relations",
        r"\bpr manager\b",
        r"communications manager",
        r"corporate communications",
        r"email marketing",
        r"lifecycle marketing",
        r"events marketing",
        r"marketing operations",
    ],
    "finance": [
        r"finance manager",
        r"financial analyst",
        r"finance director",
        r"vp of finance",
        r"chief financial officer",
        r"\bcfo\b",
        r"head of finance",
        r"\bfp&a\b",
        r"financial planning",
        r"accountant",
        r"accounting manager",
        r"senior accountant",
        r"staff accountant",
        r"tax accountant",
        r"cost accountant",
        r"auditor",
        r"internal audit",
        r"audit senior",
        r"audit manager",
        r"controller",
        r"comptroller",
        r"assistant controller",
        r"treasury analyst",
        r"treasury manager",
        r"tax analyst",
        r"tax manager",
        r"bookkeeper",
        r"bookkeeping",
        r"accounts payable",
        r"accounts receivable",
        r"\bap specialist\b",
        r"\bar specialist\b",
        r"billing specialist",
        r"credit analyst",
        r"investment analyst",
        r"portfolio manager",
        r"underwriter",
        r"actuary",
        r"actuarial",
        r"wealth manager",
        r"equity research",
    ],
    "operations": [
        r"operations manager",
        r"operations coordinator",
        r"operations director",
        r"chief operating officer",
        r"\bcoo\b",
        r"vp of operations",
        r"head of operations",
        r"business operations",
        r"bizops",
        r"supply chain",
        r"logistics",
        r"logistics manager",
        r"logistics coordinator",
        r"procurement",
        r"procurement specialist",
        r"purchasing manager",
        r"inventory manager",
        r"warehouse manager",
        r"warehouse supervisor",
        r"fulfillment manager",
        r"distribution manager",
        r"facilities manager",
        r"workplace manager",
        r"office manager",
        r"office administrator",
        r"executive assistant",
        r"administrative assistant",
        r"admin assistant",
        r"customer service",
        r"customer support",
        r"client support",
        r"support specialist",
        r"help desk",
        r"customer success manager",
        r"\bcsm\b",
        r"client success",
    ],
    "design": [
        r"product designer", r"ux designer", r"ui designer", r"ux researcher",
        r"user researcher", r"visual designer", r"graphic designer", r"brand designer",
        r"interaction designer", r"service designer", r"design systems designer",
        r"design director", r"head of design", r"creative designer",
    ],
    "legal": [
        r"legal counsel", r"general counsel", r"corporate counsel", r"employment counsel",
        r"paralegal", r"legal assistant", r"legal operations", r"compliance counsel",
        r"attorney", r"solicitor", r"litigation associate", r"contract specialist",
    ],
    "healthcare": [
        r"registered nurse", r"nurse practitioner", r"clinical nurse", r"staff nurse",
        r"physician assistant", r"physician", r"medical doctor", r"pharmacist",
        r"physical therapist", r"occupational therapist", r"clinical coordinator",
        r"medical assistant", r"radiologic technologist", r"clinical research coordinator",
    ],
}

# Single title word tokens (checked on title word boundaries, weight 5)
TITLE_WORDS: dict[str, list[str]] = {
    "tech": ["developer", "engineer", "programmer", "architect", "coder", "devops", "software", "sysadmin", "firmware"],
    "hr": ["recruiter", "recruiting", "staffing", "sourcer", "headhunter"],
    "sales": ["sales", "seller"],
    "marketing": ["marketing", "marketer", "copywriter", "branding"],
    "finance": ["finance", "financial", "accountant", "accounting", "auditor", "controller", "comptroller", "bookkeeper", "treasury"],
    "operations": ["operations", "logistics", "procurement", "warehouse", "fulfillment", "facilities", "receptionist", "custodian"],
    "design": ["designer", "design", "illustrator", "animator"],
    "legal": ["attorney", "lawyer", "paralegal", "solicitor"],
    "healthcare": ["nurse", "physician", "pharmacist", "therapist", "clinician"],
}

# General description / keyword signals (weight 1 each, capped at 5 occurrences per term)
DESCRIPTION_KEYWORDS: dict[str, list[str]] = {
    "tech": [
        r"software", r"coding", r"programming", r"python", r"javascript", r"typescript", r"java\b",
        r"c\+\+", r"golang", r"rust\b", r"react", r"node\.js", r"aws\b", r"azure", r"docker", r"kubernetes",
        r"git\b", r"ci/cd", r"api\b", r"database", r"sql\b", r"linux", r"algorithms", r"debugging",
        r"machine learning", r"deep learning", r"data science", r"neural network",
        r"security", r"network", r"malware", r"vulnerability",
    ],
    "hr": [
        r"talent acquisition", r"onboarding", r"offboarding", r"applicant tracking", r"ats\b",
        r"recruiting", r"interviews", r"employee relations", r"total rewards", r"compensation",
        r"benefits administration", r"employee engagement", r"performance reviews", r"hris\b",
        r"workplace culture", r"labor laws",
    ],
    "sales": [
        r"quota", r"prospecting", r"cold call", r"sales pipeline", r"closing deals", r"inbound leads",
        r"outbound leads", r"salesforce", r"crm\b", r"annual contract value", r"client acquisition",
        r"lead qualification", r"revenue targets", r"sales cycle", r"pitching", r"cross-sell", r"upsell",
    ],
    "marketing": [
        r"campaign", r"campaigns", r"brand awareness", r"social media", r"seo\b", r"sem\b",
        r"content strategy", r"copywriting", r"press release", r"conversion rate", r"click-through",
        r"ctr\b", r"cac\b", r"google analytics", r"email newsletter", r"market research",
        r"audience segmentation", r"paid media",
    ],
    "finance": [
        r"general ledger", r"gaap\b", r"ifrs\b", r"balance sheet", r"income statement", r"cash flow",
        r"financial reporting", r"p&l\b", r"profit and loss", r"budgeting", r"financial modeling",
        r"reconciliation", r"statutory reporting", r"tax return", r"tax compliance", r"sox\b",
        r"accounts payable", r"accounts receivable", r"ebitda",
    ],
    "operations": [
        r"supply chain", r"logistics", r"inventory", r"warehouse", r"fulfillment", r"procurement",
        r"vendor management", r"facilities", r"operational efficiency", r"process improvement",
        r"standard operating procedures", r"sop\b", r"ticketing", r"customer support", r"customer inquiries",
        r"sla\b", r"day-to-day operations",
    ],
    "design": [r"figma", r"user experience", r"user research", r"prototyping", r"design system", r"visual design"],
    "legal": [r"contract review", r"legal research", r"litigation", r"regulatory compliance", r"legal advice"],
    "healthcare": [r"patient care", r"clinical care", r"electronic health record", r"medical records", r"nursing"],
}


def categorize_job(title: str, description: str = "") -> str:
    """
    Categorizes a job posting into one of CATEGORIES.

    Parameters
    ----------
    title : str
        Job title string (e.g. "Senior Software Engineer", "Talent Partner").
    description : str, optional
        Job description or raw requirements string.

    Returns
    -------
    str
        One of CATEGORIES.
    """
    clean_title = (title or "").lower().strip()
    clean_desc = (description or "").lower().strip()

    if not clean_title and not clean_desc:
        return "other"

    scores: dict[str, float] = {cat: 0.0 for cat in CATEGORIES}

    # 1. Multi-word title patterns (Highest confidence: +10 pts)
    for cat, patterns in TITLE_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, clean_title):
                scores[cat] += 10.0

    # 2. Single-word title tokens (+5 pts)
    for cat, words in TITLE_WORDS.items():
        for word in words:
            if re.search(rf"\b{re.escape(word)}\b", clean_title):
                scores[cat] += 5.0

    # 3. Description keyword occurrences (+1 pt each, max 5 per pattern)
    for cat, patterns in DESCRIPTION_KEYWORDS.items():
        for pat in patterns:
            matches = len(re.findall(pat, clean_desc))
            if matches > 0:
                scores[cat] += min(matches, 5) * 1.0

    # Determine highest score
    best_cat = "other"
    best_score = 0.0

    for cat in CATEGORIES:
        score = scores[cat]
        if score > best_score:
            best_score = score
            best_cat = cat

    return best_cat


_SPONSORSHIP_NEGATIVE = re.compile(
    r"(?:\b(?:do|does|will|can)\s+not\s+sponsor\b|\b(?:no|without|unable to|not able to)\s+(?:visa\s+|work\s+)?sponsorship\b|"
    r"\b(?:visa|work authorization)\s+sponsorship\s+(?:is\s+)?not\s+(?:available|provided|offered)\b|"
    r"\bnot\s+(?:offer|provide)\s+(?:visa\s+|work\s+)?sponsorship\b)",
    re.I,
)
_SPONSORSHIP_POSITIVE = re.compile(
    r"(?:\b(?:visa|work authorization|h-?1b)\s+sponsorship\s+(?:is\s+)?(?:available|provided|offered)\b|"
    r"\b(?:offer|provide)\s+(?:visa\s+|work\s+)?sponsorship\b|"
    r"\b(?:will|can)\s+sponsor\s+(?:work\s+)?visas?\b|"
    r"\bsponsorship\s+(?:is\s+)?available\s+for\s+(?:this|the)\s+(?:role|position)\b)",
    re.I,
)


def classify_visa_sponsorship(description: str | None) -> tuple[str, str]:
    """Return an evidence-backed status: offered, not_offered, or unknown.

    Generic work-authorization requirements and historical company policy do not
    establish whether this particular opening offers sponsorship.
    """
    text = re.sub(r"<[^>]+>", " ", description or "")
    text = re.sub(r"\s+", " ", text).strip()
    negative = _SPONSORSHIP_NEGATIVE.search(text)
    positive = _SPONSORSHIP_POSITIVE.search(text)
    if bool(negative) == bool(positive):
        return "unknown", ""
    match = positive or negative
    assert match is not None
    start = max(0, match.start() - 80)
    end = min(len(text), match.end() + 120)
    excerpt = text[start:end].strip()[:240]
    return ("offered" if positive else "not_offered"), excerpt
