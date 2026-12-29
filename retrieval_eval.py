"""Small labelled development set. Run with python retrieval_eval.py, no model or user notes."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from note_tools import search_notes
from retrieval import ranked_search

NOTES = {
    "00-overview.md": "课程索引\n下周讨论 Python、工具调用、分类和检索。",
    "dict.md": "Python 字典\n字典使用键值对保存数据。\n可以通过键访问对应的值。",
    "agent.md": "Agent 循环\n模型决定是否调用工具。\n程序执行工具，并把结果返回给模型。",
    "tools.md": "工具调用\n模型生成函数参数，程序检查参数后再执行。",
    "precision.md": "分类指标 Precision\n预测为正的样本中真正为正的比例。",
    "recall.md": "分类指标 Recall\n实际为正的样本中被找出的比例。",
    "rank.md": "Rerank\n先检索候选，再对候选文档进行排序。",
    "rag.md": "RAG\n将检索得到的证据加入提示词，再交给大语言模型生成回答。",
    "queue.md": "消息队列\n消费者处理成功后才确认消息。\n重复投递需要幂等处理。",
    "vector.md": "向量搜索\n通过近似最近邻索引快速检索相关文档。",
    "http.md": "HTTP 请求重试\n遇到限流，先等待再尝试发送请求。",
    "db.md": "数据库事务\n提交时一起生效，失败时一起回滚。",
}
CASES = [
    ("字典使用键值对", "dict.md"),
    ("模型决定是否调用工具", "agent.md"),
    ("工具调用", "tools.md"),
    ("消息队列", "queue.md"),
    ("数据库事务", "db.md"),
    ("分类指标 Recall", "recall.md"),
    ("HTTP 请求重试", "http.md"),
    ("Rerank", "rank.md"),
    ("字典如何保存数据", "dict.md"),
    ("如何通过键访问", "dict.md"),
    ("模型 工具 结果", "agent.md"),
    ("限流 请求", "http.md"),
    ("事务 回滚", "db.md"),
    ("队列 重复投递", "queue.md"),
    ("向量 最近邻", "vector.md"),
    ("分类 真正 比例", "precision.md"),
    ("Python dict", "dict.md"),
    ("智能体循环", "agent.md"),
    ("函数调用", "tools.md"),
    ("精确率", "precision.md"),
    ("召回率", "recall.md"),
    ("检索增强生成", "rag.md"),
    ("重排序", "rank.md"),
    ("向量检索", "vector.md"),
]
# Harder follow-up cases, with synonyms and incomplete wording outside the alias list.
CASES += [
    ("哪个指标衡量漏检", "recall.md"),
    ("消息重复怎么办", "queue.md"),
    ("失败一起回滚", "db.md"),
    ("如何用 key 取值", "dict.md"),
    ("怎样对候选文档排序", "rank.md"),
    ("HTTP 限流", "http.md"),
    ("用索引搜索最近邻", "vector.md"),
    ("智能体如何执行工具", "agent.md"),
]
NEGATIVES = [
    "量子力学",
    "机器翻译",
    "Python 装饰器",
    "HTTP 缓存",
    "区块链",
    "线性代数",
    "召回率曲线图",
    "光学成像",
]


def evaluate(search):
    ranks = []
    misses = []
    for query, want in CASES:
        files = list(dict.fromkeys(hit["filename"] for hit in search(query)["matches"]))[:3]
        rank = files.index(want) + 1 if want in files else 0
        ranks.append(rank)
        if rank != 1:
            misses.append(query)
    false_hits = [q for q in NEGATIVES if search(q)["matches"]]
    return {
        "top1": ranks.count(1),
        "top3": sum(bool(r) for r in ranks),
        "mrr@3": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
        "false_hits": false_hits,
        "not_first": misses,
    }


def benchmark():
    with tempfile.TemporaryDirectory() as folder, patch("note_tools.NOTES_DIR", Path(folder)):
        for name, content in NOTES.items():
            (Path(folder) / name).write_text(content, encoding="utf-8")
        return {
            "literal": evaluate(search_notes),
            "ranked": evaluate(lambda q: ranked_search(q, expand=False)),
            "ranked_alias": evaluate(ranked_search),
        }


if __name__ == "__main__":
    print(json.dumps(benchmark(), ensure_ascii=False, indent=2))
