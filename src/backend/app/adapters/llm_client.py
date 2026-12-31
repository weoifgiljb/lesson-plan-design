# -*- coding: utf-8 -*-
"""OpenAI 兼容 LLM 适配器：仅负责 HTTP 调用与 JSON 提取，不记录或持久化 API Key。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)

SYSTEM_PROMPT = """你是中国职业院校资深教研员与教学设计专家。
请严格输出一个合法 JSON 对象（不要包含多余解释文字），用于校标教案系统。
JSON 字段必须包含：
- school, academicYear, semester(1或2), course, planNumber, teachingGroup
- teacher, teachingObject, teachDate, week(正整数), session(正整数), plannedHours(正整数)
- contentTitle, contentDetail
- teachingPurpose, knowledgeGoals, abilityGoals, qualityGoals
- keyPoints, teachingMethods, teachingResources
- activityFlow：对象，固定包含 8 个键：
  introduction, learningGoals, knowledgeLearning, taskImplementation,
  assessment, summary, homework, reflection
每个步骤可以是包含以下字段的对象：
{
  "mainContent": "主要内容",
  "teacherActivity": "教师活动",
  "studentActivity": "学生活动",
  "minutes": 5,
  "evidence": "可检查的学习证据或产物"
}
要求：
1. 知识/能力/素质三维目标必须具体、可观察、可考核，避免空话。
2. 八步流程总分钟数应尽量接近 plannedHours * 45。
3. 任务实施、考核评价与三维目标严格对应，形成教学闭环。
4. `activityFlow.taskImplementation` 的 mainContent 中必须明确写出「必做」或「必须完成」任务说明。"""


def env_config() -> dict[str, str]:
    return {
        "baseUrl": os.getenv("LPP_LLM_BASE_URL", "").strip().rstrip("/"),
        "apiKey": os.getenv("LPP_LLM_API_KEY", "").strip(),
        "model": os.getenv("LPP_LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
    }


def status() -> dict[str, Any]:
    cfg = env_config()
    if _use_codex_cli():
        return {
            "configured": True,
            "baseUrl": "codex-cli://local",
            "model": "codex-local",
        }
    return {
        "configured": bool(cfg["baseUrl"] and cfg["apiKey"]),
        "baseUrl": cfg["baseUrl"],
        "model": cfg["model"],
    }


def _use_codex_cli() -> bool:
    return os.getenv("LPP_LLM_PROVIDER", "").strip().lower() == "codex"


def _run_codex_json(system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], str]:
    codex_bin = shutil.which("codex") or shutil.which("codex.cmd")
    if not codex_bin:
        raise RuntimeError("未找到本机 codex CLI")
    full_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"
    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tmp:
        out_path = Path(tmp.name)
    try:
        completed = subprocess.run(
            [
                codex_bin,
                "exec",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
                "-o",
                str(out_path),
                "-",
            ],
            input=full_prompt,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=_timeout_seconds(),
            check=False,
        )
        raw_out = out_path.read_text(encoding="utf-8", errors="replace").strip()
        if completed.returncode != 0 and not raw_out:
            raise RuntimeError(f"codex exec 失败（exit {completed.returncode}）: {(completed.stderr or '')[:160]}")
        return _extract_json(raw_out or completed.stdout), "codex-local"
    finally:
        out_path.unlink(missing_ok=True)


def _timeout_seconds() -> float:
    raw = os.getenv("LPP_LLM_TIMEOUT", "120").strip()
    try:
        value = float(raw)
    except ValueError:
        return 120.0
    return max(5.0, min(value, 180.0))


def _extract_json(text: str) -> dict[str, Any]:
    stripped = (text or "").strip()
    if not stripped:
        raise ValueError("模型返回内容为空")
    match = JSON_BLOCK_RE.search(stripped)
    candidate = match.group(1) if match else stripped
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start : end + 1]
    parsed = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError("模型返回的 JSON 不是对象")
    return parsed


def _build_user_prompt(payload: dict[str, Any]) -> str:
    lines = [
        "请为以下课程生成一份完整校标教案 JSON：",
        f"- 课程：{payload.get('course') or '信息技术'}",
        f"- 课题：{payload.get('contentTitle') or '未命名课题'}",
        f"- 周次/课次：第 {payload.get('week') or 1} 周 第 {payload.get('session') or 1} 次课",
        f"- 计划学时：{payload.get('plannedHours') or 2} 学时（参考总时长 {(int(payload.get('plannedHours') or 2)) * 45} 分钟）",
    ]
    for key, label in (
        ("school", "学校"),
        ("academicYear", "学年"),
        ("teachingGroup", "教研组"),
        ("teacher", "任课教师"),
        ("teachingObject", "教学对象"),
        ("teachDate", "授课日期"),
        ("extraRequirements", "补充要求与学情"),
    ):
        value = str(payload.get(key) or "").strip()
        if value:
            lines.append(f"- {label}：{value}")
    if payload.get("semester") in (1, 2):
        lines.append(f"- 学期：第 {payload['semester']} 学期")
    return "\n".join(lines)


def generate_plan_json(
    payload: dict[str, Any],
    *,
    base_url: str = "",
    api_key: str = "",
    model: str = "",
) -> tuple[dict[str, Any], str]:
    """调用 OpenAI 兼容 /chat/completions 生成结构化教案 JSON，返回 (plan, used_model)。"""
    cfg = env_config()
    url_root = (base_url or cfg["baseUrl"]).strip().rstrip("/")
    token = (api_key or cfg["apiKey"]).strip()
    used_model = (model or cfg["model"]).strip() or "gpt-4o-mini"
    if not (base_url or api_key) and _use_codex_cli():
        return _run_codex_json(SYSTEM_PROMPT, _build_user_prompt(payload))
    if not url_root or not token:
        raise RuntimeError("未配置 LLM 服务地址或 API Key")
    endpoint = url_root if url_root.endswith("/chat/completions") else f"{url_root}/chat/completions"
    body = {
        "model": used_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(payload)},
        ],
        "temperature": 0.4,
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=_timeout_seconds()) as client:
        response = client.post(endpoint, headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("模型响应缺少 choices")
    content = str(((choices[0].get("message") or {}).get("content")) or "")
    return _extract_json(content), used_model


REVIEW_SYSTEM_PROMPT = """你是中国职业院校教案独立审校员。
请结合给定的教案 JSON 和结构校验结果，严格输出一个合法 JSON 对象（不要多余文字），格式如下：
{
  "conclusion": "一句话审校总结",
  "findings": [
    {
      "severity": "blocker | major | minor",
      "hypothesis": "具体问题描述（不可空话）",
      "repair": "可执行的修复建议（尽量具体到该怎么改）",
      "evidence": ["引用教案中的原文或数值作为证据"],
      "affectedPaths": ["字段路径，例如 knowledgeGoals 或 activityFlow.taskImplementation.mainContent"]
    }
  ]
}
审查重点：
1. 三维目标（knowledgeGoals/abilityGoals/qualityGoals）是否具体、可观察、可考核；
2. 八步教学流程（activityFlow）时间分配是否合理、总时长是否接近 plannedHours * 45；
3. taskImplementation.mainContent 是否包含明确「必做」或「必须完成」任务；
4. 教学评价 assessment 是否能验证三维目标达成，是否具备可查证据（evidence）；
5. 若无明显问题，findings 返回空数组 []。
6. 表达要求：conclusion、hypothesis、repair 中面向教师阅读，禁止出现英文字段名（如 contentDetail、keyPoints、activityFlow），统一使用中文名称（如「内容补充」「教学重点与难点」「八步教学流程」）；只有 affectedPaths 里保留字段路径。"""


REWRITE_FIELD_SYSTEM_PROMPT = """你是中国职业院校资深教研员，正在对一份校标教案做【单字段局部修订】。
请严格输出一个合法 JSON 对象（不要多余解释文字），格式如下：
{
  "value": "修订后的字段新值（文本字段返回字符串；若目标是某个步骤对象，返回包含 mainContent/teacherActivity/studentActivity/minutes/evidence 的对象）",
  "rationale": "一句话说明改了什么"
}
硬性约束：
1. 只能修订指定的目标字段，不得输出整份教案；
2. 保持与整份教案的课程、课题、学情与前后步骤一致；
3. 严格落实用户的修改要求；
4. 若目标是 taskImplementation.mainContent，必须保留或明确「必做」/「必须完成」任务要求。"""


def _post_chat_json(
    system_prompt: str,
    user_prompt: str,
    *,
    base_url: str = "",
    api_key: str = "",
    model: str = "",
    temperature: float = 0.3,
) -> tuple[dict[str, Any], str]:
    cfg = env_config()
    url_root = (base_url or cfg["baseUrl"]).strip().rstrip("/")
    token = (api_key or cfg["apiKey"]).strip()
    used_model = (model or cfg["model"]).strip() or "gpt-4o-mini"
    if not (base_url or api_key) and _use_codex_cli():
        return _run_codex_json(system_prompt, user_prompt)
    if not url_root or not token:
        raise RuntimeError("未配置 LLM 服务地址或 API Key")
    endpoint = url_root if url_root.endswith("/chat/completions") else f"{url_root}/chat/completions"
    body = {
        "model": used_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=_timeout_seconds()) as client:
        response = client.post(endpoint, headers=headers, json=body)
        response.raise_for_status()
        data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("模型响应缺少 choices")
    content = str(((choices[0].get("message") or {}).get("content")) or "")
    return _extract_json(content), used_model


def review_plan_json(
    plan: dict[str, Any],
    validation: dict[str, Any],
    *,
    base_url: str = "",
    api_key: str = "",
    model: str = "",
) -> tuple[dict[str, Any], str]:
    """调用 LLM 对教案执行独立审校，返回 ({conclusion, findings}, used_model)。"""
    user_prompt = "\n".join(
        [
            "请审查以下校标教案 JSON：",
            json.dumps(plan, ensure_ascii=False, indent=2),
            "",
            "程序结构校验结果：",
            json.dumps(validation, ensure_ascii=False, indent=2),
        ]
    )
    return _post_chat_json(
        REVIEW_SYSTEM_PROMPT,
        user_prompt,
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0.2,
    )


def rewrite_field_json(
    plan: dict[str, Any],
    field_path: str,
    current_value: Any,
    instruction: str,
    *,
    base_url: str = "",
    api_key: str = "",
    model: str = "",
) -> tuple[dict[str, Any], str]:
    """调用 LLM 只改写教案中的指定字段，返回 ({value, rationale}, used_model)。"""
    user_prompt = "\n".join(
        [
            f"目标字段路径：{field_path}",
            f"用户修改要求：{instruction.strip()}",
            "",
            "该字段当前值：",
            json.dumps(current_value, ensure_ascii=False, indent=2),
            "",
            "教案完整上下文（仅作参考，不要输出整份教案）：",
            json.dumps(plan, ensure_ascii=False, indent=2),
        ]
    )
    return _post_chat_json(
        REWRITE_FIELD_SYSTEM_PROMPT,
        user_prompt,
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0.3,
    )


def try_review_plan_json(
    plan: dict[str, Any],
    validation: dict[str, Any],
    *,
    base_url: str = "",
    api_key: str = "",
    model: str = "",
) -> dict[str, Any]:
    """安全调用 LLM 审校：失败时返回 ok=False 与脱敏错误信息，避免上层写宽泛 except。"""
    try:
        data, used_model = review_plan_json(
            plan, validation, base_url=base_url, api_key=api_key, model=model
        )
        return {"ok": True, "data": data, "model": used_model, "error": ""}
    except Exception as exc:  # noqa: BLE001
        reason = str(exc)
        if api_key and api_key in reason:
            reason = reason.replace(api_key, "***")
        return {"ok": False, "data": {}, "model": "", "error": reason[:160]}
