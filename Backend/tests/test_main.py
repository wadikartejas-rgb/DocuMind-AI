import unittest

from app.main import (
    SAMPLE_PAGES,
    _fallback_answer,
    _retrieve,
    load_sample,
)


class DocumentAnalysisTests(unittest.TestCase):
    def test_sample_has_page_grounded_clauses_and_risk_score(self):
        sample = load_sample()

        self.assertEqual(sample["page_count"], len(SAMPLE_PAGES))
        self.assertGreaterEqual(sample["risk_score"], 0)
        self.assertLessEqual(sample["risk_score"], 100)
        self.assertEqual(
            [clause["name"] for clause in sample["clauses"]],
            ["Payment Terms", "Termination", "Confidentiality", "SLA Penalties"],
        )

    def test_retrieval_and_fallback_preserve_source_page(self):
        sample = load_sample()
        from app.main import documents

        document = documents[sample["id"]]
        chunks = _retrieve(document, "How long does the customer have to pay an invoice?")
        answer = _fallback_answer("How long does the customer have to pay an invoice?", chunks)

        self.assertTrue(chunks)
        self.assertIn("[Page 1]", answer)
        self.assertIn("thirty (30) days", answer)


if __name__ == "__main__":
    unittest.main()
