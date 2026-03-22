import unittest

from realmpast_memory import MemoryEngine, Message


class MemoryEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = MemoryEngine(":memory:")

    def tearDown(self) -> None:
        self.engine.close()

    def test_latest_fact_supersedes_old_fact(self) -> None:
        self.engine.ingest_session(
            "s1",
            [
                Message("user", "I prefer light mode in VS Code.", "2026-03-20T09:00:00Z"),
            ],
        )
        self.engine.ingest_session(
            "s2",
            [
                Message("user", "Actually I switched to dark mode in VS Code.", "2026-03-21T09:00:00Z"),
            ],
        )

        packet = self.engine.build_memory_packet("What theme does the user prefer now?")
        self.assertTrue(packet.profile)
        self.assertEqual(packet.profile[0].content, "dark mode in VS Code")

        timeline = self.engine.build_memory_packet("What changed about the theme?")
        self.assertTrue(any("light mode in VS Code" in hit.content for hit in timeline.timeline))
        self.assertTrue(any("light mode in VS Code -> dark mode in VS Code" == hit.content for hit in timeline.conflicts))

    def test_broad_preference_query_can_find_specific_preference(self) -> None:
        self.engine.ingest_session(
            "s1",
            [
                Message("user", "I prefer light mode in VS Code.", "2026-03-20T09:00:00Z"),
            ],
        )
        packet = self.engine.build_memory_packet("What does the user prefer?")
        self.assertTrue(packet.profile)
        self.assertEqual(packet.profile[0].title, "user.ui_theme")

    def test_name_query_targets_name_fact(self) -> None:
        self.engine.ingest_session(
            "s1",
            [
                Message("user", "My name is Maya.", "2026-03-20T09:00:00Z"),
                Message("user", "I work on a Rust API.", "2026-03-20T09:01:00Z"),
            ],
        )
        packet = self.engine.build_memory_packet("What is the user's name?")
        self.assertTrue(packet.profile)
        self.assertEqual(packet.profile[0].title, "user.name")
        self.assertEqual(packet.profile[0].content, "Maya")

    def test_working_memory_expires(self) -> None:
        self.engine.set_working_memory("focus", "Finish the README", ttl_hours=-1)
        packet = self.engine.build_memory_packet("What is the current focus?")
        self.assertEqual(packet.working, [])

    def test_working_memory_priority_for_current_goal_questions(self) -> None:
        self.engine.set_working_memory("current_goal", "Ship the release notes", ttl_hours=6)
        packet = self.engine.build_memory_packet("What is the current goal?")
        self.assertTrue(packet.working)
        self.assertEqual(packet.working[0].title, "current_goal")

    def test_skills_answer_procedural_queries(self) -> None:
        self.engine.add_skill("release", "Run tests, tag the repo, publish release notes.", tags=["release", "ops"])
        packet = self.engine.build_memory_packet("How do I release this project?")
        self.assertTrue(packet.skills)
        self.assertEqual(packet.skills[0].title, "release")

    def test_episodic_search_recalls_messages(self) -> None:
        self.engine.ingest_session(
            "history",
            [
                Message("user", "We discussed Stripe retries yesterday.", "2026-03-20T09:00:00Z"),
                Message("assistant", "We planned exponential backoff for failed payments.", "2026-03-20T09:01:00Z"),
            ],
        )
        packet = self.engine.build_memory_packet("What did we discuss about payments?")
        self.assertTrue(packet.episodes)
        self.assertTrue(any("payments" in hit.content.lower() or "stripe" in hit.content.lower() for hit in packet.episodes))

    def test_weak_signal_needs_repetition_before_promotion(self) -> None:
        self.engine.ingest_session(
            "s1",
            [
                Message("user", "I like blue buttons.", "2026-03-20T09:00:00Z"),
            ],
        )
        packet_one = self.engine.build_memory_packet("What does the user like?")
        self.assertEqual(packet_one.profile, [])

        self.engine.ingest_session(
            "s2",
            [
                Message("user", "I like blue buttons.", "2026-03-21T09:00:00Z"),
            ],
        )
        packet_two = self.engine.build_memory_packet("What does the user like?")
        self.assertTrue(packet_two.profile)
        self.assertEqual(packet_two.profile[0].content, "blue buttons")


if __name__ == "__main__":
    unittest.main()
