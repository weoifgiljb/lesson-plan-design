# -*- coding: utf-8 -*-
"""OpenAI 兼容 LLM 适配器：仅负责 HTTP 调用与 JSON 提取，不记录或持久化 API Key。"""
from __future__ import annotations

import json
import os
import re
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
    return {
        "configured": bool(cfg["baseUrl"] and cfg["apiKey"]),
        "baseUrl": cfg["baseUrl"],
        "model": cfg["model"],
    }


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
