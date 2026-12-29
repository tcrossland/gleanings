"""Hiding credentials in text before it is stored.

Known forms only, so some will be missed. The archive holds everything as it was.
"""

import re

BREAK = r"(?:\s|\\[nr])"  # in text, or as a string in code spells it

# Credentials that can be told by their form, as each provider publishes it.
FORMS = {
    "Anthropic, OpenAI": r"\bsk-(?=[\w-]{0,100}\d)[\w-]{20,}",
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
    # The repeats that end in "+" never give back what they took. Without that, a few lines that
    # look like headers could be divided up in so many ways that a match took for ever.
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?s:(?!-----BEGIN ).)*?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    rf"|(?:{BREAK}++[\w-]++:[^\n\\]*+)*+{BREAK}*+[\w+/=]{{20,}}+(?:{BREAK}++[\w+/=]++)*+)",
}

# Credentials that can be told by what is around them, which is kept. Once one is found, all of it
# up to a space, a quote or a backslash is hidden, since a password can hold any other character.
CONTEXTS = {
    # Up to the last "@" before a slash, as a password can hold one. A port before a quote isn't a
    # password. One with a slash in it, which a URL shouldn't have, is missed.
    "password in a URL": r"""(?P<url>://[^\s:/@]*:)(?!\d+["'\\])[^\s/]+(?=@)""",
    "Authorization header": r"(?P<header>\b(?:bearer|basic)\s+)(?=[\w.~+/-]{16})[^\s\"'\\]+",
    # A name for a secret, then a long value with both a letter and a digit in it. To leave code
    # alone, its first 12 characters must be letters, digits or any of "_./+-", so a password with
    # others there is missed. In JSON within a shell command, the quotes are escaped.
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
