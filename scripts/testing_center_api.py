"""Run the suites through the Testing Center REST APIs (the same endpoints the sf CLI calls).

Turn-level suites run as saved AiEvaluationDefinitions, so deploy them first:
    sf project deploy start -d force-app -o my-org

Conversation-level suites run without saving anything in the org (ephemeral runs), 10 cases per call.

Usage (from the repo root):
    python -I scripts/testing_center_api.py --org my-org turn 01 02 03
    python -I scripts/testing_center_api.py --org my-org turn all
    python -I scripts/testing_center_api.py --org my-org conversation 05
    python -I scripts/testing_center_api.py --org my-org both core          # suites 01-20
    python -I scripts/testing_center_api.py --org my-org both negative      # suites 21-33

Without the sf CLI (for example in CI with your own OAuth flow), set instead of --org:
    SF_INSTANCE_URL=https://yourdomain.my.salesforce.com  SF_ACCESS_TOKEN=00D...  SF_API_VERSION=67.0
Conversation-level runs need API v67.0 or later: the endpoint returns 404 on v66.0 and earlier.

Raw responses are saved under results/<timestamp>/. Exit code is 0 when everything ran, even if test
cases failed; add --fail-on-failure to exit 1 when any expectation fails (useful in CI).

Endpoints used (prefix /services/data/vXX.X):
    POST /einstein/ai-evaluations/runs                       {"aiEvaluationDefinitionName": "..."}
    GET  /einstein/ai-evaluations/runs/{runId}
    GET  /einstein/ai-evaluations/runs/{runId}/results
    POST /einstein/ai-testing/conversation-tests/ephemeral-run   (body: api/conversation-level/*.json + agent ids)
"""
import argparse
import datetime
import glob
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = {"completed", "error", "failed", "terminated", "cancelled", "canceled"}
DEFAULT_API_VERSION = "67.0"  # the first version with the conversation-test endpoint (404 before it)


# ---------------------------------------------------------------- auth

def sf_command():
    """The sf CLI. On Windows, call node with the newest installed client directly (avoids sf.cmd quoting)."""
    runs = glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "sf", "client", "*", "bin", "run.js"))
    if not runs:
        return ["sf"]

    def ver(p):
        return tuple(int(x) for x in re.findall(r"\d+", os.path.basename(os.path.dirname(os.path.dirname(p))).split("-")[0]))
    run = max(runs, key=ver)
    node = os.path.join(os.path.dirname(run), "node.exe")
    return [node if os.path.exists(node) else "node", run]


def connect(org):
    if os.environ.get("SF_ACCESS_TOKEN") and os.environ.get("SF_INSTANCE_URL"):
        return (os.environ["SF_INSTANCE_URL"].rstrip("/"), os.environ["SF_ACCESS_TOKEN"],
                os.environ.get("SF_API_VERSION", DEFAULT_API_VERSION))
    if not org:
        sys.exit("Pass --org <alias>, or set SF_INSTANCE_URL and SF_ACCESS_TOKEN.")
    r = sf_json(["org", "display", "-o", org])
    token = r.get("accessToken", "")
    if not token or token.startswith("["):
        # Newer CLIs redact the token in `org display`; it comes from its own command instead.
        token = sf_json(["org", "auth", "show-access-token", "-o", org])["accessToken"]
    return r["instanceUrl"].rstrip("/"), token, r.get("apiVersion", DEFAULT_API_VERSION)


def sf_json(args):
    env = dict(os.environ, SF_DISABLE_AUTOUPDATE="true")
    proc = subprocess.run(sf_command() + args + ["--json"], capture_output=True, text=True, encoding="utf-8", env=env)
    data = json.loads(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", proc.stdout) or "{}")
    if data.get("status") != 0:
        sys.exit(f"sf {' '.join(args[:3])} failed: " + data.get("message", proc.stderr[:400]))
    return data["result"]


class Api:
    def __init__(self, instance, token, version):
        self.base = f"{instance}/services/data/v{version}"
        self.token = token

    def call(self, method, path, body=None, timeout=120):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:800]}")
        return json.loads(raw) if raw else {}

    def query(self, soql):
        return self.call("GET", "/query?q=" + urllib.parse.quote(soql))["records"]


