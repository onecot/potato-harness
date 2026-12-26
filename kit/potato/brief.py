"""Working rules for the task, written once by V Pro before the first turn."""

import re

from .model_calls import create_patiently
from .verify import rule_documents

BRIEF_MODEL = "v-pro"
BRIEF_MAX_TOKENS = 12288
BRIEF_TIMEOUT = 90  # 20 to 50 seconds are usual.
BRIEF_INPUT_CHARS = 60_000
BRIEF_CHARS = 8000
MIN_RULE_CHARS = 300

BRIEF_PROMPT = """You prepare a task for another agent. It writes code fast but applies written rules carelessly. You get the task, the text of its documents and a first look at the data. Write the exact working rules for this task. Do not solve it, do not decide single records, and do not invent data.

The agent must never select the records of the requested period, person or group first and then add up what hangs on them: that loses rows that a clause moves in from elsewhere. Instead every source table is assigned completely, then grouped, and the requested value is read at the end. So write:

A. Assignment. For each source table (orders, order lines, refunds, receipts, leave days and so on) one short Python function that works for ANY of its rows: def target_refund(row, order) returns the period ("2026-09"), person or total the row counts in, or None. Put the clause number behind each branch. The functions must not mention the period, person, channel or limit that the task asks about: they are run over all rows of all periods and owners. Compute dates from the row ("closing day = day 05 of the month after the delivery month"). Leave this part out if the task has no totals, counts or lists over records.

B. Requested items, in the order of the task. For each: which grouped values of part A are combined and with which sign, written as a lookup by the target (such as refunds_by_target[month]); never describe the rows of a period again by a date or by their parent record, because rows that a clause moved in would be lost; extra filters that hold only for this item, with the clause number; filters of other items that must not be used here; ties, priority, inclusive or exclusive limits, rounding; output type and format, and what to write when data is missing. Copy word for word what the task says about the value of a field ("as written in the document", "only for approved ones"). A form that a document prescribes for one place, such as a file name, does not hold for another field.
If the task decides or changes records: the checks in the order in which they apply, each with its condition, result or code, and clause number; what to read for each check; what must stay unchanged.
If the task plans or optimizes: every hard constraint, then the goals in their order, to be solved by trying all combinations in code.

C. 3 to 6 checks: the kinds of boundary and exception records to list in code before saving. If part A has a clause that moves rows, one check is: rows counted in a requested item although their parent record belongs elsewhere, and the reverse.

If a clause can be read in two ways, say so and name the reading that fits the wording best. A limit that names no start, unit or exclusion of its own takes them from the end of the sentence: in "within 5 weeks; for members within 8 weeks, counted from the order date, holidays not counted" the way of counting holds for both limits. State each condition in the words of its clause. Do not turn it into a test on a code, SKU, name or status unless a document or the data shows that both mean the same; otherwise name the fields to compare and say that the agent must judge the meaning (for example, two sizes of one product have different SKUs). Name sources that use other definitions and must not be used. Before you answer, compare each line with its clause: no line may contradict a clause or another line. Copy codes letter by letter from the document. Leave out general advice, and rules that cannot matter for this task. Write short lines in the language of the task, at most 450 words.
"""

BRIEF_HEADER = (
    "Working rules for this task, written before your first call by a colleague who compared "
    "every clause of the documents. Carry them out in code step by step: assign every row of "
    "every source table first, then group, then read each requested item. Where they differ from "
    "the task or a document, the task and the document win."
)

# With parallel_brief the first calls of a web task do not wait for the rules.
BRIEF_PENDING = (
    "A colleague is comparing the clauses of the documents now. The working rules will stand here "
    "after your next calls. Until then read the records that the clauses need. Do not decide or "
    "change anything yet."
)
BRIEF_LATE = (
    "Working rules for this task, written during your first calls by a colleague who compared every "
    "clause of the documents. Compare the code that you have run so far with them, line by line, and "
    "run again what differs. Carry them out in code: assign every row of every source table first, "
    "then group, then read each requested item. Where they differ from the task or a document, the "
    "task and the document win."
)
BRIEF_ARRIVED = "The working rules are ready, at the end of the first message. Read them before you go on."
BRIEF_FIRST = (
    "Not sent yet. The working rules have just arrived, at the end of the first message. Compare "
    "every decision with them, correct what differs, then send this again."
)


# What documents take for granted. Added to the first message when the task is about it.
MEANINGS = (
    (
        r"sao lưu|backup",
        "Backups: a full backup is a complete state by itself. Unless the documents say otherwise, restore from "
        "the newest valid full backup at or before the cut-off, alone, and apply only the valid increments of "
        "that same chain, in order. A deletion mark in an increment removes that file from the state. Files "
        "that exist only in older chains do not belong in the result.",
    ),
    (
        r"(?:thao tác|việc) nào khác|no other action",
        "No other action: make exactly the changes and send exactly the messages that the task and its "
        "documents ask for. A record or letter that fits none of the named cases gets no order, note or reply. "
        "The same holds for a kind that is named only to say what it does not get, as in \"letters that only ask "
        "for a price get no order\": they get no reply either, even if they ask for one.",
    ),
)


def common_meanings(instruction: str) -> str:
    return "\n".join(text for topic, text in MEANINGS if re.search(topic, instruction, re.I))


def needs_brief(found: dict | None) -> bool:
    """True when the inputs contain written rules. found is a read_documents result."""
    if not found:
        return False
    texts = list(rule_documents(found).values())
    texts += [
        item["text"]
        for item in found.get("files", [])
        if item["path"].startswith("/app/files/")
        and item["path"].lower().endswith((".txt", ".md"))
        and not item.get("shortened")
    ]
    return sum(len(text.strip()) for text in texts) >= MIN_RULE_CHARS


async def write_brief(
    client, instruction: str, inputs: str, timeout: float
) -> tuple[str, dict | None]:
    """The rules, or "" if V Pro gave none in time, and the model call to record."""
    case = f"# TASK\n{instruction}\n\n# FIRST LOOK AT THE INPUTS\n{inputs[:BRIEF_INPUT_CHARS]}"
    timeout = min(BRIEF_TIMEOUT, timeout)
    try:
        response, _ = await create_patiently(
            client,
            model=BRIEF_MODEL,
            messages=[
                {"role": "system", "content": BRIEF_PROMPT},
                {"role": "user", "content": case},
            ],
            max_tokens=BRIEF_MAX_TOKENS,
            stream=False,
            timeout=timeout,
            reasoning_effort="medium",
        )
    except Exception:  # noqa: BLE001 - the task can be solved without the brief
        return "", None
    choice = response.choices[0] if response.choices else None
    text = ((choice.message.content if choice else "") or "").strip()
    error = None if text and choice.finish_reason == "stop" else "Incomplete"
    record = {"response": response, "model": BRIEF_MODEL, "error": error}
    return ("" if error else text[:BRIEF_CHARS]), record
