# -*- coding: utf-8 -*-
"""教案生成工作台与 AI 起草冒烟测试（SMK-BE-01 ~ SMK-BE-09）。

使用独立临时 LPP_DATA_DIR 与本地 Mock OpenAI 兼容 HTTP 服务，不污染日常 data/app.db。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from app.adapters.db.connection import open_database
from app.adapters.db.repo import Repo
from app.application import authoring_service, sample_service
from app.domain.errors import AppError

SECRET_KEY = "sk-smoke-secret-never-leak-987654"
REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_FILE = (
    REPO_ROOT
    / "plugins"
    / "lesson-plan-design"
    / "skills"
    / "lesson-plan-design"
    / "examples"
    / "信息技术0201.json"
)


class _MockState:
    mode = "ok"


class _MockLLMHandler(BaseHTTPRequestHandler):
    def log_message(self, _fmt: str, *_args: object) -> None:
        return

    def do_POST(self) -> None:  # noqa: N802
        if _MockState.mode == "error":
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(f"upstream failed with key {SECRET_KEY}".encode("utf-8"))
            return
        if _MockState.mode == "bad_json":
            content = "sorry, not json at all"
        else:
            plan = {
                "school": "东莞经贸学校",
                "academicYear": "2026-2027",
                "semester": 1,
                "course": "信息技术",
                "planNumber": "IT-SMK-01",
                "teachingGroup": "计算机教研组",
                "teacher": "张老师",
                "teachingObject": "24计算机1班",
                "teachDate": "2026-12-30",
                "week": 8,
                "session": 1,
                "plannedHours": 2,
                "contentTitle": "MockAI函数课",
                "contentDetail": "VLOOKUP与IF嵌套",
                "teachingPurpose": "掌握常用统计与查找函数完成成绩分析。",
                "knowledgeGoals": "能说出VLOOKUP四个参数的含义与常见错误码。",
                "abilityGoals": "能独立完成成绩表等级判定与跨表查找任务。",
                "qualityGoals": "养成核对引用范围与保存备份的职业习惯。",
                "keyPoints": "重点：VLOOKUP精确匹配；难点：绝对引用。",
                "teachingMethods": "任务驱动法、示范讲解法。",
                "teachingResources": "机房电子教室、Excel练习素材。",
                "activityFlow": {
                    "introduction": {
                        "mainContent": "展示成绩汇总痛点",
                        "teacherActivity": "提问导入",
                        "studentActivity": "思考回答",
                        "minutes": 5,
                        "evidence": "口头反馈",
                    },
                    "learningGoals": {
                        "mainContent": "说明三维目标",
                        "teacherActivity": "展示目标清单",
                        "studentActivity": "齐读确认",
                        "minutes": 5,
                        "evidence": "目标勾选",
                    },
                    "knowledgeLearning": {
                        "mainContent": "讲解VLOOKUP参数",
                        "teacherActivity": "演示操作",
                        "studentActivity": "跟练记录",
                        "minutes": 20,
                        "evidence": "笔记截图",
                    },
                    "taskImplementation": {
                        "mainContent": "必做任务：独立完成综合成绩表汇总与等级判定",
                        "teacherActivity": "巡回指导",
                        "studentActivity": "独立实操",
                        "minutes": 40,
                        "evidence": "xlsx成品",
                    },
                    "assessment": {
                        "mainContent": "互评与机房抽查",
                        "teacherActivity": "按量规打分",
                        "studentActivity": "提交自查",
                        "minutes": 10,
                        "evidence": "评分表",
                    },
                    "summary": {
                        "mainContent": "梳理常见#N/A原因",
                        "teacherActivity": "点评共性错题",
                        "studentActivity": "修正错题",
                        "minutes": 5,
                        "evidence": "订正记录",
                    },
                    "homework": {
                        "mainContent": "完成拓展练习2",
                        "teacherActivity": "布置分层作业",
                        "studentActivity": "记录任务",
                        "minutes": 5,
                        "evidence": "作业单",
                    },
                    "reflection": {
                        "mainContent": "课后记录学生引用错误率",
                        "teacherActivity": "复盘调整",
                        "studentActivity": "—",
                        "minutes": 0,
                        "evidence": "反思日志",
                    },
                },
            }
            content = "```json\n" + json.dumps(plan, ensure_ascii=False) + "\n```"
        body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


class AuthoringSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._server = HTTPServer(("127.0.0.1", 0), _MockLLMHandler)
        cls._port = cls._server.server_address[1]
        cls._thread = threading.Thread(target=cls._server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.shutdown()
        cls._server.server_close()

    def setUp(self) -> None:
        self._old_data_dir = os.environ.get("LPP_DATA_DIR")
        self._tmp = tempfile.mkdtemp(prefix="lpp-authoring-smoke-")
        os.environ["LPP_DATA_DIR"] = self._tmp
        self.conn = open_database()
        self.repo = Repo(self.conn, threading.Lock())
        u1_id = self.repo.insert_user("smk_t1", "hash", "teacher", "教师1", must_change_password=False)
        u2_id = self.repo.insert_user("smk_t2", "hash", "teacher", "教师2", must_change_password=False)
        self.u1 = {"id": u1_id, "role": "teacher", "username": "smk_t1"}
        self.u2 = {"id": u2_id, "role": "teacher", "username": "smk_t2"}
        sample = sample_service.create(self.repo, {"id": u1_id, "role": "admin"}, SAMPLE_FILE.read_bytes())
        self.sample_id = sample["sampleId"]
        _MockState.mode = "ok"

    def tearDown(self) -> None:
        self.conn.close()
        if self._old_data_dir is None:
            os.environ.pop("LPP_DATA_DIR", None)
        else:
            os.environ["LPP_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_01_ai_status_no_secret(self) -> None:
        st = authoring_service.ai_status()
        self.assertNotIn("apiKey", st)
        self.assertIn("configured", st)

    def test_02_skeleton_honest_score(self) -> None:
        skel = authoring_service.generate_draft(
            self.repo,
            {"course": "信息技术", "week": 1, "session": 1, "contentTitle": "骨架测试"},
            mode="skeleton",
        )
        self.assertEqual(skel["source"], "skeleton")
        self.assertTrue(skel["validation"]["ok"])
        # 占位文本不得虚高评分
        self.assertEqual(skel["score"]["score"], 0)

    def test_03_sample_clone(self) -> None:
        samp = authoring_service.generate_draft(
            self.repo,
            {"course": "信息技术", "week": 9, "session": 2, "contentTitle": "套用测试", "teacher": "李老师"},
            mode="sample",
            sample_id=self.sample_id,
        )
        self.assertTrue(samp["source"].startswith("sample:"))
        self.assertEqual(samp["plan"]["contentTitle"], "套用测试")
        self.assertEqual(samp["plan"]["teacher"], "李老师")
        self.assertEqual(samp["score"]["score"], 100)

    def test_04_mock_ai_ok(self) -> None:
        ai_ok = authoring_service.generate_ai(
            self.repo,
            {"course": "信息技术", "week": 8, "session": 1, "contentTitle": "MockAI函数课"},
            llm_config={"baseUrl": f"http://127.0.0.1:{self._port}/v1", "apiKey": SECRET_KEY, "model": "mock-gpt"},
        )
        self.assertTrue(ai_ok["aiUsed"])
        self.assertFalse(ai_ok["fallback"])
        self.assertTrue(ai_ok["validation"]["ok"])

    def test_05_unconfigured_fallback(self) -> None:
        ai_un = authoring_service.generate_ai(
            self.repo,
            {"course": "信息技术", "week": 8, "session": 1, "contentTitle": "降级测试"},
            sample_id=self.sample_id,
        )
        self.assertFalse(ai_un["aiUsed"])
        self.assertTrue(ai_un["fallback"])
        self.assertTrue(ai_un["warning"])

    def test_06_error_redaction_and_bad_json_fallback(self) -> None:
        _MockState.mode = "error"
        ai_err = authoring_service.generate_ai(
            self.repo,
            {"course": "信息技术", "week": 8, "session": 1, "contentTitle": "错误脱敏"},
            llm_config={"baseUrl": f"http://127.0.0.1:{self._port}/v1", "apiKey": SECRET_KEY, "model": "mock-gpt"},
        )
        self.assertTrue(ai_err["fallback"])
        self.assertNotIn(SECRET_KEY, ai_err["warning"])

        _MockState.mode = "bad_json"
        ai_bad = authoring_service.generate_ai(
            self.repo,
            {"course": "信息技术", "week": 8, "session": 1, "contentTitle": "脏JSON"},
            llm_config={"baseUrl": f"http://127.0.0.1:{self._port}/v1", "apiKey": SECRET_KEY, "model": "mock-gpt"},
        )
        self.assertTrue(ai_bad["fallback"])

    def test_07_validation_fail(self) -> None:
        skel = authoring_service.generate_draft(
            self.repo,
            {"course": "信息技术", "week": 1, "session": 1, "contentTitle": "缺目标"},
            mode="skeleton",
        )
        bad_plan = dict(skel["plan"])
        bad_plan["knowledgeGoals"] = ""
        vs = authoring_service.validate_and_score(bad_plan)
        self.assertFalse(vs["validation"]["ok"])
        self.assertGreater(len(vs["validation"]["issues"]), 0)

    def test_08_save_v1_to_v2_immutable(self) -> None:
        ai_ok = authoring_service.generate_ai(
            self.repo,
            {"course": "信息技术", "week": 8, "session": 1, "contentTitle": "版本测试"},
            llm_config={"baseUrl": f"http://127.0.0.1:{self._port}/v1", "apiKey": SECRET_KEY, "model": "mock-gpt"},
        )
        v1 = authoring_service.save_new_version(self.repo, self.u1, ai_ok["plan"])
        p2 = dict(ai_ok["plan"])
        p2["contentDetail"] = "v2 updated"
        v2 = authoring_service.save_new_version(self.repo, self.u1, p2, plan_id=v1["planId"])
        self.assertEqual(v1["versionNo"], 1)
        self.assertEqual(v2["versionNo"], 2)
        self.assertNotEqual(v1["planHash"], v2["planHash"])
        vers = self.repo.list_versions(v1["planId"])
        self.assertEqual(len(vers), 2)
        self.assertEqual(vers[0]["plan_hash"], v1["planHash"])

    def test_09_cross_owner_forbidden(self) -> None:
        samp = authoring_service.generate_draft(
            self.repo,
            {"course": "信息技术", "week": 9, "session": 2, "contentTitle": "权限测试"},
            mode="sample",
            sample_id=self.sample_id,
        )
        v1 = authoring_service.save_new_version(self.repo, self.u1, samp["plan"])
        with self.assertRaises(AppError) as ctx:
            authoring_service.save_new_version(self.repo, self.u2, samp["plan"], plan_id=v1["planId"])
        self.assertEqual(ctx.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
