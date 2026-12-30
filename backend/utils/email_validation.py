"""
Email Normalization and Disposable Domain Validation Utilities
Provides server-side email format validation, normalization, and detection
of disposable/temporary email providers using the maintained
disposable-email-domains dataset plus supplemental domains.
"""

import logging
import re
from typing import Optional, Tuple

try:
    from disposable_email_domains import blocklist as _MAINTAINED_BLOCKLIST
except ImportError:  # pragma: no cover
    _MAINTAINED_BLOCKLIST = frozenset()

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

# Supplemental disposable/temporary domains not yet present in the PyPI snapshot
SUPPLEMENTAL_DISPOSABLE_DOMAINS = frozenset({
    "meetincome.com",
    "tempmail.com",
    "temp-mail.com",
    "temp-mail.org",
    "guerrillamail.com",
    "guerrillamail.net",
    "guerrillamail.org",
    "yopmail.com",
    "yopmail.fr",
    "yopmail.net",
    "mailinator.com",
    "10minutemail.com",
    "10minutemail.net",
    "trashmail.com",
    "trashmail.net",
    "sharklasers.com",
    "throwawaymail.com",
    "getnada.com",
    "dispostable.com",
    "fakeinbox.com",
    "maildrop.cc",
    "mintemail.com",
    "mytemp.email",
    "mohmal.com",
    "emailondeck.com",
    "crazymailing.com",
    "tempmailo.com",
    "burnermail.io",
    "inboxkitten.com",
    "harakirimail.com",
    "mailnesia.com",
    "spambog.com",
    "tempail.com",
    "wegwerfmail.de",
})

DISPOSABLE_DOMAINS = frozenset(_MAINTAINED_BLOCKLIST) | SUPPLEMENTAL_DISPOSABLE_DOMAINS


def normalize_email(raw_email: Optional[str]) -> str:
    """Trim whitespace and normalize email casing."""
    if raw_email is None:
        return ""
    return str(raw_email).strip().lower()


def is_valid_email_format(email: str) -> bool:
    """Validate normalized email syntax and structural boundaries."""
    if not email or len(email) > 254 or ".." in email:
        return False
    if not EMAIL_REGEX.match(email):
        return False
    local_part, domain = email.rsplit("@", 1)
    if not local_part or len(local_part) > 64:
        return False
    if local_part.startswith(".") or local_part.endswith("."):
        return False
    if domain.startswith(".") or domain.endswith(".") or domain.startswith("-") or domain.endswith("-"):
        return False
    return True


def is_disposable_email_domain(domain: str) -> bool:
    """
    Check whether a domain (or any parent domain) belongs to the
    disposable email blocklist.
    """
    clean_domain = str(domain or "").strip().lower().rstrip(".")
    if not clean_domain or "." not in clean_domain:
        return False

    parts = clean_domain.split(".")
    for idx in range(len(parts) - 1):
        candidate = ".".join(parts[idx:])
        if candidate in DISPOSABLE_DOMAINS:
            return True
    return False


def validate_email_address(
    raw_email: Optional[str],
    context: str = "account",
    client_ip: Optional[str] = None,
) -> Tuple[bool, str, Optional[str], bool]:
    """
    Normalize and validate an email address, rejecting invalid formats and
    disposable email domains.

    Returns:
        (is_valid, normalized_email, error_message, is_disposable)
    """
    normalized = normalize_email(raw_email)
    if not normalized:
        return False, "", "Email address is required.", False

    if not is_valid_email_format(normalized):
        return False, normalized, "Please provide a valid email address.", False

    domain = normalized.rsplit("@", 1)[1]
    if is_disposable_email_domain(domain):
        logger.warning(
            "Blocked disposable email domain '%s' during %s (ip=%s)",
            domain,
            context,
            client_ip or "unknown",
        )
        return (
            False,
            normalized,
            "Disposable or temporary email addresses are not permitted. Please use a valid personal, academic, or corporate email address.",
            True,
        )

    return True, normalized, None, False
