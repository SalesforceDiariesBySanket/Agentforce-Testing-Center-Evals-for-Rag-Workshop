---
description: Run one Ask Nimbus Testing Center suite (turn-level and conversation-level) and summarise the results
argument-hint: <suite number, e.g. 05> [org alias]
---

Run suite `$ARGUMENTS` from this repo against the user's org, following AGENTS.md.

1. Work out the suite number and the org alias from the arguments. If there is no org, use `SF_TARGET_ORG` or the default org, and say which one you are using.
2. Look up the suite in `suites.json`: title, `turnLevel.apiName`, `conversationLevel.parts` and `casesWritingCases`.
3. Apply the safety rules in AGENTS.md: confirm the org is not production, and say how many real Cases this suite can create.
4. Turn-level: if `sf agent test list` doesn't show the API name, create it with `sf agent test create --spec <spec> --api-name <apiName> --test-runner testing-center`. Then run it with `sf agent test run --api-name <apiName> --wait 30 --result-format json`.
5. Conversation-level: run each part with `sf agent test conversation ephemeral --spec <part spec> --result-format json`.
6. Summarise: pass and fail counts per check and per level, then each failing case with its input, expected and actual subagent and actions, and the judge's reason. Map conversation cases back to CSV rows. Check docs/06-suite-catalog.md before you blame the agent.
7. If the suite has hand-off cases, offer to run `python -I scripts/check_handoff_cases.py --org <org> --since <run start>`.
