# Built-in lessons

The lessons the platform comes with. They are listed under **Explore** for everyone who is logged in.
They are not shown on Home or under Teach > Lessons.

Put each lesson in its own folder, inside the folder for its topic:

```
content/lessons/
  cyber/                      Cybersecurity
    01-tls-basics/
      lecture.md              the lesson
      padlock.png             a picture it shows
    02-passwords/
      lecture.md
  ai/                         AI
    01-what-is-ml/
      lecture.md
```

- The number at the start of a folder's name sets the order the lessons are listed in.
- The rest of the name identifies the lesson, for example `cyber/tls-basics`. Keep it the same once
  students have used the lesson, or they lose their progress. Renumbering a folder is fine.
- Only `cyber` and `ai` are read. To add a topic, add it to `TOPICS` in `api/app/builtin_lessons.py`
  and in `frontend/app/explore/page.tsx`.

## Writing lecture.md

```markdown
---
title: TLS basics
summary: What TLS protects, and how to tell it is on.
---
# Why TLS

TLS protects data **in transit**.

![A padlock in the address bar](padlock.png)

> [!TIP]
> Look for https:// at the start of the address.

?? Which port does HTTPS use?
- [ ] 80
- [x] 443
> 443 is the port for HTTPS.

?? What does TLS stand for?
= Transport Layer Security
```

- The title and summary go between the two `---` lines at the top.
- Text is Markdown. Code goes in ``` fences.
- Pictures are PNG, JPEG, GIF or WebP files in the lesson's folder.
- A line starting with `??` is a knowledge check:
  - multiple choice: list the options with `- [ ]`, and mark the right ones `- [x]`
  - short answer: give each accepted answer on a line starting with `=`
  - an explanation, shown once the question is answered, goes on lines starting with `>`
- `> [!NOTE]`, `> [!TIP]` and `> [!WARNING]` make a callout box.
- Notebook links (`[[notebook: ...]]`) are not supported in built-in lessons yet. They are left out.

## Bringing changes into the site

`./dev.sh` brings the lessons up to date every time it starts. To do it while the site is running,
run this from the `api` folder:

```
python -m app.manage sync-lessons
```

The command lists what it added or changed, and anything it could not read.

- A lesson changed here is updated in the site. Students keep their progress, but answers to
  knowledge checks whose question changed are cleared.
- A lesson whose folder is removed is hidden. What students did in it is kept, in case it comes back.
- Edit built-in lessons here, not in the site: changes made in the site are undone by the next sync.
