---
name: start-task
description: Start the next numbered task. Writes prompts/NNN-slug.md and creates branch task/NNN-slug, then stops for approval. Use when Om says to start, open or begin a task.
argument-hint: "[NNN] [slug] [one-line goal]"
disable-model-invocation: true
allowed-tools: Read Write Bash(git status *) Bash(git switch *) Bash(git branch *)
---

Start task: $ARGUMENTS

Current state:
!`git status --short --branch`
!`git branch --list "task/*"`

1. Read `progress.md` and `ROADMAP.md`. If no number was given, use the next free number after the
   highest file in `prompts/`. If no goal was given, propose the next unchecked ROADMAP item.
2. Make sure the working tree is clean and you are on `main`. If not, stop and say why.
3. Write `prompts/NNN-slug.md` from the template below. Keep scope to one reviewable change
   (about a day of work). List the files you expect to touch.
4. `git switch -c task/NNN-slug`.
5. Show Om the prompt and **stop**. Do not write code until Om approves the prompt.

Template:

```markdown
# NNN: <title>

Status: in progress
Branch: task/NNN-slug
Milestone: M<n>

## Goal
<one paragraph: what will be true when this is done>

## Scope
- In: ...
- Out: ...

## Plan
1. ...

## Acceptance
- [ ] tests that prove it
- [ ] ruff, mypy, pytest green

## Completion report
<filled by /finish-task>
```
