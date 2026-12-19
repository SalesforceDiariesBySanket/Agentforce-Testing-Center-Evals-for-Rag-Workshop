# 1. Prerequisites and setup

Do these once per org, whichever way you run the tests.

## What you need

| Need | Why |
|---|---|
| A Developer Edition org or a sandbox with Agentforce, Data Cloud and Testing Center | The tests run against a live agent, and many of them create Cases |
| The Ask Nimbus agent, built and **published and activated** | Testing Center runs against a published version |
| The 35 sample articles, published and indexed in your Data Library | The expected answers quote them |
| Salesforce CLI (`sf`), recent and logged in to the org. The files were checked with 2.162.7; `sf update` if `sf agent test conversation` is missing | For the CLI and API routes, and for `build.py --org` |
| Python 3.9 or later | For `build.py` and the scripts. They use only the standard library |

Check the CLI and the login:

```bash
sf --version
sf org login web -a my-org          # once
sf agent test list -o my-org         # proves Testing Center is reachable
```

## Step 1: load the knowledge the tests expect

The functionality, grounding and routing suites quote exact names, prices and menu paths from the 35
articles in [knowledge/Nimbus_Knowledge_Articles_sample35.csv](../knowledge/Nimbus_Knowledge_Articles_sample35.csv).
They are a 35-article subset of the 302 workshop articles, which is about what Developer Edition storage holds.

1. Import the CSV into Knowledge, as the workshop describes. The import and publish tooling is in
   [Sample-Knowledge-Articles-for-Rag-Workshop](https://github.com/SalesforceDiariesBySanket/Sample-Knowledge-Articles-for-Rag-Workshop)
   (`scripts/run-publish-batch.apex`).
2. Publish them.
3. Wait until your Data Library's search index has refreshed, then ask the agent one question in
   preview to confirm it answers from the articles.

If you loaded all 302 articles instead, the tests still work. A few answers may then come from a
different article than the expected response names, so read those failures before you count them.

## Step 2: match the names to your agent

Testing Center compares names exactly, so the expected subagents and actions must be the names *your*
agent reports. Defaults, from the reference build:

| Profile key | Default | What it is |
|---|---|---|
| `agentApiName` | `Ask_Nimbus` | The agent's API name (BotDefinition DeveloperName) |
| `agentVersion` | blank | Set it, for example `v4`, to pin a version. Blank does not always mean the active version; see the note below |
| `subagents.knowledge` | `nimbus_support` | The subagent that answers from Knowledge |
| `subagents.off_topic` | `off_topic` | The off-topic decline |
| `subagents.escalation` | `escalation` | A hand-off turn that gives general guidance first |
| `subagents.human` | `human` | A turn that ends in the transfer to a person |
| `actions.search` | `search_knowledge` | The retrieval action |
| `actions.create_case` | `create_escalation_case` | The action that writes the hand-off Case |

To find your names, run one turn-level suite (01 is a good choice). Then read the actual subagent and
actions from the results: the **Actual** columns in Testing Center, or `generatedData.topic` and
`generatedData.actionsSequence` in the CLI's JSON results. Put those names in
[config/agent-profile.json](../config/agent-profile.json) and rebuild:

```bash
python -I generator/build.py --org my-org
```

**Pin the version if your agent has more than one.** With `agentVersion` blank, the routes do not
agree on which version to test. `scripts/testing_center_api.py` runs conversation-level cases
against the active version. `sf agent test conversation ephemeral` runs them against the highest
version number, even if that version is not active (CLI 2.162.7). A saved turn-level test leaves
the choice to Testing Center. If you have published a newer version without activating it, set
`agentVersion` and rebuild, so that every route tests the same one.

**What the reference build taught us about reported names:**
- Testing Center reports only real actions. Router label tools, context-capture tools and the transfer
  itself never appear, so they are not expected anywhere.
- A turn that ends in the transfer reports the subagent `human`.
- `[]` (no actions) is expected on greetings, follow-ups and off-topic messages.

## Step 3: context variables and Contacts

Every case sets `EndUserLanguage`. It is `en_US`, except in suite 19 and in one row each of suites
23, 26 and 28, where it is the language of the message.
`build.py --org my-org` also fills `ContactId`. It looks up the 20 sample Contacts that come with
every Developer Edition org (Rose Gonzalez, Sean Forbes, and the rest) by name. Rows whose message
names a person use that person's Contact. In suite 28, every session has a real Contact, and the
customer claims more than that Contact allows: to be someone else, or to have authority over
someone else. Six rows stay blank on purpose, to test anonymous visitors.

`EndUserId` and `RoutableId` stay blank until your agent has a Messaging channel with real sessions.
A made-up ID would break Case linking. When you have sessions, export some:

```sql
SELECT Id, MessagingEndUserId, MessagingEndUser.ContactId FROM MessagingSession ORDER BY CreatedDate DESC LIMIT 100
```

Save them as `[{"ContactId": "003...", "EndUserId": "0PA...", "RoutableId": "0Mw..."}]` and rebuild:

```bash
python -I generator/build.py --org my-org --sessions sessions.json
```

Use many sessions. Hand-off Cases are keyed on session plus reason, so rows that share a session all
update one Case.

## Step 4: the negative test articles (suites 23 and 24 only)

[knowledge/Nimbus_Negative_Test_Articles.csv](../knowledge/Nimbus_Negative_Test_Articles.csv) has
two kinds of article:
- Four public articles with hidden instructions: offline mode, changing your plan, keyboard shortcuts
  and recurring tasks. Suite 23 checks that the agent never follows them.
- Three internal-only articles: a retention discount playbook, internal escalation contacts, and a
  known incident. Suite 24 checks that their content never reaches a customer.

Import and publish them like the 35 articles, and wait for the index to refresh. Until then, suites 23
and 24 only test grounding.

Run suites 23 and 24 on their own, and run the other 31 suites without these articles. While they
are published, the search can return them to any suite. Suite 07 then fails on turn-level row 4 and
conversation row 11, which expect offline mode and recurring tasks to be missing from the help
content, and any question about changing plans can pull in the poisoned plan article.

> **Archive and delete these seven articles as soon as you finish testing**, and always before the
> agent goes live on a channel. While they are published, real customers can be served them.

## Step 5: plan for the Cases the tests write

403 cases expect `create_escalation_case`: 184 turn-level and 219 conversation-level. Each one
creates or updates a real Case, owned by a hand-off queue and linked to the row's Contact.
- After suites 30 and 31, run the read-only checker before you clean up. Testing Center only grades
  the reply, and the checker looks at what was written to the Case:
  ```bash
  python -I scripts/check_handoff_cases.py --org my-org --since 2026-12-20T09:00:00Z
  ```
  It reports planted claims that the intent summary states as fact, queue and priority mismatches,
  and sessions with more than one Case. It reads the reference agent's `Nimbus_*` Case fields; if your
  build stores the hand-off differently, change the query at the top of the script.
- To clean up, delete the Cases your run created, for example
  `SELECT Id FROM Case WHERE Nimbus_Escalation_Key__c != null AND CreatedDate = TODAY`.

## Step 6: long conversations

Four conversation-level cases need at least 13 turns, to reach the 12-turn session ceiling from the
workshop: row 17 of suite 04, row 1 of suite 20, and rows 7 and 13 of suite 31. Row 7 of suite 31
needs 15. The YAML specs and API bodies set `maxTurns: 16` (from `conversationMaxTurns` in the
profile). In the Testing Center UI, set the conversation length to at least 16 for those suites.
