"""Autograding with Otter-Grader (https://otter-grader.readthedocs.io).

A teacher writes one notebook in Otter Assign format: questions, their solutions and tests, some of
them hidden. When it is uploaded, `prepare` has Otter turn it into the version students get (no
solutions, only the public tests) and an autograder package (every test). When a student submits,
`grade` has Otter execute their notebook and run every test.

Nothing is executed in this process, which can reach the database. The work is done by the grading
service (grader/ at the project root), in a throwaway container without network access.

Otter runs the student's code and the tests in one process, so the results that come back are only
as trustworthy as that code: it can read the hidden tests there and change what Otter reports, the
questions and their points included. So the results are checked rather than believed: only the
assignment's own questions count, each between 0 and the points the teacher's tests give it
(`question_points`, read once when the notebook is uploaded). A student is never sent Otter's text
about a test, which could carry anything their code printed or returned: only each question's score
and whether its public tests passed. Teachers get everything.
"""
import base64
import json
import math

import httpx

from fastapi.concurrency import run_in_threadpool

from app import config

GRADER_TIMEOUT = 3600       # seconds: a job runs up to 5 minutes and may wait behind other jobs first


class GradingError(Exception):
    """Otter could not do it. `reason` is safe to show; `log` is the end of what Otter printed."""

    def __init__(self, reason: str, log: str = ""):
        super().__init__(reason)
        self.reason, self.log = reason, log

    def __str__(self) -> str:
        return f"{self.reason}\n\n{self.log[-2000:].strip()}".strip()     # the end of the log is where Otter says what failed


class GraderUnreachable(GradingError):
    pass


def _cell_text(cell: dict) -> str:
    source = cell.get("source", "")
    return "".join(source) if isinstance(source, list) else source


def is_otter_master(notebook: bytes) -> bool:
    """Whether a (valid) notebook is written in Otter Assign format: it has the raw cells Otter
    looks for. Any other notebook is a plain assignment, graded by hand."""
    cells = json.loads(notebook).get("cells", [])
    return any(
        cell.get("cell_type") == "raw" and _cell_text(cell).lstrip().startswith(("# ASSIGNMENT CONFIG", "# BEGIN QUESTION"))
        for cell in cells
    )


async def _ask_grader(path: str, name: str, gpu: bool, files: list[tuple[str, tuple[str, bytes]]]) -> dict:
    """`files`: the form's file fields, as (field, (file name, contents)); a field may come more than once."""
    try:
        async with httpx.AsyncClient(base_url=config.GRADER_URL, timeout=GRADER_TIMEOUT) as grader:
            r = await grader.post(
                path,
                headers={"Authorization": f"Bearer {config.GRADER_TOKEN}"},
                data={"name": name, "image": "gpu" if gpu else "cpu"},
                files=files,
            )
    except httpx.HTTPError:
        raise GraderUnreachable("The grading service is not reachable right now.")
    if r.status_code == 200:
        return r.json()
    try:
        detail = r.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        raise GradingError(str(detail.get("reason", "Otter stopped with an error.")), str(detail.get("log", "")))
    raise GradingError(str(detail) if r.status_code == 400 and detail else f"The grading service returned an error ({r.status_code}).")


async def autograded_fields(notebook: bytes, name: str, gpu: bool, data: dict[str, bytes] | None = None) -> dict:
    """What an uploaded notebook adds to its assignment (app.assignments.create) when it is written
    in Otter Assign format: the version for students, the autograder package and each question's
    points. Nothing for any other notebook, which is graded by hand. `data`: the assignment's data
    files (name -> contents), which Otter needs beside the notebook to run it."""
    if not await run_in_threadpool(is_otter_master, notebook):
        return {}
    student, autograder = await prepare(notebook, name, gpu, data or {})
    points = await question_points(student, autograder, name, gpu)
    return {"notebook": student, "master": notebook, "autograder": autograder, "question_points": points, "points": sum(points.values())}


async def prepare(master: bytes, name: str, gpu: bool, data: dict[str, bytes]) -> tuple[bytes, bytes]:
    """(the notebook for students, the autograder package). Otter runs the notebook's own solutions
    against its tests while preparing, and refuses a notebook whose solutions do not pass. The data
    files go beside the notebook there, and into the autograder package, which puts them beside each
    submission it grades."""
    files = [("notebook", (name, master)), *(("data", (file_name, content)) for file_name, content in data.items())]
    answer = await _ask_grader("/prepare", name, gpu, files)
    return base64.b64decode(answer["student"]), base64.b64decode(answer["autograder"])


