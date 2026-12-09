"""Checks the D&D evaluation harness without a model."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from evals import rules_eval


class RulesEvalTest(unittest.TestCase):
    def test_records_completed_answers_for_review(self):
        done = {"type": "done", "answer": "Answer", "sources": [{"title": "SRD"}],
                "unfinished": False, "unopened": False, "seconds": 1}
        with patch.object(rules_eval.core, "system_prompt", return_value="rules"), \
                patch.object(rules_eval.core, "chat_events", return_value=iter([done])), \
                patch.object(rules_eval, "CASES", (("case", "Question?", "Check the SRD."),)):
            result = rules_eval.evaluate("model", object(), {"tools"})
        self.assertEqual(result[0]["answer"], "Answer")
        self.assertEqual(result[0]["sources"], [{"title": "SRD"}])
        self.assertEqual(result[0]["review"], "Check the SRD.")

    def test_missing_completion_fails(self):
        with patch.object(rules_eval.core, "system_prompt", return_value="rules"), \
                patch.object(rules_eval.core, "chat_events", return_value=iter([])), \
                patch.object(rules_eval, "CASES", (("case", "Question?", "Review"),)):
            with self.assertRaisesRegex(RuntimeError, "case"):
                rules_eval.evaluate("model", object(), set())


if __name__ == "__main__":
    unittest.main()
