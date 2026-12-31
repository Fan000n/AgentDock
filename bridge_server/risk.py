import re

_HIGH_PATTERNS = (
    r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f\b",
    r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*r\b",
    r"\bsudo\b",
    r"\bgit\s+push\s+.*(--force|-f)\b",
    r"\bdrop\s+table\b",
    r"\bdrop\s+database\b",
    r"\btruncate\s+table\b",
    r"\bformat\s+[a-zA-Z]:",
    r"\bdel\s+/[a-zA-Z]*[sq]\b",
    r"\bremove-item\b.*-recurse",
    r"\bcurl\b.*\|\s*(sh|bash|zsh)\b",
    r"\bwget\b.*\|\s*(sh|bash|zsh)\b",
    r"\b(irm|iwr)\b.*\|\s*iex\b",
    r"\breg\s+(add|delete)\b",
)

_MEDIUM_PATTERNS = (
    r"\b(npm|pnpm|yarn)\s+(install|add|uninstall|remove)\b",
    r"\bpip3?\s+(install|uninstall)\b",
    r"\bflutter\s+pub\s+(add|remove|upgrade)\b",
    r"\bgit\s+(commit|push|reset|rebase|merge|clean)\b",
    r"\b(rm|del|rmdir|rd|erase|mv|move)\b",
    r"\b(npm|pnpm|yarn)\s+run\s+build\b",
    r"\bflutter\s+build\b",
    r"\bdocker\s+(rm|rmi|stop|kill|compose\s+down)\b",
)


def classify_risk(command: str) -> str:
    """Return 'high', 'medium', or 'low' for a shell command."""
    normalized = (command or "").strip().lower()
    if not normalized:
        return "low"

    for pattern in _HIGH_PATTERNS:
        if re.search(pattern, normalized, re.IGNORECASE):
            return "high"

    for pattern in _MEDIUM_PATTERNS:
        if re.search(pattern, normalized, re.IGNORECASE):
            return "medium"

    return "low"