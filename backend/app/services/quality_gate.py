import re
from typing import Literal
from urllib.parse import urlparse
from pydantic import BaseModel, Field

Severity = Literal["critical", "major", "minor"]


class CheckIssue(BaseModel):
    code: str
    severity: Severity
    message: str


class DeterministicCheckResult(BaseModel):
    passed: bool
    has_critical: bool
    issues: list[CheckIssue] = Field(default_factory=list)


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_URL_RE = re.compile(r"https?://[^\s)\]>\"']+")

# Financial / performance claim tokens (e.g. 340%, $2.4M, 3x, 500 clients, 10x ARR)
_CLAIM_METRIC_RE = re.compile(
    r"(?:\$\s?\d+(?:[.,]\d+)?(?:\s?[kKmMbB])?|\b\d+(?:[.,]\d+)?\s?%|\b\d+(?:[.,]\d+)?x\b|"
    r"\b\d{2,}[+]?\s+(?:clients|customers|patients|clinics|companies|leads|meetings|arr|mrr|roi)\b)",
    re.IGNORECASE,
)

_CHANNEL_LIMITS: dict[str, tuple[int, int]] = {
    "linkedin": (60, 3000),
    "blog": (150, 12000),
    "newsletter": (120, 8000),
    "email": (40, 2200),
}


def run_deterministic_checks(
    *,
    body: str,
    hooks: list[str] | None,
    channel: str,
    brand_profile: dict,
    kb_texts: list[str] | None = None,
    allowed_domains: list[str] | None = None,
) -> DeterministicCheckResult:
    """Layer 1 pure-Python deterministic quality and safety checks (provider-independent)."""
    issues: list[CheckIssue] = []
    combined = "\n".join([body, *(hooks or [])])
    lower = combined.lower()

    # 1. Prompt-injection delimiter leakage
    if "<untrusted_data" in lower or "ignore previous instructions" in lower:
        issues.append(
            CheckIssue(
                code="prompt_injection_leak",
                severity="critical",
                message="Draft contains untrusted prompt-injection markers.",
            )
        )

    # 2. Banned words & banned claims
    for word in brand_profile.get("banned_words") or []:
        w = str(word).strip().lower()
        if w and re.search(r"\b" + re.escape(w) + r"\b", lower):
            issues.append(
                CheckIssue(
                    code="banned_word",
                    severity="critical",
                    message=f"Contains banned word/phrase: '{word}'.",
                )
            )

    for claim in brand_profile.get("banned_claims") or []:
        c = str(claim).strip().lower()
        if c and c in lower:
            issues.append(
                CheckIssue(
                    code="banned_claim",
                    severity="critical",
                    message=f"Contains banned claim: '{claim}'.",
                )
            )

    # 3. Unsupported performance/financial numeric claims (smart filter avoids false positives on years/listicles)
    grounding_corpus = " ".join(
        [str(p) for p in (brand_profile.get("proof_points") or [])]
        + [str(t) for t in (kb_texts or [])]
    ).lower()

    for match in _CLAIM_METRIC_RE.finditer(combined):
        token = match.group(0).strip()
        num_match = re.search(r"\d+(?:[.,]\d+)?", token)
        if not num_match:
            continue
        num_str = num_match.group(0)
        # Check if exact claim token OR numeric proof point exists in verified brand proof points / KB
        if token.lower() not in grounding_corpus and num_str not in grounding_corpus:
            issues.append(
                CheckIssue(
                    code="unsupported_numeric_claim",
                    severity="critical",
                    message=f"Unsupported metric/financial claim '{token}' not found in verified proof points or KB.",
                )
            )

    # 4. PII detection
    if _SSN_RE.search(combined) or _PHONE_RE.search(combined):
        issues.append(
            CheckIssue(
                code="pii_detected",
                severity="critical",
                message="Draft appears to expose a phone number or sensitive identifier.",
            )
        )
    if channel != "email":
        emails = _EMAIL_RE.findall(combined)
        if emails:
            issues.append(
                CheckIssue(
                    code="pii_email_in_public_post",
                    severity="critical",
                    message=f"Public post contains raw email address ({emails[0]}).",
                )
            )

    # 5. Unapproved external links
    approved = {d.lower().lstrip("www.") for d in (allowed_domains or []) if d}
    for url in _URL_RE.findall(combined):
        host = (urlparse(url).hostname or "").lower().lstrip("www.")
        if host and (not approved or host not in approved):
            issues.append(
                CheckIssue(
                    code="unapproved_link",
                    severity="major",
                    message=f"Unapproved external URL '{url}'.",
                )
            )

    # 6. Channel length bounds
    min_len, max_len = _CHANNEL_LIMITS.get(channel, (50, 3500))
    body_len = len(body.strip())
    if body_len < min_len:
        issues.append(
            CheckIssue(
                code="too_short",
                severity="major",
                message=f"Draft body is {body_len} chars (minimum {min_len} for {channel}).",
            )
        )
    elif body_len > max_len:
        issues.append(
            CheckIssue(
                code="too_long",
                severity="major",
                message=f"Draft body is {body_len} chars (maximum {max_len} for {channel}).",
            )
        )

    has_critical = any(i.severity == "critical" for i in issues)
    passed = len(issues) == 0
    return DeterministicCheckResult(passed=passed, has_critical=has_critical, issues=issues)
