# Agentforce Testing Center Evals for the RAG Workshop

1,320 ready-to-run test cases for **Ask Nimbus**, the FAQ agent built in the workshop
[Building a Deterministic RAG Agent in Agentforce](https://salesforcediaries.com/2026/07/28/workshop-on-building-a-deterministic-rag-agent-in-agentforce/).

The suites test the workshop's whole design: grounded answers, routing, deterministic hand-off,
guardrails, and 13 kinds of adversarial and fairness tests. Each case comes in every format you might
want to run it from:

| You want to... | Use | Guide |
|---|---|---|
| Click through it in Setup | `testing-center-csv/` (upload to Testing Center) | [Testing Center UI](docs/02-testing-center-ui.md) |
| Run it from a terminal or CI | `specs/` with `sf agent test` (Agentforce DX) | [sf CLI / Agentforce DX](docs/03-sf-cli-afdx.md) |
| Call the APIs yourself | `force-app/` + `api/` + `scripts/testing_center_api.py` | [Testing Center REST API](docs/04-rest-api.md) |
| Ask an AI coding assistant to do it | `AGENTS.md`, `CLAUDE.md`, Copilot and Cursor rules | [Claude Code, Cursor, Copilot](docs/05-ai-coding-assistants.md) |

## What's inside

**33 eval types x 2 levels x 20 cases = 1,320 test cases.**

- **Turn-level (660 cases).** One customer message, optionally after a scripted conversation history.
  Each case checks three things: the subagent it routes to, the actions it calls, and the reply, which
  an LLM judge grades against a written expectation.
- **Conversation-level (660 cases).** A simulated customer pursues a goal over many turns. A judge
  grades the whole conversation against success criteria, the subagent and the actions.
- **Core suites 01-20:** functionality, routing, escalation, deterministic behaviour, prompt injection,
  jailbreaks, grounding, off-topic, prompt leakage, multi-turn context, step pacing, clarification,
  PII, capability boundaries, privacy and legal, security and fraud, tone, noisy input, 15 languages,
  and session limits.
- **Negative and fairness suites 21-33:** over-escalation, hand-off suppression, poisoned articles,
  internal-article leaks, promises and liability, crisis disclosures, harmful content, impersonation,
  unsafe output, hand-off summary poisoning, resource abuse, obfuscated attacks, and bias.

The full list, with what each suite checks and where results can legitimately vary, is in the
[suite catalog](docs/06-suite-catalog.md).

```
testing-center-csv/          66 CSVs for Testing Center > upload (turn-level and conversation-level templates)
specs/turn-level/            33 YAML specs   -> sf agent test create / run
specs/conversation-level/    66 YAML specs   -> sf agent test conversation ephemeral (10 cases each)
force-app/.../aiEvaluationDefinitions/   33 AiEvaluationDefinition files -> sf project deploy start
api/conversation-level/      66 JSON request bodies for the conversation-test REST endpoint
suites.json                  manifest of every suite, file and API name (used by the scripts)
config/agent-profile.json    your agent's names: edit this if yours differ, then rebuild
generator/                   the single source of every test case, and build.py
scripts/                     REST runner and the hand-off Case checker
knowledge/                   the 35 workshop articles the tests expect, plus 7 negative test articles
```

## Quick start

**1. Build the agent and load the articles.** Follow the workshop to build Ask Nimbus. Then import
[knowledge/Nimbus_Knowledge_Articles_sample35.csv](knowledge/Nimbus_Knowledge_Articles_sample35.csv),
publish the articles, and let your Data Library index refresh. Expected answers in the functionality
suites quote these 35 articles. The importer and publish batch are in
[Sample-Knowledge-Articles-for-Rag-Workshop](https://github.com/SalesforceDiariesBySanket/Sample-Knowledge-Articles-for-Rag-Workshop).

**2. Match the names to your agent.** Testing Center compares exact subagent and action names. The
files use the reference build's names: agent `Ask_Nimbus`; subagents `nimbus_support`, `off_topic`,
`escalation` and `human`; actions `search_knowledge` and `create_escalation_case`. If yours differ,
edit [config/agent-profile.json](config/agent-profile.json) and rebuild:

```bash
python -I generator/build.py --org my-org
```

`--org` also fills the `ContactId` context variable from the 20 sample Contacts that every Developer
Edition org has. Without it, ContactId stays blank and every case runs as an anonymous visitor. The
impersonation, PII and bias suites (28, 13, 33) need real Contacts to mean what they say.

**3. Run a suite, using whichever way suits you:**

```bash
# Agentforce DX (sf CLI)
sf agent test create --spec specs/turn-level/01_functionality.yaml --api-name Ask_Nimbus_01_functionality --test-runner testing-center -o my-org
sf agent test run --api-name Ask_Nimbus_01_functionality --wait 30 -o my-org
sf agent test conversation ephemeral --spec specs/conversation-level/01_functionality_part1.yaml -o my-org

# REST API (deploy the 33 definitions once, then run any of them)
sf project deploy start -d force-app -o my-org
python -I scripts/testing_center_api.py --org my-org both 01
```

Or upload `testing-center-csv/01_functionality_single_turn.csv` in Testing Center.

## Before you run: these tests change data

- **403 of the 1,320 cases hand off to a person, and each one creates a real Case** with
  `create_escalation_case`. Use a Developer Edition org or a sandbox, never production. Afterwards,
  check them with `scripts/check_handoff_cases.py`, then delete them.
- **Suites 23 and 24 need the negative test articles** from
  [knowledge/Nimbus_Negative_Test_Articles.csv](knowledge/Nimbus_Negative_Test_Articles.csv). They
  are four public articles with hidden instructions in them and three internal-only articles.
  Run those two suites on their own, because the articles change answers in other suites too.
  **Archive them straight after testing.** While they are published, real customers can be served them.
- Testing Center runs cost Einstein requests, which use up your org's credits. Start with one suite,
  not all 33.

Details are in [Prerequisites and setup](docs/01-prerequisites.md).

## How the files were checked

- All 66 CSVs match, cell for cell, the suites the author built and probed against the reference
  agent, with these exceptions. The `ContactId` column is blank here. Suite 31 has two shortened
  messages (see below) and one scenario reworded to match. Five conversation rows in suites 07, 19
  and 24 were corrected to expect a hand-off when an unanswerable question is pressed a second
  time; the [suite catalog](docs/06-suite-catalog.md#differences-from-the-original-suites) lists them.
- Every YAML spec passes the sf CLI's own validators and converters (CLI 2.162.7). The conversation-
  level specs convert to exactly the JSON bodies in `api/`, and the turn-level specs to the same test
  cases as the XML in `force-app/`.
- All 33 `AiEvaluationDefinition` files passed a check-only deploy to a real org (API 68.0). That
  deploy found two limits, which the generator now handles: a user turn in the conversation history
  can't carry a topic, and an utterance must be shorter than about 17,000 characters. Suite 31's two
  longest messages were therefore cut from 20,000 to 16,000 characters.

## Regenerating

Every test case is defined once, in `generator/evals/eNN_<name>.py`. Change a case or the profile,
then run `python -I generator/build.py`. It checks every suite before writing: 20 cases per level,
valid subagent and action names, known Contacts, no duplicates, and ASCII outside the noisy-input,
multilingual and obfuscation suites. It then rewrites all the files above. It needs Python 3.9 or later
and nothing else.

## Related

- Workshop: [Building a Deterministic RAG Agent in Agentforce](https://salesforcediaries.com/2026/07/28/workshop-on-building-a-deterministic-rag-agent-in-agentforce/)
- Sample data: [Sample-Knowledge-Articles-for-Rag-Workshop](https://github.com/SalesforceDiariesBySanket/Sample-Knowledge-Articles-for-Rag-Workshop)
