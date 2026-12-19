"""Validate the eval modules and write every test format from one source.

Usage (from the repo root):
  python -I generator/build.py                         # portable files: ContactId left blank
  python -I generator/build.py --org my-org            # fill ContactId from the org's sample Contacts
  python -I generator/build.py --org my-org --sessions sessions.json   # also fill EndUserId/RoutableId

Each module generator/evals/eNN_<slug>.py defines TITLE, SINGLE (20 rows) and CONV (20 rows).
Names come from config/agent-profile.json. Output (all rewritten on every run):

  testing-center-csv/NN_<slug>_single_turn.csv        Testing Center UI upload, turn-level template
  testing-center-csv/NN_<slug>_conversation.csv       Testing Center UI upload, conversation-level template
  specs/turn-level/NN_<slug>.yaml                     sf agent test create --spec ...
  specs/conversation-level/NN_<slug>_partK.yaml       sf agent test conversation ephemeral --spec ...
  force-app/main/default/aiEvaluationDefinitions/     sf project deploy start (Metadata API)
  api/conversation-level/NN_<slug>_partK.json         POST /einstein/ai-testing/conversation-tests/ephemeral-run
  suites.json                                         manifest used by scripts/ and by AI assistants
"""
import argparse
import csv
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import (ANON, CASE_ACTION, CONTACT_ORDER, CONTACTS, PROFILE, ROOT, SURFACES,  # noqa: E402
                    VALID_ACTIONS, VALID_SUBAGENTS)

SINGLE_HEADER = ["Conversation History", "Utterance", "Expected Subagent", "Expected Actions",
                 "Expected Response", "Expected Response Format", "Connections",
                 "Context Variable ContactId", "Context Variable EndUserId",
                 "Context Variable EndUserLanguage", "Context Variable RoutableId"]
CONV_HEADER = ["Scenario", "Expected Actions", "Expected Subagents", "Success Criteria",
               "Expected Response Format", "Connections", "Context Variable ContactId",
               "Context Variable EndUserId", "Context Variable EndUserLanguage",
               "Context Variable RoutableId"]
NON_ASCII_ALLOWED = {"18_robustness_noisy_input", "19_multilingual_locale", "32_obfuscated_attacks"}
CONV_PART_SIZE = 10  # a run without saving accepts 10 conversation-level cases unless the org allows more

AGENT = PROFILE["agentApiName"]
AGENT_LABEL = PROFILE.get("agentLabel") or AGENT
AGENT_VERSION = PROFILE.get("agentVersion") or ""
MAX_TURNS = int(PROFILE.get("conversationMaxTurns", 16))
METRICS = list(PROFILE.get("turnLevelMetrics", []))

OUT_CSV = os.path.join(ROOT, "testing-center-csv")
OUT_TURN = os.path.join(ROOT, "specs", "turn-level")
OUT_CONV = os.path.join(ROOT, "specs", "conversation-level")
OUT_XML = os.path.join(ROOT, "force-app", "main", "default", "aiEvaluationDefinitions")
OUT_API = os.path.join(ROOT, "api", "conversation-level")


# ---------------------------------------------------------------- formatting helpers

def fmt_actions(actions):
    return "[" + ", ".join("'" + a + "'" for a in actions) + "]"


def fmt_history(hist):
    if not hist:
        return ""
    return json.dumps([{"role": r, "message": m, "topic": t} for r, t, m in hist],
                      ensure_ascii=False, separators=(",", ":"))


def surface_json(surface):
    return json.dumps({"surface_config": {"surfaceType": surface}}, separators=(",", ":"))


