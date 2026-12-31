# -*- coding: utf-8 -*-
"""教案在线生成与编辑编排：骨架/样例套用、AI 起草与降级、校验评分、保存新版本。"""
from __future__ import annotations

import copy
import json
import logging
from typing import Any

from app.adapters import engine, llm_client
from app.adapters.db.repo import Repo
from app.application import audit_service, sample_service
from app.domain import versions
from app.domain.errors import AppError

logger = logging.getLogger("lpp")

STEP_KEYS = (
    "introduction",
    "learningGoals",
    "knowledgeLearning",
    "taskImplementation",
    "assessment",
    "summary",
    "homework",
    "reflection",
)

IDENTITY_FIELDS = (
    "school",
    "academicYear",
    "semester",
    "course",
    "planNumber",
    "teachingGroup",
    "teacher",
    "teachingObject",
    "teachDate",
    "week",
    "session",
    "plannedHours",
    "contentTitle",
    "contentDetail",
)


def ai_status() -> dict[str, Any]:
    return llm_client.status()


def _normalize_meta(plan: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(plan)
    for field in IDENTITY_FIELDS:
        incoming = params.get(field)
        if incoming is None:
            continue
        if isinstance(incoming, str):
            trimmed = incoming.strip()
            if trimmed:
                merged[field] = trimmed
        else:
            merged[field] = incoming
    merged["week"] = max(1, int(merged.get("week") or 1))
    merged["session"] = max(1, int(merged.get("session") or 1))
    merged["semester"] = 2 if int(merged.get("semester") or 1) == 2 else 1
    merged["plannedHours"] = max(1, int(merged.get("plannedHours") or 2))
    flow = merged.get("activityFlow")
    if not isinstance(flow, dict):
        flow = {}
    normalized_flow: dict[str, Any] = {}
    for key in STEP_KEYS:
        normalized_flow[key] = flow.get(key, "")
    merged["activityFlow"] = normalized_flow
    return merged


def _build_base_plan(repo: Repo, params: dict[str, Any], sample_id: int | None = None) -> tuple[dict[str, Any], str]:
    course = str(params.get("course") or "信息技术").strip() or "信息技术"
    title = str(params.get("contentTitle") or "未命名课题").strip() or "未命名课题"
    week = max(1, int(params.get("week") or 1))
    session = max(1, int(params.get("session") or 1))
    if sample_id is not None:
        detail = sample_service.detail(repo, int(sample_id))
        content = detail.get("content")
        if isinstance(content, dict):
            source_name = str(detail.get("title") or f"样例 #{sample_id}")
            return _normalize_meta(content, params), f"sample:{source_name}"
    skeleton = engine.draft_plan(week, session, title, course)
    return _normalize_meta(skeleton, params), "skeleton"


def generate_draft(
    repo: Repo,
    params: dict[str, Any],
    *,
    mode: str = "skeleton",
    sample_id: int | None = None,
) -> dict[str, Any]:
    plan, source = _build_base_plan(repo, params, sample_id if mode == "sample" else None)
    validation = engine.validate_plan(plan)
    score = engine.score_plan(plan)
    return {
        "plan": plan,
        "source": source,
        "validation": validation,
        "score": score,
    }


def generate_ai(
    repo: Repo,
    params: dict[str, Any],
    *,
    sample_id: int | None = None,
    llm_config: dict[str, str] | None = None,
) -> dict[str, Any]:
    cfg = llm_config or {}
    base_url = str(cfg.get("baseUrl") or "").strip()
    api_key = str(cfg.get("apiKey") or "").strip()
    model = str(cfg.get("model") or "").strip()
    try:
        generated, used_model = llm_client.generate_plan_json(
            params,
            base_url=base_url,
            api_key=api_key,
            model=model,
        )
        plan = _normalize_meta(generated, params)
        validation = engine.validate_plan(plan)
        score = engine.score_plan(plan)
        return {
            "plan": plan,
            "source": f"ai:{used_model}",
            "aiUsed": True,
            "fallback": False,
            "warning": "",
            "validation": validation,
            "score": score,
        }
    except Exception as exc:  # noqa: BLE001 - 未配置或上游故障时安全降级到样例/骨架
        reason = str(exc)
        # 避免把潜在密钥带入日志或响应
        if api_key and api_key in reason:
            reason = reason.replace(api_key, "***")
        logger.warning("AI generate_plan fallback: %s", reason[:240])
        fallback_plan, fallback_source = _build_base_plan(repo, params, sample_id)
        validation = engine.validate_plan(fallback_plan)
        score = engine.score_plan(fallback_plan)
        return {
            "plan": fallback_plan,
            "source": fallback_source,
            "aiUsed": False,
            "fallback": True,
            "warning": f"AI 起草未启用或调用失败（{reason[:160]}），已自动降级为{fallback_source}。",
            "validation": validation,
            "score": score,
        }


def validate_and_score(plan: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise AppError("PAYLOAD_REJECTED", "教案内容必须是 JSON 对象")
    validation = engine.validate_plan(plan)
    score = engine.score_plan(plan)
    plan_hash = engine.plan_hash(plan)
    return {
        "planHash": plan_hash,
        "validation": validation,
        "score": score,
    }


def save_new_version(
    repo: Repo,
    user: dict[str, Any],
    plan: dict[str, Any],
    *,
    plan_id: int | None = None,
    source: str = "studio",
    ip: str = "",
    trace_id: str = "",
) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise AppError("PAYLOAD_REJECTED", "教案内容必须是 JSON 对象")
    course = str(plan.get("course") or "").strip()
    title = str(plan.get("contentTitle") or "").strip()
    if not course or not title:
        raise AppError("PAYLOAD_REJECTED", "课程与课题不能为空")
    normalized = _normalize_meta(plan, {})
    validation = engine.validate_plan(normalized)
    score = engine.score_plan(normalized)
    plan_hash = engine.plan_hash(normalized)
    owner_id = int(user.get("id") or 0)
    info = engine.engine_versions()
    actual_source = (source or "studio").strip()[:32] or "studio"

    with repo.transaction():
        target_plan_id = int(plan_id) if plan_id else 0
        if target_plan_id:
            existing_plan = repo.get_plan(target_plan_id)
            if existing_plan is None or existing_plan.get("deleted_at") is not None:
                raise AppError("NOT_FOUND", "目标教案不存在")
            if str(user.get("role") or "") != "admin" and int(existing_plan["owner_id"]) != owner_id:
                raise AppError("FORBIDDEN", "只能为自己名下的教案保存新版本")
        else:
            target_plan_id = repo.find_or_create_plan(owner_id, normalized)

        version_no = repo.next_version_no(target_plan_id)
        version_id, created = repo.insert_version_or_existing(
            target_plan_id,
            version_no,
            json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            plan_hash,
            "",
            int(versions.VERSIONS["schemaVersion"]),
            str(versions.VERSIONS["rubricVersion"]),
            str(info.get("engineVersion") or ""),
            str(info.get("templateVersion") or ""),
            source=actual_source,
        )
        if not created:
            raise AppError("CONFLICT_STALE", "版本写入冲突，请重试")
        repo.set_current_version(target_plan_id, version_id)
        repo.insert_sync_event("version", target_plan_id, version_id)
        audit_service.record(
            repo,
            actor_id=owner_id,
            action="plan.studio.save",
            target_type="plan",
            target_id=str(target_plan_id),
            detail={
                "planId": target_plan_id,
                "versionNo": version_no,
                "planHash": plan_hash,
                "source": actual_source,
                "valid": bool(validation.get("ok") if "ok" in validation else validation.get("valid")),
                "score": int(score.get("score") or 0),
            },
            ip=ip,
            trace_id=trace_id,
            after_hash=plan_hash,
        )

    return {
        "planId": target_plan_id,
        "versionNo": version_no,
        "planHash": plan_hash,
        "source": actual_source,
        "validation": validation,
        "score": score,
    }


STEP_SUB_KEYS = ("mainContent", "teacherActivity", "studentActivity", "minutes", "evidence")
REWRITABLE_TOP_FIELDS = (
    "contentTitle",
    "contentDetail",
    "teachingObject",
    "teachingPurpose",
    "knowledgeGoals",
    "abilityGoals",
    "qualityGoals",
    "keyPoints",
    "teachingMethods",
    "teachingResources",
)


def _read_field_value(plan: dict[str, Any], field_path: str) -> Any:
    parts = [segment for segment in (field_path or "").strip().split(".") if segment]
    if not parts:
        raise AppError("PAYLOAD_REJECTED", "fieldPath 不能为空")
    if len(parts) == 1 and parts[0] in REWRITABLE_TOP_FIELDS:
        return plan.get(parts[0], "")
    if len(parts) == 2 and parts[0] == "activityFlow" and parts[1] in STEP_KEYS:
        flow = plan.get("activityFlow") if isinstance(plan.get("activityFlow"), dict) else {}
        return flow.get(parts[1], {})
    if (
        len(parts) == 3
        and parts[0] == "activityFlow"
        and parts[1] in STEP_KEYS
        and parts[2] in STEP_SUB_KEYS
    ):
        flow = plan.get("activityFlow") if isinstance(plan.get("activityFlow"), dict) else {}
        step = flow.get(parts[1])
        if isinstance(step, dict):
            return step.get(parts[2], "" if parts[2] != "minutes" else None)
        return step if parts[2] == "mainContent" else ""
    raise AppError("PAYLOAD_REJECTED", f"不支持单独改写的字段路径：{field_path}")


def rewrite_field(
    plan: dict[str, Any],
    field_path: str,
    instruction: str,
    *,
    llm_config: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise AppError("PAYLOAD_REJECTED", "教案内容必须是 JSON 对象")
    clean_instruction = (instruction or "").strip()
    if not clean_instruction:
        raise AppError("PAYLOAD_REJECTED", "请填写修改要求")
    before = _read_field_value(plan, field_path)
    cfg = llm_config or {}
    base_url = str(cfg.get("baseUrl") or "").strip()
    api_key = str(cfg.get("apiKey") or "").strip()
    model = str(cfg.get("model") or "").strip()
    try:
        result, used_model = llm_client.rewrite_field_json(
            plan,
            field_path.strip(),
            before,
            clean_instruction,
            base_url=base_url,
            api_key=api_key,
            model=model,
        )
    except Exception as exc:  # noqa: BLE001
        reason = str(exc)
        if api_key and api_key in reason:
            reason = reason.replace(api_key, "***")
        logger.warning("AI rewrite_field failed: %s", reason[:240])
        raise AppError("INTERNAL", f"AI 单字段改写失败：{reason[:160]}")
    if "value" not in result:
        raise AppError("INTERNAL", "模型未返回修订后的 value 字段")
    return {
        "fieldPath": field_path.strip(),
        "before": before,
        "after": result["value"],
        "rationale": str(result.get("rationale") or "").strip(),
        "model": used_model,
        "aiUsed": True,
    }
