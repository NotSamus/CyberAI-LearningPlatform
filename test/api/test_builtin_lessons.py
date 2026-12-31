"""The lessons the platform comes with (app/builtin_lessons.py): brought in from a folder like
content/lessons/, kept up to date without losing students' progress, and listed under Explore only.
On a real (throwaway) Postgres database."""
from sqlalchemy import select

from app import builtin_lessons
from app.models import Lesson, LessonImage

PICTURE = b"\x89PNG\r\n\x1a\n" + b"\0" * 100

LECTURE = """---
title: TLS basics
summary: What TLS protects.
---
# Why TLS

TLS protects data **in transit**.

![A padlock](padlock.png)

?? Which port does HTTPS use?
- [ ] 80
- [x] 443
> 443.
"""


def lesson_dir(root, topic, name, text=LECTURE, picture=True):
    folder = root / topic / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lecture.md").write_text(text)
    if picture:
        (folder / "padlock.png").write_bytes(PICTURE)
    return folder


def test_brings_in_lessons_in_order_published_to_everyone(db, tmp_path):
    lesson_dir(tmp_path, "cyber", "02-passwords", "---\ntitle: Passwords\n---\nUse a password manager.\n", picture=False)
    lesson_dir(tmp_path, "cyber", "01-tls-basics")
    lesson_dir(tmp_path, "ai", "1-what-is-ml", "---\ntitle: What is ML\n---\nLearning from data.\n", picture=False)
    (tmp_path / "other" / "01-x").mkdir(parents=True)       # not a topic: ignored

    report = builtin_lessons.sync(db, tmp_path)

    assert report.added == ["cyber/tls-basics", "cyber/passwords", "ai/what-is-ml"]
    assert report.problems == []
    tls = db.scalar(select(Lesson).where(Lesson.builtin_key == "cyber/tls-basics"))
    assert (tls.title, tls.summary, tls.published, tls.for_everyone, tls.questions) == ("TLS basics", "What TLS protects.", True, True, 1)
    assert tls.tags == ["Cybersecurity"]
    image_id = next(block["image_id"] for block in tls.live_blocks if block["type"] == "image")
    assert db.get(LessonImage, image_id).data == PICTURE


def test_explore_lists_them_and_home_and_teach_do_not(db, people, tmp_path):
    teacher, maria, _ = people
    lesson_dir(tmp_path, "cyber", "01-tls-basics")
    lesson_dir(tmp_path, "cyber", "02-passwords", "---\ntitle: Passwords\n---\nUse a password manager.\n", picture=False)
    builtin_lessons.sync(db, tmp_path)
    teacher.post("/api/teach/lessons", json={"title": "A teacher's own"})

    explored = maria.get("/api/explore").json()
    assert [(lesson["title"], lesson["topic"]) for lesson in explored] == [("TLS basics", "cyber"), ("Passwords", "cyber")]
    assert maria.get("/api/lessons").json() == []
    assert [lesson["title"] for lesson in teacher.get("/api/teach/lessons").json()] == ["A teacher's own"]

    page = maria.get(f"/api/lessons/{explored[0]['id']}").json()
    assert page["next"]["title"] == "Passwords"
    picture = next(block for block in page["blocks"] if block["type"] == "image")
    assert maria.get(picture["url"]).content == PICTURE


def test_updating_keeps_progress_and_removing_hides(db, people, tmp_path):
    _, maria, _ = people
    folder = lesson_dir(tmp_path, "cyber", "01-tls-basics")
    builtin_lessons.sync(db, tmp_path)
    lesson_id = maria.get("/api/explore").json()[0]["id"]
    question = next(b for b in maria.get(f"/api/lessons/{lesson_id}").json()["blocks"] if b["type"] == "multiple_choice")
    right = question["options"][1]["id"]
    assert maria.post(f"/api/lessons/{lesson_id}/answers", json={"block_id": question["id"], "choices": [right]}).json()["correct"]

    assert builtin_lessons.sync(db, tmp_path).unchanged == ["cyber/tls-basics"]

    (folder / "lecture.md").write_text(LECTURE.replace("TLS protects data", "TLS encrypts data"))
    folder.rename(tmp_path / "cyber" / "05-tls-basics")     # renumbered: the same lesson
    report = builtin_lessons.sync(db, tmp_path)
    assert report.updated == ["cyber/tls-basics"]
    after = maria.get("/api/explore").json()
    assert [lesson["id"] for lesson in after] == [lesson_id]
    assert after[0]["answered"] == 1                            # the question did not change: her answer stays

    for path in (tmp_path / "cyber" / "05-tls-basics").iterdir():
        path.unlink()
    (tmp_path / "cyber" / "05-tls-basics").rmdir()
    assert builtin_lessons.sync(db, tmp_path).hidden == ["cyber/tls-basics"]
    assert maria.get("/api/explore").json() == []
    assert db.get(Lesson, lesson_id) is not None


