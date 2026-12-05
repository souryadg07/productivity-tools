# Claude Code skills

Skills I wrote for [Claude Code](https://docs.claude.com/en/docs/claude-code/skills). A skill is a folder with a
`SKILL.md` file that tells Claude how to do one kind of task; Claude loads it when a request matches its description.

| Skill | What it does |
|---|---|
| [sync-profiles](sync-profiles/) | Keeps my GitHub profile README, CV profile, resume PDF and LinkedIn in step when one of my portfolio projects changes. It drafts every change, shows them together for approval, and never posts on LinkedIn. |

The lecture-notes skill lives with its tool, in [lecture-capture-mcp](../lecture-capture-mcp/SKILL.md).

## Install

Copy a skill folder into your personal skills folder:

```powershell
Copy-Item -Recurse .\sync-profiles $HOME\.claude\skills\
```

`sync-profiles` is written for my own setup (my GitHub account, folders and a personal job-search MCP server), so
adapt the paths and accounts in `reference.md` before using it yourself.