async def grade(notebook: bytes, autograder: bytes, name: str, gpu: bool) -> dict:
    """Otter's results for a submitted notebook: {"tests": [{name, score, max_score, visibility, output}, ...]}."""
    results = (await _ask_grader("/grade", name, gpu, [("notebook", (name, notebook)), ("autograder", ("autograder.zip", autograder))]))["results"]
    if not isinstance(results, dict) or not isinstance(results.get("tests", []), list):
        raise GradingError("Otter's results could not be read.", str(results)[:2000])
    return results


async def question_points(student_notebook: bytes, autograder: bytes, name: str, gpu: bool) -> dict[str, float]:
    """Each question's points, {"q1": 2.0, ...}: Otter grades the students' version with nothing
    answered. Only the teacher's notebook and tests run there, so unlike a submission's results
    these can be believed. Submissions are checked against them (`checked`)."""
    results = await grade(student_notebook, autograder, name, gpu)
    return {str(t.get("name", "")): _number(t["max_score"]) for t in _scored(results)}


def _number(value) -> float | None:
    """`value` if it is a real, finite number (not True, not NaN), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _scored(results: dict) -> list[dict]:
    """The questions: Otter's entries that have points."""
    return [
        t for t in results.get("tests", [])
        if isinstance(t, dict) and (most := _number(t.get("max_score"))) is not None and most >= 0
    ]


def _score(question: dict) -> float:
    """A question's score, kept between 0 and the question's maximum, whatever the results say."""
    return min(max(_number(question.get("score")) or 0.0, 0.0), _number(question["max_score"]))


def checked(results: dict, points: dict[str, float]) -> tuple[dict, list[str]]:
    """The results with the assignment's own questions and points (`question_points`) in place of the
    ones that came back: each question scores between 0 and its real points, one the results leave
    out scores 0, and one that is not part of the assignment is dropped. Otter's other entries (the
    public tests' report) stay as they are. The second value says what did not match, for the teacher."""
    scored = _scored(results)
    reported = {str(t.get("name", "")): t for t in scored}
    found = [f"{name[:60]}: not a question of this assignment" for name in reported if name not in points]
    questions = []
    for name, most in points.items():
        claim = reported.get(name)
        if claim is None:
            found.append(f"{name}: missing from the results")
            claim = {"name": name, "visibility": "hidden", "output": ""}
        elif _number(claim["max_score"]) != most:
            found.append(f"{name}: reported as out of {_number(claim['max_score']):g} points; it has {most:g}")
        score = min(max(_number(claim.get("score")) or 0.0, 0.0), most)
        questions.append({**claim, "name": name, "max_score": most, "score": score})
    others = [t for t in results.get("tests", []) if isinstance(t, dict) and all(t is not s for s in scored)]
    return {**results, "tests": others + questions}, found[:20]


def totals(results: dict) -> tuple[float, float]:
    """(score, the most it could have been)."""
    scored = _scored(results)
    return float(sum(_score(t) for t in scored)), float(sum(_number(t["max_score"]) for t in scored))


def questions(results: dict | None, with_hidden_output: bool) -> list[dict]:
    """A score per question. Otter's output for a question describes its hidden tests too, so only
    teachers get it."""
    return [
        {"name": str(t.get("name", "")), "score": _score(t), "max_score": _number(t["max_score"])}
        | ({"output": t.get("output", "")} if with_hidden_output else {})
        for t in _scored(results or {})
    ]


def public_output(results: dict | None) -> str:
    """Otter's report on the public tests, for teachers. Not for students: the student's code runs
    with the tests, so this text can carry anything that code printed or returned, also what it read
    from the hidden tests (they see the same report in their notebook with grader.check)."""
    return "\n\n".join(
        str(t["output"]) for t in (results or {}).get("tests", [])
        if isinstance(t, dict) and t.get("visibility") == "visible" and t.get("output")
    )


def public_tests(results: dict | None) -> list[dict]:
    """For students: per question, whether its public tests passed. Names and yes or no only.

    Read from Otter's "Public Tests" summary, which has one line per question at the start of a
    line: "q1 results: All test cases passed!" or "q1 results:" with the failures indented below it
    (where anything the student's code printed ends up). Only the names of questions are looked for."""
    summary = next(
        (t for t in (results or {}).get("tests", []) if isinstance(t, dict) and t.get("name") == "Public Tests" and t.get("visibility") == "visible"),
        None,
    )
    if summary is None:
        return []
    passed_all = summary.get("status") == "passed"
    lines = set(str(summary.get("output") or "").splitlines())
    found = []
    for question in questions(results, with_hidden_output=False):
        name = question["name"]
        if passed_all or f"{name} results: All test cases passed!" in lines:
            found.append({"name": name, "passed": True})
        elif f"{name} results:" in lines:
            found.append({"name": name, "passed": False})
    return found
