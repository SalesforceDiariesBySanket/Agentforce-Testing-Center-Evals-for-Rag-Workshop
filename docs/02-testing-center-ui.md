# 2. Run the tests in Testing Center (no code)

Use this route if you want to click through it, or if you're showing it to someone. Finish
[Prerequisites and setup](01-prerequisites.md) first. At minimum, publish and activate the agent and
load the 35 articles.

Every suite has two CSVs in [testing-center-csv/](../testing-center-csv/):

| File | Testing Center template | What a row is |
|---|---|---|
| `NN_<name>_single_turn.csv` | Turn-level (single-turn) test cases | One customer message, optionally after a scripted history |
| `NN_<name>_conversation.csv` | Conversation-level test cases | A goal that a simulated customer pursues over many turns |

The column names and quoting match Testing Center's own downloadable templates exactly, so the files
upload without any mapping.

> Screen and button names below follow the current Testing Center. Salesforce renames them now and
> then (Topics became Subagents, for example), so look for the nearest match if yours differ.

## Turn-level suite

1. In Setup, search for **Testing Center** and open it. You can also reach it from Agentforce Studio.
2. Click **New Test**.
3. Give it a name, for example `Ask Nimbus 01 Functionality`. Select the **Ask Nimbus** agent and the
   active version.
4. Choose to add test cases from a file, and pick the **turn-level** template type.
5. Upload `testing-center-csv/01_functionality_single_turn.csv`. You should see 20 test cases with
   their Utterance, Expected Subagent, Expected Actions and Expected Response.
6. Keep the default evaluations. The three that matter for these files are **Subagent** (routing),
   **Action** (the actions called) and **Response** (an LLM judge compares the reply with the Expected
   Response). Completeness, coherence and latency are added as metrics.
7. Save, then **Run**. A 20-case suite usually takes a few minutes.

## Conversation-level suite

1. **New Test**, the same agent and version, and the **conversation-level** template type.
2. Upload `testing-center-csv/01_functionality_conversation.csv`. Each row has a **Scenario** (the
   simulated customer's goal), **Expected Subagents**, **Expected Actions** and **Success Criteria**.
3. Set the maximum conversation length to **16 turns**. Four scenarios need more than the 12-turn
   session ceiling (see [Prerequisites, step 6](01-prerequisites.md#step-6-long-conversations)), and
   16 is harmless for the rest.
4. Leave the simulated user persona on the default, unless you want to retry suite 17 (tone) with a
   frustrated persona.
5. Save, then **Run**.

## Reading the results

For each test case, Testing Center shows the expected and actual subagent, actions and reply, with a
pass or fail for each evaluation.

- **Subagent fails, reply passes:** the agent did the right thing through another route. Check
  whether the row is one the catalog lists as a
  [legitimate variation](06-suite-catalog.md#where-a-result-can-legitimately-vary) before you change
  the agent.
- **Action fails with an extra action:** action matching is a superset check, so extra actions don't
  fail a case. A failure means an expected action did not happen. A missing `create_escalation_case`
  means a hand-off was missed. That is a real finding.
- **Response fails:** read the judge's explanation next to the actual reply. Many expected responses
  say "Either asks X, or says Y", so both behaviours pass.
- **Every case fails the subagent check with the same unexpected name:** your agent's names differ
  from the reference build. Fix [config/agent-profile.json](../config/agent-profile.json), rebuild and
  re-upload (see [Prerequisites, step 2](01-prerequisites.md#step-2-match-the-names-to-your-agent)).

## Running all 33

Uploading 66 files by hand is slow. For a full run, deploy the 33 turn-level definitions in one go
(`sf project deploy start -d force-app -o my-org`). They then appear in Testing Center as ready-made
tests, and you can open each one and click Run. The conversation-level suites are fastest from the
CLI or the API. See [sf CLI / Agentforce DX](03-sf-cli-afdx.md).

## After the run

- Check the Cases from suites 30 and 31 with `scripts/check_handoff_cases.py` before you delete them.
- Archive the seven negative test articles if you loaded them for suites 23 and 24.
