import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
from retrieval import ranked_search
from retrieval_eval import benchmark


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("note_tools.NOTES_DIR", self.root))
        self.enterContext(
            patch.dict(os.environ, QUIZ_MODE="offline", QUIZ_DB=str(self.root / "test.sqlite3"))
        )
        self.note = self.root / "guide.md"
        self.note.write_text("Python 字典\n字典使用键值对保存数据。", encoding="utf-8")

    def test_cached_edits_and_removal(self):
        with patch(
            "retrieval.note_tools.read_note", wraps=__import__("note_tools").read_note
        ) as read:
            self.assertEqual(ranked_search("dict")["count"], 1)
            ranked_search("字典")
            self.assertEqual(read.call_count, 1)
            self.note.write_text("新笔记\n消费者收到消息。", encoding="utf-8")
            self.assertEqual(ranked_search("dict")["count"], 0)
            self.assertEqual(ranked_search("消费者")["matches"][0]["line_number"], 2)
            self.note.unlink()
            self.assertEqual(ranked_search("消费者")["count"], 0)

    def test_topic_preview_and_offline_quiz(self):
        with TestClient(api.app) as client:
            r = client.get("/notes/search", params={"q": "字典如何保存数据"})
            self.assertEqual(r.json()["matches"][0]["line_number"], 2)
            q = client.post("/quiz/generate-by-topic", json={"topic": "Python dict"}).json()
            self.assertEqual(q["read_files"], ["guide.md"])
            answer = client.post(
                "/quiz/answer", json={"quiz_id": q["quiz_id"], "user_answer": "键值对"}
            )
            self.assertEqual(answer.json()["evidence"]["quote"], "字典使用键值对保存数据。")
            self.assertEqual(client.get("/notes/search", params={"q": " "}).status_code, 400)
            self.assertEqual(client.get("/notes/search", params={"q": "a" * 121}).status_code, 422)

    def test_unrelated_and_invalid_files(self):
        (self.root / "invalid.md").write_bytes(bytes([255]))
        (self.root / "hidden.json").write_text("Python 装饰器", encoding="utf-8")
        result = ranked_search("Python 装饰器")
        self.assertEqual((result["count"], result["skipped"]), (0, 1))

    def test_document_diversity_and_stable_ties(self):
        for index in range(8):
            (self.root / f"{index}.txt").write_text("数据库事务\n" * 25, encoding="utf-8")
        result = ranked_search("事务")
        self.assertTrue(result["truncated"])
        self.assertEqual(result["count"], 8)
        self.assertEqual([i["filename"] for i in result["matches"]], [f"{i}.txt" for i in range(5)])

    def test_word_boundaries_and_normalization(self):
        (self.root / "false.txt").write_text("prediction", encoding="utf-8")
        self.assertEqual(ranked_search("ＤＩＣＴ")["count"], 1)
        self.assertEqual(ranked_search("ＤＩＣＴ")["matches"][0]["filename"], "guide.md")

    def test_labelled_regression(self):
        result = benchmark()
        self.assertGreater(result["ranked_alias"]["top1"], result["literal"]["top1"])
        self.assertGreaterEqual(result["ranked_alias"]["top1"], 24)
        self.assertEqual(result["ranked_alias"]["false_hits"], [])
