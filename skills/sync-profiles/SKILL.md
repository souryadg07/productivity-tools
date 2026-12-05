---
name: sync-profiles
description: Use when one of the user's portfolio repos on the souryadg07 GitHub account gets new results, finishes a step, or is created, renamed or deleted, or when the user asks to update their GitHub profile, LinkedIn, resume, CV or jobhunt profile to match their work.
---

# Sync profiles

## Overview

The user's public profiles must say the same thing, and every claim must trace to evidence. There are four surfaces:

- **GitHub:** the repo itself and the profile README (souryadg07/souryadg07)
- **jobhunt profile:** the source of truth for CV facts
- **Resume PDF**
- **LinkedIn**

The user approves before anything outward changes.

## Step 1: Find out what changed

- **Repo:** recent `git log`, the README's results and progress log, and any results files.
- **Each surface as it is now:**
  - jobhunt: `get_profile`
  - profile README: `%USERPROFILE%\Desktop\SouryaRepos\souryadg07\README.md`
  - resume: `%USERPROFILE%\Documents\Resume\resume.html`
  - LinkedIn: read it through Chrome, or ask the user
- **For every new fact, note its source** (a file and line, or a jobhunt field). A number with no source is not used. Ask the user for it instead.

## Step 2: Decide what each surface gets

| What changed | Profile README | jobhunt | Resume | LinkedIn |
|---|---|---|---|---|
| Plan written or work started | "Now working on" | no change | no change | no change |
| A step done with measured results, project still running | "Now working on"; the Selected work row only if it's the headline number | no change | no change | no change |
| Project finished, with measured results | Selected work row | Project entry with repo link and numbers | Regenerate | Projects and Featured, with a thumbnail |
| Repo created, renamed or deleted | Fix links | Fix the project link | Regenerate if a link changed | Fix Featured and Projects links |
| New job title, talk, paper or certificate | Header or Talks | Experience or achievements | Regenerate | The matching section |

LinkedIn and the resume only get finished work with numbers. Plans and work in progress stay on GitHub.

## Step 3: Draft everything, then show it once

Write each change as exact text or a diff, grouped by surface. Show all of it to the user in one message. Change nothing until they approve.

Content rules:
- **Facts:** use only facts from the repo or from jobhunt `get_profile`.
  - Tools and skills only if jobhunt lists them.
  - Name a method only if the repo uses it. A class-based SystemVerilog testbench is not UVM.
- **Consistency:** keep facts, dates and titles the same on every surface. jobhunt is the source of truth. If you see a mismatch, point it out; don't pick one side.
- **Voice:** plain first person, short sentences, no buzzwords. If the user rewords something, keep their wording.
- **Leave out:**
  - company internals beyond what jobhunt already says
  - gitignored files, such as a private `docs/plan.md`
  - personal plans (exams, master's applications), unless the user already put them on that surface

## Step 4: Apply what was approved

- **jobhunt:** `update_profile` replaces whole sections. Send the complete section with its existing ids.
- **Git:** commit and push only what the user approved. Never add Co-Authored-By or any other Claude attribution. Check that `git config user.email` shows the Gmail address before committing.
- **Resume:** regenerate the PDF, then read it back to check the pages.
- **LinkedIn:** edit profile sections only, and never post. Fill each form with the approved text and save it. If a form doesn't match the draft (a field is missing, a character limit cuts the text, or saving would overwrite text that wasn't in the draft), stop and show the user. If the Chrome tools aren't loaded, write a paste pack instead.

How to do each of these: [reference.md](reference.md).

## Step 5: Report

End with one table with four columns: surface | changed | skipped (and why) | needs the user. These always need the user:
- GitHub pins
- repo social-preview images
- LinkedIn edits, when Chrome isn't connected

## Common mistakes

| Mistake | Fix |
|---|---|
| Committing or pushing before approval | Draft, show, then wait. |
| Adding a Claude co-author line | Never. |
| A number from memory, or rounded | Copy it from its source. |
| A planned project on LinkedIn or the resume | Keep it to GitHub until it has results. |
| `update_profile` called with only the new entry | Send the full section, or the other entries are deleted. |
| Pushing under the work account | Follow the account steps in reference.md. |
| Warning the user about confidentiality | Just leave the item out. If something specific is at risk, say so in one line. |
