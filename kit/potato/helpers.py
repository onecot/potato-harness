"""Small helpers predefined in run_python; their source is sent into the task container."""

import inspect


def number(text):
    """A Vietnamese (or English) amount or quantity as int or float; None without digits."""
    import re

    if text is None or isinstance(text, (int, float)) and not isinstance(text, bool):
        return text
    value = re.sub("[\u00a0\u2009\u202f]", " ", str(text)).strip()
    found = list(re.finditer(r"\d{1,3}(?: \d{3}(?!\d))+(?:[.,]\d+)?|\d+(?:[.,]\d+)*", value))
    if not found:
        return None
    if len(found) > 1 or re.search(r"\d\s*(?:k|tr|triệu|nghìn|ngàn|tỷ|tỉ)\b", value, re.I):
        raise ValueError(f"number() cannot read one plain number from {text!r}")
    token = found[0].group().replace(" ", "")
    before = value[: found[0].start()]
    negative = bool(re.fullmatch(r"[^\w]*[-−–]\s*(?:[₫đ$]\s*)?", before)) or (
        value.startswith("(") and value.endswith(")")
    )
    groups = re.split(r"[.,]", token)
    marks = re.findall(r"[.,]", token)
    decimal = ""
    if marks:
        # Two kinds of separator: the last one is the decimal mark.
        mixed = len(set(marks)) == 2 and marks.count(marks[-1]) == 1
        thousands = groups[:-1] if mixed else groups
        grouped = (
            len(thousands[0]) <= 3
            and (mixed or thousands[0] != "0")
            and all(len(group) == 3 for group in thousands[1:])
            and len(set(marks[:-1] if mixed else marks)) <= 1
        )
        if mixed and grouped:
            decimal = groups.pop()
        elif not grouped:
            if len(marks) > 1:
                raise ValueError(f"number() cannot read one plain number from {text!r}")
            decimal = groups.pop()
    whole = "".join(groups)
    result = float(f"{whole}.{decimal}") if decimal else int(whole)
    return -result if negative else result


# Solutions forget these imports again and again, and every forgotten one costs a call.
IMPORTS = """import csv, itertools, json, math, os, re, unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
"""
HELPERS_SETUP = f"{IMPORTS}\n\n{inspect.getsource(number)}"
