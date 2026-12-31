# -*- coding: utf-8 -*-
"""教案在线生成与编辑路由：骨架/样例套用、AI 起草、实时校验评分与保存新版本。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.deps import require_csrf_role, require_role
from app.application import authoring_service

router = APIRouter()


class DraftParams(BaseModel):
    course: str = "信息技术"
    week: int = Field(1, ge=1, le=30)
    session: int = Field(1, ge=1, le=20)
    contentTitle: str = ""
    school: str = ""
    academicYear: str = ""
    semester: int = Field(1, ge=1, le=2)
    teachingGroup: str = ""
    teacher: str = ""
    teachingObject: str = ""
    teachDate: str = ""
    plannedHours: int = Field(2, ge=1, le=12)
    planNumber: str = ""
    contentDetail: str = ""
    extraRequirements: str = ""


class GenerateDraftIn(DraftParams):
    mode: str = "skeleton"
    sampleId: int | None = None


class LlmOverride(BaseModel):
    baseUrl: str = ""
    apiKey: str = ""
    model: str = ""


class GenerateAiIn(DraftParams):
    sampleId: int | None = None
    llm: LlmOverride | None = None


class ValidateScoreIn(BaseModel):
    plan: dict[str, Any]


class SaveStudioIn(BaseModel):
    plan: dict[str, Any]
    planId: int | None = None
    source: str = "studio"


class RewriteFieldIn(BaseModel):
    plan: dict[str, Any]
    fieldPath: str
    instruction: str
    llm: LlmOverride | None = None


@router.get("/authoring/ai-status")
def get_ai_status(
    _context: dict[str, Any] = Depends(require_role("teacher", "lead", "admin")),
) -> dict[str, Any]:
    return authoring_service.ai_status()


@router.post("/authoring/generate-draft")
def generate_draft(
    body: GenerateDraftIn,
    context: dict[str, Any] = Depends(require_csrf_role("teacher", "lead")),
) -> dict[str, Any]:
    return authoring_service.generate_draft(
        context["repo"],
        body.model_dump(exclude={"mode", "sampleId"}),
        mode=body.mode,
        sample_id=body.sampleId,
    )


@router.post("/authoring/generate-ai")
def generate_ai(
    body: GenerateAiIn,
    context: dict[str, Any] = Depends(require_csrf_role("teacher", "lead")),
) -> dict[str, Any]:
    return authoring_service.generate_ai(
        context["repo"],
        body.model_dump(exclude={"sampleId", "llm"}),
        sample_id=body.sampleId,
        llm_config=body.llm.model_dump() if body.llm else None,
    )


@router.post("/authoring/validate-score")
def validate_score(
    body: ValidateScoreIn,
    _context: dict[str, Any] = Depends(require_role("teacher", "lead", "admin")),
) -> dict[str, Any]:
    return authoring_service.validate_and_score(body.plan)


@router.post("/authoring/rewrite-field")
def rewrite_field(
    body: RewriteFieldIn,
    _context: dict[str, Any] = Depends(require_csrf_role("teacher", "lead")),
) -> dict[str, Any]:
    return authoring_service.rewrite_field(
        body.plan,
        body.fieldPath,
        body.instruction,
        llm_config=body.llm.model_dump() if body.llm else None,
    )


@router.post("/authoring/save", status_code=201)
def save_plan(
    request: Request,
    body: SaveStudioIn,
    context: dict[str, Any] = Depends(require_csrf_role("teacher", "lead")),
) -> dict[str, Any]:
    return authoring_service.save_new_version(
        context["repo"],
        context["user"],
        body.plan,
        plan_id=body.planId,
        source=body.source,
        ip=str(request.client.host) if request.client else "",
        trace_id=str(getattr(request.state, "trace_id", "")),
    )
