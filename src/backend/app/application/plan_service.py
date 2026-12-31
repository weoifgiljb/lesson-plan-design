# -*- coding: utf-8 -*-
"""教案库编排：可见范围、详情、版本链、差异与软删除。"""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from app.adapters.db.repo import Repo
from app.adapters import engine
from app.application import audit_service
from app.domain import diff, library
from app.domain.errors import AppError


def list_plans(
    repo: Repo,
    user: dict[str, Any],
    *,
    filters: dict[str, Any],
    page: int | None,
    page_size: int | None,
) -> dict[str, Any]:
    actual_page, actual_size, offset = library.page_params(page, page_size)
    rows, total = repo.list_plans(library.scope_for(user), filters, actual_size, offset)
    return {
        "items": [_item(row) for row in rows],
        "page": actual_page,
        "pageSize": actual_size,
        "total": total,
    }


def plan_detail(
    repo: Repo,
    user: dict[str, Any],
    plan_id: int,
    *,
    version_no: int | None = None,
    ip: str = "",
    trace_id: str = "",
) -> dict[str, Any]:
    row = _visible(repo, user, plan_id, ip=ip, trace_id=trace_id)
    versions = repo.list_versions(plan_id)
    target_no = int(version_no) if version_no is not None else row["version_no"]
    current = next((item for item in versions if int(item["version_no"]) == int(target_no)), None)
    if version_no is not None and current is None:
        raise AppError("NOT_FOUND", f"版本不存在：v{version_no}")
    plan_item = _item(row)
    if current is not None and version_no is not None:
        plan_item["versionNo"] = current["version_no"]
        plan_item["planHash"] = current["plan_hash"]
        plan_item["versionCreatedAt"] = current["created_at"]
        plan_item.update(_review_fields(current))
    payload = {
        "plan": plan_item,
        "currentVersion": None,
        "latestReview": None,
    }
    if current is not None:
        payload["currentVersion"] = {
            "versionNo": current["version_no"],
            "source": current.get("source"),
            "planHash": current["plan_hash"],
            "engineVersion": current["engine_version"],
            "createdAt": current["created_at"],
            "content": json.loads(current["content_json"]),
        }
        payload["latestReview"] = _review_payload(current)
    return payload


def plan_versions(
    repo: Repo, user: dict[str, Any], plan_id: int, *, ip: str = "", trace_id: str = ""
) -> dict[str, Any]:
    _visible(repo, user, plan_id, ip=ip, trace_id=trace_id)
    items = [
        {
            "versionNo": row["version_no"],
            "source": row.get("source"),
            "planHash": row["plan_hash"],
            "engineVersion": row["engine_version"],
            "templateVersion": row.get("template_version") or "",
            "rubricVersion": row.get("rubric_version") or "",
            "createdAt": row["created_at"],
            **_review_fields(row),
        }
        for row in repo.list_versions(plan_id)
    ]
    return {"planId": plan_id, "items": items, "total": len(items)}


def plan_diff(
    repo: Repo,
    user: dict[str, Any],
    plan_id: int,
    *,
    from_version: int | None = None,
    to_version: int | None = None,
    ip: str = "",
    trace_id: str = "",
) -> dict[str, Any]:
    _visible(repo, user, plan_id, ip=ip, trace_id=trace_id)
    versions = repo.list_versions(plan_id)
    numbers = sorted({int(item["version_no"]) for item in versions})
    if len(numbers) < 2:
        raise AppError("NOT_FOUND", "至少需要两个版本才能对比")
    source_no = numbers[-2] if from_version is None else int(from_version)
    target_no = numbers[-1] if to_version is None else int(to_version)
    if source_no not in numbers or target_no not in numbers:
        raise AppError("NOT_FOUND", f"版本不存在：{source_no} -> {target_no}")
    if source_no == target_no:
        raise AppError("NOT_FOUND", "两个版本相同，无法对比")
    source = repo.version_by_no(plan_id, source_no)
    target = repo.version_by_no(plan_id, target_no)
    if source is None or target is None:
        raise AppError("NOT_FOUND", "版本不存在")
    changes = diff.diff_plans(json.loads(source["content_json"]), json.loads(target["content_json"]))
    return {
        "planId": plan_id,
        "fromVersion": source_no,
        "toVersion": target_no,
        "changes": changes,
        "count": len(changes),
    }


def plan_diff_csv(
    repo: Repo,
    user: dict[str, Any],
    plan_id: int,
    *,
    from_version: int | None = None,
    to_version: int | None = None,
    ip: str = "",
    trace_id: str = "",
) -> str:
    payload = plan_diff(
        repo,
        user,
        plan_id,
        from_version=from_version,
        to_version=to_version,
        ip=ip,
        trace_id=trace_id,
    )
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["path", "before", "after"])
    for change in payload["changes"]:
        writer.writerow(
            [
                change.get("path", ""),
                json.dumps(change.get("before"), ensure_ascii=False),
                json.dumps(change.get("after"), ensure_ascii=False),
            ]
        )
    return stream.getvalue()


