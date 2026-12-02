"""空档补台领域服务：编排补位轮次、回执、开场提示和下一档报名。

状态以单个聚合文档保存在既有 SQLite 模块仓库的 ``cover_workflow`` 记录中。
轮次创建时冻结候选节目快照，因此节目单之后被编辑不会改变同一轮人选。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from app.cover_domain import (
    build_initial_cover_state,
    evaluate_candidate,
    format_minutes,
    normalize_role,
    operator_snapshot,
    select_candidate,
)
from app.store import store

MODULE = "cover_workflow"

CANDIDATE_EDITABLE_FIELDS = {
    "group_name",
    "display_name",
    "title",
    "variant",
    "program_version",
    "location",
    "readiness",
    "duration_minutes",
    "turnover_minutes",
    "sm_authorized",
    "on_site",
    "qualification_status",
    "priority",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ok_result(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": True, "message": message, **extra}


def fail_result(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "message": message, **extra}


class CoverWorkflowService:
    """空档补台核验与流程彩排提示的应用服务。"""

    MODULE = MODULE

    def get_state(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        if not rows:
            self.reset_state()
            rows = store.rows(self.MODULE)
        return deepcopy(rows[0])

    def reset_state(self) -> dict[str, Any]:
        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            records.clear()
            records.append(build_initial_cover_state())
            return deepcopy(records[0])

    @staticmethod
    def _find(items: list[dict[str, Any]], item_id: str) -> dict[str, Any] | None:
        return next((item for item in items if item.get("id") == item_id or item.get("number") == item_id), None)

    def _append_history(
        self,
        state: dict[str, Any],
        *,
        kind: str,
        title: str,
        ref_id: str,
        status: str,
        note: str,
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sequence = state.setdefault("sequence", {})
        sequence["history"] = int(sequence.get("history", len(state.get("history", [])))) + 1
        event = {
            "id": f"HIST-{sequence['history']:03d}",
            "kind": kind,
            "ref_id": ref_id,
            "title": title,
            "status": status,
            "occurred_at": now_iso(),
            "note": note,
        }
        if snapshot is not None:
            event["snapshot"] = deepcopy(snapshot)
        state.setdefault("history", []).append(event)
        return event

    def _replay_round(
        self,
        state: dict[str, Any],
        round_obj: dict[str, Any],
        *,
        message: str | None = None,
    ) -> dict[str, Any]:
        receipt = self._find(state.get("receipts", []), round_obj.get("receipt_id") or "") if round_obj.get("receipt_id") else None
        cue = self._find(state.get("cues", []), round_obj.get("cue_id") or "") if round_obj.get("cue_id") else None
        return ok_result(
            message or "同一轮补位已取回原回执和开场资格；人选以轮次快照为准，未跟随后来编辑过的节目单改变。",
            replayed=True,
            round=deepcopy(round_obj),
            receipt=deepcopy(receipt),
            cue=deepcopy(cue),
        )

    def auto_cover(
        self,
        slot_id: str,
        operator: dict[str, Any] | None = None,
        *,
        idempotency_key: str | None = None,
        selection_policy: str | None = None,
    ) -> dict[str, Any]:
        operator_info, permission_error = operator_snapshot(operator)
        if permission_error:
            return fail_result(permission_error, permission_denied=True)

        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            if not records:
                records.append(build_initial_cover_state())
            state = records[0]

            slot = self._find(state.get("slots", []), slot_id)
            if slot is None:
                return fail_result(f"空档 {slot_id} 不存在")

            # 幂等键优先：超时后两个页面用同一 key 重试，必须取回同一轮。
            if idempotency_key:
                existing = next(
                    (item for item in state.get("rounds", []) if item.get("idempotency_key") == idempotency_key),
                    None,
                )
                if existing is not None:
                    if existing.get("slot_id") != slot_id:
                        return fail_result("幂等键已用于另一个空档，不能跨空档复用")
                    return self._replay_round(state, existing)

            # 每个空档只允许一个有效补位轮次；普通重复点击/页面重试返回原轮。
            active_round_id = slot.get("active_round_id")
            if active_round_id:
                existing = self._find(state.get("rounds", []), active_round_id)
                if existing is not None:
                    if existing.get("status") == "failed":
                        return fail_result(
                            "该空档本轮自动补位已失败；流程彩排应等待下一项已确认仪式，"
                            "不能在同一四分钟空档重复占台。",
                            round=deepcopy(existing),
                            failure=existing.get("failure"),
                        )
                    return self._replay_round(state, existing)

            try:
                evaluations, selected_eval, policy = select_candidate(
                    state, slot, selection_policy
                )
            except ValueError as exc:
                return fail_result(str(exc))

            sequence = state.setdefault("sequence", {})
            sequence["round"] = int(sequence.get("round", 0)) + 1
            round_number = sequence["round"]
            round_id = f"COVER-R{round_number:04d}"
            request_key = idempotency_key or f"auto-cover:{slot_id}:{round_id}"
            created_at = now_iso()

            candidate_snapshots = deepcopy(state.get("candidates", []))
            evaluation_payload = [deepcopy(item) for item in evaluations]

            if selected_eval is None:
                reasons = [
                    f"{item['group_name']}：{'；'.join(item['blockers'])}"
                    for item in evaluations
                    if not item["fits"]
                ]
                failure_reason = (
                    "两组候选均无法在剩余时间内完成上台（总时间均含撤换，且不得挤占"
                    f"{slot['next_ceremony']['start_label']}的已确认仪式节点）。"
                    f" 核验明细：{' | '.join(reasons)}"
                )
                round_obj = {
                    "id": round_id,
                    "slot_id": slot_id,
                    "idempotency_key": request_key,
                    "status": "failed",
                    "selection_policy": policy,
                    "created_at": created_at,
                    "initiated_by": operator_info,
                    "slot_snapshot": deepcopy(slot),
                    "candidate_snapshots": candidate_snapshots,
                    "evaluations": evaluation_payload,
                    "selected_candidate_id": None,
                    "receipt_id": None,
                    "cue_id": None,
                    "failure": {
                        "reason": failure_reason,
                        "next_ceremony": deepcopy(slot.get("next_ceremony")),
                    },
                }
                state.setdefault("rounds", []).append(round_obj)
                slot["status"] = "failed"
                slot["active_round_id"] = round_id
                self._append_history(
                    state,
                    kind="cover_failed",
                    title=f"{slot['code']} 自动补位失败",
                    ref_id=slot_id,
                    status="补位失败",
                    note=failure_reason,
                )
                return fail_result(
                    failure_reason,
                    round=deepcopy(round_obj),
                    failure=round_obj["failure"],
                    state=deepcopy(state),
                )

            selected_candidate = self._find(state["candidates"], selected_eval["candidate_id"])
            assert selected_candidate is not None
            next_ceremony = slot["next_ceremony"]
            schedule = {
                "slot_id": slot_id,
                "slot_code": slot["code"],
                "slot_start_label": slot["start_label"],
                "slot_available_minutes": float(slot["available_minutes"]),
                "slot_window_end_label": slot["end_label"],
                "performance_duration_minutes": selected_eval["duration_minutes"],
                "turnover_minutes": selected_eval["turnover_minutes"],
                "required_minutes": selected_eval["required_minutes"],
                "performance_window_label": selected_eval["performance_window_label"],
                "occupied_end_label": selected_eval["occupied_end_label"],
                "buffer_minutes": selected_eval["buffer_minutes"],
                "buffer_label": selected_eval["buffer_label"],
                "next_ceremony_id": next_ceremony["id"],
                "next_ceremony_name": next_ceremony["name"],
                "next_ceremony_start_label": next_ceremony["start_label"],
                "next_ceremony_status": next_ceremony["status"],
                "fits_next_ceremony": bool(selected_eval["fits"]),
                "time_rule": "补位总时间含换台/布置撤换；占用结束不得晚于下一个已确认仪式开场。",
            }

            sequence["receipt"] = int(sequence.get("receipt", 0)) + 1
            receipt_number = f"CB-RCPT-20261202-{sequence['receipt']:03d}"
            receipt_id = f"RCPT-{sequence['receipt']:04d}"
            receipt = {
                "id": receipt_id,
                "number": receipt_number,
                "round_id": round_id,
                "slot_id": slot_id,
                "status": "issued",
                "created_at": created_at,
                "issued_by": operator_info,
                "selected_candidate": deepcopy(selected_candidate),
                "evaluation": deepcopy(selected_eval),
                "schedule": schedule,
                "uniqueness": {
                    "slot_id": slot_id,
                    "one_valid_opening_cue": True,
                    "rule": "同一空档只能发出一条有效开场提示；重试返回原提示。",
                },
                "cue_id": None,
                "consumed_at": None,
            }
            state.setdefault("receipts", []).append(receipt)

            if policy == "max_buffer":
                decision_reason = (
                    "两组均通过授权与时间硬核验；按最大换台缓冲策略，"
                    f"{selected_candidate['group_name']}总占用"
                    f"{format_minutes(selected_eval['required_minutes'])}"
                    f"（含撤换），剩余{selected_eval['buffer_label']}，缓冲最大。"
                )
            elif policy == "registration_order":
                decision_reason = (
                    "两组均通过授权与时间硬核验；按报名顺序选择 "
                    f"{selected_candidate['group_name']}。"
                )
            else:
                decision_reason = (
                    "两组均通过舞监授权和时间硬核验；默认按节目单连续性优先，"
                    f"选择与被暂缓原节目同源的{selected_candidate['group_name']}。"
                    f"其获准短版{format_minutes(selected_eval['duration_minutes'])}"
                    f"加换台{format_minutes(selected_eval['turnover_minutes'])}"
                    f"共{format_minutes(selected_eval['required_minutes'])}，"
                    f"未超过{format_minutes(slot['available_minutes'])}空档，"
                    f"于{selected_eval['occupied_end_label']}清台，"
                    f"距{next_ceremony['start_label']}下一仪式还剩{selected_eval['buffer_label']}。"
                )

            round_obj = {
                "id": round_id,
                "slot_id": slot_id,
                "idempotency_key": request_key,
                "status": "selected",
                "selection_policy": policy,
                "created_at": created_at,
                "initiated_by": operator_info,
                "slot_snapshot": deepcopy(slot),
                "candidate_snapshots": candidate_snapshots,
                "evaluations": evaluation_payload,
                "selected_candidate_id": selected_candidate["id"],
                "selected_candidate": deepcopy(selected_candidate),
                "decision_reason": decision_reason,
                "receipt_id": receipt_id,
                "receipt_number": receipt_number,
                "cue_id": None,
            }
            state.setdefault("rounds", []).append(round_obj)

            slot["status"] = "arranged"
            slot["active_round_id"] = round_id
            slot["selected_candidate_id"] = selected_candidate["id"]
            slot["receipt_id"] = receipt_id

            self._append_history(
                state,
                kind="auto_cover_selected",
                title=f"{slot['code']} 安排 {selected_candidate['group_name']}",
                ref_id=round_id,
                status="已生成补位回执",
                note=decision_reason,
                snapshot={"receipt_number": receipt_number, "schedule": schedule},
            )

            return ok_result(
                f"自动补位完成：{selected_candidate['group_name']}上台，"
                f"已生成彩排补位回执 {receipt_number}；请前往流程彩排领取开场提示。",
                replayed=False,
                round=deepcopy(round_obj),
                receipt=deepcopy(receipt),
                cue=None,
                state=deepcopy(state),
            )

    def retry_round(self, round_id: str, operator: dict[str, Any] | None = None) -> dict[str, Any]:
        operator_info, permission_error = operator_snapshot(operator)
        if permission_error:
            return fail_result(permission_error, permission_denied=True)

        with store.edit(self.MODULE):
            state = store.rows(self.MODULE)[0]
            round_obj = self._find(state.get("rounds", []), round_id)
            if round_obj is None:
                return fail_result(f"补位轮次 {round_id} 不存在")
            # 重试不重新选组，也不读取当前节目单，直接返回冻结轮次和既有资格。
            round_obj["last_retry_by"] = operator_info
            round_obj["last_retry_at"] = now_iso()
            return self._replay_round(
                state,
                round_obj,
                message="重试成功：已取回同一轮补位回执和开场资格，未重新编排人选。",
            )

    def issue_opening_cue(
        self,
        receipt_id: str,
        operator: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        operator_info, permission_error = operator_snapshot(operator)
        if permission_error:
            return fail_result(
                permission_error + " 领取开场提示须由负责现场彩排的舞监执行。",
                permission_denied=True,
            )

        with store.edit(self.MODULE):
            state = store.rows(self.MODULE)[0]
            receipt = self._find(state.get("receipts", []), receipt_id)
            if receipt is None:
                return fail_result(f"彩排补位回执 {receipt_id} 不存在")

            if receipt.get("status") == "consumed" and receipt.get("cue_id"):
                cue = self._find(state.get("cues", []), receipt["cue_id"])
                if cue is not None:
                    return ok_result(
                        "开场提示已发放；重试返回同一条有效提示，同一空档不会重复发卡。",
                        replayed=True,
                        receipt=deepcopy(receipt),
                        cue=deepcopy(cue),
                        round=deepcopy(self._find(state["rounds"], receipt["round_id"])),
                    )

            if receipt.get("status") != "issued":
                return fail_result(
                    f"回执 {receipt.get('number')} 当前状态为「{receipt.get('status')}」，不能消费。",
                    receipt=deepcopy(receipt),
                )

            slot = self._find(state.get("slots", []), receipt["slot_id"])
            if slot is None:
                return fail_result("回执关联的空档不存在")

            existing_cue = next(
                (
                    cue
                    for cue in state.get("cues", [])
                    if cue.get("slot_id") == slot["id"] and cue.get("status") == "valid"
                ),
                None,
            )
            if existing_cue is not None:
                receipt["status"] = "consumed"
                receipt["cue_id"] = existing_cue["id"]
                receipt["consumed_at"] = receipt.get("consumed_at") or now_iso()
                return ok_result(
                    "该空档已有有效开场提示，已返回原提示。",
                    replayed=True,
                    receipt=deepcopy(receipt),
                    cue=deepcopy(existing_cue),
                )

            sequence = state.setdefault("sequence", {})
            sequence["cue"] = int(sequence.get("cue", 0)) + 1
            cue_number = f"OPEN-CUE-{slot['start_label'].replace(':', '')}-{sequence['cue']:03d}"
            cue_id = f"CUE-{sequence['cue']:04d}"
            selected = receipt["selected_candidate"]
            schedule = receipt["schedule"]
            next_ceremony = schedule["next_ceremony_start_label"]
            next_name = schedule["next_ceremony_name"]

            cue = {
                "id": cue_id,
                "number": cue_number,
                "type": "opening",
                "status": "valid",
                "receipt_id": receipt["id"],
                "receipt_number": receipt["number"],
                "round_id": receipt["round_id"],
                "slot_id": slot["id"],
                "slot_code": slot["code"],
                "title": f"当场开场提示：{selected['group_name']} · {selected['title']}",
                "issued_by": operator_info,
                "issued_at": now_iso(),
                "stage_group": {
                    "candidate_id": selected["id"],
                    "group_name": selected["group_name"],
                    "title": selected["title"],
                    "program_version": selected["program_version"],
                    "location": selected["location"],
                },
                "program_snapshot": deepcopy(selected),
                "schedule": deepcopy(schedule),
                "next_ceremony": {
                    "id": schedule["next_ceremony_id"],
                    "name": next_name,
                    "start_label": next_ceremony,
                    "status": schedule["next_ceremony_status"],
                },
                "continuation": (
                    f"本空档补台完成后，按原流程接续 {next_ceremony} 的已确认仪式节点"
                    f"「{next_name}」；该仪式时间和状态不被补位流程修改。"
                ),
                "uniqueness": "同一空档只能发出一条有效开场提示",
                "replayed": False,
            }
            state.setdefault("cues", []).append(cue)

            receipt["status"] = "consumed"
            receipt["consumed_at"] = cue["issued_at"]
            receipt["cue_id"] = cue_id

            round_obj = self._find(state.get("rounds", []), receipt["round_id"])
            if round_obj is not None:
                round_obj["status"] = "cue_issued"
                round_obj["cue_id"] = cue_id

            slot["status"] = "cued"
            slot["cue_id"] = cue_id

            self._append_history(
                state,
                kind="opening_cue_issued",
                title=f"流程彩排派发 {cue_number}",
                ref_id=cue_id,
                status="有效开场提示",
                note=(
                    f"流程彩排消费回执 {receipt['number']}，舞监派发开场提示；"
                    f"{selected['group_name']}唯一上台，{schedule['occupied_end_label']}清台，"
                    f"可接续 {next_ceremony} {next_name}。"
                ),
                snapshot={"cue_number": cue_number, "receipt_number": receipt["number"]},
            )

            return ok_result(
                f"流程彩排已消费回执 {receipt['number']}，舞监派发唯一开场提示 {cue_number}。",
                replayed=False,
                receipt=deepcopy(receipt),
                cue=deepcopy(cue),
                round=deepcopy(round_obj),
                state=deepcopy(state),
            )

    def apply_next_slot(
        self,
        candidate_id: str,
        *,
        slot_id: str | None = None,
        source_round_id: str | None = None,
        operator: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        applicant = None
        if operator:
            applicant, _ = operator_snapshot(operator)
            # 报名不要求舞监发起权；若传入普通角色也允许，但保留操作者快照。
            if applicant is None:
                applicant = {
                    "id": str(operator.get("id") or "CANDIDATE"),
                    "name": str(operator.get("name") or candidate_id),
                    "role": normalize_role(operator.get("role")),
                    "role_label": str(operator.get("role") or "节目方"),
                }

        with store.edit(self.MODULE):
            state = store.rows(self.MODULE)[0]
            candidate = self._find(state.get("candidates", []), candidate_id)
            if candidate is None:
                return fail_result(f"候选节目 {candidate_id} 不存在")

            source_round = None
            source_receipt = None
            if source_round_id:
                source_round = self._find(state.get("rounds", []), source_round_id)
                if source_round is None:
                    return fail_result(f"来源补位轮次 {source_round_id} 不存在")
                snapshot_ids = {item.get("id") for item in source_round.get("candidate_snapshots", [])}
                if candidate_id not in snapshot_ids:
                    return fail_result("该节目不在本轮回补位候选快照中，不能以本轮未上台组身份报名")
                if source_round.get("selected_candidate_id") == candidate_id:
                    return fail_result("该节目已获本轮补位并持有开场资格，无需按未上台组报名")
                if source_round.get("receipt_id"):
                    source_receipt = self._find(state.get("receipts", []), source_round["receipt_id"])

            if slot_id:
                slot = self._find(state.get("slots", []), slot_id)
            else:
                slot = next(
                    (item for item in state.get("slots", []) if item.get("status") == "open" and item["id"] != "SLOT-1900-GAP04"),
                    state.get("slots", [None])[-1] if state.get("slots") else None,
                )
            if slot is None:
                return fail_result("没有可报名的下一处空档")

            duplicate = next(
                (
                    item
                    for item in state.get("applications", [])
                    if item.get("candidate_id") == candidate_id
                    and item.get("slot_id") == slot["id"]
                    and item.get("source_round_id") == (source_round_id or None)
                ),
                None,
            )
            if duplicate is not None:
                return ok_result(
                    "该节目已报名此空档，返回原报名记录。",
                    replayed=True,
                    application=deepcopy(duplicate),
                    state=deepcopy(state),
                )

            evaluation = evaluate_candidate(candidate, slot)
            sequence = state.setdefault("sequence", {})
            sequence["application"] = int(sequence.get("application", 0)) + 1
            application_number = f"APP-NEXT-{sequence['application']:03d}"
            application = {
                "id": f"APP-{sequence['application']:04d}",
                "number": application_number,
                "candidate_id": candidate_id,
                "candidate_snapshot": deepcopy(candidate),
                "slot_id": slot["id"],
                "slot_code": slot["code"],
                "slot_snapshot": deepcopy(slot),
                "source_round_id": source_round_id,
                "source_receipt_number": source_receipt.get("number") if source_receipt else None,
                "source_schedule": deepcopy(source_receipt["schedule"]) if source_receipt else None,
                "evaluation": deepcopy(evaluation),
                "status": "已报名" if evaluation["fits"] else "已登记·时长待核验",
                "registered_at": now_iso(),
                "applicant": applicant,
                "note": (
                    "未获本轮补位的节目可继续报名下一处空档；本轮回执中的占用结束时间"
                    "与下一仪式开场时间可用于核对衔接。"
                ),
            }
            state.setdefault("applications", []).append(application)
            self._append_history(
                state,
                kind="next_slot_application",
                title=f"{candidate['group_name']} 报名 {slot['code']}",
                ref_id=application["id"],
                status=application["status"],
                note=(
                    f"按候选时长核验总占用{evaluation['required_minutes']:g}分钟，"
                    f"预计{evaluation['occupied_end_label']}结束，"
                    f"下一仪式{evaluation['next_ceremony_start_label']}开场，"
                    f"剩余缓冲{evaluation['buffer_label']}。"
                ),
            )
            return ok_result(
                f"{candidate['group_name']}已报名下一处空档 {slot['code']}；"
                f"核验总占用{format_minutes(evaluation['required_minutes'])}，"
                f"可在{evaluation['occupied_end_label']}结束，"
                f"不挤占{evaluation['next_ceremony_start_label']}的下一仪式。",
                replayed=False,
                application=deepcopy(application),
                state=deepcopy(state),
            )

    def update_candidate(self, candidate_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """编辑后续节目单候选；只影响当前候选，不回写已冻结轮次。"""
        with store.edit(self.MODULE):
            state = store.rows(self.MODULE)[0]
            candidate = self._find(state.get("candidates", []), candidate_id)
            if candidate is None:
                return fail_result(f"候选节目 {candidate_id} 不存在")
            before = deepcopy(candidate)
            applied: dict[str, Any] = {}
            for field, value in changes.items():
                if field not in CANDIDATE_EDITABLE_FIELDS:
                    continue
                if field in {"duration_minutes", "turnover_minutes", "priority"} and value not in (None, ""):
                    value = float(value)
                if field in {"sm_authorized", "on_site"}:
                    value = bool(value)
                candidate[field] = value
                applied[field] = value
            if applied:
                self._append_history(
                    state,
                    kind="program_list_edited",
                    title=f"节目单候选被编辑：{candidate.get('group_name')}",
                    ref_id=candidate_id,
                    status="已编辑",
                    note=f"后续编辑字段：{'、'.join(applied)}；已有补位轮次继续使用创建时快照。",
                    snapshot={"before": before, "after": deepcopy(candidate)},
                )
            return ok_result(
                "节目单候选已更新；历史补位轮次、回执和开场提示仍保留原快照人选。",
                candidate=deepcopy(candidate),
                applied=applied,
                state=deepcopy(state),
            )
cover_workflow_service = CoverWorkflowService()
