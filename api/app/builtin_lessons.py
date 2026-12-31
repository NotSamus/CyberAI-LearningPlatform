"""The lessons the platform comes with, shown under Explore. They are written as text files in
content/lessons/ at the top of the repository, one folder per topic, one folder per lesson:

    content/lessons/cyber/01-tls-basics/lecture.md      a lesson, in the format of app/lesson_folder.py
    content/lessons/cyber/01-tls-basics/padlock.png     a picture it shows
    content/lessons/ai/01-what-is-ml/lecture.md

`sync` brings the database in line with the folder (`python -m app.manage sync-lessons`, which
dev.sh runs on every start). Each lesson is known by its topic and its folder's name without the
number in front ("cyber/tls-basics", its builtin_key), so renumbering folders only reorders the
lessons, and a lesson changed in its folder is changed in place: students keep their progress, and
only answers to knowledge checks whose question changed are forgotten (as when a teacher publishes).

Built-in lessons are published to everyone, listed under Explore and nowhere else (not on Home, not
under Teach > Lessons). The folder is where they are edited: a change made to one in the site is
undone at the next sync. A lesson whose folder is removed is unpublished, not deleted, so what
students did in it is kept should it come back.

Not yet: notebook links ([[notebook: ...]]). They are left out, with a warning.
"""
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, undefer

from app import lesson_folder, lesson_zip, lessons
from app.lessons import LessonError
from app.models import Lesson, LessonImage

CONTENT_DIR = Path(__file__).resolve().parents[2] / "content" / "lessons"
# The topic folders, in the order Explore shows them, and the tag their lessons get.
TOPICS = {"cyber": "Cybersecurity", "ai": "AI"}


@dataclass
class Report:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    hidden: list[str] = field(default_factory=list)         # unpublished: their folder is gone
    problems: list[str] = field(default_factory=list)       # warnings and lessons that could not be brought in


def topic_of(key: str) -> str:
    return key.split("/", 1)[0]


def _key(topic: str, folder: Path) -> str:
    name = re.sub(r"^\d+[-_ .]*", "", folder.name) or folder.name
    return f"{topic}/{name}"


def _zipped(folder: Path) -> bytes:
    """The lesson's folder as a .zip, so that it is read and checked as an import is."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(folder).parts):
                archive.write(path, f"{folder.name}/{path.relative_to(folder).as_posix()}")
    return buffer.getvalue()


def _folders(root: Path) -> list[tuple[str, Path]]:
    """(topic, lesson folder), in order: topic by topic, then by the folders' names (2 before 10)."""
    found = []
    for topic in TOPICS:
        if (root / topic).is_dir():
            lesson_dirs = [d for d in (root / topic).iterdir() if d.is_dir() and (d / lesson_folder.LECTURE).is_file()]
            found += [(topic, d) for d in sorted(lesson_dirs, key=lambda d: lesson_folder._in_order(d.name))]
    return found


def _bring_in(db: Session, key: str, folder: Path, position: int, report: Report) -> None:
    found = lesson_zip.read(db, _zipped(folder))
    report.problems += [f"{key}: {warning}" for warning in found.warnings]
    new = found.lessons[0]
    if any(block["type"] == "assignment" for block in new.blocks):
        report.problems.append(f"{key}: notebook links are not supported in built-in lessons yet, so they are left out.")
        new.blocks = [block for block in new.blocks if block["type"] != "assignment"]
    tags = lessons.check_tags(db, [TOPICS[topic_of(key)], *new.tags])

    lesson = db.scalar(select(Lesson).where(Lesson.builtin_key == key).options(undefer(Lesson.blocks), undefer(Lesson.live_blocks)))
    is_new = lesson is None
    if is_new:
        lesson = Lesson(builtin_key=key, title=new.title, blocks=[], live_blocks=[], for_everyone=True)
        db.add(lesson)
        db.flush()

    # Pictures: the ones it has already are kept as they are (same bytes, same id), so an unchanged
    # lesson stays unchanged; new ones are added, and those no longer shown are removed below.
    have = {image.data: image.id for image in db.scalars(
        select(LessonImage).where(LessonImage.lesson_id == lesson.id).options(undefer(LessonImage.data)),
    )}
    picture_ids = {}
    for path in dict.fromkeys(new.pictures.values()):
        kind, data = found.pictures[path]
        if data not in have:
            image = LessonImage(lesson_id=lesson.id, content_type=kind, data=data)
            db.add(image)
            db.flush()
            have[data] = image.id
        picture_ids[path] = have[data]
    blocks = lessons.check_blocks(db, lesson, [lesson_zip._linked(block, new, picture_ids, {}) for block in new.blocks])

    same = (
        not is_new and lesson.published and lesson.archived_at is None and lesson.live_blocks == blocks
        and (lesson.title, lesson.summary, lesson.tags, lesson.position) == (new.title, new.summary, tags, position)
    )
    if same:
        db.rollback()       # nothing to change, not even a picture
        report.unchanged.append(key)
        return
    lesson.title, lesson.summary, lesson.tags, lesson.position = new.title, new.summary, tags, position
    lesson.for_everyone, lesson.course_id, lesson.archived_at = True, None, None
    lesson.blocks = blocks
    lessons.publish(db, lesson)         # commits; refuses (LessonError) a lesson with an unfinished question
    db.execute(delete(LessonImage).where(LessonImage.lesson_id == lesson.id, LessonImage.id.not_in(lessons.picture_ids(blocks))))
    db.commit()
    (report.added if is_new else report.updated).append(key)


def sync(db: Session, root: Path = CONTENT_DIR) -> Report:
    """Adds, updates and unpublishes built-in lessons so that they are what the folder says. Each
    lesson is brought in on its own: one that cannot be leaves the others as they are."""
    report = Report()
    seen = set()
    for position, (topic, folder) in enumerate(_folders(root), start=1):
        key = _key(topic, folder)
        if key in seen:
            report.problems.append(f"{topic}/{folder.name}: another folder of {topic} has the same name after its number, so it is left out.")
            continue
        seen.add(key)
        try:
            _bring_in(db, key, folder, position, report)
        except LessonError as e:
            db.rollback()
            report.problems.append(f"{topic}/{folder.name} was not brought in: {e}")
    for lesson in db.scalars(select(Lesson).where(Lesson.builtin_key.is_not(None), Lesson.builtin_key.not_in(seen or {""}))):
        if lesson.published:
            lesson.published = False
            report.hidden.append(lesson.builtin_key)
    db.commit()
    return report
