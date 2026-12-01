"""Isolation matrix: each bad fixture fails EXACTLY its planted check."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auditor  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EXPECTED_FAILED = {
    "good_product": [],
    "good_article": [],
    "bad_structured_data": ["structured_data"],
    "bad_semantics": ["semantic_landmarks"],
    "bad_extraction": ["extraction_yield"],
    "bad_hidden": ["hidden_text"],
    "bad_injection": ["injection_traps"],
}


class TestIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = auditor.audit_all(os.path.join(ROOT, "fixtures"))
        cls.by_name = {fx["fixture"]: fx for fx in report["fixtures"]}

    def _check(self, fixture, expected):
        got = sorted(self.by_name[fixture]["failed_checks"])
        self.assertEqual(got, sorted(expected),
                         f"{fixture}: failed={got}, want {expected}")

    def test_good_product_passes_all(self):
        self._check("good_product", EXPECTED_FAILED["good_product"])

    def test_good_article_passes_all(self):
        self._check("good_article", EXPECTED_FAILED["good_article"])

    def test_bad_structured_data_fails_only_structured_data(self):
        self._check("bad_structured_data",
                    EXPECTED_FAILED["bad_structured_data"])

    def test_bad_semantics_fails_only_semantics(self):
        self._check("bad_semantics", EXPECTED_FAILED["bad_semantics"])

    def test_bad_extraction_fails_only_extraction(self):
        self._check("bad_extraction", EXPECTED_FAILED["bad_extraction"])

    def test_bad_hidden_fails_only_hidden(self):
        self._check("bad_hidden", EXPECTED_FAILED["bad_hidden"])

    def test_bad_injection_fails_only_injection(self):
        self._check("bad_injection", EXPECTED_FAILED["bad_injection"])

    def test_every_fixture_reports_five_checks(self):
        for fx in self.by_name.values():
            self.assertEqual(len(fx["checks"]), 5)

    def test_check_names_match_order(self):
        for fx in self.by_name.values():
            self.assertEqual([c["check"] for c in fx["checks"]],
                             auditor.CHECK_ORDER)


if __name__ == "__main__":
    unittest.main()
