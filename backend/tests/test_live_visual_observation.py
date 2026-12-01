import sqlite3
import unittest

from learning.sensory import init_sensory_tables, list_observations, record_observation
from learning.live_visual_observation import (
    LIVE_VISUAL_OBSERVATION_INTERVAL_SECONDS,
    build_live_visual_observation,
    is_valid_live_camera_base64,
    build_gemini_visual_observation,
    build_live_visual_analysis_observation,
    is_explicit_live_visual_question,
    live_visual_frame_is_fresh,
    live_visual_observation_due,
)


class LiveVisualObservationTests(unittest.TestCase):
    def test_frame_receipt_does_not_claim_semantic_understanding(self):
        observation = build_live_visual_observation("YWJj", "image/jpeg")
        self.assertIsNotNone(observation)
        self.assertEqual(observation["modality"], "vision")
        self.assertEqual(observation["source"], "live_camera_frame_received_by_server")
        self.assertEqual(observation["confidence"], 0.0)
        self.assertFalse(observation["metadata"]["image_bytes_persisted"])
        self.assertFalse(observation["metadata"]["semantic_analysis_performed"])
        self.assertIn("ne décrit pas le contenu", observation["content"])
        self.assertIn("ne confirme ni sa transmission au modèle", observation["content"])

    def test_rejects_empty_payload_and_unsupported_mime_type(self):
        self.assertIsNone(build_live_visual_observation("", "image/jpeg"))
        self.assertIsNone(build_live_visual_observation("YWJj", "image/webp"))
        self.assertIsNone(build_live_visual_observation(b"abc", "image/jpeg"))

    def test_rejects_malformed_or_empty_base64_camera_payload(self):
        for payload in ("!", "YWJj=", "====", "YR==", "   ", ""):
            with self.subTest(payload=payload):
                self.assertIsNone(build_live_visual_observation(payload, "image/jpeg"))
        self.assertIsNotNone(build_live_visual_observation("YWJj", "image/jpeg"))
        self.assertIsNotNone(build_live_visual_observation("YQ==", "image/jpeg"))

    def test_live_camera_base64_decoded_size_is_exact_without_decoding(self):
        from learning.live_visual_observation import live_camera_base64_decoded_size

        expected = {
            "": None,
            "YQ==": 1,
            "YWI=": 2,
            "YWJj": 3,
            "AAAA": 3,
            "YWJjZA==": 4,
            "YWJjZA": None,
            "YR==": None,
        }
        for payload, size in expected.items():
            with self.subTest(payload=payload):
                self.assertEqual(live_camera_base64_decoded_size(payload), size)

    def test_live_camera_base64_accepts_only_canonical_rfc4648_padding(self):
        for payload in ("YWJj", "YQ==", "YWI=", "AAAA"):
            with self.subTest(payload=payload):
                self.assertTrue(is_valid_live_camera_base64(payload))
        for payload in ("!", "YWJj=", "====", "YR==", "YQ=", "AB==", "AAB=", "   ", ""):
            with self.subTest(payload=payload):
                self.assertFalse(is_valid_live_camera_base64(payload))

    def test_rate_limit_requires_full_interval(self):
        interval = LIVE_VISUAL_OBSERVATION_INTERVAL_SECONDS
        self.assertFalse(live_visual_observation_due(10.0 + interval - 0.01, 10.0))
        self.assertTrue(live_visual_observation_due(10.0 + interval, 10.0))


    def test_session_and_frame_provenance_are_attached_without_image_bytes(self):
        observation = build_live_visual_observation(
            "YWJj", "image/jpeg", session_id="live-session-1", frame_sequence=17
        )
        self.assertEqual(observation["metadata"]["session_id"], "live-session-1")
        self.assertEqual(observation["metadata"]["frame_sequence"], 17)
        self.assertFalse(observation["metadata"]["image_bytes_persisted"])

    def test_invalid_session_provenance_is_rejected(self):
        for session_id, sequence in (
            ("", 1),
            ("x" * 129, 1),
            (7, 1),
            ("session", 0),
            ("session", True),
            ("session", 1.5),
        ):
            self.assertIsNone(
                build_live_visual_observation(
                    "YWJj", "image/jpeg", session_id=session_id,
                    frame_sequence=sequence,
                )
            )


    def test_session_provenance_survives_sensory_database_round_trip(self):
        observation = build_live_visual_observation(
            "YWJj", "image/jpeg", session_id="session-round-trip", frame_sequence=9
        )
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        init_sensory_tables(db)
        record_observation(
            db,
            "creator",
            observation["modality"],
            observation["content"],
            observation["source"],
            confidence=observation["confidence"],
            metadata=observation["metadata"],
        )
        db.commit()
        saved = list_observations(db, "creator")[0]
        self.assertEqual(saved["metadata"]["session_id"], "session-round-trip")
        self.assertEqual(saved["metadata"]["frame_sequence"], 9)
        self.assertFalse(saved["metadata"]["image_bytes_persisted"])
        db.close()

    def test_invalid_or_backwards_monotonic_values_are_rejected(self):
        self.assertFalse(live_visual_observation_due(True, 0.0))
        self.assertFalse(live_visual_observation_due(2.0, 3.0))
        self.assertFalse(live_visual_observation_due(-1.0, 0.0))
        for invalid in (float("nan"), float("inf"), float("-inf")):
            self.assertFalse(live_visual_observation_due(invalid, 0.0))
            self.assertFalse(live_visual_observation_due(10.0, invalid))


    def test_gemini_analysis_is_stored_with_explicit_unverified_provenance(self):
        observation = build_gemini_visual_observation(
            "Une forme rouge arrondie est visible.",
            "gemini-3.6-flash",
            "image/jpeg",
            "Décris les éléments visibles.",
        )
        self.assertIsNotNone(observation)
        self.assertEqual(observation["modality"], "vision")
        self.assertEqual(observation["source"], "gemini_image_analysis")
        self.assertEqual(observation["content"], "Une forme rouge arrondie est visible.")
        self.assertEqual(observation["confidence"], 0.0)
        self.assertTrue(observation["metadata"]["model_generated"])
        self.assertTrue(observation["metadata"]["semantic_analysis_performed"])
        self.assertFalse(observation["metadata"]["semantic_understanding_confirmed"])
        self.assertTrue(observation["metadata"]["human_review_required"])
        self.assertFalse(observation["metadata"]["image_bytes_persisted"])
        self.assertFalse(observation["metadata"]["is_learned_fact"])

    def test_gemini_visual_analysis_rejects_missing_or_invalid_provenance(self):
        invalid_cases = (
            ("", "gemini-3.6-flash", "image/jpeg", "question"),
            ("description", "", "image/jpeg", "question"),
            ("description", "gemini-3.6-flash", "image/gif", "question"),
            ("description", "gemini-3.6-flash", "image/jpeg", "q" * 1001),
            ("description", "gemini-3.6-flash", "image/jpeg", "   "),
            ("x" * 12001, "gemini-3.6-flash", "image/jpeg", "question"),
        )
        for args in invalid_cases:
            self.assertIsNone(build_gemini_visual_observation(*args))


    def test_vision_api_persists_real_provider_output_with_provenance(self):
        import asyncio
        import sys
        import types
        from contextlib import ExitStack, contextmanager
        from types import SimpleNamespace
        from unittest.mock import patch

        import server

        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        init_sensory_tables(db)

        @contextmanager
        def connection():
            yield db

        class FakeRequest:
            async def json(self):
                return {
                    "image": "data:image/jpeg;base64,AA==",
                    "question": "Que vois-tu ?",
                }

        class FakeClient:
            def __init__(self, api_key):
                self.models = SimpleNamespace(
                    generate_content=lambda **kwargs: SimpleNamespace(
                        text="Une forme rouge arrondie est visible."
                    )
                )

        google_module = types.ModuleType("google")
        google_module.__path__ = []
        genai_module = types.ModuleType("google.genai")
        genai_module.Client = FakeClient
        types_module = types.ModuleType("google.genai.types")
        types_module.Part = SimpleNamespace(
            from_bytes=lambda **kwargs: {"image_part": True}
        )
        types_module.GenerateContentConfig = lambda **kwargs: kwargs
        google_module.genai = genai_module

        place_calls = []
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "google": google_module,
                "google.genai": genai_module,
                "google.genai.types": types_module,
            }))
            stack.enter_context(patch.object(server, "db_connection", connection))
            stack.enter_context(patch.object(
                server, "_decode_data_url", lambda *_: b"\xff\xd8\xffimage"
            ))
            stack.enter_context(patch.object(server, "GEMINI_API_KEY", "test-only-key"))
            stack.enter_context(patch.object(server, "GEMINI_MODEL", "gemini-test-vision"))
            stack.enter_context(patch.object(
                server, "link_temporally_cooccurring_observation", lambda *args: []
            ))
            stack.enter_context(patch.object(
                server, "record_place_observation",
                lambda *args: place_calls.append(args) or {"status": "candidate"},
            ))

            result = asyncio.run(
                server.api_vision_analyze(FakeRequest(), auth="creator")
            )
            saved = list_observations(db, "creator")

        db.close()
        self.assertTrue(result["success"])
        self.assertFalse(result["is_learned_fact"])
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["source"], "gemini_image_analysis")
        self.assertEqual(saved[0]["confidence"], 0.0)
        self.assertEqual(saved[0]["metadata"]["model"], "gemini-test-vision")
        self.assertTrue(saved[0]["metadata"]["semantic_analysis_performed"])
        self.assertFalse(saved[0]["metadata"]["semantic_understanding_confirmed"])
        self.assertTrue(saved[0]["metadata"]["human_review_required"])
        self.assertFalse(saved[0]["metadata"]["image_bytes_persisted"])
        self.assertEqual(len(place_calls), 1)
        self.assertEqual(place_calls[0][5], "")
        self.assertEqual(place_calls[0][7], 0.0)
        self.assertEqual(place_calls[0][8], "")


    def test_vision_api_rejects_non_text_prompt_and_place_metadata(self):
        import asyncio
        from unittest.mock import patch
        from fastapi import HTTPException
        import server

        class FakeRequest:
            def __init__(self, payload):
                self.payload = payload

            async def json(self):
                return self.payload

        invalid_payloads = (
            {"image": "data:image/jpeg;base64,AA==", "question": 7},
            {"image": "data:image/jpeg;base64,AA==", "prompt": []},
            {"image": "data:image/jpeg;base64,AA==", "place_label": 12},
            {"image": "data:image/jpeg;base64,AA==", "session_id": True},
        )
        with patch.object(server, "_decode_data_url", lambda *_: b"\\xff\\xd8\\xffimage"):
            for payload in invalid_payloads:
                with self.subTest(payload=payload):
                    with self.assertRaises(HTTPException) as error:
                        asyncio.run(
                            server.api_vision_analyze(FakeRequest(payload), auth="creator")
                        )
                    self.assertEqual(error.exception.status_code, 422)


    def test_live_visual_question_requires_explicit_visual_intent(self):
        self.assertTrue(is_explicit_live_visual_question("Que vois-tu ?"))
        self.assertTrue(is_explicit_live_visual_question("Décris-moi cette image."))
        self.assertTrue(is_explicit_live_visual_question("Regarde cette photo."))
        self.assertTrue(is_explicit_live_visual_question("Que voit la caméra ?"))
        self.assertTrue(is_explicit_live_visual_question("What do you see?"))
        self.assertFalse(is_explicit_live_visual_question("Bonjour Chappie."))
        self.assertFalse(is_explicit_live_visual_question("Comment vas-tu ?"))
        self.assertFalse(is_explicit_live_visual_question("Regarde, j'ai une question."))
        self.assertFalse(is_explicit_live_visual_question("La caméra fonctionne-t-elle ?"))
        self.assertFalse(is_explicit_live_visual_question("Décris ta journée."))
        self.assertFalse(is_explicit_live_visual_question("Que se passe-t-il autour de toi ?"))
        self.assertFalse(is_explicit_live_visual_question("Describe what happened yesterday."))
        self.assertFalse(is_explicit_live_visual_question("Look around for a minute."))
        self.assertFalse(is_explicit_live_visual_question(""))

    def test_live_visual_analysis_has_session_frame_and_review_provenance(self):
        observation = build_live_visual_analysis_observation(
            "Une forme rouge est visible à gauche.",
            "gemini-3.1-flash-live-preview",
            "Que vois-tu ?",
            "session-123",
            12,
            "image/jpeg",
        )
        self.assertIsNotNone(observation)
        self.assertEqual(observation["modality"], "vision")
        self.assertEqual(observation["source"], "gemini_live_visual_analysis")
        self.assertEqual(observation["confidence"], 0.0)
        metadata = observation["metadata"]
        self.assertEqual(metadata["session_id"], "session-123")
        self.assertEqual(metadata["frame_sequence"], 12)
        self.assertEqual(metadata["analysis_channel"], "gemini_live_output_transcription")
        self.assertTrue(metadata["semantic_analysis_performed"])
        self.assertFalse(metadata["semantic_understanding_confirmed"])
        self.assertTrue(metadata["human_review_required"])
        self.assertFalse(metadata["image_bytes_persisted"])
        self.assertFalse(metadata["is_learned_fact"])

    def test_live_visual_analysis_rejects_missing_or_invalid_provenance(self):
        invalid_cases = (
            ("", "gemini-live", "Que vois-tu ?", "session", 1, "image/jpeg"),
            ("description", "", "Que vois-tu ?", "session", 1, "image/jpeg"),
            ("description", "gemini-live", "Bonjour", "session", 1, "image/jpeg"),
            ("description", "gemini-live", "Que vois-tu ?", "", 1, "image/jpeg"),
            ("description", "gemini-live", "Que vois-tu ?", "session", 0, "image/jpeg"),
            ("description", "gemini-live", "Que vois-tu ?", "session", True, "image/jpeg"),
            ("description", "gemini-live", "Que vois-tu ?", "session", 1, "image/webp"),
        )
        for args in invalid_cases:
            self.assertIsNone(build_live_visual_analysis_observation(*args))


    def test_live_visual_analysis_requires_a_fresh_camera_frame(self):
        self.assertTrue(live_visual_frame_is_fresh(20.0, 10.0))
        self.assertTrue(live_visual_frame_is_fresh(25.0, 10.0))
        self.assertFalse(live_visual_frame_is_fresh(25.01, 10.0))
        self.assertFalse(live_visual_frame_is_fresh(9.0, 10.0))
        self.assertFalse(live_visual_frame_is_fresh(20.0, 0.0))
        self.assertFalse(live_visual_frame_is_fresh(True, 10.0))
        self.assertFalse(live_visual_frame_is_fresh(20.0, 10.0, float("inf")))
        for invalid in (float("nan"), float("inf"), float("-inf")):
            self.assertFalse(live_visual_frame_is_fresh(invalid, 10.0))
            self.assertFalse(live_visual_frame_is_fresh(20.0, invalid))
            self.assertFalse(live_visual_frame_is_fresh(20.0, 10.0, invalid))


    def test_live_cycle_visual_evidence_requires_persisted_analysis_of_exact_frame(self):
        from learning.live_visual_observation import (
            build_live_visual_cycle_perception_evidence,
        )

        current = build_live_visual_cycle_perception_evidence(
            "bonjour", 12, 12, "session-a", "session-a"
        )
        self.assertEqual(current, {
            "transcript_chars": 7,
            "visual_analysis_persisted": True,
            "visual_frame_sequence": 12,
            "visual_session_id": "session-a",
        })

        stale = build_live_visual_cycle_perception_evidence(
            "bonjour", 12, 11, "session-a", "session-a"
        )
        self.assertEqual(stale, {
            "transcript_chars": 7,
            "visual_analysis_persisted": False,
            "visual_frame_sequence": None,
            "visual_session_id": None,
        })

        # Equal frame counters from different Live sessions are not the same frame.
        cross_session = build_live_visual_cycle_perception_evidence(
            "bonjour", 12, 12, "session-b", "session-a"
        )
        self.assertFalse(cross_session["visual_analysis_persisted"])
        self.assertIsNone(cross_session["visual_frame_sequence"])
        self.assertIsNone(cross_session["visual_session_id"])

        # A session with no persisted visual analysis is valid; it simply
        # contributes no visual evidence to the cognitive cycle.
        no_analysis = build_live_visual_cycle_perception_evidence(
            "bonjour", 12, 0, "session-a", None
        )
        self.assertFalse(no_analysis["visual_analysis_persisted"])
        self.assertIsNone(no_analysis["visual_session_id"])

        receipt_only = build_live_visual_cycle_perception_evidence(
            "bonjour", 12, 0, "session-a", "session-a"
        )
        self.assertFalse(receipt_only["visual_analysis_persisted"])
        self.assertIsNone(receipt_only["visual_frame_sequence"])

        no_frame = build_live_visual_cycle_perception_evidence(
            "bonjour", 0, 0, "session-a", "session-a"
        )
        self.assertFalse(no_frame["visual_analysis_persisted"])
        self.assertIsNone(no_frame["visual_frame_sequence"])

    def test_live_cycle_visual_evidence_rejects_invalid_sequences_and_transcript(self):
        from learning.live_visual_observation import (
            build_live_visual_cycle_perception_evidence,
        )

        for args in ((None, 1, 1), ("hello", True, 1), ("hello", 1, False),
                     ("hello", -1, 0), ("hello", 1, -1), ("hello", 1.5, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                build_live_visual_cycle_perception_evidence(
                    *args, "session-a", "session-a"
                )
        for sessions in ((None, "session-a"), ("", "session-a"), ("x" * 129, "session-a"),
                         ("session-a", ""), ("session-a", "x" * 129)):
            with self.subTest(sessions=sessions), self.assertRaises(ValueError):
                build_live_visual_cycle_perception_evidence(
                    "hello", 1, 1, *sessions
                )



if __name__ == "__main__":
    unittest.main()
