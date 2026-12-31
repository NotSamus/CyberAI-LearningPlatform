"""Lessons over HTTP (the rules are in app/lessons.py).

`teach_router`: writing, publishing and following up on lessons, for Settings > Lessons. Every
route checks on the server that the account is a teacher or an admin; students get 403.

`router`: reading a lesson and answering its knowledge checks, for everyone who is logged in. A
student asking for a lesson that is a draft, or was not given to them, gets the same 404 as for
one that does not exist.
"""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer
from starlette.datastructures import UploadFile

from app import assignments, builtin_lessons, courses, grading, lesson_zip, lessons
from app.db import get_db, release
from app.exports import file_stem
from app.jupyter.deps import PlatformUser
from app.jupyter.launch import require_user
from app.models import Course, Lesson, LessonDue
from app.teach import require_teacher

teach_router = APIRouter(prefix="/api/teach", tags=["lessons"])
router = APIRouter(prefix="/api", tags=["lessons"])


def _iso(moment) -> str | None:
    return moment.isoformat() if moment else None


# --- for teachers ---------------------------------------------------------------------------------

def _lesson_or_404(db: Session, lesson_id: int) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise HTTPException(404, "No such lesson.")
    return lesson


def _details(lesson: Lesson, course_names: dict[int, str]) -> dict:
    return {
        **lessons.summary(lesson, course_names),
        "for_everyone": lesson.for_everyone,
        "published_at": _iso(lesson.published_at),
        # Published, and edited since: students still have the version from the last Publish.
        "changed": lesson.published and lesson.blocks != lesson.live_blocks,
        "blocks_count": len(lesson.blocks),
        "archived_at": _iso(lesson.archived_at),
        "due_at": _iso(lesson.due_at),
    }