def revalidate_version(
    repo: Repo,
    user: dict[str, Any],
    plan_id: int,
    version_no: int,
    *,
    ip: str = "",
    trace_id: str = "",
) -> dict[str, Any]:
    _visible(repo, user, plan_id, ip=ip, trace_id=trace_id)
    row = repo.version_by_no(plan_id, version_no)
    if row is None:
        raise AppError("NOT_FOUND", "版本不存在")
    result = engine.validate_plan(json.loads(row["content_json"]))
    current = engine.engine_versions()
    return {
        "planId": plan_id,
        "versionNo": version_no,
        "planHash": row["plan_hash"],
        "engineVersion": row.get("engine_version") or "",
        "templateVersion": row.get("template_version") or "",
        "currentEngineVersion": current.get("engineVersion") or "",
        "currentTemplateVersion": current.get("templateVersion") or "",
        "reviewStatus": row.get("status"),
        "ok": bool(result.get("ok")),
        "issues": result.get("issues", []),
        "warnings": result.get("warnings", []),
    }


def delete_plan(
    repo: Repo, user: dict[str, Any], plan_id: int, *, ip: str = "", trace_id: str = ""
) -> dict[str, Any]:
    row = repo.get_plan(plan_id, include_deleted=True)
    if row is None:
        raise AppError("NOT_FOUND", "教案不存在")
    actor_id = int(user.get("id") or 0)
    if not library.can_delete(str(user.get("role") or ""), actor_id, int(row["owner_id"])):
        _audit_denied(repo, user, plan_id, "plan.delete", ip, trace_id)
        raise AppError("FORBIDDEN", "只能删除本人教案")
    if row.get("deleted_at") is not None:
        return {"planId": plan_id, "deleted": True, "alreadyDeleted": True}
    with repo.transaction():
        changed = repo.soft_delete_plan(plan_id)
        if not changed:
            return {"planId": plan_id, "deleted": True, "alreadyDeleted": True}
        audit_service.record(
            repo,
            actor_id=actor_id,
            action="plan.delete",
            target_type="plan",
            target_id=str(plan_id),
            detail={"alreadyDeleted": False},
            ip=ip,
            trace_id=trace_id,
            before_hash=str(row.get("plan_hash") or ""),
        )
        # 删除也要能被增量同步拉到（BS-04）
        repo.insert_sync_event("deleted", plan_id)
    return {"planId": plan_id, "deleted": True, "alreadyDeleted": False}


def _visible(
    repo: Repo, user: dict[str, Any], plan_id: int, *, ip: str = "", trace_id: str = ""
) -> dict[str, Any]:
    row = repo.get_plan(plan_id)
    if row is None:
        raise AppError("NOT_FOUND", "教案不存在")
    allowed = library.can_view(
        str(user.get("role") or ""),
        int(user.get("id") or 0),
        str(user.get("group_name") or ""),
        int(row["owner_id"]),
        str(row["owner_group"] or ""),
    )
    if not allowed:
        _audit_denied(repo, user, plan_id, "plan.read", ip, trace_id)
        raise AppError("FORBIDDEN", "无权访问该教案")
    return row


def _audit_denied(
    repo: Repo, user: dict[str, Any], plan_id: int, action: str, ip: str, trace_id: str
) -> None:
    audit_service.record(
        repo,
        actor_id=int(user.get("id") or 0),
        action=f"{action}.denied",
        target_type="plan",
        target_id=str(plan_id),
        detail={"role": user.get("role")},
        ip=ip,
        trace_id=trace_id,
    )


def _item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "planId": int(row["plan_id"]),
        "contentTitle": row["content_title"],
        "course": row["course"],
        "week": int(row["week"]),
        "session": int(row["session"]),
        "ownerId": int(row["owner_id"]),
        "teacher": row["teacher"],
        "versionNo": row["version_no"],
        "planHash": row["plan_hash"],
        "reviewStatus": row["review_status"],
        "reviewRound": row["review_round"],
        "versionCreatedAt": row["version_created_at"],
    }


def _review_payload(row: dict[str, Any]) -> dict[str, Any] | None:
    if row.get("round") is None:
        return None
    return {
        "round": int(row["round"]),
        "status": row["status"],
        "reviewerMode": row["reviewer_mode"] if "reviewer_mode" in row else None,
        "reportSha256": row["report_sha256"],
    }


def _review_fields(row: dict[str, Any]) -> dict[str, Any]:
    return {"round": row["round"], "status": row["status"], "reportSha256": row["report_sha256"]}
