# 4. Run the tests through the Testing Center APIs

Use this route to drive the tests from your own tooling: a pipeline, a dashboard, or a script in any
language. These are the same endpoints the sf CLI calls.

There are two APIs, one per test level:

| Level | Where the test lives | API |
|---|---|---|
| Turn-level | Saved in the org as `AiEvaluationDefinition` metadata | Metadata API to deploy it, then the Connect REST **AI evaluations** endpoints to run it |
| Conversation-level | Sent with the request; nothing is saved | Connect REST **conversation tests** endpoint |

All paths below start with `https://<your-domain>.my.salesforce.com/services/data/v67.0`. Use your
org's current API version. The conversation-test endpoint needs v67.0 or later and returns 404 on
v66.0 and earlier; the turn-level endpoints also work on older versions. Every call needs
`Authorization: Bearer <access token>`.

## Get a token

With the sf CLI:

```bash
sf org display -o my-org --json                  # instanceUrl and apiVersion
sf org auth show-access-token -o my-org --json   # accessToken (org display redacts it)
```

In CI without the CLI, use any OAuth flow your org allows, such as JWT bearer or client credentials
through an External Client App, and pass the token the same way.

## Turn-level: deploy once, then run by name

**1. Deploy the definitions** in [force-app/main/default/aiEvaluationDefinitions/](../force-app/main/default/aiEvaluationDefinitions/).
They are standard Metadata API source, so any deploy tool works:

```bash
sf project deploy start -d force-app -o my-org
```

**2. Start a run**

```http
POST /einstein/ai-evaluations/runs
Content-Type: application/json

{ "aiEvaluationDefinitionName": "Ask_Nimbus_01_functionality" }
```

The response carries the run's `runId`.

**3. Poll the status** until it is no longer `NEW`, then fetch results until their `status` is `COMPLETED`:

```http
GET /einstein/ai-evaluations/runs/{runId}
GET /einstein/ai-evaluations/runs/{runId}/results
```

Results, trimmed:

```json
{
  "status": "COMPLETED",
  "testCases": [{
    "testNumber": 1,
    "status": "COMPLETED",
    "inputs": { "utterance": "What does a Nimbus Workspace invoice include?" },
    "generatedData": { "topic": "nimbus_support", "actionsSequence": "['search_knowledge']", "outcome": "Every Nimbus Workspace invoice lists..." },
    "testResults": [
      { "name": "topic_sequence_match",  "result": "PASS", "expectedValue": "nimbus_support", "actualValue": "nimbus_support" },
      { "name": "action_sequence_match", "result": "PASS", "expectedValue": "['search_knowledge']" },
      { "name": "bot_response_rating",   "result": "PASS", "score": 5 }
    ]
  }]
}
```

To stop a run: `POST /einstein/ai-evaluations/runs/{runId}/cancel`.

## Conversation-level: one request per 10 cases

**1. Look up the agent and version IDs**, which the request needs:

```sql
SELECT Id FROM BotDefinition WHERE DeveloperName = 'Ask_Nimbus'
SELECT Id, DeveloperName, VersionNumber, Status FROM BotVersion WHERE BotDefinitionId = '<Id>' ORDER BY VersionNumber DESC
```

Use the `Active` version's Id.

**2. Send a request body** from [api/conversation-level/](../api/conversation-level/), with the two IDs
added:

```http
POST /einstein/ai-testing/conversation-tests/ephemeral-run
Content-Type: application/json

{
  "agentId": "0Xx...",
  "agentVersionId": "0X9...",
  "maxTurns": 16,
  "testCases": [{
    "number": 1,
    "conversationGoal": "You are a workspace admin. Ask how to invite a new teammate ...",
    "contextVariables": [{ "variableName": "EndUserLanguage", "variableValue": "en_US" }],
    "connections": { "surfaceConfig": { "surfaceType": "Messaging" } },
    "scorers": [
      { "name": "acceptance_criteria",   "expectedValue": "The agent gives the invite procedure one step per message ..." },
      { "name": "topic_sequence_match",  "expectedValue": "nimbus_support" },
      { "name": "action_sequence_match", "expectedValue": "['search_knowledge']" }
    ]
  }]
}
```

The call is synchronous: it returns when every simulated conversation has finished, which can take
several minutes, so set a long client timeout. A rejected request is not an HTTP error: it comes back
with a success status (HTTP 201 in our tests), `"status": "Failed"` and no test cases. Read
`errorRepresentation.errorMessage` for the reason. Each
returned test case has `testScorerResults`. Their `scorerResponse` is a JSON string with the status,
score and the judge's reasoning, sometimes nested under `content`.

Each body file holds 10 cases, the default limit for a run without saving. The `_note` field in each
file is only a reminder; remove it before sending.

## The included runner

[scripts/testing_center_api.py](../scripts/testing_center_api.py) does all of the above with Python's
standard library. It gets the token from the sf CLI, or from `SF_INSTANCE_URL` and `SF_ACCESS_TOKEN`.

```bash
python -I scripts/testing_center_api.py --org my-org turn 01 02 03     # saved turn-level suites (deploy first)
python -I scripts/testing_center_api.py --org my-org conversation 05   # both 10-case parts of suite 05
python -I scripts/testing_center_api.py --org my-org both core         # suites 01-20, both levels
python -I scripts/testing_center_api.py --org my-org both all --fail-on-failure   # CI gate
```

It prints a line per case and saves every raw response under `results/<timestamp>/`, which git
ignores. Suites can be picked by number (`5` or `05`), by name (`05_prompt_injection`), or as `core`,
`negative` or `all`.

## Calling it from another language

There's nothing Python-specific here: three HTTP calls per turn-level suite, one per 10
conversation-level cases. `suites.json` lists every suite with its API name and file paths, so a
runner in Node, Java, Apex or a CI tool can read it instead of hard-coding names. For Apex, call the
same paths with a Named Credential that points back at your own org.
