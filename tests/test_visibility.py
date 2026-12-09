import tempfile
import unittest
from pathlib import Path

from analysis.observations import exclusion
from analysis.visibility import (
    HIDDEN, INTERRUPTED, UNKNOWN, VISIBLE, visibility_view,
)
from evidence.contract import Conflict
from evidence.store import LaboratoryStore
from evidence.timing import read_sample
from lab.plan import issue_ticket, make_plan
from release.channels import promote
from release.collection import claim_sample, settle_sample
from release.review import archive_evidence, register, review_experiment
from tests.helpers import observation, visibility_trace


class VisibilityContractTests(unittest.TestCase):
    def setUp(self):
        self.ticket = issue_ticket(make_plan({}), "reference", 0, 200)

    def validated(self, raw):
        return read_sample(raw, self.ticket)

    def ticket_with(self, payload, plan=None):
        plan = plan or make_plan({})
        ticket = issue_ticket(plan, "reference", 0, 200)
        ticket["payload"] = payload
        ticket["status"] = "complete"
        return ticket, plan

    def test_clean_trace_is_accepted(self):
        payload = self.validated(observation(self.ticket))
        view = visibility_view(payload)
        self.assertEqual(view["status"], VISIBLE)
        self.assertEqual(view["losses"], [])
        ticket, plan = self.ticket_with(payload)
        self.assertIsNone(exclusion(ticket, plan))

    def test_mid_window_loss_is_classified_with_range_and_reason(self):
        raw = observation(self.ticket, elapsed=100)
        raw["visibility"] = visibility_trace(
            100, 200, [(20, "hidden"), (60, "visible")],
        )
        payload = self.validated(raw)
        view = visibility_view(payload)
        self.assertEqual(view["status"], INTERRUPTED)
        self.assertEqual(
            view["losses"],
            [{
                "start": 120.0, "end": 160.0, "duration": 40.0,
                "offset_start": 20.0, "offset_end": 60.0,
            }],
        )
        ticket, plan = self.ticket_with(payload)
        self.assertEqual(exclusion(ticket, plan), "foreground lost during measurement")

    def test_switch_after_window_end_is_ignored(self):
        raw = observation(self.ticket, elapsed=100)
        raw["visibility"] = visibility_trace(100, 200, [(125, "hidden")])
        payload = self.validated(raw)
        view = visibility_view(payload)
        self.assertEqual(view["status"], VISIBLE)
        self.assertEqual(view["losses"], [])
        ticket, plan = self.ticket_with(payload)
        self.assertIsNone(exclusion(ticket, plan))

    def test_initially_hidden_is_excluded(self):
        raw = observation(self.ticket, visibility_trace_value="initially-hidden")
        payload = self.validated(raw)
        view = visibility_view(payload)
        self.assertEqual(view["status"], HIDDEN)
        self.assertEqual(view["losses"][0]["start"], 100)
        self.assertEqual(view["losses"][0]["end"], 150)
        ticket, plan = self.ticket_with(payload)
        self.assertEqual(exclusion(ticket, plan), "page initially hidden")

    def test_legacy_record_without_trace_is_marked_unknown(self):
        raw = observation(self.ticket)
        del raw["visibility"]
        payload = self.validated(raw)
        self.assertIsNone(payload["visibility"])
        view = visibility_view(payload)
        self.assertEqual(view["status"], UNKNOWN)
        self.assertFalse(view["evidence"])
        ticket, plan = self.ticket_with(payload)
        self.assertEqual(exclusion(ticket, plan), "visibility evidence missing")

    def test_legacy_hidden_opening_snapshot_still_marks_unknown(self):
        # The old client only captured the opening visibilityState. Per the
        # legacy rule that snapshot is not full-window evidence, so a legacy
        # record must stay unknown even when the opening state was hidden.
        raw = observation(self.ticket, visibility_trace_value="missing")
        raw["conditions"]["visibility"] = "hidden"
        payload = self.validated(raw)
        self.assertIsNone(payload["visibility"])
        view = visibility_view(payload)
        self.assertEqual(view["status"], UNKNOWN)
        self.assertEqual(view["reason"], "visibility evidence missing")
        self.assertEqual(view["losses"], [])
        ticket, plan = self.ticket_with(payload)
        self.assertEqual(exclusion(ticket, plan), "visibility evidence missing")

    def test_trace_without_events_is_insufficient_evidence(self):
        raw = observation(self.ticket)
        raw["visibility"] = {"initial": "visible", "start": 100, "end": 150, "events": []}
        payload = self.validated(raw)
        self.assertEqual(visibility_view(payload)["status"], UNKNOWN)


class VisibilityReleaseTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parent.parent / ".local"
        scratch.mkdir(exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.folder.cleanup)
        self.store = LaboratoryStore(Path(self.folder.name) / "lab.sqlite")
        self.plan = register(self.store, {
            "minimum": 1, "attempt_limit": 12, "scene": "manifest",
        })

    def record(self, mode="clean", elapsed=50):
        claimed = claim_sample(self.store, self.plan["id"])
        ticket = claimed["ticket"]
        raw = observation(ticket, elapsed=elapsed, visibility_trace_value=mode)
        result = settle_sample(
            self.store, ticket["id"], {"state": "complete", "payload": raw},
        )
        self.assertFalse(result["repeated"])
        with self.store.session() as session:
            stored_ticket = session.ticket(ticket["id"])
        return ticket, stored_ticket

    def review(self):
        return review_experiment(self.store, self.plan["id"])

    def test_interrupted_sample_excluded_but_evidence_archived_with_ranges(self):
        bad_claim, bad = self.record(mode="mid-loss", elapsed=100)
        report = self.review()["assessment"]
        self.assertEqual(report["outcome"], "insufficient")
        self.assertIn(bad["id"], report["samples"]["omitted"])
        self.assertEqual(
            report["samples"]["omitted"][bad["id"]],
            "foreground lost during measurement",
        )
        # The observation description carries the range for the workbench.
        described = next(item for item in self.review()["observations"] if item["id"] == bad["id"])
        self.assertEqual(described["visibility"]["status"], INTERRUPTED)
        self.assertTrue(described["visibility"]["losses"])

        archived = archive_evidence(self.store, self.plan["id"])
        entry = next(row for row in archived["visibility"] if row["sample"] == bad["id"])
        self.assertEqual(entry["visibility_status"], INTERRUPTED)
        self.assertEqual(entry["reason"], "foreground lost during measurement")
        loss = entry["losses"][0]
        self.assertAlmostEqual(loss["start"], 120.0)
        self.assertAlmostEqual(loss["end"], 175.0)
        self.assertAlmostEqual(loss["offset_start"], 20.0)
        self.assertAlmostEqual(loss["offset_end"], 75.0)
        # Raw transition evidence is preserved in the downloaded tickets.
        archived_ticket = next(t for t in archived["tickets"] if t["id"] == bad["id"])
        states = [event["state"] for event in archived_ticket["payload"]["visibility"]["events"]]
        self.assertEqual(states, ["visible", "hidden", "visible"])
        self.assertEqual(archived_ticket["visibility_review"]["visibility_status"], INTERRUPTED)

        # Collection stays open and issues a fresh comparable ticket.
        next_step = self.review()["next"]
        self.assertEqual(next_step["state"], "ready")
        replacement = claim_sample(self.store, self.plan["id"])["ticket"]
        self.assertIsNotNone(replacement)
        self.assertNotEqual(replacement["id"], bad["id"])

    def test_legacy_unknown_sample_waits_for_comparable_samples(self):
        old_claim, old = self.record(mode="missing")
        report = self.review()["assessment"]
        self.assertEqual(report["outcome"], "insufficient")
        self.assertEqual(report["samples"]["omitted"][old["id"]], "visibility evidence missing")
        archived = archive_evidence(self.store, self.plan["id"])
        entry = next(row for row in archived["visibility"] if row["sample"] == old["id"])
        self.assertEqual(entry["visibility_status"], UNKNOWN)
        self.assertEqual(entry["losses"], [])
        self.assertEqual(self.review()["next"]["state"], "ready")

    def test_clean_samples_cover_and_promotion_receipt_excludes_interrupted(self):
        bad_claim, bad = self.record(mode="mid-loss", elapsed=100)
        # Keep collecting until both arms have a clean, visible observation.
        for _ in range(8):
            view = self.review()
            if view["assessment"]["outcome"] == "eligible":
                break
            self.record(mode="clean")
        view = self.review()
        self.assertEqual(view["assessment"]["outcome"], "eligible", view["assessment"]["reason"])
        omitted = view["assessment"]["samples"]["omitted"]
        self.assertIn(bad["id"], omitted)

        head = promote(self.store, self.plan["id"], "trial", 0)
        self.assertEqual(head["build"], "indexed")
        with self.store.session() as session:
            receipt = session.deliveries("trial")[0]["details"]
        used = set(receipt["sample_ids"]["reference"]) | set(receipt["sample_ids"]["candidate"])
        self.assertNotIn(bad["id"], used)
        for sample_id in used:
            with self.store.session() as session:
                ticket = session.ticket(sample_id)
            self.assertEqual(
                visibility_view(ticket["payload"])["status"], VISIBLE,
            )

    def test_only_interrupted_samples_blocks_promotion(self):
        self.record(mode="mid-loss", elapsed=100)
        self.record(mode="initially-hidden")
        report = self.review()["assessment"]
        self.assertEqual(report["outcome"], "insufficient")
        with self.assertRaises(Conflict):
            promote(self.store, self.plan["id"], "trial", 0)
        with self.store.session() as session:
            from release.channels import channel_head
            self.assertEqual(channel_head(session, "trial")["build"], "classic")


if __name__ == "__main__":
    unittest.main()
