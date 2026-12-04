import os
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

from backend import ai_engine
from backend.api import app
from backend.knowledge_base import (
    get_corpus_stats,
    resolve_section_from_text,
    search_knowledge,
    term_exists_in_corpus,
)


class RetrievalTests(unittest.TestCase):
    def test_toc_chunks_excluded_and_stats_valid(self):
        stats = get_corpus_stats()
        self.assertEqual(stats["total_chunks"], 964)
        self.assertLess(stats["indexed_chunks"], stats["total_chunks"])
        self.assertGreater(stats["total_sections"], 200)

    def test_sections_145_to_151_complete_retrieval(self):
        expected = {
            "What is Section 145?": [765, 766],
            "What is Section 146?": [767, 768, 769],
            "What is Section 147?": [770, 771, 772, 773, 774, 775],
            "What are the duties of an insurer under Section 149?": [
                777, 778, 779, 780, 781, 782, 783, 784
            ],
            "What is Section 150?": [785, 786, 787, 788],
            "What is Section 151?": [789, 790, 791, 792],
        }
        for query, chunk_ids in expected.items():
            with self.subTest(query=query):
                results = search_knowledge(query, top_k=7)
                actual_ids = [r["chunk_id"] for r in results]
                self.assertEqual(actual_ids, chunk_ids)

    def test_subsection_continuation_included(self):
        results = search_knowledge("Explain Section 149(3)", top_k=5)
        self.assertEqual([r["chunk_id"] for r in results], [779, 780])

    def test_missing_section_returns_empty(self):
        self.assertEqual(search_knowledge("What is Section 999?", top_k=5), [])

    def test_duration_not_treated_as_section_number(self):
        sec, sub, explicit = resolve_section_from_text(
            "What happens within 14 days of transfer?"
        )
        self.assertIsNone(sec)
        self.assertIsNone(sub)
        self.assertFalse(explicit)
        results = search_knowledge("What happens within 14 days of transfer?", top_k=5)
        self.assertTrue(any(r["chunk_id"] == 801 for r in results))

    def test_spelling_mistakes_handled(self):
        res_ins = search_knowledge("What is third-party insurence?", top_k=5)
        self.assertTrue(len(res_ins) > 0)
        self.assertTrue(any(r["section_number"] in {"146", "147"} for r in res_ins))

        res_trib = search_knowledge("What is a Claims Tribunel?", top_k=5)
        self.assertTrue(len(res_trib) > 0)
        self.assertTrue(any(r["section_number"] == "165" for r in res_trib))

    def test_absent_concepts_detection(self):
        self.assertFalse(term_exists_in_corpus("comprehensive"))
        self.assertFalse(term_exists_in_corpus("own damage"))
        self.assertTrue(term_exists_in_corpus("third party"))
        self.assertTrue(term_exists_in_corpus("cover note"))


class FollowUpResolutionTests(unittest.TestCase):
    def test_followup_anaphora_resolves_topic(self):
        history = [
            {"role": "user", "content": "What is third-party insurance?"},
            {"role": "assistant", "content": "Third-party insurance covers liability to others."},
        ]
        resolved = ai_engine._build_retrieval_query(
            "Does it cover my own vehicle?", history
        )
        self.assertIn("third-party insurance", resolved.lower())

    def test_followup_subsection_resolves_previous_section(self):
        history = [
            {"role": "user", "content": "Tell me about Section 149"},
            {"role": "assistant", "content": "Section 149 covers insurer duties..."},
        ]
        resolved = ai_engine._build_retrieval_query(
            "Explain subsection 2 in detail", history
        )
        self.assertTrue(resolved.startswith("Section 149(2)"))


class ApiValidationAndErrorTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_config_endpoints_hide_secret(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["app"], "MotorCare AI")
        self.assertNotIn("GEMINI_API_KEY", str(body))
        self.assertNotIn("AIza", str(body))

        cfg = self.client.get("/api/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertIn("model", cfg.json())
        self.assertIn("max_output_tokens", cfg.json())

    def test_frontend_index_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("MotorCare AI", res.text)

    def test_empty_message_rejected(self):
        res = self.client.post("/api/chat", json={"question": "   "})
        self.assertEqual(res.status_code, 422)

    def test_invalid_model_and_tokens_rejected(self):
        res_model = self.client.post(
            "/api/chat", json={"question": "What is Section 146?", "model": "bad-model"}
        )
        self.assertEqual(res_model.status_code, 422)

        res_tok = self.client.post(
            "/api/chat", json={"question": "What is Section 146?", "max_output_tokens": 50}
        )
        self.assertEqual(res_tok.status_code, 422)

    def test_gemini_rate_limit_error_handled(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = genai_errors.APIError(
            429, {"error": {"message": "RESOURCE_EXHAUSTED"}}
        )
        with patch.object(ai_engine, "_create_client", return_value=mock_client):
            res = self.client.post("/api/chat", json={"question": "What is Section 146?"})
            self.assertEqual(res.status_code, 429)
            self.assertEqual(res.json()["error_code"], "gemini_rate_limit")

    def test_gemini_network_error_handled(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = ConnectionError("Network down")
        with patch.object(ai_engine, "_create_client", return_value=mock_client):
            res = self.client.post("/api/chat", json={"question": "What is Section 146?"})
            self.assertEqual(res.status_code, 503)
            self.assertEqual(res.json()["error_code"], "gemini_network_error")

    def test_missing_info_short_circuit_without_gemini_call(self):
        res = self.client.post(
            "/api/chat", json={"question": "What is the recipe for pasta?"}
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["is_unavailable"])
        self.assertEqual(data["sources"], [])
        self.assertIn("not specified", data["answer"].lower())


@unittest.skipUnless(
    os.getenv("RUN_LIVE_GEMINI_TESTS") == "1",
    "Set RUN_LIVE_GEMINI_TESTS=1 to run live Gemini integration tests.",
)
class LiveGeminiEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def _ask(self, question, history=None, max_output_tokens=2500):
        res = self.client.post(
            "/api/chat",
            json={
                "question": question,
                "history": history or [],
                "max_output_tokens": max_output_tokens,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_section_146(self):
        data = self._ask("Explain Section 146 including exemptions under Section 146(3)")
        ans = data["answer"].lower()
        self.assertIn("commercial enterprise", ans)
        self.assertIn("local authority", ans)
        self.assertIn("state transport undertaking", ans)
        self.assertIn("fund", ans)
        self.assertTrue(len(data["sources"]) >= 3)

    def test_section_147_certificate_vs_cover_note(self):
        data = self._ask(
            "What is Section 147 and how do a certificate of insurance and a cover note differ?"
        )
        ans = data["answer"].lower()
        self.assertIn("certificate of insurance", ans)
        self.assertIn("cover note", ans)
        self.assertIn("seven days", ans)

    def test_section_149_duties_and_defences(self):
        data = self._ask("What are the duties of an insurer under Section 149?")
        ans = data["answer"].lower()
        self.assertIn("notice", ans)
        self.assertIn("war", ans)
        self.assertIn("non-disclosure", ans)
        self.assertIn("reciprocating", ans)
        self.assertEqual(len(data["sources"]), 8)

    def test_section_150_and_151(self):
        d150 = self._ask("Explain Section 150")
        self.assertIn("insolvent", d150["answer"].lower())
        self.assertIn("excess", d150["answer"].lower())
        self.assertIn("balance", d150["answer"].lower())

        d151 = self._ask("Explain Section 151")
        self.assertIn("certificate of insurance", d151["answer"].lower())
        self.assertIn("inspect", d151["answer"].lower())

    def test_third_party_vs_comprehensive_and_own_damage_followup(self):
        comp = self._ask(
            "What is the difference between third-party insurance and comprehensive insurance?"
        )
        self.assertIn("not specified", comp["answer"].lower())
        self.assertIn("third", comp["answer"].lower())

        turn1 = self._ask("What is third-party insurance?")
        self.assertTrue(len(turn1["sources"]) > 0)

        turn2 = self._ask(
            "Does it cover my own vehicle?",
            history=[
                {"role": "user", "content": "What is third-party insurance?"},
                {"role": "assistant", "content": turn1["answer"]},
            ],
        )
        ans2 = turn2["answer"].lower()
        self.assertTrue("third party" in ans2 or "third-party" in ans2)
        self.assertTrue(
            "not" in ans2 or "only" in ans2 or "own vehicle" in ans2
        )

    def test_ambiguous_or_misspelled_question(self):
        data = self._ask("Explain third party insurence coverge")
        self.assertTrue(len(data["sources"]) > 0)
        self.assertGreater(len(data["answer"]), 40)

    def test_unavailable_question_section_999(self):
        data = self._ask("What does Section 999 say?")
        self.assertTrue(data["is_unavailable"])
        self.assertEqual(data["sources"], [])


if __name__ == "__main__":
    unittest.main()
