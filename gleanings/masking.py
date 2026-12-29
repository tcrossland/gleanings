"""Hiding credentials in text before it is stored.

Known forms only, so some will be missed. The archive holds everything as it was.
"""

import re

# Credentials that can be told by their form, as each provider publishes it.
FORMS = {
    "Anthropic, OpenAI": r"\bsk-(?=[\w-]*\d)[\w-]{20,}",
    "AWS": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "DigitalOcean": r"\bdo[opr]_v1_[a-f0-9]{64}",
    "GitHub": r"\b(?:gh[opsur]_|github_pat_)[\w.-]{20,}",
    "GitLab": r"\bgl(?:agent|cbt|dt|ffct|ft|imt|oas|pat|ptt|rt|rtr|soat|wt)-[\w.-]{20,}",
    "Google": r"\b(?:AIza[\w-]{35}|ya29\.[\w.-]{20,}|GOCSPX-[\w-]{20,})",
    "Hugging Face": r"\bhf_\w{30,}",
    "npm": r"\bnpm_\w{36}",
    "PyPI": r"\bpypi-[\w-]{50,}",
    "SendGrid": r"\bSG\.[\w-]{16,}\.[\w-]{16,}",
    "Slack": r"\b(?:xox[a-z]-[\w.-]{10,}|xapp-[\w-]{10,}|hooks\.slack\.com/services/[\w/]{20,})",
    "Stripe": r"\b(?:[rs]k_(?:live|test)_\w{16,}|whsec_[\w+/=]{16,})",
    "JSON Web Token": r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]*",
    # Whole, or cut short.
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"(?:(?s:.*?)-----END [A-Z ]*PRIVATE KEY-----|[\w+/=\s\\]*)",
}

# Credentials that can be told by what comes before them, which is kept.
CONTEXTS = {
    "password in a URL": r"://[^\s:/@]*:(?=[^\s/@]+@)",
    "Authorization header": r"\b(?:bearer|basic)\s+(?=[\w.~+/-]{16})",
    # A name for a secret, then a long value with both a letter and a digit in it.
    "named value": r"(?:passw(?:or)?d|secret|token|api[_-]?key|access[_-]?key)[\w-]*"
    r"""["']?\s*[:=]\s*["']?"""
    r"(?=[A-Za-z_./+-]*\d)(?=[\d_./+-]*[A-Za-z])(?=[\w./+-]{12})",
}

BY_FORM = re.compile("|".join(FORMS.values()))
BY_CONTEXT = re.compile(
    rf"""(?P<before>{"|".join(CONTEXTS.values())})[^\s"'@,;&]+""", re.IGNORECASE
)


def mask(text: str) -> str:
    return BY_CONTEXT.sub(r"\g<before>[masked]", BY_FORM.sub("[masked]", text))
