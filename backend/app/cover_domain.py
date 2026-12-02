"""空档补台领域规则：时间核验、角色归一和确定性选组。

这里只放无副作用的规则与示例场景，持久化和 HTTP 分派分别在
``app.services.cover_workflow`` 与 ``app.routers.cover`` 中完成。
"""
from __future__ import annotations

from typing import Any

EPSILON_MINUTES = 1e-9

ROLE_ALIASES = {
    "stage_manager": "stage_manager",
    "舞监": "stage_manager",
    "舞台监督": "stage_manager",
    "舞台总监": "stage_manager",
    "live_rehearsal_lead": "live_rehearsal_lead",
    "rehearsal_director": "live_rehearsal_lead",
    "runway_manager": "live_rehearsal_lead",
    "现场彩排负责人": "live_rehearsal_lead",
    "彩排负责人": "live_rehearsal_lead",
    "流程彩排负责人": "live_rehearsal_lead",
}

# 自动补位的发起权只属于现场彩排负责人；本场景中由舞监行使。
INITIATOR_ROLES = {"stage_manager", "live_rehearsal_lead"}

ROLE_LABELS = {
    "stage_manager": "舞监（现场彩排负责人）",
    "live_rehearsal_lead": "现场彩排负责人",
    "planner": "策划师",
    "checkin_staff": "节目单报到员",
    "unknown": "未授权角色",
}


def normalize_role(role: str | None) -> str:
    """把前端可能传入的中文角色或角色码归一为内部角色码。"""
    raw = str(role or "").strip()
    return ROLE_ALIASES.get(raw, raw.lower().replace(" ", "_") if raw else "unknown")


def operator_snapshot(operator: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str | None]:
    """核验操作者角色，返回可写入快照的操作者信息。"""
    source = operator or {}
    role_code = normalize_role(source.get("role"))
    if role_code not in INITIATOR_ROLES:
        raw_role = str(source.get("role") or "未提供")
        return None, (
            "只有负责现场彩排的舞监/现场彩排负责人能发起自动补位；"
            f"当前角色「{raw_role}」不具备发起权。节目单报到只证明人员到齐，"
            "报到操作本身不能取得占台资格。"
        )
    return {
        "id": str(source.get("id") or "SM-001"),
        "name": str(source.get("name") or "沈舞监"),
        "role": role_code,
        "role_label": ROLE_LABELS[role_code],
    }, None


def to_minutes(value: Any) -> float:
    """把数字、数字字符串或常见中文时长转为分钟。"""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text in {"半分钟", "半", "0.5分钟"}:
        return 0.5
    if text.endswith("分钟"):
        text = text[:-2]
    return float(text)


def format_clock(minutes: float) -> str:
    """把从零点起的分钟数格式化为 HH:MM；含半分钟时显示到秒。"""
    total_seconds = int(round(float(minutes) * 60))
    hours, remainder = divmod(total_seconds, 3600)
    minutes_part, seconds = divmod(remainder, 60)
    if seconds:
        return f"{hours:02d}:{minutes_part:02d}:{seconds:02d}"
    return f"{hours:02d}:{minutes_part:02d}"


def format_minutes(minutes: float) -> str:
    value = round(float(minutes), 6)
    if abs(value - round(value)) < EPSILON_MINUTES:
        return f"{int(round(value))}分钟"
    if abs(value - 0.5) < EPSILON_MINUTES:
        return "半分钟"
    return f"{value:g}分钟"


def evaluate_candidate(candidate: dict[str, Any], slot: dict[str, Any]) -> dict[str, Any]:
    """核验一个候选节目是否能完整放入空档。

    总占用时间=获准表演时长+换台/布置撤换时长；结束时间不得晚于
    下一个已确认仪式节点。报到状态不是占台资格，舞监核准和现场合格
    就位才是。
    """
    duration = to_minutes(candidate.get("duration_minutes"))
    turnover = to_minutes(candidate.get("turnover_minutes"))
    required = round(duration + turnover, 6)

    slot_start = float(slot.get("start_minute", 0))
    available = to_minutes(slot.get("available_minutes"))
    next_ceremony = slot.get("next_ceremony") or {}
    next_start = float(next_ceremony.get("start_minute", slot_start + available))
    occupied_end = round(slot_start + required, 6)
    buffer_minutes = round(next_start - occupied_end, 6)

    blockers: list[str] = []
    if duration <= 0:
        blockers.append("缺少获准表演时长")
    if not candidate.get("sm_authorized"):
        blockers.append("未经舞监核准参加自动补位")
    if not candidate.get("on_site") or candidate.get("qualification_status") != "approved":
        blockers.append("尚未达到现场合格就位状态")
    if candidate.get("checked_in") and not candidate.get("sm_authorized"):
        blockers.append("节目单报到仅证明人员到齐，不能取得占台资格")
    if required > available + EPSILON_MINUTES:
        blockers.append(
            f"补位总时间{format_minutes(required)}（含撤换）超过空档"
            f"{format_minutes(available)}"
        )
    if occupied_end > next_start + EPSILON_MINUTES:
        blockers.append(
            f"补位占用结束{format_clock(occupied_end)}晚于下一确认仪式"
            f"{next_ceremony.get('start_label', format_clock(next_start))}"
        )

    return {
        "candidate_id": candidate["id"],
        "group_name": candidate.get("group_name", ""),
        "title": candidate.get("title", ""),
        "duration_minutes": duration,
        "turnover_minutes": turnover,
        "required_minutes": required,
        "slot_start_label": slot.get("start_label", format_clock(slot_start)),
        "performance_window_label": (
            f"{slot.get('start_label', format_clock(slot_start))}–"
            f"{format_clock(slot_start + duration)}"
        ),
        "occupied_end_label": format_clock(occupied_end),
        "next_ceremony_start_label": next_ceremony.get(
            "start_label", format_clock(next_start)
        ),
        "buffer_minutes": max(buffer_minutes, 0.0) if not blockers else buffer_minutes,
        "buffer_label": format_minutes(buffer_minutes),
        "fits": not blockers,
        "blockers": blockers,
        "authorization_id": candidate.get("authorization_id"),
        "program_version": candidate.get("program_version"),
    }


