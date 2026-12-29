from pathlib import Path

NOTES_DIR = Path(__file__).resolve().parent / "notes"


MAX_CHARS = 16000


class NoteTooLongError(ValueError):
    pass


class NoteNotFoundError(ValueError):
    code = "NOT_FOUND"


def read_note(filename: str) -> dict[str, str]:
    if not isinstance(filename, str):
        raise TypeError("filename 必须是字符串 str")

    if (
        Path(filename).name != filename
        or Path(filename).suffix.lower() not in (".md", ".txt")
        or "/" in filename
        or chr(92) in filename
        or ":" in filename
        or chr(0) in filename
        or filename.startswith(".")
        or (NOTES_DIR / filename).is_symlink()
    ):
        raise ValueError("仅支持笔记目录中的 Markdown 或 TXT 普通文件")
    note_path = (NOTES_DIR / filename).resolve()

    if note_path.parent != NOTES_DIR.resolve():
        raise ValueError("只能读取 notes 目录顶层的文件")

    try:
        if note_path.stat().st_size > MAX_CHARS * 4:
            raise NoteTooLongError("笔记超过 16000 字符，请先拆分。")
        if not note_path.is_file():
            raise ValueError("笔记必须是普通文件")
        content = note_path.read_text(encoding="utf-8")
        if len(content) > MAX_CHARS:
            raise NoteTooLongError("笔记超过 16000 字符，请先拆分。")
    except FileNotFoundError as exc:
        raise NoteNotFoundError(f"找不到笔记：{filename}") from exc
    except (OSError, UnicodeError) as exc:
        raise ValueError("读取笔记失败，请检查文件是否存在且使用 UTF-8 编码") from exc

    return {
        "filename": note_path.name,
        "content": content,
    }


def list_notes() -> dict[str, list[str]]:
    filenames = []

    try:
        for note_path in NOTES_DIR.iterdir():
            if (
                not note_path.is_file()
                or note_path.is_symlink()
                or note_path.name.startswith(".")
                or ":" in note_path.name
                or chr(92) in note_path.name
            ):
                continue

            if note_path.suffix.lower() not in (".md", ".txt"):
                continue

            filenames.append(note_path.name)
    except OSError as exc:
        raise ValueError("无法列出笔记，请检查 notes 目录") from exc

    filenames.sort()
    return {"filenames": filenames}


def search_notes(keyword: str) -> dict:
    if not isinstance(keyword, str):
        raise TypeError("keyword 必须是字符串 str")

    keyword = keyword.strip()
    if not keyword:
        raise ValueError("keyword 不能为空")

    matches = []
    skipped = 0
    count = 0
    for filename in list_notes()["filenames"]:
        try:
            note = read_note(filename)
        except ValueError:
            skipped += 1
            continue
        for line_number, line in enumerate(note["content"].splitlines(), start=1):
            if keyword.lower() in line.lower():
                count += 1
                if len(matches) >= 20:
                    continue
                idx = line.lower().find(keyword.lower())
                matches.append(
                    {
                        "filename": note["filename"],
                        "line_number": line_number,
                        "content": line[max(0, idx - 80) : idx + 160],
                    }
                )

    return {
        "keyword": keyword,
        "count": count,
        "skipped": skipped,
        "truncated": count > len(matches),
        "matches": matches,
    }
