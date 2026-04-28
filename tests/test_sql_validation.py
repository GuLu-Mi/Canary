from __future__ import annotations

import unittest

from canary.db import _validate_identifier


class SqlIdentifierValidationTests(unittest.TestCase):
    """Tests for the SQL identifier whitelist validation."""

    def test_valid_table_name(self):
        self.assertEqual(_validate_identifier("sessions", "table"), "sessions")

    def test_valid_column_name_with_underscore(self):
        self.assertEqual(_validate_identifier("metric_name", "column"), "metric_name")

    def test_valid_column_name_with_numbers(self):
        self.assertEqual(_validate_identifier("col123", "column"), "col123")

    def test_rejects_sql_injection_semicolon(self):
        with self.assertRaises(ValueError):
            _validate_identifier("sessions; DROP TABLE--", "table")

    def test_rejects_sql_injection_quotes(self):
        with self.assertRaises(ValueError):
            _validate_identifier("sessions'", "table")

    def test_rejects_spaces(self):
        with self.assertRaises(ValueError):
            _validate_identifier("table name", "table")

    def test_rejects_empty_string(self):
        with self.assertRaises(ValueError):
            _validate_identifier("", "table")

    def test_rejects_leading_number(self):
        with self.assertRaises(ValueError):
            _validate_identifier("123col", "column")

    def test_accepts_leading_underscore(self):
        self.assertEqual(_validate_identifier("_private", "column"), "_private")
