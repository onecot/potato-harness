"""Plain Python arithmetic for sessions that must not reach files, network or shell."""

import ast
import json
import shlex

from harbor.environments.base import BaseEnvironment

CALCULATE = (
    "Run a short Python calculation and return what it prints: totals, whole packs rounded up, discounts, "
    "fees, running balances, days between dates. Plain Python with math and datetime only: no files, no "
    "network, no screen."
)
MODULES = ("math", "datetime", "calendar", "decimal", "collections")
MAX_CODE = 8000
MAX_TEXT = 4000

_NODES = (
    ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.While, ast.If, ast.Pass,
    ast.Break, ast.Continue, ast.FunctionDef, ast.Return, ast.Lambda, ast.arguments, ast.arg, ast.Import,
    ast.ImportFrom, ast.alias, ast.Assert, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
    ast.Call, ast.keyword, ast.Name, ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set, ast.Subscript,
    ast.Slice, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension, ast.JoinedStr,
    ast.FormattedValue, ast.Starred, ast.Attribute, ast.NamedExpr, ast.expr_context, ast.operator,
    ast.unaryop, ast.boolop, ast.cmpop,
)
# Without names such as format or __class__, no attribute leads from these values to the system.
_ATTRIBUTES = frozenset(
    "ceil floor sqrt fabs trunc isclose inf date datetime timedelta days seconds total_seconds year month day "
    "hour minute weekday isoweekday isocalendar strftime strptime fromisoformat isoformat combine time replace "
    "monthrange append extend insert items keys values get setdefault add update pop sort index count join split "
    "strip upper lower startswith endswith Decimal quantize to_integral_value ROUND_HALF_UP ROUND_UP ROUND_DOWN "
    "Counter defaultdict OrderedDict most_common".split()
)

# Runs in the task container. The code was checked before.
_RUN = """
import ast, builtins, datetime, math, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (1 << 29, 1 << 29))
resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
modules = MODULES
def load(name, *args, **kwargs):
    if name not in modules:
        raise ImportError('only these modules: ' + ', '.join(modules))
    return builtins.__import__(name, *args, **kwargs)
names = ('abs all any bool dict divmod enumerate filter float int isinstance len list map max min pow print '
         'range reversed round set sorted str sum tuple zip').split()
scope = {'__builtins__': {name: getattr(builtins, name) for name in names} | {'__import__': load},
         'math': math, 'ceil': math.ceil, 'floor': math.floor, 'datetime': datetime,
         'date': datetime.date, 'timedelta': datetime.timedelta}
tree = ast.parse(sys.argv[1])
last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
try:
    exec(compile(tree, 'calculation', 'exec'), scope)
    value = eval(compile(ast.Expression(last.value), 'calculation', 'eval'), scope) if last else None
    if value is not None:
        print(value)
except BaseException as exc:
    line = exc.__traceback__.tb_next.tb_lineno if exc.__traceback__.tb_next else 0
    print(f'{type(exc).__name__} in line {line}: {exc}')
""".replace("MODULES", repr(MODULES))


def problem(code: str) -> str | None:
    """Why this code is more than a calculation, or None."""
    if len(code) > MAX_CODE or "\x00" in code:
        return "The code is too long."
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        return f"Syntax error in line {getattr(exc, 'lineno', '?')}: {getattr(exc, 'msg', exc)}"
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            return f"{type(node).__name__} is not available in calculate."
        if isinstance(node, ast.Attribute) and node.attr not in _ATTRIBUTES:
            return f".{node.attr} is not available in calculate. Format text with f-strings."
        if isinstance(node, ast.Name | ast.FunctionDef | ast.arg):
            name = node.id if isinstance(node, ast.Name) else node.name if isinstance(node, ast.FunctionDef) else node.arg
            if name.startswith("__"):
                return f"{name} is not available in calculate."
        if isinstance(node, ast.Import | ast.ImportFrom):
            wanted = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
            if any(name not in MODULES for name in wanted):
                return f"Only these modules are available: {', '.join(MODULES)}."
            if isinstance(node, ast.ImportFrom) and any(a.name not in _ATTRIBUTES for a in node.names):
                return "Import whole modules only."
    return None


async def calculate(code, environment: BaseEnvironment, timeout_sec: int) -> str:
    if not isinstance(code, str) or not code.strip():
        return "Expected Python code."
    if refused := problem(code):
        return f"{refused} Nothing was calculated."
    try:
        result = await environment.exec(
            shlex.join(["python3", "-I", "-c", _RUN, code]), timeout_sec=max(1, min(15, timeout_sec))
        )
    except (TimeoutError, RuntimeError):
        return "The calculation took too long."
    text = (result.stdout or "").strip()
    if result.return_code and not text:
        return "The calculation took too long or needed too much memory."
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n[more output was cut off]"
    return json.dumps({"result": text}, ensure_ascii=False) if text else "Nothing was printed. Use print."
