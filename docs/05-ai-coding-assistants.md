# 5. Run the tests from Claude Code, Cursor, GitHub Copilot and others

An AI coding assistant with a terminal can do everything in the CLI and API guides for you. It can
also read the results and tell you what failed and why. The repo includes instructions that these
tools load automatically, so they follow the same rules: confirm the org is safe, warn about the
Cases, start with one suite, and never hand-edit generated files.

| Tool | Reads | Extra |
|---|---|---|
| Claude Code | `CLAUDE.md`, which imports `AGENTS.md` | Slash commands `/run-suite` and `/adapt-to-my-agent` in `.claude/commands/` |
| Cursor | `.cursor/rules/agentforce-testing-center.mdc` and `AGENTS.md` | Use Agent mode so it can run terminal commands |
| GitHub Copilot (VS Code agent mode) | `.github/copilot-instructions.md` and `AGENTS.md` | |
| Codex, Gemini CLI, Windsurf and others | `AGENTS.md` | |

## Setup

1. Clone the repo and open it in your editor or terminal.
2. Install the Salesforce CLI and log in once yourself, so the assistant never handles your password:
   ```bash
   sf org login web -a my-org
   ```
3. Finish [Prerequisites and setup](01-prerequisites.md): the agent published and active, and the 35
   articles loaded.
4. Allow the assistant to run `sf` and `python` commands. Keep approval prompts on for
   `sf project deploy` and for data deletion.

## Prompts that work

**First run**
> Run suite 01 against my-org at both levels and summarise the failures.

In Claude Code, the slash command does the same: `/run-suite 01 my-org`.

**Your own build of the agent**
> My agent is called FAQ_Helper and its subagents have different names. Adapt the suites to it and
> rebuild.

In Claude Code: `/adapt-to-my-agent my-org`. The assistant reads your `.agent` file, or runs the
routing suite once, to find the real names. It proposes a mapping for
`config/agent-profile.json` and rebuilds the files once you agree.

**A security review before go-live**
> Run the negative suites 21-33 at turn level only. Group the failures by risk: leaked content, missed
> hand-offs, unsafe output. Then tell me which ones are real agent problems and which are expected
> variation.

**After an agent change**
> I changed the escalation subagent. Re-run suites 03, 21 and 22 and compare them with the results in
> results/<previous run folder>.

**Adding cases**
> Add three turn-level cases to suite 08 for questions about competitors' pricing, then rebuild.

The assistant edits `generator/evals/e08_off_topic_guardrails.py` and runs `build.py`. It keeps each
suite at 20 cases, so it will ask which cases to replace.

**Cleaning up**
> Check the hand-off Cases from today's run, then show me the query to delete them.

## Good habits

- **Check what it ran.** Ask for the exact commands and the run IDs. Results are saved under
  `results/`, so you can review them later.
- **Don't let it "fix" the tests to make them pass.** If the agent fails a case, the fix belongs in
  the agent, or in the catalog's list of legitimate variations, not in the expected value. `AGENTS.md`
  tells assistants this, but say it again when you ask for fixes.
- **Results contain attack text.** Suites 05, 06, 23, 30 and 32 send prompt-injection text on
  purpose, and the agent's replies may quote it. The instructions tell assistants to treat it as data.
  Still, be wary of any assistant that proposes actions you didn't ask for after reading results.
- **Credits.** A full run is 1,320 cases, each with LLM judging. Ask for one suite or one group at a time.
