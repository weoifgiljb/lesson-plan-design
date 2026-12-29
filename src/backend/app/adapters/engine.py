# -*- coding: utf-8 -*-
"""插件端引擎接入：全后端唯一修改 sys.path 的地方，保证两端哈希与校验一致。"""
from __future__ import annotations

import logging
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger("lpp")

REPO_ROOT = Path(__file__).resolve().parents[4]
PLUGIN_SCRIPTS = REPO_ROOT / "plugins" / "lesson-plan-design" / "skills" / "lesson-plan-design" / "scripts"
FORMATTING_SCRIPTS = REPO_ROOT / "plugins" / "lesson-plan-design" / "skills" / "formatting-lesson-docx" / "scripts"
FOOTER_PATH = PLUGIN_SCRIPTS / "docx_export" / "footer.py"
ENGINE_VERSION_RE = re.compile(r"^\s*ENGINE_VERSION\s*=\s*\"([^\"]+)\"", re.M)

logger = logging.getLogger("lpp")


@lru_cache(maxsize=1)
def _lib() -> Any:
    target = str(PLUGIN_SCRIPTS)
    if target not in sys.path:
        sys.path.insert(0, target)
    import lib  # noqa: PLC0415 - 延迟导入，避免未装插件时影响后端启动

    return lib


def plan_hash(plan: dict[str, Any]) -> str:
    return _lib().plan_hash(plan)


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return _lib().validate_plan(plan)


def export_gate(plan: dict[str, Any], report: dict[str, Any] | None) -> dict[str, Any]:
    return _lib().export_gate(plan, report)


def draft_plan(week: int, session: int, title: str, course: str) -> dict[str, Any]:
    """任务只有四项教案身份信息，不足以推断学年、教材或教学内容。"""
    # 插件的 draft_plan 和 empty_plan 都带学科默认值。这里按校标白名单生成占位稿，
    # 避免课题关键词碰巧命中其他专业，或把样例学校、学期和教师信息带入新任务。
    return {
        "course": course,
        "week": week,
        "session": session,
        "contentTitle": title,
        "contentDetail": "【占位模板】未生成教学正文。学期和计划学时的 1 仅为占位，请按实际安排填写。",
        "school": "待填写",
        "academicYear": "待填写",
        "teachingGroup": "待填写",
        # 校标要求 semester 为 1 或 2、plannedHours 为正数，不能用空串冒充数值。
        "semester": 1,
        "plannedHours": 1,
        "planNumber": "",
        "teacher": "",
        "teachingObject": "",
        "teachDate": "",
        "teachingPurpose": f"【待填写】说明《{course}》中“{title}”的教学目的。",
        "knowledgeGoals": "【待填写】列出学生应掌握的知识。",
        "abilityGoals": "【待填写】说明学生应能独立完成的操作或问题。",
        "qualityGoals": "【待填写】说明本课培养的素养及可观察的表现。",
        "keyPoints": "【待填写】列出教学重点、难点与突破方法。",
        "teachingMethods": "【待填写】选择适合本班的教学方法。",
        "teachingResources": "【待填写】列出本课实际使用的教学资源。",
        "activityFlow": {
            "introduction": "【待填写】设计联系已有知识的导入问题。",
            "learningGoals": "【待填写】向学生说明本课目标与达成标准。",
            "knowledgeLearning": "【待填写】补充知识要点、示例和学习活动。",
            "taskImplementation": "【待填写】明确必做任务、实施步骤和预期成果。",
            "assessment": "【待填写】列出考核方式、评价标准与证据。",
            "summary": "【待填写】梳理本课要点与易错之处。",
            "homework": "【待填写】设计课后任务与反馈方式。",
            "reflection": "【待填写】课后根据真实学习表现记录反思。",
        },
    }


def score_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """结构贴近分（0–100）：复用插件的五维评分，失败时降级为 0 分而不是 500。"""
    try:
        return _lib().score_against_examples(plan)
    except Exception as exc:  # noqa: BLE001 - 适配层统一兜底
        logger.warning("score_plan failed: %s", exc)
        return {"score": 0, "maxScore": 100, "level": "", "dimensions": []}


def export_docx(
    plan: dict[str, Any],
    output: Path,
    base_dir: Path | None = None,
    *,
    independence: str | None = None,
    strict_metadata: bool = False,
) -> dict[str, Any]:
    """调用插件 export_docx 生成 DOCX；先写临时文件，成功后再原子替换。

    `independence` 让平台产物与插件 CLI 一致（审校方式标注）；
    异常文本只进服务端日志，不回给客户端（避免泄露服务器绝对路径）。
    """
    temporary = output.with_name(output.name + ".tmp")
    try:
        target = str(FORMATTING_SCRIPTS)
        if target not in sys.path:
            sys.path.insert(0, target)
        _lib()
        from export_docx import export_docx_result  # noqa: PLC0415

        output.parent.mkdir(parents=True, exist_ok=True)
        result = export_docx_result(
            plan,
            temporary,
            base_dir=base_dir,
            independence=independence,
            strict_metadata=strict_metadata,
        )
        os.replace(temporary, output)
    except Exception as exc:  # noqa: BLE001 - 适配层统一转成可展示错误
        logger.warning("export_docx failed: %s", exc)
        temporary.unlink(missing_ok=True)
        output.unlink(missing_ok=True)
        return {"ok": False, "code": "INTERNAL", "message": "导出失败（详见服务端日志）"}
    finally:
        temporary.unlink(missing_ok=True)
    return {"ok": True, "result": result}


def engine_version() -> str:
    """从插件 footer 读取引擎版本；读取失败时返回空串，由调用方降级。"""
    try:
        text = FOOTER_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""
    match = ENGINE_VERSION_RE.search(text)
    return match.group(1) if match else ""


def engine_versions() -> dict[str, Any]:
    try:
        lib = _lib()
        return {
            "engineVersion": engine_version(),
            "rulesVersion": lib.RULES_VERSION,
            "rubricVersion": lib.RUBRIC_VERSION,
            "templateVersion": lib.TEMPLATE_VERSION,
            "reviewSchemaVersion": lib.REVIEW_SCHEMA_VERSION,
            "exampleCount": lib.check_examples().get("count", 0),
        }
    except Exception:  # noqa: BLE001 - 健康检查需要给出状态而不是 500
        return {"status": "unavailable"}
