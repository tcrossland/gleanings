"""Hiding credentials in text before it is stored.

Known forms only, so some will be missed. The archive holds everything as it was.
"""

import re

BREAK = r"(?:\s|\\[nr])"  # in text, or as a string in code spells it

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
    "JSON Web Token": r"(?<![\w-])eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]*",
    # Whole, or cut short: then any header lines, and a long line of the key with what follows it.
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?s:.*?)-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    rf"|(?:{BREAK}+[\w-]+:[^\n\\]*)*{BREAK}*[\w+/=]{{20,}}(?:{BREAK}+[\w+/=]+)*)",
}

# Credentials that can be told by what is around them, which is kept. Whatever follows one without
# a space or a quote is hidden with it, since a password can hold any other character.
CONTEXTS = {
    "password in a URL": r"(?P<url>://[^\s:/@]*:)[^\s/@]+(?=@)",
    "Authorization header": r"(?P<header>\b(?:bearer|basic)\s+)(?=[\w.~+/-]{16})[^\s\"'\\]+",
    # A name for a secret, then a long value with both a letter and a digit in it. In JSON within a
    # shell command, the quotes around them are escaped.
    "named value": r"(?P<name>(?:passw(?:or)?d|secret|token|api[_-]?key|access[_-]?key)[\w-]{0,40}"
    r"""\\*["']?\s*[:=]\s*\\*["']?)"""
    r"(?=[A-Za-z_./+-]*\d)(?=[\d_./+-]*[A-Za-z])(?=[\w./+-]{12})[^\s\"'\\]+",
}

BY_FORM = re.compile("|".join(FORMS.values()))
BY_CONTEXT = re.compile("|".join(CONTEXTS.values()), re.IGNORECASE)


def mask(text: str) -> str:
    return BY_CONTEXT.sub(
        lambda found: f"{found[found.lastgroup]}[masked]", BY_FORM.sub("[masked]", text)
    )
