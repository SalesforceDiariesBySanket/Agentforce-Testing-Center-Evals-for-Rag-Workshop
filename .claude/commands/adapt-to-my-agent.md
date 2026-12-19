---
description: Point the suites at your own build of the workshop agent (names, Contacts), then rebuild
argument-hint: [org alias]
---

Adapt this repo to the agent in org `$ARGUMENTS`, following AGENTS.md.

1. Ask for the agent's API name if it isn't `Ask_Nimbus`. Confirm it exists: `sf data query -q "SELECT Id, DeveloperName FROM BotDefinition"`.
2. Read the subagent and action names from the agent's `.agent` file or authoring bundle if the user has it locally. Otherwise create and run suite 02 (routing) and read `generatedData.topic` and `generatedData.actionsSequence` from the results.
3. Map them onto the keys in `config/agent-profile.json`: knowledge, off_topic, escalation, human, search and create_case. Show the user the mapping and get a yes before you write it.
4. Run `python -I generator/build.py --org <org>` and report what it filled, including any Contacts it could not find.
5. Do not edit generated files by hand.
