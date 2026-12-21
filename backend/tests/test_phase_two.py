import unittest

from campusflow.simulation import CounterDecision, RunConfig, simulate


def records(config, choice=None):
    trace = list(simulate(config, choice))
    frames = {row["frame"]["t"]: row["frame"] for row in trace[1:-1]}
    events = [event for row in trace[1:-1] for event in row["events"]]
    return trace, frames, events


class DisruptionTests(unittest.TestCase):
    def test_finance_closure_blocks_admission_and_uses_authorized_backup(self):
        config = RunConfig(incident="finance_closure")
        trace, frames, events = records(config)
        self.assertTrue(trace[-1]["all_completed"])
        closure = [e for e in events if e.get("status") == "closed"]
        self.assertEqual([(e["t"], e["office"], e["protocol"]) for e in closure], [(8, "finance", "subscribe")])
        self.assertTrue(any(e.get("status") == "open" and e["t"] == 26 for e in events))
        self.assertTrue(any(e["kind"] == "subscription" and e["performative"] == "SUBSCRIBE" for e in events))
        self.assertTrue(any(e["kind"] == "approved" and e["office"] == "affairs" for e in events))
        self.assertFalse(any(e["office"] == "finance" and e["kind"] in {"serving", "approved"} and 8 <= e["t"] < 26 for e in events))
        self.assertTrue(all(s["approvals"][-1] == "registrar" for s in frames[trace[-1]["duration"]]["students"]))
        self.assertTrue(any(e["kind"] == "replanned" and e.get("cause") == "closure" for e in events))

    def test_library_closure_reorders_and_static_run_preserves_route(self):
        adaptive = RunConfig(incident="library_closure", preset="peak", students=26)
        static = RunConfig(incident="library_closure", preset="peak", students=26, strategy="static")
        a, af, ae = records(adaptive)
        b, bf, be = records(static)
        self.assertTrue(a[-1]["all_completed"] and b[-1]["all_completed"])
        self.assertEqual(a[0]["profiles"], b[0]["profiles"])
        self.assertTrue(any(e["kind"] == "replanned" and e["plan"][0] == "finance" for e in ae))
        self.assertFalse(any(e["kind"] == "replanned" for e in be))
        self.assertGreater(af[a[-1]["duration"]]["metrics"]["on_time"], bf[b[-1]["duration"]]["metrics"]["on_time"])

    def test_surge_can_replan_without_an_office_closure(self):
        config = RunConfig(preset="peak", students=26)
        trace, frames, events = records(config)
        self.assertTrue(trace[-1]["all_completed"])
        changes = [event for event in events if event.get("cause") == "congestion"]
        self.assertTrue(changes)
        for change in changes:
            tick, student_id = change["t"], change["student"]
            before = next(student for student in frames[tick - 1]["students"] if student["id"] == student_id)
            after = next(student for student in frames[tick]["students"] if student["id"] == student_id)
            self.assertEqual(before["approvals"], after["approvals"])
            self.assertNotEqual(before["office"], after["office"])
            self.assertLessEqual(((after["x"] - before["x"]) ** 2 + (after["y"] - before["y"]) ** 2) ** 0.5, 44)

    def test_mandatory_registrar_closure_blocks_clearance(self):
        t, frames, events = records(RunConfig(incident="registrar_closure", deadline=45))
        final = frames[t[-1]["duration"]]
        self.assertFalse(t[-1]["all_completed"])
        self.assertEqual(final["metrics"]["blocked"], 14)
        self.assertEqual(final["metrics"]["on_time"], 0)
        self.assertFalse(any(e["kind"] == "completed" for e in events))
        self.assertTrue(all(set(student["approvals"]) == {"finance", "library"} for student in final["students"]))


class CounterTests(unittest.TestCase):
    def test_contract_net_yields_two_bids_and_defers_award_until_operator_choice(self):
        config = RunConfig(preset="peak", students=26, temporary_counter=True)
        requested, _, prior = records(config)
        tender = requested[-1]["decision"]
        self.assertIsNotNone(tender)
        self.assertEqual(tender["t"], 15)
        self.assertGreaterEqual(len(tender["proposals"]), 2)
        self.assertTrue(any(e["performative"] == "CFP" for e in prior))
        self.assertTrue(any(e["performative"] == "PROPOSE" for e in prior))
        self.assertFalse(any(e["performative"] == "ACCEPT_PROPOSAL" for e in prior))
        invalid, _, _ = records(config, CounterDecision("counter-1-finance", "approve"))
        self.assertEqual(requested, invalid)

        approved, frames, events = records(config, CounterDecision(tender["id"], "approve"))
        self.assertEqual(requested[:-1], approved[:len(requested) - 1])
        self.assertTrue(approved[-1]["all_completed"])
        self.assertEqual(len([e for e in events if e["performative"] == "ACCEPT_PROPOSAL"]), 1)
        self.assertTrue(any(e["performative"] == "REJECT_PROPOSAL" for e in events))
        winner = tender["winner"]
        sample = lambda minute: next(o for o in frames[minute]["offices"] if o["id"] == winner)
        self.assertEqual(sample(16)["admission_capacity"], 3)
        self.assertEqual(sample(31)["admission_capacity"], 2)
        for frame in frames.values():
            self.assertTrue(all(len(office["serving"]) <= office["capacity"] for office in frame["offices"]))
            self.assertLessEqual(sum(office["extra_until"] is not None for office in frame["offices"]), 1)

        declined, declined_frames, declined_events = records(config, CounterDecision(tender["id"], "decline"))
        self.assertTrue(declined[-1]["all_completed"])
        self.assertFalse(any(e["performative"] == "ACCEPT_PROPOSAL" for e in declined_events))
        self.assertTrue(all(office["extra_until"] is None for frame in declined_frames.values() for office in frame["offices"]))

    def test_counter_option_under_low_demand_needs_no_decision(self):
        t, _, events = records(RunConfig(students=4, temporary_counter=True))
        self.assertIsNone(t[-1]["decision"])
        self.assertTrue(t[-1]["all_completed"])
        self.assertFalse(any(e["performative"] == "CFP" for e in events))
