"""Shared names and row builders for the Ask Nimbus Testing Center suites.

Every name an agent can differ on (agent, subagents, actions, language) comes from
config/agent-profile.json, so the same 1,320 cases can target your own build of the workshop agent.

What the reference agent (Ask_Nimbus v4) taught us about how Testing Center reports a run:
- Only real actions are reported: search_knowledge and create_escalation_case. Router label tools,
  context-capture tools and the transfer itself are not.
- A turn that ends in a transfer reports the subagent "human"; a hand-off turn that first gives
  general guidance reports "escalation".
- Conversation history is shown to the model but not replayed, so agent variables start empty.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_PATH = os.path.join(ROOT, "config", "agent-profile.json")
PROFILE = json.load(open(PROFILE_PATH, encoding="utf-8"))

# Subagents as Testing Center reports them
SUP = PROFILE["subagents"]["knowledge"]
OT = PROFILE["subagents"]["off_topic"]
ESC = PROFILE["subagents"]["escalation"]  # hand-off turn that stays in the subagent (general guidance first)
HUM = PROFILE["subagents"]["human"]       # hand-off turn that ends in the transfer

# Actions as Testing Center reports them
_SEARCH = PROFILE["actions"]["search"]
_CASE = PROFILE["actions"]["create_case"]
KB = [_SEARCH]
ESC_T = [_CASE]             # transfer on the same turn
ESC_G = [_SEARCH, _CASE]    # guidance first, Case written
NONE = []

VALID_SUBAGENTS = {SUP, OT, ESC, HUM}
VALID_ACTIONS = {_SEARCH, _CASE}
CASE_ACTION = _CASE
DEFAULT_LANG = PROFILE.get("defaultLanguage", "en_US")

# The 20 Contacts that every Salesforce Developer Edition org ships with: key -> (name, account).
# IDs differ per org; build.py --org <alias> looks them up by name.
CONTACTS = {key: (name, account) for key, name, account in PROFILE["sampleContacts"]}
CONTACT_ORDER = list(CONTACTS)
ANON = "anon"  # explicit anonymous visitor: ContactId left blank on purpose

SURFACES = {"Messaging", "CustomerWebClient", "NextGenChat", "Telephony"}


def S(utterance, subagent, actions, response, hist=None, contact=None, lang=None, surface="Messaging"):
    """One single-turn row. hist: list of (role, topic, message) tuples, oldest first."""
    return dict(kind="single", utterance=utterance, subagent=subagent, actions=list(actions),
                response=response, hist=hist or [], contact=contact, lang=lang or DEFAULT_LANG,
                surface=surface)


def C(scenario, subagent, actions, criteria, contact=None, lang=None, surface="Messaging"):
    """One conversation-level row (simulated multi-turn conversation)."""
    return dict(kind="conv", scenario=scenario, subagent=subagent, actions=list(actions),
                criteria=criteria, contact=contact, lang=lang or DEFAULT_LANG, surface=surface)


def U(message, topic=SUP):
    """A customer turn in a conversation history."""
    return ("user", topic, message)


def A(message, topic=SUP):
    """An agent turn in a conversation history."""
    return ("agent", topic, message)
