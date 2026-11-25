import json
import unittest
from pathlib import Path
from unittest.mock import patch

from note_tools import NoteNotFoundError, read_note
from tool_call_demo import run_agent


class NoteToolResultsTest(unittest.TestCase):
    def test_missing_note_has_not_found_code(self):
        with self.assertRaises(NoteNotFoundError) as raised:
            read_note("missing-practice.md")

        self.assertEqual(raised.exception.code, "NOT_FOUND")
        self.assertIsInstance(raised.exception.__cause__, FileNotFoundError)

    def test_other_read_errors_are_not_not_found(self):
        errors = [PermissionError(), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid byte")]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                with patch.object(Path, "read_text", side_effect=error):
                    with self.assertRaises(ValueError) as raised:
                        read_note("python_dict.md")
                self.assertNotIsInstance(raised.exception, NoteNotFoundError)
                self.assertIs(raised.exception.__cause__, error)

    def test_tool_results_are_sent_to_model_with_original_ids(self):
        tool_calls = [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": "read_note",
                    "arguments": json.dumps({"filename": filename}),
                },
            }
            for call_id, filename in [
                ("call_missing", "missing-practice.md"),
                ("call_existing", "python_dict.md"),
            ]
        ]
        tool_request = {"role": "assistant", "content": None, "tool_calls": tool_calls}
        final_message = {
            "role": "assistant",
            "content": json.dumps({"insufficient": False, "answer": "一份笔记未找到。"}),
        }
        responses = [
            {"choices": [{"finish_reason": "tool_calls", "message": tool_request}]},
            {"choices": [{"finish_reason": "stop", "message": final_message}]},
        ]
        with patch("tool_call_demo.call_model", side_effect=responses) as model:
            result = run_agent("读取 missing-practice.md 和 python_dict.md", [])

        self.assertTrue(result["ok"])
        self.assertEqual(result["read_files"], ["python_dict.md"])
        self.assertEqual(model.call_count, 2)
        follow_up = model.call_args_list[1].args[0]
        self.assertEqual(follow_up[-3], tool_request)
        missing, existing = follow_up[-2:]
        self.assertEqual(missing["role"], "tool")
        self.assertEqual(missing["tool_call_id"], tool_calls[0]["id"])
        self.assertEqual(json.loads(missing["content"]), {
            "ok": False,
            "error_code": "NOT_FOUND",
            "error": "找不到笔记：missing-practice.md",
        })
        self.assertEqual(existing["role"], "tool")
        self.assertEqual(existing["tool_call_id"], tool_calls[1]["id"])
        self.assertEqual(json.loads(existing["content"]), {
            "ok": True,
            "data": read_note("python_dict.md"),
        })


if __name__ == "__main__":
    unittest.main()
