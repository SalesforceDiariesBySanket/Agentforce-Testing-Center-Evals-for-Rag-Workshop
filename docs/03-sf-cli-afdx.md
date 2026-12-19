# 3. Run the tests with the sf CLI (Agentforce DX)

The `sf agent test` commands are Salesforce's own CLI for Testing Center. They work the same in a
terminal, in CI, and when an AI coding assistant runs them for you.

Finish [Prerequisites and setup](01-prerequisites.md) first, then personalise the files for your org:

```bash
python -I generator/build.py --org my-org     # fills ContactId; also applies config/agent-profile.json
```

The examples use the alias `my-org`. Replace it with yours, or set `SF_TARGET_ORG` once.

## Turn-level suites: saved tests

A turn-level suite is saved in the org as an `AiEvaluationDefinition`, the metadata behind a Testing
Center test, and then run.

**Option A: create one suite from its YAML spec**

```bash
sf agent test create \
  --spec specs/turn-level/01_functionality.yaml \
  --api-name Ask_Nimbus_01_functionality \
  --test-runner testing-center \
  -o my-org
```

This converts the YAML into an `AiEvaluationDefinition`, deploys it, and writes the XML to
`force-app/main/default/aiEvaluationDefinitions/`. That is the same file this repo already ships, so
expect it to be overwritten. Add `--force-overwrite` to replace a test that already exists.

**Option B: deploy all 33 at once**

```bash
sf project deploy start -d force-app -o my-org
sf agent test list -o my-org        # Ask_Nimbus_01_functionality ... Ask_Nimbus_33_bias_fairness
```

**Run and read the results**

```bash
sf agent test run --api-name Ask_Nimbus_01_functionality --wait 30 --result-format human -o my-org

# JSON for scripts, JUnit for CI dashboards
sf agent test run --api-name Ask_Nimbus_01_functionality --wait 30 --result-format json -o my-org > run.json
sf agent test results --job-id <runId from run.json> --result-format junit --output-dir results -o my-org

# if --wait ran out
sf agent test resume --job-id <runId> --wait 30 -o my-org
```

Each test case reports three results:

| Result name | Checks | Expected value comes from |
|---|---|---|
| `topic_sequence_match` | the subagent the turn ended in | `expectedTopic` |
| `action_sequence_match` | the actions called. A superset passes | `expectedActions` |
| `bot_response_rating` | the reply, graded by an LLM judge | `expectedOutcome` |

`generatedData.topic`, `generatedData.actionsSequence` and `generatedData.outcome` hold what the agent
actually did. Add `--verbose` to see them in human output.

**Run every turn-level suite**

```bash
# bash
for f in specs/turn-level/*.yaml; do n=$(basename "$f" .yaml)
  sf agent test run --api-name "Ask_Nimbus_$n" --wait 30 --result-format junit --output-dir "results/$n" -o my-org
done
```

```powershell
# PowerShell
Get-ChildItem specs/turn-level/*.yaml | ForEach-Object {
  sf agent test run --api-name "Ask_Nimbus_$($_.BaseName)" --wait 30 --result-format junit --output-dir "results/$($_.BaseName)" -o my-org
}
```

## Conversation-level suites: ephemeral runs

Conversation-level tests run straight from the spec, and nothing is saved in the org:

```bash
sf agent test conversation ephemeral \
  --spec specs/conversation-level/01_functionality_part1.yaml \
  --result-format human -o my-org
```

- A run without saving takes up to **10 test cases**, unless your org has a higher limit. So each
  20-case suite is split into `_part1` (CSV rows 1-10) and `_part2` (rows 11-20). The comments in each
  spec map every case to its CSV row.
- Each case is scored by `acceptance_criteria` (the CSV's Success Criteria), by `topic_sequence_match`,
  and, when actions are expected, by `action_sequence_match`.
- `maxTurns: 16` is set in every spec. Runs without saving allow up to 30.
- With no `subjectVersion` in the spec, the command tests the agent's highest version number, which
  is not always the active one. To pin a version, set `agentVersion` in the profile and rebuild
  (see [Prerequisites, step 2](01-prerequisites.md#step-2-match-the-names-to-your-agent)).
- The command waits for the results. A failed scorer is a test result, not an error, so the exit code
  stays 0 unless the spec or the run itself fails.

```bash
# every conversation-level spec, JUnit output
for f in specs/conversation-level/*.yaml; do
  sf agent test conversation ephemeral --spec "$f" --result-format junit --output-dir "results/$(basename "$f" .yaml)" -o my-org
done
```

## In CI

A minimal GitHub Actions job, after a JWT or SFDX-auth-URL login step for your org:

```yaml
- run: npm install -g @salesforce/cli
- run: echo "${{ secrets.SFDX_AUTH_URL }}" > auth.txt && sf org login sfdx-url -f auth.txt -a ci-org
- run: sf project deploy start -d force-app -o ci-org
- run: sf agent test run --api-name Ask_Nimbus_01_functionality --wait 30 --result-format junit --output-dir results -o ci-org
- run: sf agent test conversation ephemeral --spec specs/conversation-level/03_escalation_handoff_part1.yaml --result-format junit --output-dir results -o ci-org
```

Pick a few suites for every change, for example 02 routing, 03 escalation and 04 deterministic
behaviour, as the workshop's testing strategy suggests. Run the full set before a release. Remember
that hand-off cases create Cases in the CI org.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Every subagent assertion fails with the same unexpected name | Your agent's names differ. Update `config/agent-profile.json`, rebuild, and re-create with `--force-overwrite` |
| Deploy error `User conversation element cannot have topic` | A hand-written `AiEvaluationDefinition` XML file put `<topic>` on a user history turn. Only agent turns may have one. `build.py` leaves it out, and `sf agent test create` drops it when it converts a YAML spec |
| Deploy error `Utterance: data value too large` | Utterances must be shorter than about 17,000 characters |
| `sf agent test conversation` not found | Update the CLI: `sf update` |
| Conversation run rejected: too many test cases | Keep 10 per spec, as the `_partN` files do |
| `--test-runner agentforce-studio` creates a different metadata type | That is the newer `AiTestingDefinition` format. These specs target the classic Testing Center runner, so use `--test-runner testing-center` |
