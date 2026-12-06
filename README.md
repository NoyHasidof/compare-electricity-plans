# Electricity Plan Comparison

An Agent Skill for comparing household electricity plans using measured consumption, current supplier terms, and net costs after fees.

## Use with Codex

Open this repository in Codex and invoke `$compare-electricity-plans`. The skill lives in `.agents/skills/compare-electricity-plans/`.

## Use with Claude Code

Clone or open this repository, start Claude Code from the repository root, and run `/compare-electricity-plans`. The project skill links to the shared skill folder. If your Git checkout stores symbolic links as plain text, copy the shared skill directory to `.claude/skills/compare-electricity-plans/` in place of that file.

## Use with Claude on the web

From the root of a local clone, create an upload archive containing the skill and its supporting files:

```sh
git archive --format=zip --prefix=compare-electricity-plans/ --output=compare-electricity-plans.zip HEAD:.agents/skills/compare-electricity-plans SKILL.md references scripts
```

In Claude, enable file creation and code execution, then go to **Customize → Skills → + → Create skill → Upload a skill** and select the archive.

## Provide consumption data

Attach a smart-meter CSV or XLSX export and recent bills, or use email or utility connections available in your account. Provider access depends on your Claude or ChatGPT setup. State the market, your current plan, and any dated changes in household routines that affect usage.

Example prompt: “Compare my current electricity plan with available offers using these bills and this meter export. I started working from home in February. Use my recent consumption and include switching fees.”
