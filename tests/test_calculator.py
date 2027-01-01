"""The calculator of browser sessions. The program runs locally in place of the task container."""

import json
import sys
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.calculator import calculate, problem
from test_tools import run_local

QUOTES = """
import math
from datetime import date

need = {"Kho A": 21, "Kho B": 13}
quotes = {
    "NCC-B": dict(size=6, price=7_680_000, packs=4, off=0.04, fee=1_200_000, free=21_000_000, until=date(2026, 5, 19)),
    "NCC-D": dict(size=8, price=12_160_000, packs=3, off=0.10, fee=900_000, free=24_000_000, until=date(2026, 5, 25)),
}

def total(q):
    amount = 0
    for store, pieces in need.items():
        packs = math.ceil(pieces / q["size"])
        goods = packs * q["price"] * (1 - q["off"] if packs >= q["packs"] else 1)
        amount += goods + (0 if goods >= q["free"] else q["fee"])
        print(f"{store}: {packs} packs, {goods:,.0f}")
    return round(amount)

valid = {name: total(q) for name, q in quotes.items() if q["until"] >= date(2026, 5, 19)}
min(valid.items(), key=lambda item: (item[1], item[0]))
"""


class ProblemTest(TestCase):
    def test_only_calculations_are_accepted(self):
        self.assertIsNone(problem(QUOTES))
        for code, reason in (
            ("import os", "Only these modules"),
            ("from datetime import sys", "Import whole modules"),
            ("import datetime\ndatetime.sys", ".sys is not available"),
            ("open('/app/.gui_token').read()", ".read is not available"),
            ("().__class__", ".__class__ is not available"),
            ("'{0.__class__}'.format(1)", "Format text with f-strings"),
            ("__builtins__", "__builtins__ is not available"),
            ("with x: pass", "With is not available"),
            ("a = (1", "Syntax error in line 1"),
            ("1" * 9000, "too long"),
        ):
            with self.subTest(code=code[:40]):
                self.assertIn(reason, problem(code) or "")


class CalculateTest(IsolatedAsyncioTestCase):
    async def run_code(self, code):
        if sys.platform == "darwin":
            self.skipTest("The calculator runs with a Linux address space limit.")
        env = AsyncMock()
        env.exec.side_effect = run_local
        return await calculate(code, env, 30)

    async def test_prints_and_the_last_value_come_back(self):
        result = json.loads(await self.run_code(QUOTES))["result"].splitlines()
        self.assertEqual(result[0], "Kho A: 4 packs, 29,491,200")
        self.assertEqual(result[-1], "('NCC-B', 52531200)")

    async def test_errors_name_the_line(self):
        self.assertIn("ZeroDivisionError in line 2", await self.run_code("a = 1\nb = a / 0"))
        self.assertIn("NameError", await self.run_code("open('/etc/passwd')"))

    async def test_nothing_is_sent_for_refused_code(self):
        env = AsyncMock()
        self.assertIn("Nothing was calculated", await calculate("import socket", env, 30))
        self.assertIn("Expected", await calculate(None, env, 30))
        env.exec.assert_not_awaited()

    async def test_no_output_and_failures_are_explained(self):
        self.assertIn("Use print", await self.run_code("a = 1"))
        env = AsyncMock()
        env.exec.side_effect = TimeoutError
        self.assertIn("too long", await calculate("1", env, 30))
        env.exec.side_effect = [ExecResult(return_code=137)]
        self.assertIn("too long or needed too much memory", await calculate("1", env, 30))
