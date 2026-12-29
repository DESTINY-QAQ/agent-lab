"""In-process lexical retrieval for a personal collection of Markdown and TXT notes."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import note_tools

# Query and document use exactly the same small, inspectable vocabulary.
ALIASES = {
    "dict": "字典",
    "dictionary": "字典",
    "智能体": "agent",
    "向量检索": "向量搜索",
    "召回率": "recall",
    "精确率": "precision",
    "大语言模型": "llm",
    "检索增强生成": "rag",
    "重排序": "rerank",
    "函数调用": "工具调用",
}
TOKEN = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
FILLER = re.compile(r"为什么|怎么|如何|什么是|是什么|请问|请解释|介绍一下|的|呢|吗")


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def terms(text, expand=True):
    text = normalize(text)
    if expand:
        for source, target in ALIASES.items():
            if not source.isascii():
                text = text.replace(source, " " + target + " ")
    result = []
    for word in TOKEN.findall(text):
        if expand and word.isascii():
            word = ALIASES.get(word, word)
        if word.isascii() or len(word) == 1:
            result.append(word)
        else:
            result.extend(word[i : i + 2] for i in range(len(word) - 1))
    return result


@dataclass(frozen=True)
class Document:
    filename: str
    lines: tuple
    normalized: str
    counts: Counter
    length: int
    title: set


@lru_cache(maxsize=256)
def _document(root, filename, signature, expand):
    lines = tuple(note_tools.read_note(filename)["content"].splitlines())
    counts = Counter(terms("\n".join(lines), expand))
    title = next((s for s in lines if s.strip()), "")
    return Document(
        filename,
        lines,
        normalize("\n".join(lines)),
        counts,
        sum(counts.values()),
        set(terms(title, expand)),
    )


def collection(expand):
    docs = []
    skipped = 0
    for name in note_tools.list_notes()["filenames"]:
        root = note_tools.NOTES_DIR
        try:
            stat = (root / name).lstat()
            signature = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            docs.append(_document(root, name, signature, expand))
        except (OSError, ValueError):
            skipped += 1
    return docs, skipped


def literal_match(text, query):
    if query.isascii() and query.isalnum():
        return re.search(r"(?<![a-z0-9])" + re.escape(query) + r"(?![a-z0-9])", text) is not None
    return query in text


def snippet(doc, query, weights, expand):
    def score(line):
        return (
            int(literal_match(normalize(line), query)),
            math.fsum(weights.get(t, 0) for t in set(terms(line, expand))),
        )

    number, line = max(enumerate(doc.lines, 1), key=lambda item: score(item[1]))
    index = normalize(line).find(query)
    if index < 0:
        index = min((i for t in weights if (i := normalize(line).find(t)) >= 0), default=0)
    start = max(0, index - 45)
    return {"filename": doc.filename, "line_number": number, "content": line[start : start + 160]}


def ranked_search(keyword: str, *, limit=5, expand=True) -> dict:
    if not isinstance(keyword, str) or not 1 <= len(keyword.strip()) <= 120:
        raise ValueError("搜索词长度应为 1 到 120 个字符")
    query = normalize(keyword.strip())
    cleaned = FILLER.sub(" ", query)
    tokens = set(terms(cleaned, expand))
    docs, skipped = collection(expand)
    avg = sum(d.length for d in docs) / max(1, len(docs)) or 1
    weights = {}
    for token in sorted(tokens):
        df = sum(token in doc.counts for doc in docs)
        weights[token] = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
    ranked = []
    for doc in docs:
        if not doc.lines or not tokens:
            continue
        hit = tokens.intersection(doc.counts)
        exact = literal_match(doc.normalized, query)
        # A single Chinese character may not have its own bigram.
        if not exact and len(hit) / len(tokens) < 0.60:
            continue
        score = 0.0
        for token in sorted(hit):
            tf = doc.counts[token]
            score += weights[token] * (
                tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * doc.length / avg))
                + 0.6 * (token in doc.title)
            )
        ranked.append((exact, score, doc))
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2].filename))
    matches = [snippet(doc, query, weights, expand) for _, _, doc in ranked[:limit]]
    return {
        "keyword": keyword,
        "count": len(ranked),
        "skipped": skipped,
        "truncated": len(ranked) > limit,
        "matches": matches,
    }