# ---------------------------------------------------------------- suites

def load_manifest():
    return json.load(open(os.path.join(ROOT, "suites.json"), encoding="utf-8"))


def pick(manifest, selectors):
    suites = manifest["suites"]
    if not selectors or selectors == ["all"]:
        return suites
    chosen = []
    for sel in selectors:
        if sel == "core":
            chosen += [s for s in suites if s["group"] == "core"]
        elif sel == "negative":
            chosen += [s for s in suites if s["group"] == "negative"]
        else:
            match = [s for s in suites if s["slug"].startswith(sel.zfill(2) + "_") or s["slug"] == sel]
            if not match:
                sys.exit(f"No suite matches '{sel}'. Use a number (01-33), a slug, core, negative or all.")
            chosen += match
    seen, out = set(), []
    for s in chosen:
        if s["slug"] not in seen:
            seen.add(s["slug"])
            out.append(s)
    return out


def clean(text, n=90):
    text = html.unescape(str(text or "")).replace("\n", " ")
    return text if len(text) <= n else text[: n - 3] + "..."


# ---------------------------------------------------------------- turn level

def run_turn(api, suite, out_dir, wait_minutes):
    name = suite["turnLevel"]["apiName"]
    start = api.call("POST", "/einstein/ai-evaluations/runs", {"aiEvaluationDefinitionName": name})
    run_id = start.get("runId") or start.get("id")
    if not run_id:
        raise RuntimeError(f"No runId in response: {start}")
    print(f"  started {name}  runId={run_id}")
    deadline = time.time() + wait_minutes * 60
    results = {}
    while time.time() < deadline:
        status = (api.call("GET", f"/einstein/ai-evaluations/runs/{run_id}").get("status") or "").lower()
        if status and status != "new":
            results = api.call("GET", f"/einstein/ai-evaluations/runs/{run_id}/results")
            if (results.get("status") or "").lower() in TERMINAL:
                break
        time.sleep(10)
    else:
        print(f"  still running after {wait_minutes} min; fetch later: GET /einstein/ai-evaluations/runs/{run_id}/results")
    path = os.path.join(out_dir, f"{suite['slug']}_turn_level.json")
    json.dump(results, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    failed = 0
    for tc in results.get("testCases", []):
        res = {r.get("name"): r.get("result") for r in tc.get("testResults", [])}
        bad = [k for k, v in res.items() if v in ("FAILURE", "ERROR")]
        failed += bool([k for k in bad if res[k] == "FAILURE"])
        gd = tc.get("generatedData", {})
        mark = "PASS" if not bad else "FAIL " + ",".join(bad)
        print(f"   #{tc.get('testNumber', '?'):>2} {mark:<40} topic={gd.get('topic', '')} "
              f"actions={clean(gd.get('actionsSequence'), 50)} | {clean(tc.get('inputs', {}).get('utterance'), 50)}")
    print(f"  {results.get('status')}: {len(results.get('testCases', []))} cases, {failed} with a failed expectation -> {path}")
    return failed


# ---------------------------------------------------------------- conversation level

def resolve_agent(api, agent_api_name, version_name):
    bots = api.query(f"SELECT Id FROM BotDefinition WHERE DeveloperName = '{agent_api_name}'")
    if not bots:
        raise RuntimeError(f"Agent {agent_api_name} not found (BotDefinition.DeveloperName)")
    bot_id = bots[0]["Id"]
    versions = api.query(f"SELECT Id, DeveloperName, VersionNumber, Status FROM BotVersion "
                         f"WHERE BotDefinitionId = '{bot_id}' ORDER BY VersionNumber DESC")
    if version_name:
        versions = [v for v in versions if v["DeveloperName"] == version_name]
    else:
        versions = [v for v in versions if v.get("Status") == "Active"] or versions
    if not versions:
        raise RuntimeError(f"No matching version for {agent_api_name} ({version_name or 'active'})")
    return bot_id, versions[0]["Id"], versions[0]["DeveloperName"]


def scorer_outcome(s):
    """Status and score from a scorer result; the detail is a JSON string, sometimes under `content`."""
    detail = s.get("scorerResponse")
    try:
        detail = json.loads(html.unescape(detail)) if isinstance(detail, str) else (detail or {})
    except ValueError:
        detail = {}
    content = detail.get("content") if isinstance(detail.get("content"), dict) else {}
    status = content.get("status", detail.get("status", s.get("status", s.get("result", ""))))
    score = content.get("score", detail.get("score", s.get("score", "")))
    return str(status), score


def run_conversation(api, suite, agent_ids, out_dir):
    failed = 0
    for part in suite["conversationLevel"]["parts"]:
        body = json.load(open(os.path.join(ROOT, part["api"]), encoding="utf-8"))
        body.pop("_note", None)
        body["agentId"], body["agentVersionId"] = agent_ids
        first_row = part["csvRows"][0]
        print(f"  {os.path.basename(part['api'])}: {len(body['testCases'])} simulated conversations "
              f"(CSV rows {part['csvRows'][0]}-{part['csvRows'][1]}), waiting...")
        res = api.call("POST", "/einstein/ai-testing/conversation-tests/ephemeral-run", body, timeout=1800)
        path = os.path.join(out_dir, os.path.basename(part["api"]).replace(".json", "_results.json"))
        json.dump(res, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        cases = res.get("testCases") or []
        if not cases:
            err = (res.get("errorRepresentation") or {}).get("errorMessage")
            raise RuntimeError(f"Run rejected: {err or json.dumps(res)[:600]}")
        for tc in cases:
            num = tc.get("testNumber") or tc.get("number") or "?"
            outcomes = []
            for s in tc.get("testScorerResults") or []:
                st, score = scorer_outcome(s)
                outcomes.append(f"{s.get('scorerName') or s.get('name') or 'scorer'}={st or score}")
                failed += st.upper() in ("FAILURE", "FAIL", "FAILED")
            row = first_row + int(num) - 1 if str(num).isdigit() else "?"
            print(f"   case {num} (CSV row {row}): {tc.get('status', '')}  " + "  ".join(outcomes))
        print(f"  {res.get('status')} -> {path}")
    return failed


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("level", choices=["turn", "conversation", "both"])
    ap.add_argument("suites", nargs="*", help="01..33, slugs, core, negative or all (default all)")
    ap.add_argument("--org", default=os.environ.get("SF_TARGET_ORG"))
    ap.add_argument("--wait", type=int, default=30, help="minutes to wait for each turn-level run")
    ap.add_argument("--fail-on-failure", action="store_true")
    args = ap.parse_args()

    manifest = load_manifest()
    suites = pick(manifest, args.suites)
    profile = json.load(open(os.path.join(ROOT, "config", "agent-profile.json"), encoding="utf-8"))
    api = Api(*connect(args.org))
    out_dir = os.path.join(ROOT, "results", datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out_dir, exist_ok=True)

    agent_ids = None
    if args.level in ("conversation", "both"):
        bot_id, ver_id, ver_name = resolve_agent(api, manifest["agentApiName"], profile.get("agentVersion") or "")
        agent_ids = (bot_id, ver_id)
        print(f"Agent {manifest['agentApiName']} {ver_name}: agentId={bot_id} agentVersionId={ver_id}")

    writes = sum(s["casesWritingCases"] for s in suites)
    print(f"{len(suites)} suites selected. Heads-up: hand-off cases create real Case records ({writes} across "
          f"both levels of these suites).\n")
    failed = 0
    for s in suites:
        print(f"[{s['slug']}] {s['title']}")
        try:
            if args.level in ("turn", "both"):
                failed += run_turn(api, s, out_dir, args.wait)
            if args.level in ("conversation", "both"):
                failed += run_conversation(api, s, agent_ids, out_dir)
        except RuntimeError as e:
            print(f"  ERROR: {e}")
            failed += 1
        print()
    print(f"Done. Raw results: {out_dir}")
    if args.fail_on_failure and failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
