"""空档补台领域规则与服务流转的回归测试。

运行：
    cd backend && .venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault(
    "WORKBENCH_DB",
    os.path.join(tempfile.mkdtemp(prefix="cover-workflow-test-"), "workbench.sqlite3"),
)

from app.cover_domain import evaluate_candidate  # noqa: E402
from app.services.cover_workflow import cover_workflow_service as service  # noqa: E402
from app.store import store  # noqa: E402

SLOT_ID = "SLOT-1900-GAP04"
ORIGINAL_ID = "CAND-ORIG-SHORT"
BACKUP_ID = "CAND-BACKUP-DUET"
MANAGER = {"id": "SM-001", "name": "沈舞监", "role": "舞监"}
PLANNER = {"id": "PLAN-001", "name": "策划员", "role": "planner"}


class CoverWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        service.reset_state()

    def test_seed_scenario_has_two_authorized_qualified_groups(self) -> None:
        state = service.get_state()
        slot = next(item for item in state["slots"] if item["id"] == SLOT_ID)
        self.assertEqual(slot["available_minutes"], 4.0)
        self.assertEqual(slot["next_ceremony"]["start_label"], "19:04")
        self.assertEqual(len(state["candidates"]), 2)
        self.assertTrue(all(item["sm_authorized"] for item in state["candidates"]))
        self.assertTrue(all(item["on_site"] for item in state["candidates"]))

        evaluations = [evaluate_candidate(item, slot) for item in state["candidates"]]
        by_id = {item["candidate_id"]: item for item in evaluations}
        self.assertEqual(by_id[ORIGINAL_ID]["required_minutes"], 3.5)
        self.assertEqual(by_id[ORIGINAL_ID]["buffer_minutes"], 0.5)
        self.assertEqual(by_id[ORIGINAL_ID]["occupied_end_label"], "19:03:30")
        self.assertEqual(by_id[BACKUP_ID]["required_minutes"], 3.0)
        self.assertEqual(by_id[BACKUP_ID]["buffer_minutes"], 1.0)
        self.assertTrue(all(item["fits"] for item in evaluations))

    def test_checkin_alone_does_not_grant_stage_qualification(self) -> None:
        state = service.get_state()
        slot = next(item for item in state["slots"] if item["id"] == SLOT_ID)
        candidate = dict(state["candidates"][0])
        candidate["sm_authorized"] = False
        candidate["qualification_status"] = "registered_only"
        evaluation = evaluate_candidate(candidate, slot)
        self.assertFalse(evaluation["fits"])
        self.assertTrue(any("报到" in blocker for blocker in evaluation["blockers"]))
        self.assertTrue(any("舞监核准" in blocker for blocker in evaluation["blockers"]))

    def test_only_live_rehearsal_operator_can_start(self) -> None:
        result = service.auto_cover(SLOT_ID, PLANNER, idempotency_key="denied-1")
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("permission_denied"))
        self.assertIn("只有负责现场彩排", result["message"])
        state = service.get_state()
        self.assertEqual(state["rounds"], [])
        self.assertEqual(state["slots"][0]["status"], "open")

    def test_default_policy_selects_original_short_and_issues_one_cue(self) -> None:
        auto = service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-default-1")
        self.assertTrue(auto["ok"], auto["message"])
        round_obj = auto["round"]
        receipt = auto["receipt"]
        self.assertEqual(round_obj["selected_candidate_id"], ORIGINAL_ID)
        self.assertEqual(round_obj["selection_policy"], "program_fidelity")
        self.assertEqual(receipt["schedule"]["required_minutes"], 3.5)
        self.assertEqual(receipt["schedule"]["buffer_minutes"], 0.5)

        # 同一幂等键重试必须取回原轮次和原回执。
        replay = service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-default-1")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["round"]["id"], round_obj["id"])
        self.assertEqual(replay["receipt"]["id"], receipt["id"])

        # 轮次重试接口同样不重新选组。
        retry = service.retry_round(round_obj["id"], MANAGER)
        self.assertTrue(retry["replayed"])
        self.assertEqual(retry["round"]["id"], round_obj["id"])

        # 后来编辑节目单候选，不改变冻结轮次/回执。
        edited = service.update_candidate(
            ORIGINAL_ID,
            {"duration_minutes": 5, "title": "后来编辑的五分钟完整版"},
        )
        self.assertTrue(edited["ok"])
        self.assertEqual(edited["candidate"]["duration_minutes"], 5.0)
        snapshot_retry = service.retry_round(round_obj["id"], MANAGER)
        self.assertEqual(
            snapshot_retry["round"]["selected_candidate"]["duration_minutes"], 3.0
        )
        self.assertEqual(
            snapshot_retry["receipt"]["schedule"]["required_minutes"], 3.5
        )

        cue_result = service.issue_opening_cue(receipt["id"], MANAGER)
        self.assertTrue(cue_result["ok"], cue_result["message"])
        cue = cue_result["cue"]
        self.assertEqual(cue["status"], "valid")
        self.assertEqual(cue["slot_id"], SLOT_ID)
        self.assertEqual(cue["program_snapshot"]["id"], ORIGINAL_ID)
        self.assertEqual(cue["receipt_id"], receipt["id"])
        self.assertIn("19:04", cue["continuation"])
        self.assertIn("新人交换戒指", cue["continuation"])

        cue_retry = service.issue_opening_cue(receipt["id"], MANAGER)
        self.assertTrue(cue_retry["replayed"])
        self.assertEqual(cue_retry["cue"]["id"], cue["id"])

        state = service.get_state()
        valid_cues = [
            item for item in state["cues"]
            if item["slot_id"] == SLOT_ID and item["status"] == "valid"
        ]
        self.assertEqual(len(valid_cues), 1)
        consumed_receipt = next(item for item in state["receipts"] if item["id"] == receipt["id"])
        self.assertEqual(consumed_receipt["status"], "consumed")
        self.assertEqual(state["slots"][0]["status"], "cued")

    def test_max_buffer_policy_can_select_backup(self) -> None:
        result = service.auto_cover(
            SLOT_ID,
            MANAGER,
            idempotency_key="test-buffer-1",
            selection_policy="max_buffer",
        )
        self.assertTrue(result["ok"], result["message"])
        self.assertEqual(result["round"]["selected_candidate_id"], BACKUP_ID)
        schedule = result["receipt"]["schedule"]
        self.assertEqual(schedule["required_minutes"], 3.0)
        self.assertEqual(schedule["buffer_minutes"], 1.0)
        self.assertEqual(schedule["occupied_end_label"], "19:03")

    def test_unselected_backup_can_apply_to_next_slot(self) -> None:
        auto = service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-apply-1")
        self.assertTrue(auto["ok"], auto["message"])
        round_id = auto["round"]["id"]

        application = service.apply_next_slot(
            BACKUP_ID,
            source_round_id=round_id,
            operator={"name": "候补领队", "role": "program_leader"},
        )
        self.assertTrue(application["ok"], application["message"])
        app = application["application"]
        self.assertEqual(app["status"], "已报名")
        self.assertEqual(app["slot_id"], "SLOT-2030-GAP06")
        self.assertTrue(app["evaluation"]["fits"])
        self.assertEqual(app["evaluation"]["occupied_end_label"], "20:33")
        self.assertEqual(app["evaluation"]["next_ceremony_start_label"], "20:36")
        self.assertIsNotNone(app["source_schedule"])
        self.assertEqual(app["source_schedule"]["next_ceremony_start_label"], "19:04")

        duplicate = service.apply_next_slot(
            BACKUP_ID, source_round_id=round_id
        )
        self.assertTrue(duplicate["replayed"])
        self.assertEqual(duplicate["application"]["id"], app["id"])

    def test_selected_group_cannot_register_as_unselected(self) -> None:
        auto = service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-selected-apply-1")
        result = service.apply_next_slot(
            ORIGINAL_ID, source_round_id=auto["round"]["id"]
        )
        self.assertFalse(result["ok"])
        self.assertIn("已获本轮补位", result["message"])

    def test_both_groups_failing_returns_reason_and_waits_for_next_ceremony(self) -> None:
        # 把同一个四分钟窗口压缩为两分钟，两组含撤换总时长都无法放入。
        with store.edit(service.MODULE):
            state = store.rows(service.MODULE)[0]
            slot = next(item for item in state["slots"] if item["id"] == SLOT_ID)
            slot["available_minutes"] = 2.0
            slot["end_label"] = "19:02"
            slot["next_ceremony"]["start_minute"] = 19 * 60 + 2
            slot["next_ceremony"]["start_label"] = "19:02"

        result = service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-failure-1")
        self.assertFalse(result["ok"])
        self.assertIn("两组候选均无法", result["message"])
        self.assertIn("19:02", result["message"])
        self.assertEqual(result["round"]["status"], "failed")
        self.assertIsNone(result["round"]["receipt_id"])

        state = service.get_state()
        self.assertEqual(state["receipts"], [])
        self.assertEqual(state["cues"], [])
        failed_slot = next(item for item in state["slots"] if item["id"] == SLOT_ID)
        self.assertEqual(failed_slot["status"], "failed")

        # 失败轮不能被伪装成成功回执领取提示。
        cue_result = service.issue_opening_cue("RCPT-0001", MANAGER)
        self.assertFalse(cue_result["ok"])

    def test_history_records_are_not_deleted_by_cancellation(self) -> None:
        state = service.get_state()
        kinds = {item["kind"] for item in state["history"]}
        self.assertIn("performance_started", kinds)
        self.assertIn("rehearsal_started", kinds)
        self.assertIn("program_suspended", kinds)
        suspended = next(item for item in state["history"] if item["kind"] == "program_suspended")
        self.assertEqual(suspended["snapshot"] if "snapshot" in suspended else suspended["retained_version"], "PROG-ENT001-V2-FULL")

        service.auto_cover(SLOT_ID, MANAGER, idempotency_key="test-history-1")
        state = service.get_state()
        self.assertTrue(any(item["id"] == "HIST-003" for item in state["history"]))
        self.assertTrue(any(item["kind"] == "auto_cover_selected" for item in state["history"]))


if __name__ == "__main__":
    unittest.main()
