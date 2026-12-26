"""Values for date and time fields."""

from unittest import TestCase

from potato import dates


def pressed(value: str, first: str, with_time: bool = False) -> tuple[str, str]:
    keys, shown = dates.keys(dates.parse(value), first, with_time)
    return "".join(">" if key == "Right" else key for key in keys), shown


class DateTest(TestCase):
    def test_a_field_with_the_month_first(self):
        self.assertEqual(pressed("2026-12-26", "month"), ("12262026", "12/26/2026"))
        self.assertEqual(pressed("26/12/2026", "month"), ("12262026", "12/26/2026"))
        # The field goes on by itself after a digit that no other can follow.
        self.assertEqual(pressed("2027-02-05", "month"), ("252027", "02/05/2027"))
        self.assertEqual(pressed("2027-01-03", "month"), ("01032027", "01/03/2027"))

    def test_a_field_with_the_day_first(self):
        self.assertEqual(pressed("2026-12-04", "day"), ("4122026", "04/12/2026"))
        self.assertEqual(pressed("2026-12-04 16:05", "day", True), ("4122026>1605", "04/12/2026, 16:05"))

    def test_times(self):
        self.assertEqual(pressed("14:30", "time"), ("230p", "02:30 PM"))
        self.assertEqual(pressed("2:30 pm", "time"), ("230p", "02:30 PM"))
        self.assertEqual(pressed("00:07", "time"), ("127a", "12:07 AM"))
        self.assertEqual(pressed("2026-11-30T10:15", "month", True), ("11302026>1015a", "11/30/2026, 10:15 AM"))
        self.assertEqual(pressed("2026-11-30T10:15", "month"), ("11302026", "11/30/2026"))

    def test_months_and_weeks(self):
        self.assertEqual(pressed("2027-05", "name"), ("may>2027", "May 2027"))
        self.assertEqual(pressed("2027-05-17", "name"), ("may>2027", "May 2027"))
        self.assertEqual(pressed("2026-W07", "week"), ("72026", "Week 07, 2026"))
        self.assertEqual(pressed("2027-01-01", "week"), ("532026", "Week 53, 2026"))

    def test_what_is_no_date_or_means_two_days(self):
        for value in ("", "soon", "100", "PC-4441", "12.500.000"):
            self.assertIsNone(dates.parse(value))
        for value in ("03/04/2027", "2026-02-30", "31/11/2026", "25:10", "2026-W54"):
            with self.assertRaises(ValueError):
                dates.parse(value)
        self.assertEqual(dates.parse("05/05/2027"), dates.parse("2027-05-05"))

    def test_a_field_that_needs_something_else(self):
        for value, first in (("14:30", "month"), ("2027-05", "day"), ("2027-05-01", "time"), ("14:30", "name"), ("2027-05", "week")):
            with self.assertRaises(ValueError):
                dates.keys(dates.parse(value), first, False)
