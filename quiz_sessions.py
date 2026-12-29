"""One graded attempt per quiz. Never hold a SQLite transaction during inference."""

import json
import time
from uuid import uuid4

from quiz_store import database, insert_record

TTL = 24 * 3600
LEASE = 120


class QuizError(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code


def create_quiz_session(filename, question, source_hash, mode, line_number=None):
    quiz_id = uuid4().hex
    with database(write=True) as db:
        now = time.time()
        db.execute(
            "DELETE FROM sessions WHERE expires <= ? AND COALESCE(lease_until,0) <= ?", (now, now)
        )
        db.execute(
            """
            INSERT INTO sessions(quiz_id, filename, question, source_hash, mode, line_number, expires)
            VALUES (?,?,?,?,?,?,?)
        """,
            (quiz_id, filename, question, source_hash, mode, line_number, now + TTL),
        )
    return quiz_id


def claim(quiz_id, answer):
    with database(write=True) as db:
        now = time.time()
        row = db.execute("SELECT * FROM sessions WHERE quiz_id=?", (quiz_id,)).fetchone()
        if not row or row["expires"] <= now:
            raise QuizError(404, "expired", "题目不存在或已失效，请重新出题")
        if row["response"]:
            saved = db.execute(
                "SELECT payload FROM attempts WHERE quiz_id=?", (quiz_id,)
            ).fetchone()
            if json.loads(saved["payload"])["user_answer"] != answer:
                raise QuizError(409, "completed", "此题已经提交过其他答案，请重新出题。")
            return dict(row)
        if row["owner"] and row["lease_until"] > now:
            raise QuizError(409, "busy", "正在评阅，稍后提交相同答案即可取回结果。")
        owner = uuid4().hex
        db.execute(
            "UPDATE sessions SET owner=?, lease_until=? WHERE quiz_id=?",
            (owner, now + LEASE, quiz_id),
        )
        return {**row, "owner": owner}


def release(session):
    with database(write=True) as db:
        db.execute(
            "UPDATE sessions SET owner=NULL, lease_until=NULL WHERE quiz_id=? AND owner=?",
            (session["quiz_id"], session["owner"]),
        )


def complete(session, answer, result):
    with database(write=True) as db:
        now = time.time()
        changed = db.execute(
            """
            UPDATE sessions SET response=?, owner=NULL, lease_until=NULL
            WHERE quiz_id=? AND owner=? AND lease_until>? AND expires>?
        """,
            (
                json.dumps(result, ensure_ascii=False),
                session["quiz_id"],
                session["owner"],
                now,
                now,
            ),
        )
        if changed.rowcount != 1:
            raise QuizError(409, "lost_lease", "本次评阅已超时，请重新提交。")
        insert_record(
            db,
            {
                "quiz_id": session["quiz_id"],
                "filename": session["filename"],
                "question": session["question"],
                "user_answer": answer,
                "feedback": result["answer"],
                "mode": session["mode"],
                "evidence": result["evidence"],
                "source_hash": session["source_hash"],
            },
        )
