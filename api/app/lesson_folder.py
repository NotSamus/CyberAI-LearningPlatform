"""A zipped folder of lectures, written as text files, turned into what a lessons export holds
(app/lesson_zip.py), so that importing checks and stores both the same way.

    AI-lecture/01-intro/lecture.md              a lesson; lessons are in the order of their folders' names
    AI-lecture/01-intro/diagrams/loop.png       a picture it shows
    AI-lecture/01-intro/python-lab/python-lab.ipynb    a notebook it links to, with its data files beside it

lecture.md is the text of "Write or paste a whole lesson as text" in the lesson editor (importText in
frontend/lib/lessons.ts: change the two together), plus, each on a line of its own:

    ---                                         at the top: the lesson's title and summary
    title: Introduction
    summary: What the course is about.
    ---
    ![what it shows](diagrams/loop.png)         a picture
    [[notebook: python-lab]]                    a link to the notebook python-lab/python-lab.ipynb

A notebook's title is its first heading. Everything else in the folder is ignored.
"""
import json
import re
from posixpath import basename, dirname, join, normpath
from urllib.parse import unquote

from app import assignments, lessons
from app.lessons import LessonError

LECTURE = "lecture.md"
MAX_LECTURE_BYTES = 2 * lessons.MAX_LESSON_BYTES


def _in_order(path: str) -> list:
    """Sorts 2-loops before 10-files."""
    return [int(part) if part.isdecimal() else part.lower() for part in re.split(r"(\d+)", path)]


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    """The "title: ..." lines at the top, between two lines of ---, and the text after them."""
    match = re.match(r"---\n(.*?)\n---(?:\n|$)", text, re.S)
    if not match:
        return {}, text
    pairs = (line.split(":", 1) for line in match[1].split("\n") if ":" in line)
    return {key.strip().lower(): value.strip() for key, value in pairs}, text[match.end():]


def _blocks(text: str, folder: str) -> list[dict]:
    """The lecture's blocks, as in an exported lesson.json: pictures and notebooks named by their file in the .zip."""
    blocks: list[dict] = []
    prose: list[str] = []
    lines = text.split("\n")

    def add(kind: str, **fields) -> None:
        blocks.append({"type": kind, "id": f"b{len(blocks) + 1:03d}", **fields})

    def end_prose() -> None:
        if written := "\n".join(prose).strip():
            add("text", text=written)
        prose.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if fence := re.match(r"```\s*([\w+#.-]*)\s*$", line):
            end_prose()
            code = []
            while i < len(lines) and not re.match(r"```\s*$", lines[i]):
                code.append(lines[i])
                i += 1
            i += 1      # the closing ```
            add("code", language=fence[1], code="\n".join(code))
        elif question := re.match(r"\?\?\s*(.+)$", line):
            end_prose()
            asked, options, answers, why = [question[1]], [], [], []
            while i < len(lines) and lines[i].strip():
                if choice := re.match(r"\s*[-*]\s*\[([ xX])\]\s*(.+)$", lines[i]):
                    options.append({"id": f"b{len(blocks) + 1:03d}o{len(options) + 1}", "text": choice[2].strip(), "correct": choice[1] != " "})
                elif accepted := re.match(r"\s*=\s*(.+)$", lines[i]):
                    answers.append(accepted[1].strip())
                elif reason := re.match(r"\s*>\s?(.*)$", lines[i]):
                    why.append(reason[1])
                elif not options and not answers:
                    asked.append(lines[i])      # the question goes on
                else:
                    break
                i += 1
            shared = {"question": "\n".join(asked).strip(), "explanation": "\n".join(why).strip()}
            if answers and not options:
                add("short_answer", **shared, answers=answers)
            else:
                add("multiple_choice", **shared, options=options)
        elif callout := re.match(r">\s*\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*(.*)$", line, re.I):
            end_prose()
            said = [callout[2]] if callout[2] else []
            while i < len(lines) and lines[i].startswith(">"):
                said.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            tone = {"TIP": "tip", "WARNING": "warning", "CAUTION": "warning"}.get(callout[1].upper(), "note")
            add("callout", tone=tone, text="\n".join(said).strip())
        elif picture := re.match(r"!\[(.*)\]\((.+)\)\s*$", line):
            end_prose()
            add("image", alt=picture[1].strip(), image=normpath(join(folder, unquote(picture[2].strip()))))
        elif notebook := re.match(r"\[\[notebook:\s*(.+?)\s*\]\]\s*$", line):
            end_prose()
            add("assignment", notebook=join(folder, notebook[1], f"{notebook[1]}.ipynb"))
        else:
            if re.match(r"#{1,6}\s", line):
                end_prose()
            prose.append(line)
    end_prose()
    return blocks


def _notebook_title(data: bytes, path: str) -> str:
    """The notebook's first heading, or its file's name."""
    try:
        for cell in json.loads(data)["cells"]:
            text = "".join(cell["source"])      # a string, or a list of lines
            if cell["cell_type"] == "markdown" and (heading := re.search(r"^#\s+(.+)$", text, re.M)):
                return heading[1].strip()[:assignments.MAX_TITLE_LENGTH]
    except (ValueError, KeyError, TypeError):
        pass        # not a notebook: importing it says so
    return basename(path).removesuffix(".ipynb")[:assignments.MAX_TITLE_LENGTH]


def as_export(files) -> tuple[dict, dict[str, dict], list[str]] | None:
    """What lessons.json and each lesson's file would say if this folder were a lessons export, and
    warnings for the teacher. None when there is no lecture.md in it. `files`: lesson_zip._Files."""
    names = files.archive.namelist()
    lectures = sorted((name for name in names if basename(name) == LECTURE), key=_in_order)
    if not lectures:
        return None
    # The lessons are the lectures nearest the top, whether the .zip holds the course's folder, what
    # is in it, or one lecture. Those further down are drafts or old versions put away in a folder.
    top = min(name.count("/") for name in lectures)
    deeper = [dirname(name) for name in lectures if name.count("/") > top]
    warnings = [f"Left out, as they are further down than the other lessons: {', '.join(deeper)}."] if deeper else []

    made, notebooks = {}, {}
    for path in (name for name in lectures if name.count("/") == top):
        folder = dirname(path)
        try:
            text = files.read(path, MAX_LECTURE_BYTES).decode("utf-8-sig")
        except UnicodeDecodeError:
            raise LessonError(f"{path} is not plain text. Save it as UTF-8 text.")
        meta, body = _front_matter(text.replace("\r\n", "\n").replace("\r", "\n"))
        blocks = _blocks(body, folder)
        made[path] = {"title": meta.get("title") or basename(folder) or "Lesson", "summary": meta.get("summary", ""), "blocks": blocks}
        for notebook in (block["notebook"] for block in blocks if block["type"] == "assignment"):
            if notebook in notebooks or notebook not in names:
                continue        # one that is not there is said by lesson_zip.read
            beside = [n for n in names if dirname(n) == dirname(notebook) and n != notebook and basename(n) and basename(n)[0] not in "._"]
            notebooks[notebook] = {
                "file": notebook, "title": _notebook_title(files.read(notebook, assignments.MAX_NOTEBOOK_BYTES), notebook), "data": beside,
            }
    return {"lessons": list(made), "notebooks": list(notebooks.values())}, made, warnings
