"""空档补台核验 HTTP 接口。

路由层只做请求模型转换和服务分派，业务规则全部在
``app.services.cover_workflow`` / ``app.cover_domain``。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.cover_domain import evaluate_candidate
from app.services.cover_workflow import cover_workflow_service

router = APIRouter(prefix="/api/cover-workflow", tags=["空档补台核验"])


class OperatorPayload(BaseModel):
    id: str = "SM-001"
    name: str = "沈舞监"
    role: str = "stage_manager"


class AutoCoverPayload(BaseModel):
    operator: OperatorPayload = Field(default_factory=OperatorPayload)
    idempotency_key: str | None = None
    selection_policy: str | None = None


class RetryRoundPayload(BaseModel):
    operator: OperatorPayload = Field(default_factory=OperatorPayload)


class IssueCuePayload(BaseModel):
    operator: OperatorPayload = Field(default_factory=OperatorPayload)


class ApplyNextSlotPayload(BaseModel):
    operator: OperatorPayload | None = None
    slot_id: str | None = None
    source_round_id: str | None = None


class CandidateUpdatePayload(BaseModel):
    changes: dict[str, Any] = Field(default_factory=dict)


@router.get("/state")
def get_cover_state() -> dict[str, Any]:
    """读取空档、候选、轮次、回执、提示和下一档报名的完整工作台状态。"""
    state = cover_workflow_service.get_state()
    state["evaluation_previews"] = {
        slot["id"]: [evaluate_candidate(candidate, slot) for candidate in state["candidates"]]
        for slot in state["slots"]
    }
    return state


@router.post("/slots/{slot_id}/auto-cover")
def auto_cover(slot_id: str, payload: AutoCoverPayload) -> dict[str, Any]:
    """舞监发起一次自动补位；同一空档/幂等键重试返回原轮次。"""
    return cover_workflow_service.auto_cover(
        slot_id,
        payload.operator.model_dump(),
        idempotency_key=payload.idempotency_key,
        selection_policy=payload.selection_policy,
    )


@router.post("/rounds/{round_id}/retry")
def retry_round(round_id: str, payload: RetryRoundPayload) -> dict[str, Any]:
    """超时后在舞监页面重试：取回原回执和开场资格。"""
    return cover_workflow_service.retry_round(round_id, payload.operator.model_dump())


@router.post("/receipts/{receipt_id}/issue-cue")
def issue_opening_cue(receipt_id: str, payload: IssueCuePayload) -> dict[str, Any]:
    """流程彩排消费补位回执，派发同一空档唯一的开场提示。"""
    return cover_workflow_service.issue_opening_cue(
        receipt_id, payload.operator.model_dump()
    )


@router.post("/candidates/{candidate_id}/applications")
def apply_next_slot(
    candidate_id: str, payload: ApplyNextSlotPayload
) -> dict[str, Any]:
    """本轮未上台的合格节目报名下一处空档。"""
    return cover_workflow_service.apply_next_slot(
        candidate_id,
        slot_id=payload.slot_id,
        source_round_id=payload.source_round_id,
        operator=payload.operator.model_dump() if payload.operator else None,
    )


@router.patch("/candidates/{candidate_id}")
def update_candidate(candidate_id: str, payload: CandidateUpdatePayload) -> dict[str, Any]:
    """编辑后续节目单候选；已有补位轮次保持创建时快照。"""
    return cover_workflow_service.update_candidate(candidate_id, payload.changes)


@router.post("/reset")
def reset_cover_state() -> dict[str, Any]:
    """恢复题目示例状态，主要用于本地演示和自动化核验。"""
    return {"ok": True, "message": "空档补台示例状态已重置", "state": cover_workflow_service.reset_state()}