def select_candidate(
    state: dict[str, Any],
    slot: dict[str, Any],
    policy: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str]:
    """返回全部核验结果、选中项和实际使用的策略。"""
    effective_policy = policy or state.get("policy", {}).get("default", "program_fidelity")
    supported = state.get("policy", {}).get("supported", ["program_fidelity"])
    if effective_policy not in supported:
        raise ValueError(f"不支持的补位排序策略：{effective_policy}")

    evaluations = [evaluate_candidate(candidate, slot) for candidate in state.get("candidates", [])]
    feasible = [item for item in evaluations if item["fits"]]
    candidates_by_id = {item["id"]: item for item in state.get("candidates", [])}

    def sort_key(evaluation: dict[str, Any]) -> tuple[Any, ...]:
        candidate = candidates_by_id[evaluation["candidate_id"]]
        if effective_policy == "max_buffer":
            return (
                -float(evaluation["buffer_minutes"]),
                -float(candidate.get("priority", 0)),
                str(candidate["id"]),
            )
        if effective_policy == "registration_order":
            return (int(candidate.get("registered_order", 0) or 0), str(candidate["id"]))
        # 默认：已被暂缓的原节目同源短版优先，兑现节目单；随后按舞监核准
        # 优先级和剩余缓冲排序。硬约束仍在 evaluate_candidate 中先过滤。
        return (
            0 if candidate.get("is_original_program") else 1,
            -float(candidate.get("priority", 0) or 0),
            -float(evaluation["buffer_minutes"]),
            str(candidate["id"]),
        )

    feasible.sort(key=sort_key)
    selected = feasible[0] if feasible else None
    return evaluations, selected, effective_policy


