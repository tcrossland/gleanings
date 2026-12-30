"""Hiding credentials in text before it is stored.

Known forms only, so some will be missed. The archive holds everything as it was.
"""

import re

BREAK = r"(?:\s|\\[nr])"  # in text, or as a string in code spells it
# For a private key: the value of a header line, and what follows the key's first long line. The
# repeats that end in "+" never give back what they took. Without that, a few lines that look like
# headers could be divided up in so many ways that a match took for ever.
VALUE = r"(?:(?!-----BEGIN )[^\n\\])"
REST = rf"(?:{BREAK}++[\w+/=]++)*+"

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
    # Whole. Or cut short: any header lines, then a long line of the key and the rest. Or cut short
    # with its headers and the key all on one line.
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?s:(?!-----BEGIN ).)*?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----"
    rf"|(?:{BREAK}++[\w-]++:{VALUE}*+)*+{BREAK}*+[\w+/=]{{20,}}+{REST}"
    rf"|\s++[\w-]++:{VALUE}{{0,300}}?\s[\w+/=]{{20,}}+{REST})",
}

# A slash in text, or escaped, as some JSON has it. Each time JSON is put in a string of other JSON,
# the backslashes double and one is added: 1, 3, 7. The limit allows for three times, and keeps a
# match quick.
SLASH = r"\\{0,7}/"

# Credentials that can be told by what is around them, which is kept. Once one is found, all of it
# up to a space, a quote or a backslash is hidden, since a password can hold any other character.
CONTEXTS = {
    # Up to the last "@", as a password can hold one, but not past a slash, a double quote or a
    # backslash. A URL shouldn't have those in a password, and one that does can be missed. A port
    # before a quote isn't a password.
    "password in a URL": r"""(?P<url>://[^\s:/@]*:)(?!\d+["'\\])[^\s/"\\]+(?=@)""",
    "Authorization header": r"(?P<header>\b(?:bearer|basic)\s+)(?=[\w.~+/-]{16})[^\s\"'\\]+",
    # A name for a secret, then a long value with both a letter and a digit in it. To leave code
    # alone, its first 12 characters must be letters, digits or any of "_./+-", so a password with
    # others there is missed. In JSON within a shell command, the quotes are escaped. A backslash
    # before a slash doesn't end the value, as base64 often has slashes. Nothing may follow
    # "privateKey" in a name, since "privateKeyPath" and the like aren't secrets.
    "named value": r"(?P<name>(?:(?:passw(?:or)?d|secret|token|api[_-]?key|access[_-]?key)"
    r"""[\w-]{0,40}|privateKey)\\*["']?\s*[:=]\s*\\*["']?)"""
    rf"(?=(?:[A-Za-z_.+-]|{SLASH})*\d)(?=(?:[\d_.+-]|{SLASH})*[A-Za-z])"
    rf"(?=(?:[\w.+-]|{SLASH}){{12}})(?:[^\s\"'\\]|{SLASH})+",
}

BY_FORM = re.compile("|".join(FORMS.values()))
BY_CONTEXT = re.compile("|".join(CONTEXTS.values()), re.IGNORECASE)


def mask(text: str) -> str:
    return BY_CONTEXT.sub(
        lambda found: f"{found[found.lastgroup]}[masked]", BY_FORM.sub("[masked]", text)
    )
