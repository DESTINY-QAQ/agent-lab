"""Exercise the real API and a temporary database without a provider key."""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

import api
import quiz_sessions as sessions
import quiz_store as store

LINE = "字典使用键值对保存数据。"
FILE = "sample.md"


def reply(answer="正确", quote=LINE):
    data = {"insufficient": False, "answer": answer, "quote": quote}
    return {
        "choices": [
            {"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(data)}}
        ]
    }


class QuizAPI(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, QUIZ_DB=str(root / "test.sqlite3"), QUIZ_MODE="offline")
        )
        self.enterContext(patch("note_tools.NOTES_DIR", root))
        self.file = root / FILE
        self.file.write_text("Python 字典\n" + LINE, encoding="utf-8")
        self.enterContext(patch("requests.post", side_effect=AssertionError("unexpected network")))
        self.client = self.enterContext(TestClient(api.app))

    def new_quiz(self):
        result = self.client.post("/quiz/generate", json={"filename": FILE})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["quiz_id"]

    def answer(self, quiz_id, answer="键值对"):
        return self.client.post("/quiz/answer", json={"quiz_id": quiz_id, "user_answer": answer})

    def count(self):
        with store.database() as db:
            return db.execute("SELECT count(*) FROM attempts").fetchone()[0]

    def test_web_and_validation(self):
        for path in [
            "/",
            "/static/styles.css",
            "/static/app.js",
            "/static/study-notebook.jpg",
            "/health/ready",
        ]:
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(
            self.client.get("/notes/content", params={"filename": FILE})
            .json()["content"]
            .splitlines()[1],
            LINE,
        )
        for name in ("../sample.md", ".env", ".hidden.txt", "test.sqlite3"):
            self.assertEqual(
                self.client.get("/notes/content", params={"filename": name}).status_code, 404
            )
        self.assertEqual(self.answer("unknown").status_code, 404)
        self.assertEqual(self.answer("id", " ").status_code, 400)
        self.assertEqual(self.answer("id", "a" * 4001).status_code, 422)
        self.file.write_text("文" * 16001, encoding="utf-8")
        self.assertEqual(
            self.client.post("/quiz/generate", json={"filename": FILE}).status_code, 413
        )

    def test_offline_roundtrip(self):
        topic = "/quiz/generate-by-topic"
        self.assertTrue(self.client.post(topic, json={"topic": "无匹配"}).json()["insufficient"])
        q = self.client.post(topic, json={"topic": "Python 字典"}).json()
        self.assertNotIn("键值对", q["answer"])
        self.assertNotIn("evidence", q)
        r = self.answer(q["quiz_id"])
        self.assertIn("一致", r.json()["answer"])
        self.assertEqual(r.json()["evidence"], {"line": 2, "quote": LINE})
        self.assertEqual(self.client.get("/quiz/latest").json()["record"]["quiz_id"], q["quiz_id"])
        self.assertIn("不同", self.answer(self.new_quiz(), "列表").json()["answer"])

    def test_replay_twenty_deliveries(self):
        quiz_id = self.new_quiz()
        with patch("api.grade", wraps=api.grade) as grade:
            replies = [self.answer(quiz_id, " 键值对 ") for _ in range(20)]
            self.assertEqual(grade.call_count, 1)
        self.assertTrue(
            all(r.status_code == 200 and r.json() == replies[0].json() for r in replies)
        )
        self.assertEqual(sum(r.headers["X-Quiz-Replayed"] == "true" for r in replies), 19)
        self.assertEqual(len({r.headers["X-Request-ID"] for r in replies}), 20)
        self.assertEqual(self.answer(quiz_id, "不同").status_code, 409)
        self.assertEqual(self.count(), 1)

    def test_concurrent_duplicates_and_unrelated_writer(self):
        first, other = self.new_quiz(), self.new_quiz()
        started, proceed = threading.Event(), threading.Event()
        real = api.grade

        def hold(session, answer):
            if session["quiz_id"] == first:
                started.set()
                self.assertTrue(proceed.wait(10))
            return real(session, answer)

        with (
            patch("api.grade", side_effect=hold) as grade,
            ThreadPoolExecutor(max_workers=12) as pool,
        ):
            slow = pool.submit(self.answer, first)
            try:
                self.assertTrue(started.wait(3))
                duplicates = list(pool.map(self.answer, [first] * 11))
                self.assertTrue(
                    all(r.status_code == 409 and r.json()["code"] == "busy" for r in duplicates)
                )
                self.assertEqual(self.answer(other).status_code, 200)
            finally:
                proceed.set()
            self.assertEqual(slow.result().status_code, 200)
            self.assertEqual(grade.call_count, 2)
        self.assertEqual(self.count(), 2)

    def test_distinct_quizzes_do_not_overwrite_each_other(self):
        ids = [self.new_quiz() for _ in range(30)]
        with ThreadPoolExecutor(max_workers=10) as pool:
            self.assertTrue(all(r.status_code == 200 for r in pool.map(self.answer, ids)))
        self.assertEqual(self.count(), len(ids))

    def test_version_and_expiry(self):
        quiz_id = self.new_quiz()
        self.file.write_text("新版", encoding="utf-8")
        self.assertEqual(self.answer(quiz_id).json()["code"], "changed")
        with store.database(write=True) as db:
            db.execute("UPDATE sessions SET expires=0")
        self.assertEqual(self.answer(quiz_id).status_code, 404)
        self.assertEqual(self.count(), 0)

    def test_lost_owner_cannot_release_or_overwrite(self):
        quiz_id = self.new_quiz()
        old = sessions.claim(quiz_id, "A")
        with store.database(write=True) as db:
            db.execute("UPDATE sessions SET lease_until=0")
        new = sessions.claim(quiz_id, "B")
        sessions.release(old)
        with self.assertRaises(sessions.QuizError):
            sessions.complete(old, "A", {})
        self.assertEqual(self.answer(quiz_id).status_code, 409)
        sessions.complete(new, "B", {"answer": "ok", "evidence": {}})
        self.assertEqual(store.latest()["user_answer"], "B")

    def test_atomic_rollback_on_storage_failure(self):
        quiz_id = self.new_quiz()
        with patch("quiz_sessions.insert_record", side_effect=sqlite3.OperationalError()):
            self.assertEqual(self.answer(quiz_id).status_code, 503)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.answer(quiz_id).headers["X-Quiz-Replayed"], "false")
        self.assertEqual(self.count(), 1)

    def test_model_failures_release_claim_and_evidence_is_verified(self):
        api.app.state.mode = "deepseek"
        responses = [
            reply("字典怎样保存数据？"),
            requests.Timeout("private"),
            {},
            reply(quote="编造"),
            reply(),
            reply(),
        ]
        with patch("quiz_engine.call_model", side_effect=responses) as model:
            quiz_id = self.new_quiz()
            for status in (503, 502, 502):
                r = self.answer(quiz_id)
                self.assertEqual(r.status_code, status)
                self.assertNotIn("private", r.text)
                self.assertEqual(self.count(), 0)
            self.assertEqual(self.answer(quiz_id).json()["evidence"]["line"], 2)
            self.assertEqual(self.answer(quiz_id).headers["X-Quiz-Replayed"], "true")
            self.assertEqual(model.call_count, 5)
        self.assertEqual(self.count(), 1)

    def test_topic_requires_actual_read_and_quote(self):
        api.app.state.mode = "deepseek"
        path = "/quiz/generate-by-topic"
        call = {
            "id": "read",
            "type": "function",
            "function": {"name": "read_note", "arguments": json.dumps({"filename": FILE})},
        }
        tool = {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "tool_calls": [call]},
                }
            ]
        }
        search = json.loads(json.dumps(tool))
        search["choices"][0]["message"]["tool_calls"][0] = {
            "id": "search",
            "type": "function",
            "function": {"name": "search_notes", "arguments": json.dumps({"keyword": "字典"})},
        }
        with patch(
            "tool_call_demo.call_model",
            side_effect=[
                reply(),
                tool,
                reply(),
                search,
                tool,
                reply(quote="不存在"),
                search,
                tool,
                reply("问题"),
            ],
        ):
            for status in (502, 502, 502, 200):
                self.assertEqual(self.client.post(path, json={"topic": "字典"}).status_code, status)

    def test_topic_denies_nonmatching_file_before_read(self):
        from tool_call_demo import TopicEvidence

        evidence = TopicEvidence()
        evidence.execute(1, {"name": "search_notes", "arguments": json.dumps({"keyword": "字典"})})
        with patch("tool_call_demo.execute_tool") as executor:
            with self.assertRaises(ValueError):
                evidence.execute(
                    2, {"name": "read_note", "arguments": json.dumps({"filename": "else.md"})}
                )
            executor.assert_not_called()

    def test_capacity_limit_does_not_lock_answer(self):
        from contextlib import ExitStack

        from quiz_engine import model_slot

        api.app.state.mode = "deepseek"
        with patch("quiz_engine.call_model", return_value=reply()) as model:
            quiz_id = self.new_quiz()
            with ExitStack() as stack:
                for _ in range(4):
                    stack.enter_context(model_slot())
                response = self.answer(quiz_id)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "capacity")
                self.assertEqual(model.call_count, 1)
            self.assertEqual(self.answer(quiz_id).status_code, 200)

    def test_search_is_bounded_and_unreadable_notes_are_skipped(self):
        from note_tools import search_notes

        self.file.write_text((LINE + "\n") * 35, encoding="utf-8")
        self.file.with_name("invalid.txt").write_bytes(bytes([255]))
        results = search_notes("字典")
        self.assertEqual(results["count"], 35)
        self.assertEqual(results["skipped"], 1)
        self.assertTrue(results["truncated"])
        self.assertEqual(len(results["matches"]), 20)

    def test_insufficient_result_allows_another_try(self):
        api.app.state.mode = "deepseek"
        missing = reply()
        missing["choices"][0]["message"]["content"] = '{"insufficient":true}'
        with patch("quiz_engine.call_model", side_effect=[reply(), missing, reply()]):
            quiz_id = self.new_quiz()
            self.assertTrue(self.answer(quiz_id).json()["insufficient"])
            self.assertEqual(self.count(), 0)
            self.assertEqual(self.answer(quiz_id).status_code, 200)
            self.assertEqual(self.count(), 1)

    def test_live_quiz_survives_new_application_lifespan(self):
        quiz_id = self.new_quiz()
        with TestClient(api.app) as client:
            r = client.post("/quiz/answer", json={"quiz_id": quiz_id, "user_answer": "键值对"})
            self.assertEqual(r.status_code, 200)
        self.assertEqual(self.answer(quiz_id).headers["X-Quiz-Replayed"], "true")