def build_initial_cover_state() -> dict[str, Any]:
    """构造题目给定的四分钟空档、两组已核准候选和不可删除历史。"""
    return {
        "version": 1,
        "scenario": {
            "title": "演出空档补台核验",
            "live_clock": "2026-12-02 19:00（现场时间）",
            "stage_manager": {
                "id": "SM-001",
                "name": "沈舞监",
                "role": "stage_manager",
                "role_label": ROLE_LABELS["stage_manager"],
            },
        },
        "policy": {
            "default": "program_fidelity",
            "supported": ["program_fidelity", "max_buffer", "registration_order"],
            "description": (
                "先执行时间与授权硬核验；默认优先恢复与节目单原节目同源的获准短版，"
                "以兑现节目单演出。max_buffer 策略则优先选择留下最多换台缓冲的合格组。"
            ),
        },
        "slots": [
            {
                "id": "SLOT-1900-GAP04",
                "code": "GAP-1900-04",
                "title": "主唱迟到归队后尚未安排的四分钟空档",
                "date": "2026-12-02",
                "start_minute": 19 * 60,
                "start_label": "19:00",
                "available_minutes": 4.0,
                "end_label": "19:04",
                "status": "open",
                "source_absence_event_id": "ABS-1856",
                "next_ceremony_id": "CER-1904-RING",
                "next_ceremony": {
                    "id": "CER-1904-RING",
                    "name": "仪式节点：新人交换戒指",
                    "start_minute": 19 * 60 + 4,
                    "start_label": "19:04",
                    "status": "已确认",
                    "owner": "仪式流程负责人",
                    "locked": True,
                },
            },
            {
                "id": "SLOT-2030-GAP06",
                "code": "GAP-2030-06",
                "title": "仪式后下一处可报名空档",
                "date": "2026-12-02",
                "start_minute": 20 * 60 + 30,
                "start_label": "20:30",
                "available_minutes": 6.0,
                "end_label": "20:36",
                "status": "open",
                "next_ceremony_id": "CER-2036-VOW",
                "next_ceremony": {
                    "id": "CER-2036-VOW",
                    "name": "仪式节点：婚礼誓言",
                    "start_minute": 20 * 60 + 36,
                    "start_label": "20:36",
                    "status": "已确认",
                    "owner": "仪式流程负责人",
                    "locked": True,
                },
            },
        ],
        "candidates": [
            {
                "id": "CAND-ORIG-SHORT",
                "registered_order": 1,
                "program_id": "ENT-001",
                "program_no": "ENTE-0001",
                "group_name": "原团·星光乐队",
                "display_name": "原团《星光约定》获准三分钟短版",
                "title": "《星光约定》三分钟短版",
                "variant": "获准短版 V3",
                "program_version": "PROG-ENT001-V3-APPROVED",
                "duration_minutes": 3.0,
                "turnover_minutes": 0.5,
                "turnover_label": "换台半分钟",
                "location": "舞台候场区",
                "readiness": "主唱阿哲已迟到归队，三分钟短版已获核准",
                "on_site": True,
                "checked_in": True,
                "checkin_note": "节目单报到只证明人员到齐",
                "sm_authorized": True,
                "authorization_id": "SM-AUTH-20261202-01",
                "authorized_by": "沈舞监",
                "authorization_note": "舞监已核准原团短版可参加本轮自动补位",
                "qualification_status": "approved",
                "is_original_program": True,
                "priority": 100,
            },
            {
                "id": "CAND-BACKUP-DUET",
                "registered_order": 2,
                "program_id": "ENT-009",
                "program_no": "ENTE-0009",
                "group_name": "候补·霓虹二重唱",
                "display_name": "候补《霓虹微光》获准两分钟短段",
                "title": "《霓虹微光》两分钟短段",
                "variant": "侧台候补短段 V1",
                "program_version": "PROG-ENT009-V1-APPROVED",
                "duration_minutes": 2.0,
                "turnover_minutes": 1.0,
                "turnover_label": "布置与撤换总共一分钟",
                "location": "侧台",
                "readiness": "候补已到侧台，两分钟短段已获核准",
                "on_site": True,
                "checked_in": True,
                "checkin_note": "侧台就位以现场核验和舞监授权为准",
                "sm_authorized": True,
                "authorization_id": "SM-AUTH-20261202-02",
                "authorized_by": "沈舞监",
                "authorization_note": "舞监已核准候补短段可参加本轮自动补位",
                "qualification_status": "approved",
                "is_original_program": False,
                "priority": 80,
            },
        ],
        "absence_events": [
            {
                "id": "ABS-1856",
                "program_id": "ENT-001",
                "title": "《星光约定》五分钟完整版",
                "version": "PROG-ENT001-V2-FULL",
                "actor_name": "主唱阿哲",
                "event_type": "演员缺席",
                "occurred_at": "2026-12-02 18:56",
                "scheduled_start_label": "18:55",
                "duration_minutes": 5.0,
                "status": "未开始·暂缓",
                "note": (
                    "五分钟节目因主唱缺席暂缓；主唱迟到归队时现场只剩四分钟。"
                    "未开始节目取消/暂缓只追加状态，不删除历史。"
                ),
            }
        ],
        "history": [
            {
                "id": "HIST-001",
                "kind": "performance_started",
                "ref_id": "ENT-002",
                "title": "开场鼓舞《龙腾》",
                "scheduled_start_label": "18:30",
                "duration_minutes": 3.0,
                "actual_start_label": "18:30",
                "status": "已开始",
                "retained_version": "PROG-ENT002-V1",
                "note": "已开始表演保留当时曲目及时间，后续编辑节目单不回写历史。",
            },
            {
                "id": "HIST-002",
                "kind": "rehearsal_started",
                "ref_id": "RUNW-20261202-03",
                "title": "流程彩排：入场与戒指交接走位",
                "scheduled_start_label": "18:40",
                "duration_minutes": 4.0,
                "actual_start_label": "18:40",
                "status": "已开始试排",
                "retained_version": "RUNW-20261202-V1",
                "note": "已开始试排保留当时环节、曲目和时间。",
            },
            {
                "id": "HIST-003",
                "kind": "program_suspended",
                "ref_id": "ENT-001",
                "title": "《星光约定》五分钟完整版",
                "scheduled_start_label": "18:55",
                "duration_minutes": 5.0,
                "status": "未开始·因主唱缺席暂缓",
                "retained_version": "PROG-ENT001-V2-FULL",
                "note": "缺席信息已记录；该未开始后续节目被暂缓但历史保留。",
            },
        ],
        "rounds": [],
        "receipts": [],
        "cues": [],
        "applications": [],
        "sequence": {"round": 0, "receipt": 0, "cue": 0, "application": 0, "history": 3},
    }