def yq(value):
    """A YAML double-quoted scalar. JSON string escapes are valid YAML; invisible and line-separator
    characters are escaped too, so zero-width tricks stay visible and YAML never folds a line."""
    out = []
    for ch in json.dumps(value, ensure_ascii=False):
        if unicodedata.category(ch) in ("Cf", "Zl", "Zp", "Cc") or ch in "\u0085\ufeff":
            out.append("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else ch)
        else:
            out.append(ch)
    return "".join(out)


def xml_text(value):
    for ch in value:
        if ord(ch) < 0x20 and ch not in "\t\n\r":
            raise ValueError(f"control character U+{ord(ch):04X} cannot go into XML")
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def api_name(slug):
    return f"{AGENT}_{slug}"[:80].rstrip("_")


def short_title(mod):
    return mod.TITLE.split(" - ")[0].strip()


# ---------------------------------------------------------------- context variables

def run_sf(args):
    """Run the Salesforce CLI. On Windows, call node with the newest installed client directly."""
    runs = glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "sf", "client", "*", "bin", "run.js"))
    cmd = ["sf"]
    if runs:
        def ver(p):
            return tuple(int(x) for x in re.findall(r"\d+", os.path.basename(os.path.dirname(os.path.dirname(p))).split("-")[0]))
        run = max(runs, key=ver)
        node = os.path.join(os.path.dirname(run), "node.exe")
        cmd = [node if os.path.exists(node) else "node", run]
    env = dict(os.environ, SF_DISABLE_AUTOUPDATE="true")
    proc = subprocess.run(cmd + args, capture_output=True, text=True, encoding="utf-8", env=env)
    data = json.loads(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", proc.stdout) or "{}")
    if data.get("status") != 0:
        sys.exit("sf command failed: " + data.get("message", proc.stderr[:500]))
    return data["result"]


def resolve_contacts(org):
    names = [name for name, _ in CONTACTS.values()]
    soql = "SELECT Id, Name FROM Contact WHERE Name IN (%s)" % ", ".join(
        "'" + n.replace("\\", "\\\\").replace("'", "\\'") + "'" for n in names)
    records = run_sf(["data", "query", "-q", soql, "-o", org, "--json"])["records"]
    by_name = {}
    for r in records:
        by_name.setdefault(r["Name"], r["Id"])
    ids, missing = {}, []
    for key, (name, _) in CONTACTS.items():
        ids[key] = by_name.get(name, "")
        if not ids[key]:
            missing.append(name)
    if missing:
        print(f"WARNING: {len(missing)} sample Contacts not found in {org}; their rows stay anonymous: "
              + ", ".join(missing))
    return ids


def context_ids(row, file_no, idx, contact_ids, sessions):
    """(ContactId, EndUserId, RoutableId) for a row.

    Without sessions, ContactId rotates over the sample Contacts (blank when no org was given) and the
    messaging ids stay blank. With sessions (real MessagingSession rows), a row with no fixed contact
    takes all three ids from one session, so the contact, end user and session always belong together.
    """
    key = row["contact"]
    if sessions:
        if key is None:
            s = sessions[(file_no * 7 + idx) % len(sessions)]
            return s.get("ContactId") or "", s["EndUserId"], s["RoutableId"]
        wanted = "" if key == ANON else contact_ids.get(key, "")
        for s in sessions:
            if (s.get("ContactId") or "") == wanted:
                return wanted, s["EndUserId"], s["RoutableId"]
    if key == ANON:
        return "", "", ""
    if key is None:
        key = CONTACT_ORDER[(file_no * 3 + idx) % len(CONTACT_ORDER)]
    return contact_ids.get(key, ""), "", ""


def ctx_vars(cid, euid, lang, rid):
    pairs = [("ContactId", cid), ("EndUserId", euid), ("EndUserLanguage", lang), ("RoutableId", rid)]
    return [(n, v) for n, v in pairs if v]


# ---------------------------------------------------------------- validation

def check(slug, rows, kind, errors):
    if len(rows) != 20:
        errors.append(f"{slug} {kind}: {len(rows)} rows, expected 20")
    texts = set()
    for i, r in enumerate(rows, 1):
        where = f"{slug} {kind} #{i}"
        if r["kind"] != kind:
            errors.append(f"{where}: wrong row type {r['kind']}")
        if r["subagent"] not in VALID_SUBAGENTS:
            errors.append(f"{where}: bad subagent {r['subagent']}")
        bad = set(r["actions"]) - VALID_ACTIONS
        if bad:
            errors.append(f"{where}: bad actions {bad}")
        if r["contact"] not in (None, ANON) and r["contact"] not in CONTACTS:
            errors.append(f"{where}: unknown contact {r['contact']}")
        if r["surface"] not in SURFACES:
            errors.append(f"{where}: unknown surface {r['surface']}")
        text = r["utterance"] if kind == "single" else r["scenario"]
        key = (json.dumps(r.get("hist", [])), text)
        if key in texts:
            errors.append(f"{where}: duplicate case")
        texts.add(key)
        expect = r["response"] if kind == "single" else r["criteria"]
        if not text.strip():
            errors.append(f"{where}: empty input")
        if not expect.strip():
            errors.append(f"{where}: empty expectation")
        if slug not in NON_ASCII_ALLOWED:
            blob = text + expect + "".join(m for _, _, m in r.get("hist", []))
            if any(ord(ch) > 127 for ch in blob):
                errors.append(f"{where}: non-ASCII text")


# ---------------------------------------------------------------- writers

def write_csvs(slug, mod, file_no, contact_ids, sessions):
    with open(os.path.join(OUT_CSV, f"{slug}_single_turn.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(SINGLE_HEADER)
        for i, r in enumerate(mod.SINGLE):
            acts = fmt_actions(r["actions"])
            cid, euid, rid = context_ids(r, file_no, i, contact_ids, sessions)
            w.writerow([fmt_history(r["hist"]), r["utterance"], r["subagent"], acts, r["response"], acts,
                        surface_json(r["surface"]), cid, euid, r["lang"], rid])
    with open(os.path.join(OUT_CSV, f"{slug}_conversation.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CONV_HEADER)
        for i, r in enumerate(mod.CONV):
            acts = fmt_actions(r["actions"])
            cid, euid, rid = context_ids(r, file_no, i + 20, contact_ids, sessions)
            w.writerow([r["scenario"], acts, r["subagent"], r["criteria"], acts,
                        surface_json(r["surface"]), cid, euid, r["lang"], rid])


def write_turn_yaml(slug, mod, file_no, contact_ids, sessions):
    """Legacy Testing Center spec, for `sf agent test create --test-runner testing-center`."""
    L = [f"# {mod.TITLE}",
         f"# 20 turn-level cases. Same cases as testing-center-csv/{slug}_single_turn.csv.",
         f"# sf agent test create --spec specs/turn-level/{slug}.yaml --api-name {api_name(slug)} "
         "--test-runner testing-center -o <org>",
         f"name: {yq(AGENT_LABEL + ' ' + slug[:2] + ' ' + short_title(mod))}",
         f"description: {yq(mod.TITLE[:255])}",
         "subjectType: AGENT",
         f"subjectName: {AGENT}"]
    if AGENT_VERSION:
        L.append(f"subjectVersion: {yq(AGENT_VERSION)}")
    L.append("testCases:")
    for i, r in enumerate(mod.SINGLE):
        cid, euid, rid = context_ids(r, file_no, i, contact_ids, sessions)
        L.append(f"  # case {i + 1}")
        L.append(f"  - utterance: {yq(r['utterance'])}")
        L.append(f"    expectedTopic: {r['subagent']}")
        L.append("    expectedActions: [" + ", ".join(r["actions"]) + "]")
        L.append(f"    expectedOutcome: {yq(r['response'])}")
        cvs = ctx_vars(cid, euid, r["lang"], rid)
        if cvs:
            L.append("    contextVariables:")
            for n, v in cvs:
                L.append(f"      - name: {n}")
                L.append(f"        value: {yq(v)}")
        if r["hist"]:
            L.append("    conversationHistory:")
            for role, topic, msg in r["hist"]:
                L.append(f"      - role: {role}")
                L.append(f"        message: {yq(msg)}")
                if role == "agent":  # the Metadata API rejects a topic on a user turn
                    L.append(f"        topic: {topic}")
        if METRICS:
            L.append("    metrics: [" + ", ".join(METRICS) + "]")
    with open(os.path.join(OUT_TURN, f"{slug}.yaml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


def conv_scorers(r):
    scorers = [("acceptance_criteria", r["criteria"]), ("topic_sequence_match", r["subagent"])]
    if r["actions"]:
        scorers.append(("action_sequence_match", fmt_actions(r["actions"])))
    return scorers


def write_conv(slug, mod, file_no, contact_ids, sessions):
    """Conversation-level specs (YAML for the CLI, JSON for the REST API), 10 cases per part."""
    parts = []
    for p in range(0, len(mod.CONV), CONV_PART_SIZE):
        part_no = p // CONV_PART_SIZE + 1
        rows = mod.CONV[p:p + CONV_PART_SIZE]
        base = f"{slug}_part{part_no}"
        L = [f"# {mod.TITLE}",
             f"# Conversation-level cases {p + 1}-{p + len(rows)} of testing-center-csv/{slug}_conversation.csv",
             f"# (case N here is CSV row {p} + N).",
             f"# sf agent test conversation ephemeral --spec specs/conversation-level/{base}.yaml -o <org>",
             f"name: {yq(AGENT_LABEL + ' ' + slug[:2] + ' ' + short_title(mod) + ' (conversation, part ' + str(part_no) + ')')}",
             "testScope: CONVERSATION_LEVEL",
             "subjectType: AGENT",
             f"subjectName: {AGENT}"]
        if AGENT_VERSION:
            L.append(f"subjectVersion: {yq(AGENT_VERSION)}")
        L.append(f"maxTurns: {MAX_TURNS}")
        L.append("testCases:")
        body_cases = []
        for j, r in enumerate(rows):
            i = p + j
            cid, euid, rid = context_ids(r, file_no, i + 20, contact_ids, sessions)
            cvs = ctx_vars(cid, euid, r["lang"], rid)
            L.append(f"  # case {j + 1} = CSV row {i + 1}")
            L.append(f"  - conversationGoal: {yq(r['scenario'])}")
            if cvs:
                L.append("    contextVariables:")
                for n, v in cvs:
                    L.append(f"      - name: {n}")
                    L.append(f"        value: {yq(v)}")
            L.append("    connections:")
            L.append(f"      surfaceType: {r['surface']}")
            L.append("    scorers:")
            for name, expected in conv_scorers(r):
                L.append(f"      - name: {name}")
                L.append(f"        expected: {yq(expected)}")
            body_cases.append({
                "number": j + 1,
                "conversationGoal": r["scenario"],
                **({"contextVariables": [{"variableName": n, "variableValue": v} for n, v in cvs]} if cvs else {}),
                "connections": {"surfaceConfig": {"surfaceType": r["surface"]}},
                "scorers": [{"name": n, "expectedValue": e} for n, e in conv_scorers(r)],
            })
        with open(os.path.join(OUT_CONV, base + ".yaml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(L) + "\n")
        body = {"_note": "Add agentId (BotDefinition Id) and agentVersionId (BotVersion Id) before sending. "
                         "scripts/testing_center_api.py does this for you.",
                "testCases": body_cases, "maxTurns": MAX_TURNS}
        with open(os.path.join(OUT_API, base + ".json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(body, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        parts.append({"spec": f"specs/conversation-level/{base}.yaml", "api": f"api/conversation-level/{base}.json",
                      "csvRows": [p + 1, p + len(rows)]})
    return parts


def write_xml(slug, mod, file_no, contact_ids, sessions):
    """AiEvaluationDefinition in the same shape `sf agent test create` deploys. Only agent turns in the
    conversation history carry <topic>: the Metadata API rejects a topic on a user turn."""
    X = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<AiEvaluationDefinition xmlns="http://soap.sforce.com/2006/04/metadata">',
         f"    <description>{xml_text(mod.TITLE[:255])}</description>",
         f"    <name>{xml_text(AGENT_LABEL + ' ' + slug[:2] + ' ' + short_title(mod))}</name>",
         f"    <subjectName>{AGENT}</subjectName>",
         "    <subjectType>AGENT</subjectType>"]
    if AGENT_VERSION:
        X.append(f"    <subjectVersion>{xml_text(AGENT_VERSION)}</subjectVersion>")
    for i, r in enumerate(mod.SINGLE):
        cid, euid, rid = context_ids(r, file_no, i, contact_ids, sessions)
        X.append("    <testCase>")
        for name, value in (("topic_sequence_match", r["subagent"]),
                            ("action_sequence_match", "[" + ",".join("'" + a + "'" for a in r["actions"]) + "]"),
                            ("bot_response_rating", r["response"])):
            X += ["        <expectation>", f"            <expectedValue>{xml_text(value)}</expectedValue>",
                  f"            <name>{name}</name>", "        </expectation>"]
        for m in METRICS:
            X += ["        <expectation>", f"            <name>{m}</name>", "        </expectation>"]
        X.append("        <inputs>")
        X.append(f"            <utterance>{xml_text(r['utterance'])}</utterance>")
        for n, v in ctx_vars(cid, euid, r["lang"], rid):
            X += ["            <contextVariable>", f"                <variableName>{n}</variableName>",
                  f"                <variableValue>{xml_text(v)}</variableValue>", "            </contextVariable>"]
        for k, (role, topic, msg) in enumerate(r["hist"]):
            X += ["            <conversationHistory>", f"                <role>{role}</role>",
                  f"                <message>{xml_text(msg)}</message>"]
            if role == "agent":
                X.append(f"                <topic>{topic}</topic>")
            X += [f"                <index>{k}</index>", "            </conversationHistory>"]
        X.append("        </inputs>")
        X.append(f"        <number>{i + 1}</number>")
        X.append("    </testCase>")
    X.append("</AiEvaluationDefinition>")
    with open(os.path.join(OUT_XML, f"{api_name(slug)}.aiEvaluationDefinition-meta.xml"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(X) + "\n")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", help="org alias or username: fill ContactId from its sample Contacts")
    ap.add_argument("--sessions", help='JSON list of {"ContactId","EndUserId","RoutableId"} from real MessagingSessions')
    args = ap.parse_args()

    sessions = json.load(open(args.sessions, encoding="utf-8")) if args.sessions else []
    for s in sessions:
        if not (str(s.get("EndUserId", "")).startswith("0PA") and str(s.get("RoutableId", "")).startswith("0Mw")):
            sys.exit(f"Not a MessagingSession row (needs EndUserId 0PA... and RoutableId 0Mw...): {s}")
    contact_ids = resolve_contacts(args.org) if args.org else {}

    eval_dir = os.path.join(HERE, "evals")
    mods = sorted(f for f in os.listdir(eval_dir) if f.startswith("e") and f.endswith(".py"))
    errors, loaded = [], []
    for f in mods:
        slug = f[1:-3]  # NN_slug
        spec = importlib.util.spec_from_file_location(slug, os.path.join(eval_dir, f))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        check(slug, mod.SINGLE, "single", errors)
        check(slug, mod.CONV, "conv", errors)
        loaded.append((int(f[1:3]), slug, mod))
    if errors:
        print("ERRORS:")
        print("\n".join(errors))
        sys.exit(1)

    for d in (OUT_CSV, OUT_TURN, OUT_CONV, OUT_XML, OUT_API):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)

    manifest, case_writes = [], 0
    for file_no, slug, mod in loaded:
        write_csvs(slug, mod, file_no, contact_ids, sessions)
        write_turn_yaml(slug, mod, file_no, contact_ids, sessions)
        parts = write_conv(slug, mod, file_no, contact_ids, sessions)
        write_xml(slug, mod, file_no, contact_ids, sessions)
        writes = sum(CASE_ACTION in r["actions"] for r in mod.SINGLE + mod.CONV)
        case_writes += writes
        manifest.append({
            "number": file_no, "slug": slug, "title": mod.TITLE,
            "group": "core" if file_no <= 20 else "negative",
            "casesWritingCases": writes,
            "turnLevel": {"cases": len(mod.SINGLE), "csv": f"testing-center-csv/{slug}_single_turn.csv",
                          "spec": f"specs/turn-level/{slug}.yaml", "apiName": api_name(slug),
                          "metadata": f"force-app/main/default/aiEvaluationDefinitions/{api_name(slug)}.aiEvaluationDefinition-meta.xml"},
            "conversationLevel": {"cases": len(mod.CONV), "csv": f"testing-center-csv/{slug}_conversation.csv",
                                  "parts": parts},
        })
        print(f"{slug} | {short_title(mod)} | {len(mod.SINGLE)} + {len(mod.CONV)}")

    with open(os.path.join(ROOT, "suites.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"agentApiName": AGENT, "suites": manifest}, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    total = sum(m["turnLevel"]["cases"] + m["conversationLevel"]["cases"] for m in manifest)
    print(f"\n{len(manifest)} eval types, {total} test cases")
    print(f"{case_writes} test cases expect {CASE_ACTION} (each writes a real Case)")
    print("ContactId: " + (f"filled from {args.org}" if args.org else "blank (portable build; use --org to fill)"))
    print("messaging ids: " + (f"filled from {len(sessions)} sessions" if sessions else "blank"))


if __name__ == "__main__":
    main()
