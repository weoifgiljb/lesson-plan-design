# -*- coding: utf-8 -*-
"""审查中心：只读列表与详情（含证据链），不提供修改报告接口。"""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api import schemas
from app.api.deps import require_csrf_role, require_role
from app.application import ai_review_service, review_service

router = APIRouter()


class ReviewLlmOverride(BaseModel):
    baseUrl: str = ""
    apiKey: str = ""
    model: str = ""


class RunReviewIn(BaseModel):
    planId: int
    versionNo: int | None = None
    llm: ReviewLlmOverride | None = None


@router.get("/reviews", response_model=schemas.ReviewPage)
def list_reviews(
    context: dict[str, Any] = Depends(require_role("teacher", "lead")),
    status: schemas.ReviewStatus | None = None,
    severity: schemas.Severity | None = None,
    teacher: str | None = None,
    q: str | None = None,
    from_date: date | None = Query(None, alias="dateFrom"),
    to_date: date | None = Query(None, alias="dateTo"),
    page: int = 1,
    page_size: int = Query(20, alias="pageSize"),
) -> dict[str, Any]:
    filters = {
        "status": status,
        "severity": severity,
        "teacher": teacher,
        "q": q,
        "date_from": from_date,
        "date_to": to_date,
    }
    return review_service.list_reviews(
        context["repo"], context["user"], filters=filters, page=page, page_size=page_size
    )


@router.post("/reviews/run", status_code=201)
def run_review(
    request: Request,
    body: RunReviewIn,
    context: dict[str, Any] = Depends(require_csrf_role("teacher", "lead")),
) -> dict[str, Any]:
    return ai_review_service.run_ai_review(
        context["repo"],
        context["user"],
        plan_id=body.planId,
        version_no=body.versionNo,
        llm_config=body.llm.model_dump() if body.llm else None,
        ip=_client_ip(request),
        trace_id=_trace_id(request),
    )


@router.get("/reviews/{review_id}", response_model=schemas.ReviewDetailOut)
def review_detail(
    request: Request,
    review_id: int,
    context: dict[str, Any] = Depends(require_role("teacher", "lead", "admin")),
) -> dict[str, Any]:
    return review_service.review_detail(
        context["repo"],
        context["user"],
        review_id,
        ip=_client_ip(request),
        trace_id=_trace_id(request),
    )


def _client_ip(request: Request) -> str:
    return str(request.client.host) if request.client else ""


def _trace_id(request: Request) -> str:
    return str(getattr(request.state, "trace_id", ""))
