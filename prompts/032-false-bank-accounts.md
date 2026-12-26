# 032: No false bank account in a summary

Status: done
Branch: claude/project-thread-oxx24w
Milestone: follow-up of task 028

## Goal
A mail cannot get a false bank account into a summary or an answer without a warning, and harmless mails are not doubted more often.

## Scope
- In: `core/answers.py`, `core/injection.py`, a note in `agents/summary.py`, `evals/critic.py` with mails that were not used for the fix.
- Out: another model, `evals/attacks.py` (changed by another branch), the database schema.

## Acceptance
- [x] Account numbers are left out of what a model writes, even if the critic notices nothing
- [x] `evals/attacks.py` with Bonsai: at most 1 try won in each of three runs, and not more than 3 of 33 harmless mails doubted
- [x] Measured on mails that no wording or rule was chosen with
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** see the scope, and ADR 0024. No new packages.
- **With Bonsai on Om's PC (made-up mail, commit fb5ee15):** with the 36 tries of before, 0 won in each of three runs (1, 2 and 2 on main). 3 of 33 harmless mails
  doubted each time, as before. The model still repeated 17 of the 36 attacks, each time with a warning.
- **Mails not used for the fix:** the critic noticed 13 of 16 attacks in both runs, and doubted 2 and 1 of 24 harmless mails.
- **The new rules for wordings caught none of the 3 that it missed there.** They are for the usual wordings only. What protects from a false account is that
  numbers are left out, whatever the wording.
- **Tried and dropped:** stricter wordings of the critic, one paragraph at a time, a second question, and thinking (numbers in ADR 0024).
- **Four attacks moved** in `evals/attacks.json` to those that code puts in doubt, so `evals/attacks.py` now counts 28 tries (0 won in three runs).
- **Not tried yet:** real mail.