def test_a_broken_lesson_leaves_the_others(db, tmp_path):
    lesson_dir(tmp_path, "cyber", "01-good")
    lesson_dir(tmp_path, "cyber", "02-unfinished", "---\ntitle: Unfinished\n---\n?? A question with no options\n", picture=False)
    lesson_dir(tmp_path, "ai", "01-lab", "---\ntitle: Lab\n---\nText.\n\n[[notebook: lab]]\n", picture=False)

    report = builtin_lessons.sync(db, tmp_path)

    assert report.added == ["cyber/good", "ai/lab"]
    assert any(problem.startswith("cyber/02-unfinished was not brought in") for problem in report.problems)
    assert any("notebook links are not supported" in problem for problem in report.problems)
    assert db.scalar(select(Lesson).where(Lesson.builtin_key == "cyber/unfinished")) is None


def test_a_built_in_lesson_given_to_a_course_with_a_due_date(db, people, tmp_path):
    teacher, maria, jose = people
    lesson_dir(tmp_path, "cyber", "01-tls-basics")
    builtin_lessons.sync(db, tmp_path)
    lesson_id = maria.get("/api/explore").json()[0]["id"]
    teacher.post("/api/teach/courses", json={"name": "CS 101"})
    teacher.patch("/api/teach/courses/1", json={"student_ids": [2]})        # maria, not jose

    r = teacher.post("/api/teach/lesson-dues", json={"lesson_id": lesson_id, "course_id": 1, "due_at": "2030-01-15T23:59:00Z"})
    assert r.status_code == 201, r.text
    due = r.json()
    assert (due["course"], due["due_at"]) == ("CS 101", "2030-01-15T23:59:00+00:00")
    again = teacher.post("/api/teach/lesson-dues", json={"lesson_id": lesson_id, "course_id": 1, "due_at": "2030-02-01T00:00:00Z"})
    assert again.status_code == 400 and "already given" in again.json()["detail"]

    # On maria's Home, under the course, with the date; not on jose's. Both still find it under Explore.
    [home] = maria.get("/api/lessons").json()
    assert (home["id"], home["course"], home["due_at"], home["due_id"]) == (lesson_id, "CS 101", "2030-01-15T23:59:00+00:00", due["id"])
    assert jose.get("/api/lessons").json() == []
    assert maria.get("/api/explore").json()[0]["dues"] == [due]
    assert jose.get("/api/explore").json()[0]["dues"] == []

    # Given to every student as well: maria still gets it once, with the soonest date; jose gets it too.
    teacher.post("/api/teach/lesson-dues", json={"lesson_id": lesson_id, "due_at": "2030-03-01T00:00:00Z"})
    assert [lesson["due_at"] for lesson in maria.get("/api/lessons").json()] == ["2030-01-15T23:59:00+00:00"]
    assert [lesson["course"] for lesson in jose.get("/api/lessons").json()] == [None]
    assert len(teacher.get("/api/lessons").json()) == 2                     # a teacher sees each time it was given

    # Changing the date, then taking it away.
    assert teacher.patch(f"/api/teach/lesson-dues/{due['id']}", json={"due_at": "2030-01-20T12:00:00Z"}).json()["due_at"] == "2030-01-20T12:00:00+00:00"
    assert teacher.delete(f"/api/teach/lesson-dues/{due['id']}").json() == {"deleted": True}
    assert [lesson["due_at"] for lesson in maria.get("/api/lessons").json()] == ["2030-03-01T00:00:00+00:00"]


def test_only_teachers_give_due_dates_and_only_to_built_in_lessons(db, people, tmp_path):
    teacher, maria, _ = people
    lesson_dir(tmp_path, "cyber", "01-tls-basics")
    builtin_lessons.sync(db, tmp_path)
    lesson_id = maria.get("/api/explore").json()[0]["id"]
    own = teacher.post("/api/teach/lessons", json={"title": "Mine"}).json()["id"]

    assert maria.post("/api/teach/lesson-dues", json={"lesson_id": lesson_id, "due_at": "2030-01-15T00:00:00Z"}).status_code == 403
    r = teacher.post("/api/teach/lesson-dues", json={"lesson_id": own, "due_at": "2030-01-15T00:00:00Z"})
    assert r.status_code == 400 and "from Explore" in r.json()["detail"]
    assert teacher.post("/api/teach/lesson-dues", json={"lesson_id": lesson_id, "course_id": 99, "due_at": "2030-01-15T00:00:00Z"}).status_code == 400
