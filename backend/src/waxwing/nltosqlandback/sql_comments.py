"""Puts back comments the model dropped when it changed a query (refine, update, accelerate, fix).

The prompts ask for every comment to be kept (`nlsql_backend.KEEP_LAYOUT_RULE`), but a model still
drops one now and then - most often the one on the first line. A comment is put back only where its
place is certain:

- a comment before the first line of code goes back at the top, if the new query has no comment
  there of its own (an update may have reworded it);
- a comment on lines of its own goes back above the line of code that followed it, and one at the
  end of a line of code goes back at the end of that line - when that line of code is in both
  queries unchanged, once each, and the new query has no comment of its own in that place.

Anything else - a comment on a line the model changed, or in the middle of a line - stays dropped,
and shows in the diff. The result must parse to the same syntax tree as the model's query, or the
model's query is kept as it was.
"""

from __future__ import annotations

import dataclasses
import logging
from collections import Counter
from typing import Optional

from . import request_context, sql_format

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class Restored:
    sql: str
    restored: int = 0
    lost: int = 0


@dataclasses.dataclass
class _Comment:
    text: str
    first_line: int
    last_line: int
    #: Where it starts on its first line, and whether only whitespace follows it on its last.
    start_col: int
    ends_line: bool


@dataclasses.dataclass
class _Lines:
    lines: list[str]
    code: list[str]
    comments: list[_Comment]
    #: Whether each line starts and ends outside any string, quoted name or comment.
    clear: list[bool]


def restore(original: str, rewritten: str, dialect: Optional[str] = None) -> Restored:
    """`rewritten` with the comments of `original` it dropped put back where they can be placed.
    Records how many were put back and how many couldn't be on the request's log line."""
    result = _restore(original, rewritten, dialect)
    context = request_context.current()
    if context is not None and (result.restored or result.lost):
        context.attributes["commentsRestored"] = result.restored
        context.attributes["commentsLost"] = result.lost
    if result.restored or result.lost:
        logger.info("comments the model dropped: %d put back, %d couldn't be", result.restored, result.lost)
    return result


def _restore(original: str, rewritten: str, dialect: Optional[str]) -> Restored:
    if not original or not rewritten:
        return Restored(rewritten)
    before = _scan(original)
    after = _scan(rewritten)
    kept = Counter(_key(comment.text) for comment in after.comments)
    missing = []
    for comment in before.comments:
        if kept[_key(comment.text)]:
            kept[_key(comment.text)] -= 1
        else:
            missing.append(comment)
    if not missing:
        return Restored(rewritten)

    above: dict[int, list[int]] = {}
    at_end: dict[int, str] = {}
    lost = 0
    for comment in missing:
        placed = _place(comment, before, after, above, at_end)
        lost += not placed
    restored = len(missing) - lost
    if not restored:
        return Restored(rewritten, 0, lost)

    lines = []
    for i, line in enumerate(after.lines):
        lines.extend(before.lines[n] for n in sorted(set(above.get(i, []))))
        lines.append(line + at_end[i] if i in at_end else line)
    text = "\n".join(lines)
    if not _same_query(text, rewritten, dialect):
        logger.info("not putting comments back: the query wouldn't parse the same")
        return Restored(rewritten, 0, len(missing))
    return Restored(text, restored, lost)


def _place(comment: _Comment, before: _Lines, after: _Lines, above: dict[int, list[int]], at_end: dict[int, str]) -> bool:
    lines = range(comment.first_line, comment.last_line + 1)
    if not all(before.clear[i] for i in lines):
        return False
    own_lines = all(not before.code[i].strip() for i in lines)
    if own_lines:
        following = next((i for i in range(comment.last_line + 1, len(before.lines)) if before.code[i].strip()), None)
        if following is None:
            return False
        if not any(before.code[i].strip() for i in range(comment.first_line)):
            target = _first_code_line(after)
            if target is None or any(c.last_line < target for c in after.comments):
                return False
        else:
            target = _same_line(before, following, after)
            if target is None or (target > 0 and _is_comment_line(after, target - 1)):
                return False
        above.setdefault(target, []).extend(lines)
        return True
    if comment.first_line != comment.last_line or not comment.ends_line:
        return False
    line = comment.first_line
    target = _same_line(before, line, after)
    if target is None or target in at_end or any(c.first_line <= target <= c.last_line for c in after.comments):
        return False
    gap = before.code[line][len(before.code[line].rstrip()):] or " "
    at_end[target] = gap + before.lines[line][comment.start_col:].rstrip()
    after.lines[target] = after.lines[target].rstrip()
    return True


def _same_line(before: _Lines, line: int, after: _Lines) -> Optional[int]:
    """The line of `after` with the same code as `before`'s `line`, when each has it once."""
    code = _norm(before.code[line])
    if not code or [_norm(c) for c in before.code].count(code) != 1:
        return None
    matches = [i for i, c in enumerate(after.code) if _norm(c) == code]
    if len(matches) != 1 or not after.clear[matches[0]]:
        return None
    return matches[0]


def _first_code_line(lines: _Lines) -> Optional[int]:
    return next((i for i, code in enumerate(lines.code) if code.strip()), None)


def _is_comment_line(lines: _Lines, i: int) -> bool:
    return not lines.code[i].strip() and any(c.first_line <= i <= c.last_line for c in lines.comments)


def _same_query(text: str, rewritten: str, dialect: Optional[str]) -> bool:
    a = sql_format._parse(text, dialect)
    b = sql_format._parse(rewritten, dialect)
    return a is not None and b is not None and len(a) == len(b) and all(x == y for x, y in zip(a, b))


def _key(text: str) -> str:
    body = text.strip()
    if body.startswith("--"):
        body = body[2:]
    elif body.startswith("/*"):
        body = body[2:-2] if body.endswith("*/") else body[2:]
    return " ".join(body.split()).lower()


def _norm(code: str) -> str:
    return " ".join(code.split()).lower()


def _scan(text: str) -> _Lines:
    """`text` split into lines, each with its comments taken out, and the comments themselves.
    Strings and quoted names are followed so a ``--`` inside one isn't taken for a comment."""
    lines = text.split("\n")
    code = [[] for _ in lines]
    clear = [True] * len(lines)
    comments: list[_Comment] = []
    state = None  # None, "'", '"', "--" or "/*"
    start = (0, 0)
    buf: list[str] = []
    for n, line in enumerate(lines):
        if state is not None:
            clear[n] = False
        i = 0
        while i < len(line):
            ch, pair = line[i], line[i:i + 2]
            if state is None:
                if pair == "--":
                    comments.append(_Comment(line[i:], n, n, i, True))
                    break
                if pair == "/*":
                    state, start, buf = "/*", (n, i), ["/*"]
                    i += 2
                    continue
                if ch in "'\"":
                    state = ch
                code[n].append(ch)
            elif state == "/*":
                if pair == "*/":
                    buf.append("*/")
                    ends = not line[i + 2:].strip()
                    comments.append(_Comment("".join(buf), start[0], n, start[1], ends))
                    state = None
                    i += 2
                    continue
                buf.append(ch)
            else:
                code[n].append(ch)
                if ch == state:
                    state = None
            i += 1
        if state == "/*":
            buf.append("\n")
        if state is not None:
            clear[n] = False
    return _Lines(lines, ["".join(c) for c in code], comments, clear)
