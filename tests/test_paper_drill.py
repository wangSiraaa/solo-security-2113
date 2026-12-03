"""Tests for the night-shift paper workflow: matching, calibration routes,
slot conflict, safety intervals, cell placement and the reusable entry."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from handback_drill.engine import Engine
from handback_drill.errors import DrillError
from handback_drill.paper import (
    DEFAULT_DRY_LINE,
    DEFAULT_SAFE_UPPER,
    PaperFlow,
    classify_interval,
    make_interval,
)
from handback_drill.paper_scenario import run_paper_scenario
from handback_drill.server import create_handler
from handback_drill.store import Store


class PaperRuleTest(unittest.TestCase):
    def setUp(self) -> None:
        fd, path = tempfile.mkstemp(suffix=".db")
        import os

        os.close(fd)
        os.unlink(path)
        self.db_path = path
        self.store = Store(path)
        self.engine = Engine(self.store)
        self.engine.reset("empty")
        self.flow = PaperFlow(self.store, self.engine)
        self.flow.reset_paper()
        self.flow.register_bench({"id": "BENCH-01", "cabinets": ["A", "B"], "tick": 0})
        self.flow.register_cell({"id": "NT-1", "kind": "normal", "label": "常温1", "tick": 0})
        self.flow.register_cell({"id": "DRY-1", "kind": "dry", "label": "干燥1", "tick": 0})

    def tearDown(self) -> None:
        self.store.close()
        for suffix in ("", "-wal", "-shm"):
            Path(self.db_path + suffix).unlink(missing_ok=True)

    def receipt(self, rid: str, cabinet: str, tick: int, items: list[dict]) -> None:
        self.flow.register_receipt(
            {"id": rid, "cabinet": cabinet, "delivered_tick": tick, "items": items}
        )

    def test_interval_classification_boundaries(self) -> None:
        inside = make_interval(11.9, 0.05)  # high 11.95
        self.assertEqual(classify_interval(inside), "normal")
        cross = make_interval(11.85, 0.55)  # [11.30, 12.40]
        self.assertEqual(cross["explicit_upper_bound"], 12.4)
        self.assertEqual(classify_interval(cross), "crosses_boundary")
        dry = make_interval(14.6, 0.10)  # low 14.50
        self.assertEqual(classify_interval(dry, DEFAULT_SAFE_UPPER, DEFAULT_DRY_LINE), "dry_required")
        # Exactly on the safety line is still inside (high <= limit).
        on_line = make_interval(12.0, 0.0)
        self.assertEqual(classify_interval(on_line), "normal")

    def test_morning_scale_cannot_issue_night_slip(self) -> None:
        self.flow.register_strip({"id": "P1", "title": "试纸", "allowed_error": 0.5, "tick": 4})
        self.flow.register_instrument({
            "id": "M-AM", "kind": "meter", "name": "早班表", "tick": 0,
            "prior_calibration": {"id": "CAL-AM", "shift": "早班",
                                  "valid_from_tick": 0, "valid_through_tick": 3,
                                  "error_bound": 0.15},
            "allowed_locations": ["BENCH-01"],
        })
        self.flow.register_instrument({"id": "S1", "kind": "slice", "name": "标片", "verified": False})
        self.receipt("R1", "A", 4, [
            {"instrument_no": "M-AM", "kind": "meter"},
            {"instrument_no": "S1", "kind": "slice"},
        ])
        result = self.flow.inspect_at_entry({
            "request_id": "REQ-1", "strip_id": "P1", "beat": 4, "observation": 9.0,
            "meter_id": "M-AM", "slice_id": "S1", "route": "meter",
        })
        self.assertEqual(result["decision"], "no_calibration")
        self.assertEqual(result["order"]["disposition"], "under_inspected")
        self.assertIsNone(result["order"]["slip_no"])
        self.assertEqual(self.flow.list_placements(), [])
        todo = self.flow.list_todos()[0]
        self.assertEqual(todo["kind"], "missing_applicable_calibration")
        self.assertIn("早班", result["order"]["payload_obj"]["reason"])

    def test_route_b_wide_interval_inside_belt_issues_slip_without_slot(self) -> None:
        self.flow.register_strip({"id": "P2", "title": "宽区间纸样", "allowed_error": 0.8})
        self.flow.register_instrument({
            "id": "S-REF", "kind": "slice", "name": "已验标片", "verified": True,
            "verification": {"id": "VR-1"}, "interval_halfwidth": 0.55,
            "allowed_locations": ["BENCH-01"],
        })
        self.receipt("R1", "A", 4, [
            {"instrument_no": "MX", "kind": "meter"},
            {"instrument_no": "S-REF", "kind": "slice"},
        ])
        result = self.flow.inspect_at_entry({
            "request_id": "REQ-2", "strip_id": "P2", "beat": 4, "observation": 11.0,
            "slice_id": "S-REF", "route": "reference",
        })
        self.assertEqual(result["decision"], "normal")
        self.assertEqual(result["order"]["disposition"], "done_placed_normal")
        self.assertEqual(result["order"]["cell_id"], "NT-1")
        self.assertTrue(result["order"]["slip_no"])
        # Route B does not touch the unique calibration slot.
        self.assertEqual(self.flow.slot_occupants(), [])
        self.assertEqual(len(self.flow.list_placements()), 1)

    def test_route_b_crossing_interval_goes_to_retest(self) -> None:
        self.flow.register_strip({"id": "P3", "title": "跨线纸样", "allowed_error": 0.8})
        self.flow.register_instrument({
            "id": "S-REF", "kind": "slice", "verified": True,
            "verification": {"id": "VR-1"}, "interval_halfwidth": 0.55,
        })
        self.receipt("R1", "A", 4, [
            {"instrument_no": "MX", "kind": "meter"},
            {"instrument_no": "S-REF", "kind": "slice"},
        ])
        result = self.flow.inspect_at_entry({
            "request_id": "REQ-3", "strip_id": "P3", "beat": 4, "observation": 11.7,
            "slice_id": "S-REF", "route": "reference",
        })
        self.assertEqual(result["decision"], "crosses_boundary")
        self.assertEqual(result["order"]["disposition"], "retest_required")
        self.assertIsNone(result["order"]["slip_no"])
        self.assertEqual(self.flow.list_placements(), [])
        self.assertTrue(any(t["kind"] == "retest_cross_boundary" for t in self.flow.list_todos()))

    def test_slot_conflict_postpones_booking_then_clamp_calibrates_and_near_boundary_passes(self) -> None:
        self.flow.register_cell({"id": "NT-2", "kind": "normal", "label": "常温2", "tick": 4})
        self.flow.register_strip({"id": "P-BOOK", "title": "约夹窄误差件", "allowed_error": 0.15})
        self.flow.register_strip({"id": "P-NEAR", "title": "近边界件", "allowed_error": 0.5})
        self.flow.register_instrument({
            "id": "M7", "kind": "meter", "name": "转柜表",
            "prior_calibration": {"id": "CAL-AM", "shift": "早班",
                                  "valid_from_tick": 0, "valid_through_tick": 3, "error_bound": 0.15},
        })
        self.receipt("R-B", "B", 4, [
            {"instrument_no": "M7", "kind": "meter"},
            {"instrument_no": "S21", "kind": "slice"},
        ])
        self.flow.register_instrument({"id": "S21", "kind": "slice", "verified": True,
                                      "verification": {"id": "V"}, "interval_halfwidth": 0.55})
        self.flow.create_booking({"id": "BK1", "strip_id": "P-BOOK", "beat": 4})

        with self.assertRaises(DrillError) as ctx:
            self.flow.reserve_slot("BENCH-01", 4, "meter_calibration", "M7", order_id="CAL1")
        self.assertEqual(ctx.exception.code, "slot_booking_conflict")

        self.flow.postpone_booking("BK1", 5, "槽被标定占用")
        cal = self.flow.calibrate_meter({
            "order_id": "CAL1", "meter_id": "M7", "beat": 4,
            "calibration_id": "CAL-PM", "error_bound": 0.10,
        })
        self.assertEqual(cal["order"]["disposition"], "done_calibrated")
        occupants = self.flow.slot_occupants(4)
        self.assertEqual(len(occupants), 1)
        self.assertEqual(occupants[0]["occupant_id"], "M7")

        near = self.flow.inspect_at_entry({
            "request_id": "REQ-NEAR", "order_id": "O-NEAR", "strip_id": "P-NEAR",
            "beat": 4, "observation": 11.85, "meter_id": "M7", "slice_id": "S21", "route": "meter",
        })
        self.assertEqual(near["decision"], "normal")
        self.assertEqual(near["order"]["cell_id"], "NT-1")
        self.assertAlmostEqual(near["interval"]["high"], 11.95)

        # Beat 5: the postponed booking uses the free slot for direct clamp verify.
        occ5 = self.flow.reserve_slot("BENCH-01", 5, "clamp_verify", "P-BOOK",
                                      order_id="O-BOOK5", booking_id="BK1")
        booked = self.flow.inspect_at_entry({
            "request_id": "REQ-BOOK5", "order_id": "O-BOOK5", "strip_id": "P-BOOK",
            "beat": 5, "observation": 9.6, "route": "standard_clamp_direct",
            "slot_occupancy_id": occ5["id"], "booking_id": "BK1",
            "meter_id": "M7", "slice_id": "S21",
        })
        self.assertEqual(booked["order"]["disposition"], "done_placed_normal")
        self.assertEqual(booked["order"]["cell_id"], "NT-2")  # NT-1 already signed by P-NEAR
        self.flow.complete_booking("BK1", 5)
        self.assertEqual(self.flow.get_booking("BK1")["status"], "completed")

    def test_cross_cabinet_slice_rejected_then_pair_restored(self) -> None:
        self.flow.register_strip({"id": "P-FAR", "title": "远读件", "allowed_error": 0.5})
        self.flow.register_instrument({
            "id": "M7", "kind": "meter",
            "prior_calibration": {"id": "CAL-PM", "shift": "晚班",
                                  "valid_from_tick": 4, "valid_through_tick": 10, "error_bound": 0.10},
        })
        self.flow.register_instrument({"id": "S21", "kind": "slice", "verified": True})
        self.flow.register_instrument({"id": "S22", "kind": "slice", "verified": True})
        self.receipt("R-A-1", "A", 1, [{"instrument_no": "M7", "kind": "meter"},
                                        {"instrument_no": "S11", "kind": "slice"}])
        self.receipt("R-B-4", "B", 4, [{"instrument_no": "M7", "kind": "meter"},
                                        {"instrument_no": "S21", "kind": "slice"}])
        self.receipt("R-B-5", "B", 5, [{"instrument_no": "S22", "kind": "slice"},
                                        {"instrument_no": "M8", "kind": "meter"}])
        resolved = self.flow.resolve_match("BENCH-01", 6, claimed_meter="M7", claimed_slice="S22")
        self.assertEqual(resolved["status"], "mismatch_restored")
        self.assertEqual(resolved["mismatch_detail"]["slice_actual_cabinets"], ["B"])
        self.assertEqual(resolved["slice_id"], "S21")

        result = self.flow.inspect_at_entry({
            "request_id": "REQ-FAR", "order_id": "O-FAR", "strip_id": "P-FAR",
            "beat": 6, "observation": 7.4, "meter_id": "M7", "slice_id": "S22",
            "route": "meter", "on_mismatch": "restore_facts",
        })
        self.assertEqual(result["match"]["status"], "mismatch_restored")
        self.assertEqual(result["order"]["disposition"], "done_placed_normal")
        self.assertEqual(result["order"]["cell_id"], "NT-1")

        with self.assertRaises(DrillError) as ctx:
            self.flow.resolve_match("BENCH-01", 6, claimed_meter="M7", claimed_slice="S22",
                                     on_mismatch="reject")
        self.assertEqual(ctx.exception.code, "resource_match_mismatch")

    def test_dry_cell_sign_then_same_reading_awaits_cell(self) -> None:
        self.flow.register_strip({"id": "P-DRY", "title": "须干燥", "allowed_error": 0.5})
        self.flow.register_instrument({
            "id": "M7", "kind": "meter",
            "prior_calibration": {"id": "CAL-PM", "shift": "晚班",
                                  "valid_from_tick": 4, "valid_through_tick": 10, "error_bound": 0.10},
        })
        self.receipt("R1", "B", 4, [{"instrument_no": "M7", "kind": "meter"},
                                     {"instrument_no": "S21", "kind": "slice"}])
        first = self.flow.inspect_at_entry({
            "request_id": "REQ-DRY-1", "order_id": "O-DRY-1", "strip_id": "P-DRY",
            "beat": 6, "observation": 14.6, "meter_id": "M7", "route": "meter",
        })
        self.assertEqual(first["order"]["disposition"], "done_placed_dry")
        self.assertEqual(first["order"]["cell_id"], "DRY-1")
        self.assertEqual(self.flow.get_cell("DRY-1")["status"], "in_use")

        self.flow.set_cell_status("DRY-1", "in_use", "重复登记前置忙")
        second = self.flow.inspect_at_entry({
            "request_id": "REQ-DRY-2", "order_id": "O-DRY-2", "strip_id": "P-DRY",
            "beat": 6, "observation": 14.6, "meter_id": "M7", "route": "meter",
        })
        self.assertEqual(second["order"]["disposition"], "awaiting_cell")
        self.assertIsNone(second["order"]["cell_id"])
        self.assertTrue(any(t["kind"] == "drying_cell_pending" and t["status"] == "open"
                            for t in self.flow.list_todos()))
        self.assertEqual(len([p for p in self.flow.list_placements() if p["cell_id"] == "DRY-1"]), 1)

    def test_idempotent_inspect_returns_same_order(self) -> None:
        self.flow.register_strip({"id": "P1", "title": "试纸", "allowed_error": 0.5})
        self.flow.register_instrument({
            "id": "M7", "kind": "meter",
            "prior_calibration": {"id": "CAL-PM", "shift": "晚班",
                                  "valid_from_tick": 4, "valid_through_tick": 10, "error_bound": 0.10},
        })
        self.flow.register_instrument({"id": "S21", "kind": "slice", "verified": True})
        self.receipt("R1", "A", 4, [{"instrument_no": "M7", "kind": "meter"},
                                     {"instrument_no": "S21", "kind": "slice"}])
        payload = {"request_id": "REQ-IDEM", "strip_id": "P1", "beat": 4,
                   "observation": 10.0, "meter_id": "M7", "slice_id": "S21", "route": "meter"}
        first = self.flow.inspect_at_entry(payload)
        second = self.flow.inspect_at_entry(payload)
        self.assertFalse(first.get("replayed", False))
        self.assertTrue(second["replayed"])
        self.assertEqual(first["order"]["id"], second["order"]["id"])
        self.assertEqual(len(self.flow.list_orders()), 1)
        self.assertEqual(len(self.flow.list_placements()), 1)


class PaperScenarioEndToEndTest(unittest.TestCase):
    def test_prescribed_scenario_all_checks_pass_and_persists(self) -> None:
        path = tempfile.mktemp(suffix=".db")
        try:
            result = run_paper_scenario(path)
            self.assertTrue(result["ok"], [c for c in result["checks"] if not c["ok"]])
            self.assertEqual(result["summary"]["checks_passed"], result["summary"]["checks_total"])
            board = result["board"]
            self.assertIn("4", board["by_beat"])
            beat4 = board["by_beat"]["4"]
            self.assertTrue(any(s["occupant_id"] == "YQ-M-007" for s in beat4["slot_occupants"]))
            self.assertTrue(any(p["order_id"] == "DOC-PNEAR-01" and p["cell_id"] == "NT-01"
                                for p in beat4["placements"]))
            dest = {o["id"]: o["disposition"] for o in board["orders"]}
            self.assertEqual(dest["DOC-CAL-01"], "done_calibrated")
            self.assertEqual(dest["DOC-PBOOK-4"], "under_inspected_postponed")
            self.assertEqual(dest["DOC-PNEAR-01"], "done_placed_normal")
            self.assertEqual(dest["DOC-PDRY-2"], "awaiting_cell")
            self.assertEqual(dest["DOC-PNEW-1"], "under_inspected")
            self.assertEqual(dest["DOC-PNEW-2"], "retest_required")
            self.assertTrue(result["reopen_check"]["ok"])
        finally:
            for suffix in ("", "-wal", "-shm"):
                Path(path + suffix).unlink(missing_ok=True)


class PaperHttpEntryTest(unittest.TestCase):
    def test_http_paper_routes_and_inspect_entry(self) -> None:
        fd, path = tempfile.mkstemp(suffix=".db")
        import os

        os.close(fd)
        os.unlink(path)
        store = Store(path)
        engine = Engine(store)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(engine))
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"

        def call(method: str, route: str, body: dict | None = None) -> dict:
            data = None if body is None else json.dumps(body).encode()
            req = urllib.request.Request(
                base + route, data=data, method=method,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode())

        try:
            run = call("POST", "/api/paper/scenario/run", {})
            self.assertTrue(run["ok"], [c for c in run["checks"] if not c["ok"]])
            board = call("GET", "/api/paper/board?beat=4")["board"]
            self.assertTrue(any(s["occupant_id"] == "YQ-M-007"
                                for s in board["by_beat"]["4"]["slot_occupants"]))
            state = call("GET", "/api/paper/state")["paper"]
            self.assertGreaterEqual(len(state["orders"]), 10)

            # The same HTTP entry accepts a brand-new ad-hoc inspection.
            call("POST", "/api/paper/strips",
                 {"id": "P-HTTP-NEW", "title": "HTTP新批", "allowed_error": 0.5})
            call("POST", "/api/paper/cells",
                 {"id": "NT-HTTP", "kind": "normal", "label": "HTTP常温"})
            call("POST", "/api/paper/instruments", {
                "id": "M-HTTP", "kind": "meter", "name": "HTTP表",
                "calibrations": [{"id": "CAL-HTTP", "shift": "晚班",
                                  "valid_from_tick": 8, "valid_through_tick": 20,
                                  "error_bound": 0.1}],
                "allowed_locations": ["BENCH-01"]})
            call("POST", "/api/paper/receipts", {
                "id": "RCP-HTTP", "cabinet": "A", "delivered_tick": 8,
                "items": [{"instrument_no": "M-HTTP", "kind": "meter"}]})
            out = call("POST", "/api/paper/inspect", {
                "request_id": "REQ-HTTP-1", "strip_id": "P-HTTP-NEW", "beat": 8,
                "observation": 10.5, "meter_id": "M-HTTP", "route": "meter"})
            self.assertEqual(out["order"]["disposition"], "done_placed_normal")
            self.assertEqual(out["order"]["cell_id"], "NT-HTTP")
        finally:
            httpd.shutdown()
            httpd.server_close()
            store.close()
            for suffix in ("", "-wal", "-shm"):
                Path(path + suffix).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
