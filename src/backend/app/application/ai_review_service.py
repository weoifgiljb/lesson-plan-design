# -*- coding: utf-8 -*-
"""AI 独立审查编排：执行硬规则校验 + LLM 审校（或规则降级），并生成可验证证据链的审查记录。"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from app.adapters import clock, engine, llm_client
from app.adapters.db.repo import Repo
from app.application import audit_service, review_service
from app.domain import library, report_rules, versions
from app.domain.errors import AppError

logger = logging.getLogger("lpp")
_ALLOWED_SEVERITIES = {"blocker", "major", "minor"}


def _normalize_ai_findings(raw_findings: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_findings, list):
        return []
    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_findings, start=1):
        if not isinstance(item, dict):
            continue
        hypothesis = str(item.get("hypothesis") or "").strip()
        if not hypothesis:
            continue
        severity = str(item.get("severity") or "minor").strip().lower()
        if severity not in _ALLOWED_SEVERITIES:
            severity = "minor"
        evidence_raw = item.get("evidence")
        paths_raw = item.get("affectedPaths")
        normalized.append(
            {
                "id": str(item.get("id") or f"ai-{idx}").strip() or f"ai-{idx}",
                "severity": severity,
                "status": "open",
                "hypothesis": hypothesis,
                "repair": str(item.get("repair") or "").strip(),
                "evidence": [str(v).strip() for v in evidence_raw if str(v).strip()]
                if isinstance(evidence_raw, list)
                else [],
                "affectedPaths": [str(v).strip() for v in paths_raw if str(v).strip()]
                if isinstance(paths_raw, list)
                else [],
            }
        )
    return normalized


def _structural_findings(validation: dict[str, Any]) -> list[dict[str, Any]]:
    issues = validation.get("issues") or validation.get("errors") or []
    result: list[dict[str, Any]] = []
    for idx, item in enumerate(issues, start=1):
        if not isinstance(item, dict):
            continue
        message = str(item.get("message") or item.get("code") or "").strip()
        if not message:
            continue
        path = str(item.get("path") or item.get("field") or "").strip()
        severity = str(item.get("severity") or "major").strip().lower()
        if severity not in _ALLOWED_SEVERITIES:
            severity = "major"
        result.append(
            {
                "id": f"rule-{idx}",
                "severity": severity,
                "status": "open",
                "hypothesis": message,
                "repair": f"请修正字段 {path} 后重新保存版本并复审" if path else "请修正对应字段后复审",
                "evidence": [str(item.get("code") or "structural_check")],
                "affectedPaths": [path] if path else [],
            }
        )
    return result


def _load_target_version(
    repo: Repo, user: dict[str, Any], plan_id: int, version_no: int | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    plan_row = repo.get_plan(int(plan_id))
    if plan_row is None or plan_row.get("deleted_at") is not None:
        raise AppError("NOT_FOUND", "教案不存在")
    allowed = (
        str(user.get("role") or "") == "admin"
        or int(plan_row["owner_id"]) == int(user.get("id") or 0)
        or library.can_view(
            str(user.get("role") or ""),
            int(user.get("id") or 0),
            str(user.get("group_name") or ""),
            int(plan_row["owner_id"]),
            str(plan_row.get("owner_group") or ""),
        )
    )
    if not allowed:
        raise AppError("FORBIDDEN", "无权审查该教案")
    if version_no is not None:
        version_row = repo.version_by_no(int(plan_id), int(version_no))
    else:
        versions_list = repo.list_versions(int(plan_id))
        version_row = versions_list[0] if versions_list else None
    if version_row is None:
        raise AppError("NOT_FOUND", "教案版本不存在")
    plan = json.loads(version_row["content_json"])
    if not isinstance(plan, dict):
        raise AppError("PAYLOAD_REJECTED", "教案内容必须是 JSON 对象")
    return version_row, plan


def _build_report(
    *,
    plan: dict[str, Any],
    plan_hash: str,
    next_round: int,
    validation: dict[str, Any],
    structural_ok: bool,
    ai_used: bool,
    reviewer_name: str,
    conclusion: str,
    findings: list[dict[str, Any]],
) -> tuple[dict[str, Any], str, str, str]:
    if not structural_ok:
        status = "structure_invalid"
        findings = findings or _structural_findings(validation)
        attestation = ""
    elif not ai_used:
        status = "pending_reviewer"
        findings = []
        attestation = ""
    else:
        status = report_rules.derive_status(findings)
        attestation = "no_counterexample" if status == "passed" else ""
    info = engine.engine_versions()
    report: dict[str, Any] = {
        "schemaVersion": int(versions.VERSIONS["schemaVersion"]),
        "rubricVersion": str(versions.VERSIONS["rubricVersion"]),
        "toolVersion": str(info.get("engineVersion") or "platform-ai"),
        "planHash": plan_hash,
        "round": next_round,
        "duplicateReview": False,
        "reviewer": reviewer_name,
        "independence": "role_simulation",
        "reviewedAt": clock.now_iso(),
        "structuralValidation": {**validation, "ok": structural_ok},
        "findings": findings,
        "overrides": [],
        "repairHistory": [],
        "status": status,
        "conclusion": conclusion or f"第 {next_round} 轮审查完成",
        "attestation": attestation,
        "planSnapshot": plan,
    }
    report_json = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return report, report_json, hashlib.sha256(report_json.encode("utf-8")).hexdigest(), status


def run_ai_review(
    repo: Repo,
    user: dict[str, Any],
    *,
    plan_id: int,
    version_no: int | None = None,
    llm_config: dict[str, str] | None = None,
    ip: str = "",
    trace_id: str = "",
) -> dict[str, Any]:
    version_row, plan = _load_target_version(repo, user, plan_id, version_no)
    validation = engine.validate_plan(plan)
    structural_ok = bool(validation.get("ok") if "ok" in validation else validation.get("valid"))
    plan_hash = str(version_row["plan_hash"] or engine.plan_hash(plan))

    cfg = llm_config or {}
    ai_result = llm_client.try_review_plan_json(
        plan,
        validation,
        base_url=str(cfg.get("baseUrl") or "").strip(),
        api_key=str(cfg.get("apiKey") or "").strip(),
        model=str(cfg.get("model") or "").strip(),
    )
    if ai_result["ok"]:
        ai_used, fallback, warning = True, False, ""
        reviewer_name = f"ai:{ai_result['model']}"
        conclusion = str(ai_result["data"].get("conclusion") or "").strip()
        findings = _normalize_ai_findings(ai_result["data"].get("findings"))
    else:
        ai_used, fallback = False, True
        warning = f"AI 审校未启用或调用失败（{ai_result['error']}），已自动降级为硬规则结构校验。"
        reviewer_name = "rule-fallback"
        findings = _structural_findings(validation)
        conclusion = "结构校验未通过，请先修复结构问题" if not structural_ok else "硬规则校验已通过（未执行 AI 深度审校）"

    existing_rounds = repo.plan_rounds(int(plan_id))
    next_round = (max(existing_rounds) if existing_rounds else 0) + 1
    _report, report_json, report_sha, status = _build_report(
        plan=plan,
        plan_hash=plan_hash,
        next_round=next_round,
        validation=validation,
        structural_ok=structural_ok,
        ai_used=ai_used,
        reviewer_name=reviewer_name,
        conclusion=conclusion,
        findings=findings,
    )
    with repo.transaction():
        review_id = repo.insert_review(
            int(version_row["id"]), next_round, report_json, report_sha, status, "role_simulation"
        )
        repo.insert_findings(review_id, findings)
        audit_service.record(
            repo,
            actor_id=int(user.get("id") or 0) or None,
            action="review.ai.run",
            target_type="review",
            target_id=str(review_id),
            detail={
                "planId": int(plan_id),
                "versionNo": int(version_row["version_no"]),
                "round": next_round,
                "status": status,
                "findings": len(findings),
                "aiUsed": ai_used,
                "fallback": fallback,
            },
            ip=ip,
            trace_id=trace_id,
            after_hash=report_sha,
        )
    detail = review_service.review_detail(repo, user, review_id, ip=ip, trace_id=trace_id)
    detail["aiUsed"], detail["fallback"], detail["warning"] = ai_used, fallback, warning
    return detail