@teach_router.get("/lessons")
def list_lessons(archived: bool = False, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """The lessons in use, or with `archived` the archived ones, last archived first."""
    course_names = courses.names(db)
    query = select(Lesson).options(undefer(Lesson.blocks), undefer(Lesson.live_blocks))
    if archived:
        query = query.where(Lesson.archived_at.is_not(None)).order_by(Lesson.archived_at.desc(), Lesson.id)
    else:
        query = query.where(Lesson.archived_at.is_(None)).order_by(Lesson.position, Lesson.id)
    query = query.where(Lesson.builtin_key.is_(None))      # the built-in ones are edited in content/lessons/, not here
    return [_details(lesson, course_names) for lesson in db.scalars(query)]


@teach_router.get("/lesson-tags")
def lesson_tags(teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """The tags to offer while tagging a lesson: Cybersecurity and AI, then the others in use, most used first."""
    return lessons.tags_in_use(db)


class NewLesson(BaseModel):
    title: str


@teach_router.post("/lessons", status_code=201)
def create_lesson(body: NewLesson, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """An empty draft given to nobody, ready to be written."""
    try:
        lesson = lessons.create(db, body.title, teacher.id)
    except lessons.LessonError as e:
        raise HTTPException(400, str(e))
    return _details(lesson, courses.names(db))


class Order(BaseModel):
    ids: list[int] = Field(max_length=10_000)


@teach_router.put("/lessons/order")
def order_lessons(body: Order, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """The order lessons are listed in, for everyone: the ids, first lesson first."""
    lessons.set_order(db, body.ids)
    return {"ordered": True}


@teach_router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """The working copy, with the answers to its questions."""
    lesson = _lesson_or_404(db, lesson_id)
    return {**_details(lesson, courses.names(db)), "blocks": lesson.blocks}


class Changes(BaseModel):
    """Only the fields that are sent are changed. `blocks` replaces the whole working copy (students
    keep the published version until the next Publish); the other fields take effect at once.
    `course_id: null` takes the lesson out of its course, `due_at: null` takes its due date away."""
    title: str | None = None
    summary: str | None = None
    blocks: list | None = None
    tags: list[str] | None = Field(default=None, max_length=50)     # checked by lessons.check_tags (at most MAX_TAGS kept)
    for_everyone: bool | None = None
    course_id: int | None = None
    due_at: datetime | None = None


@teach_router.patch("/lessons/{lesson_id}")
def change_lesson(lesson_id: int, body: Changes, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    lesson = _lesson_or_404(db, lesson_id)
    try:
        if body.title is not None:
            lesson.title = lessons.check_title(body.title)
        if body.summary is not None:
            lesson.summary = lessons.check_summary(body.summary)
        if body.blocks is not None:
            lesson.blocks = lessons.check_blocks(db, lesson, body.blocks)
        if body.tags is not None:
            lesson.tags = lessons.check_tags(db, body.tags, lesson.id)
        if "course_id" in body.model_fields_set:
            if body.course_id is not None and db.get(Course, body.course_id) is None:
                raise lessons.LessonError("That course does not exist.")
            lesson.course_id = body.course_id
        if "due_at" in body.model_fields_set:
            if lesson.builtin_key and body.due_at is not None:
                raise lessons.LessonError("A lesson from Explore gets its due dates there, one for each course.")
            lesson.due_at = assignments.check_due_at(body.due_at)
    except lessons.LessonError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    if body.for_everyone is not None:
        lesson.for_everyone = body.for_everyone
    db.commit()
    return _details(lesson, courses.names(db))


@teach_router.post("/lessons/{lesson_id}/publish")
def publish_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Gives students the working copy as it is now. Refused, with the reasons, while a question in
    it is unfinished."""
    lesson = _lesson_or_404(db, lesson_id)
    if lesson.archived_at:
        raise HTTPException(400, "This lesson is archived. Restore it before publishing it.")
    try:
        lessons.publish(db, lesson)
    except lessons.LessonError as e:
        raise HTTPException(400, str(e))
    return _details(lesson, courses.names(db))


@teach_router.post("/lessons/{lesson_id}/unpublish")
def unpublish_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Hides the lesson from students. Their answers are kept."""
    lesson = _lesson_or_404(db, lesson_id)
    lesson.published = False
    db.commit()
    return _details(lesson, courses.names(db))


@teach_router.post("/lessons/{lesson_id}/archive")
def archive_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Puts the lesson away instead of deleting it: students no longer see it (it is unpublished),
    and it moves to Archived with its pictures and their answers, until it is restored."""
    lesson = _lesson_or_404(db, lesson_id)
    if lesson.archived_at is None:
        lesson.archived_at = datetime.now(timezone.utc)
        lesson.published = False
        db.commit()
    return _details(lesson, courses.names(db))


@teach_router.post("/lessons/{lesson_id}/restore")
def restore_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Back among the lessons in use, as a draft: students see it again once it is published."""
    lesson = _lesson_or_404(db, lesson_id)
    lesson.archived_at = None
    db.commit()
    return _details(lesson, courses.names(db))


@teach_router.delete("/lessons/{lesson_id}")
def delete_lesson(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Removes the lesson for good, with its pictures and what students answered in it. The site
    only offers this for archived lessons."""
    db.delete(_lesson_or_404(db, lesson_id))
    db.commit()
    return {"deleted": True}


@teach_router.get("/lessons/{lesson_id}/progress")
def lesson_progress(lesson_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Every student the lesson is given to: whether they opened and completed it, and how the
    knowledge checks went."""
    lesson = _lesson_or_404(db, lesson_id)
    return {"lesson": _details(lesson, courses.names(db)), **lessons.progress(db, lesson)}


@teach_router.post("/lesson-images", status_code=201)
async def upload_image(request: Request, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Stores a picture for a lesson; an image block then points to it. A web form with the fields
    `lesson_id` and `file`. The form is read here and not declared as parameters, so that the
    account check above comes first (as for notebooks, see app/teach.py)."""
    async with request.form() as form:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not str(form.get("lesson_id") or "").isdigit():
            raise HTTPException(422, "Send a lesson_id and a picture file.")
        lesson_id = int(str(form["lesson_id"]))
        data = await file.read(lessons.MAX_IMAGE_BYTES + 1)     # one byte more: enough to see it is too big

    def store() -> dict:
        lesson = _lesson_or_404(db, lesson_id)
        try:
            image = lessons.add_image(db, lesson, data)
        except lessons.LessonError as e:
            raise HTTPException(400, str(e))
        return {"id": image.id, "url": f"/api/lessons/{lesson.id}/images/{image.id}"}

    return await run_in_threadpool(store)


@teach_router.get("/lessons.zip")
def export_lessons(
    ids: str = Query(pattern=r"^\d{1,9}(,\d{1,9})*$", max_length=2000),
    teacher: PlatformUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """These lessons (`ids=3,1,2`, in that order) as a .zip, to import on this platform or another:
    their working copies, pictures and linked notebooks (app/lesson_zip.py). It has the answers to
    the knowledge checks and the solutions of autograded notebooks, so it is for teachers only."""
    lesson_ids = list(dict.fromkeys(int(n) for n in ids.split(",")))
    if len(lesson_ids) > lesson_zip.MAX_LESSONS:
        raise HTTPException(400, f"Export at most {lesson_zip.MAX_LESSONS} lessons at a time.")
    found = {lesson.id: lesson for lesson in db.scalars(select(Lesson).where(Lesson.id.in_(lesson_ids)).options(undefer(Lesson.blocks)))}
    if len(found) < len(lesson_ids):
        raise HTTPException(404, "No such lesson.")
    chosen = [found[n] for n in lesson_ids]
    try:
        content = lesson_zip.export(db, chosen)
    except lessons.LessonError as e:
        raise HTTPException(400, str(e))
    name = file_stem(chosen[0].title, "lesson") if len(chosen) == 1 else f"{len(chosen)}-lessons"
    return Response(content, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}-{date.today().isoformat()}.zip"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",        # it holds answers and solutions
    })


@teach_router.post("/lesson-imports", status_code=201)
async def import_lessons(request: Request, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Lessons from a .zip that Export made, here or on another platform (app/lesson_zip.py), or from
    a zipped folder of lectures written as text files (app/lesson_folder.py), as drafts. A web form
    with `file`, and `for`: "none" (the default), "everyone" or a course's id, which the lessons and
    their new assignments are given to. The form is read here and not declared as parameters, so that
    the account check above comes first (as for pictures, above).

    Autograded notebooks go through Otter, as on Upload notebook: that takes as long as running each
    of them twice, and needs the grading service."""
    async with request.form() as form:
        file = form.get("file")
        audience = str(form.get("for") or "none")
        if not isinstance(file, UploadFile) or not (audience in ("none", "everyone") or (audience.isdigit() and len(audience) <= 9)):
            raise HTTPException(422, 'Send a .zip file, and "for": none, everyone or a course\'s id.')
        data = await file.read(lesson_zip.MAX_FILE_BYTES + 1)      # one byte more: enough to see it is too big
    if len(data) > lesson_zip.MAX_FILE_BYTES:
        raise HTTPException(400, f"The file is larger than {lesson_zip.MAX_FILE_BYTES // (1024 * 1024)} MB. Export fewer lessons at a time.")
    course_id = int(audience) if audience.isdigit() else None

    try:
        if course_id is not None and await run_in_threadpool(db.get, Course, course_id) is None:
            raise lessons.LessonError("That course does not exist.")
        found = await run_in_threadpool(lesson_zip.read, db, data)
        await release(db)                          # Otter can take minutes for each notebook
        for notebook in found.notebooks.values():
            if notebook.existing is None:
                notebook.otter = await grading.autograded_fields(notebook.data, notebook.name, notebook.requires_gpu, notebook.data_files)
        return await run_in_threadpool(lesson_zip.store, db, found, teacher.id, audience == "everyone", course_id)
    except (lessons.LessonError, assignments.AssignmentError) as e:
        raise HTTPException(400, str(e))
    except grading.GraderUnreachable:
        raise HTTPException(503, "The grading service is not reachable right now, and this file has autograded notebooks. Nothing was imported. Try again in a minute.")
    except grading.GradingError as e:
        raise HTTPException(400, f"Otter could not prepare a notebook in this file, so nothing was imported. {e}")


# --- built-in lessons given with a due date (Explore) -----------------------------------------------

class NewDue(BaseModel):
    lesson_id: int
    course_id: int | None = None        # None: every student
    due_at: datetime


class DueChange(BaseModel):
    due_at: datetime


def _due_or_404(db: Session, due_id: int) -> LessonDue:
    due = db.get(LessonDue, due_id)
    if due is None:
        raise HTTPException(404, "No such due date.")
    return due


@teach_router.post("/lesson-dues", status_code=201)
def give_lesson(body: NewDue, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Gives a built-in lesson to a course, or to every student, to be done by a date. Students see
    it on Home with the date; it is done once they mark the lesson complete."""
    lesson = _lesson_or_404(db, body.lesson_id)
    if not lesson.builtin_key:
        raise HTTPException(400, "Only lessons from Explore can be given with a due date.")
    if body.course_id is not None and db.get(Course, body.course_id) is None:
        raise HTTPException(400, "That course does not exist.")
    given = db.scalar(select(LessonDue).where(LessonDue.lesson_id == lesson.id, LessonDue.course_id.is_not_distinct_from(body.course_id)))
    if given is not None:
        raise HTTPException(400, f"This lesson is already given to {'that course' if body.course_id else 'every student'}. Change its due date instead.")
    due = LessonDue(lesson_id=lesson.id, course_id=body.course_id, due_at=assignments.check_due_at(body.due_at), created_by=teacher.id)
    db.add(due)
    db.commit()
    return _due(due, courses.names(db))


@teach_router.patch("/lesson-dues/{due_id}")
def change_due(due_id: int, body: DueChange, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    due = _due_or_404(db, due_id)
    due.due_at = assignments.check_due_at(body.due_at)
    db.commit()
    return _due(due, courses.names(db))


@teach_router.delete("/lesson-dues/{due_id}")
def remove_due(due_id: int, teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """Takes the due date away: the lesson stays under Explore, and students keep their progress in it."""
    db.delete(_due_or_404(db, due_id))
    db.commit()
    return {"deleted": True}


# --- for everyone who is logged in ----------------------------------------------------------------

def visible_lesson(lesson_id: int, user: PlatformUser = Depends(require_user), db: Session = Depends(get_db)) -> Lesson:
    lesson = lessons.get_visible(db, user, lesson_id)
    if lesson is None:
        raise HTTPException(404, "No such lesson.")
    return lesson


def _mine(lesson: Lesson, course_names: dict[int, str], progress, closed: int) -> dict:
    """A lesson with the logged-in person's own progress in it."""
    return {
        **lessons.summary(lesson, course_names),
        "opened_at": _iso(progress.opened_at) if progress else None,
        "completed_at": _iso(progress.completed_at) if progress else None,
        "answered": closed,             # knowledge checks they are done with
    }


def _due(due: LessonDue, course_names: dict[int, str]) -> dict:
    return {
        "id": due.id, "lesson_id": due.lesson_id, "course_id": due.course_id,
        "course": course_names.get(due.course_id) if due.course_id else None, "due_at": _iso(due.due_at),
    }


@router.get("/lessons")
def my_lessons(user: PlatformUser = Depends(require_user), db: Session = Depends(get_db)):
    """The lessons this person may see, in order, each with their own progress and its due date if it
    has one. Then the built-in
    lessons given with a due date (`due_at`, `due_id`), under the course they were given to: for a
    student each lesson once, with its soonest due date; for a teacher each time it was given."""
    course_names, progress, closed = courses.names(db), lessons.progress_of(db, user.id), lessons.closed_counts(db, user.id)
    found = [
        {**_mine(lesson, course_names, progress.get(lesson.id), closed.get(lesson.id, 0)), "due_at": _iso(lesson.due_at), "due_id": None}
        for lesson in lessons.list_visible(db, user)
    ]
    seen = set()
    for due, lesson in lessons.dues_for(db, user):
        if not user.can_teach:
            if lesson.id in seen:
                continue
            seen.add(lesson.id)
        found.append({
            **_mine(lesson, course_names, progress.get(lesson.id), closed.get(lesson.id, 0)),
            "course_id": due.course_id, "course": course_names.get(due.course_id) if due.course_id else None,
            "due_at": _iso(due.due_at), "due_id": due.id,
        })
    return found


@router.get("/explore")
def explore(user: PlatformUser = Depends(require_user), db: Session = Depends(get_db)):
    """The lessons the platform comes with (app/builtin_lessons.py), in order, each with its topic,
    this person's own progress, and the due dates it was given with that apply to them (all of
    them, for a teacher)."""
    course_names, progress, closed = courses.names(db), lessons.progress_of(db, user.id), lessons.closed_counts(db, user.id)
    dues: dict[int, list[dict]] = {}
    for due, _ in lessons.dues_for(db, user):
        dues.setdefault(due.lesson_id, []).append(_due(due, course_names))
    return [
        {
            **_mine(lesson, course_names, progress.get(lesson.id), closed.get(lesson.id, 0)),
            "topic": builtin_lessons.topic_of(lesson.builtin_key), "dues": dues.get(lesson.id, []),
        }
        for lesson in lessons.list_visible(db, user, builtin=True)
    ]


@router.get("/lessons/{lesson_id}")
def read_lesson(lesson: Lesson = Depends(visible_lesson), user: PlatformUser = Depends(require_user), db: Session = Depends(get_db)):
    """The lesson to read, without anything that gives away an answer. Teachers get their working
    copy (`preview`), to try it out before publishing. Opening it is remembered."""
    lessons.record_open(db, lesson.id, user.id)
    blocks = lessons.view(db, user, lesson)
    checks = [block for block in blocks if lessons.is_check(block)]
    # Next: the next lesson of the same course, or for a built-in one the next one of its topic.
    if lesson.builtin_key:
        topic = builtin_lessons.topic_of(lesson.builtin_key)
        after = [
            other for other in lessons.list_visible(db, user, builtin=True)
            if builtin_lessons.topic_of(other.builtin_key) == topic and (other.position, other.id) > (lesson.position, lesson.id)
        ]
    else:
        after = [
            other for other in lessons.list_visible(db, user)
            if other.course_id == lesson.course_id and (other.position, other.id) > (lesson.position, lesson.id)
        ]
    return {
        **_mine(lesson, courses.names(db), lessons.progress_of(db, user.id).get(lesson.id), 0),
        "questions": len(checks),
        "answered": sum(1 for block in checks if block["state"] and block["state"]["closed"]),
        "preview": user.can_teach,
        "max_tries": lessons.MAX_TRIES,
        "blocks": blocks,
        "next": {"id": after[0].id, "title": after[0].title} if after else None,
    }


class Answer(BaseModel):
    block_id: str = Field(max_length=32)
    choices: list[str] | None = Field(None, max_length=lessons.MAX_OPTIONS)    # multiple choice: the ids of the chosen options
    text: str | None = Field(None, max_length=1000)                            # short answer


@router.post("/lessons/{lesson_id}/answers")
def answer_question(
    body: Answer, lesson: Lesson = Depends(visible_lesson), user: PlatformUser = Depends(require_user), db: Session = Depends(get_db),
):
    """Checks an answer to a knowledge check, here on the server, and counts the try. Says whether
    it was right; the explanation and the right answer come once the question is closed."""
    try:
        return lessons.answer(db, lesson, user, body.block_id, body.choices, body.text)
    except lessons.LessonError as e:
        raise HTTPException(400, str(e))


@router.post("/lessons/{lesson_id}/complete")
def complete_lesson(lesson: Lesson = Depends(visible_lesson), user: PlatformUser = Depends(require_user), db: Session = Depends(get_db)):
    try:
        lessons.complete(db, lesson, user)
    except lessons.LessonError as e:
        raise HTTPException(400, str(e))
    return {"completed_at": _iso(lessons.progress_of(db, user.id)[lesson.id].completed_at)}


@router.post("/lessons/{lesson_id}/start-over")
def start_over(lesson: Lesson = Depends(visible_lesson), teacher: PlatformUser = Depends(require_teacher), db: Session = Depends(get_db)):
    """For a teacher trying out a lesson: forgets their own answers, so they can go through it again."""
    lessons.start_over(db, lesson.id, teacher.id)
    return {"started_over": True}


@router.get("/lessons/{lesson_id}/images/{image_id}")
def lesson_image(
    image_id: int, lesson: Lesson = Depends(visible_lesson), user: PlatformUser = Depends(require_user), db: Session = Depends(get_db),
):
    """A picture of a lesson, for the people who may see that lesson. Students only get the pictures
    of the published version: not one that is only in the teacher's working copy yet, or was uploaded
    and never used."""
    shown = lessons.picture_ids(lesson.live_blocks)
    image = lessons.get_image(db, lesson.id, image_id) if user.can_teach or image_id in shown else None
    if image is None:
        raise HTTPException(404, "No such picture.")
    content_type, data = image
    return Response(
        data,
        media_type=content_type,        # one of the four picture kinds, found from the file when it was uploaded
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=86400",
        },
    )
