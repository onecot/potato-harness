"""Find data literals typed by hand into run_python code. Host side, no execution."""

import ast
import re

TYPED_LIMIT = 6
_PATHS = (
    r"[a-z]+://\S+",
    r"(?<![\w}])/[^\s'\"]*",  # Absolute paths. A date has a digit before its slash.
    r"[^\s'\",]*[A-Za-z_][^\s'\",]*/[^\s'\",]*",
    r"[^\s'\",]+\.(?:csv|docx|json|md|pdf|png|jpg|py|txt|xlsx|xml|html)\b",
)
_LITERALS = re.compile(
    r"(?<![\w-])(?:"
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{4}"
    r"|(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*[-–]\s*(?:[01]?\d|2[0-3]):[0-5]\d)?"
    r"|[A-Z]{2,5}(?:-\d{3,}|\d{4,})"
    r"|\d{1,3}(?:\.\d{3})+|\d{1,3}(?:,\d{3})+"
    r"|\d{5,}"
    r")(?!\w)"
)


def typed_literals(code: str, instruction: str) -> list[str]:
    """Distinct dates, times, record IDs and long numbers inside the code's constants."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return []
    found: dict[str, None] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        value = node.value
        if type(value) in (int, float):
            if 10_000 <= abs(value) < 1e18:
                found[str(int(value) if value == int(value) else value)] = None
        elif isinstance(value, str):
            for pattern in _PATHS:
                value = re.sub(pattern, " ", value)
            for literal in _LITERALS.findall(value):
                if literal[0].isdigit() and re.fullmatch(r"[\d.,]+", literal):
                    if sum(char.isdigit() for char in literal) < 5:
                        continue
                found[literal] = None
    return [
        literal
        for literal in found
        if not re.search(rf"(?<!\w){re.escape(literal)}(?!\w)", instruction)
    ]


def typed_hint(code: str, instruction: str, texts_path: str = "") -> str:
    literals = typed_literals(code, instruction)
    if len(literals) < TYPED_LIMIT:
        return ""
    return (
        f"This code contains {len(literals)} dates, times, IDs or amounts typed by hand "
        f"({', '.join(literals[:5])}...). Typed facts have caused wrong results. Build them in "
        "code from the source file, page or document text, or compare every typed value with its "
        "source in code before using the result."
        + (
            f" {texts_path} has the text of every document that was read, also of scans (JSON, path -> text)."
            if texts_path
            else ""
        )
    )
