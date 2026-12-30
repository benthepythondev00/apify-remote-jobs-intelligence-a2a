#!/usr/bin/env python3
"""Generate the A2A v1.0 Agent Card, agents.json catalog, Schema.org JSON-LD and Actor snapshot
for the RemoteOK Remote Jobs Intelligence Actor.

Reads the public Apify Store API (no key required):
    GET https://api.apify.com/v2/acts/benthepythondev~remote-jobs-intelligence

Usage:
    python3 scripts/generate_card.py --write
    python3 scripts/generate_card.py --check

--write regenerates data/remote-jobs-intelligence-actor.json, agent-card.json, agents.json
and schema.jsonld from the live Store metadata.
--check compares live Store metadata with the committed files and exits non-zero on drift.
Use --base-url (or A2A_PUBLIC_URL) to change the deployment origin baked into the files.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "data" / "remote-jobs-intelligence-actor.json"
CARD_PATH = ROOT / "agent-card.json"
AGENTS_PATH = ROOT / "agents.json"
SCHEMA_PATH = ROOT / "schema.jsonld"

ACTOR_OWNER = "benthepythondev"
ACTOR_NAME = "remote-jobs-intelligence"
ACTOR_API_URL = f"https://api.apify.com/v2/acts/{ACTOR_OWNER}~{ACTOR_NAME}"
ACTOR_PRODUCT_URL = f"https://apify.com/{ACTOR_OWNER}/{ACTOR_NAME}"
PROVIDER_ORG = "benthepythondev"
PROVIDER_URL = f"https://apify.com/{ACTOR_OWNER}"
REPO_URL = "https://github.com/benthepythondev00/apify-remote-jobs-intelligence-a2a"
DEFAULT_BASE_URL = "https://apify-remote-jobs-intelligence-a2a.example.com"
A2A_PATH = "/a2a"
CARD_VERSION = "1.0.0"
SCHEMA_DATE = "2026-12-30"

MIN_RESULTS = 1
MAX_RESULTS = 500
DEFAULT_MAX_RESULTS = 100
MAX_TAGS = 50
MAX_TAG_LENGTH = 100
MAX_TEXT_LENGTH = 200

SKILL_SEARCH_ID = "remoteok.search_jobs"
SKILL_SUMMARY_ID = "remoteok.jobs_summary"
CAPABILITY_SEARCH = "search_jobs"
CAPABILITY_SUMMARY = "jobs_summary"

ROW_FIELDS = (
    "id, slug, position, company, company_logo, location, tags, description, "
    "salary_min, salary_max, date, url and apply_url"
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_json(url: str) -> dict:
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "remote-jobs-intelligence-a2a-generator/1.0",
            "X-IE-Probe": "1",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_actor() -> dict:
    payload = _fetch_json(ACTOR_API_URL)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("name") != ACTOR_NAME:
        raise RuntimeError(f"unexpected Apify Store response for {ACTOR_API_URL}")
    return data


def _current_pricing(actor: dict) -> dict:
    infos = actor.get("pricingInfos") or []
    if not infos:
        return {"model": "UNKNOWN", "effective_at": None, "events": []}
    current = sorted(
        infos, key=lambda item: item.get("startedAt") or item.get("createdAt") or ""
    )[-1]
    events = []
    for key, event in (current.get("pricingPerEvent") or {}).get("actorChargeEvents", {}).items():
        tiered = event.get("eventTieredPricingUsd") or {}
        free_tier = tiered.get("FREE") or {}
        price = free_tier.get("tieredEventPriceUsd")
        if price is None:
            price = event.get("eventPriceUsd")
        events.append(
            {
                "key": key,
                "title": event.get("eventTitle") or key,
                "description": event.get("eventDescription") or "",
                "price_usd_free": price,
                "primary": bool(event.get("isPrimaryEvent")),
                "one_time": bool(event.get("isOneTimeEvent")),
            }
        )
    events.sort(key=lambda e: (not e["one_time"], e["key"]))
    return {
        "model": current.get("pricingModel") or "UNKNOWN",
        "effective_at": current.get("startedAt"),
        "events": events,
    }


def _latest_version(actor: dict) -> str:
    latest = (actor.get("taggedBuilds") or {}).get("latest") or {}
    build = str(latest.get("buildNumber") or "").strip()
    if build and build.count(".") == 2:
        return build
    return CARD_VERSION


def _example_input(actor: dict) -> dict:
    raw = (actor.get("exampleRunInput") or {}).get("body") or "{}"
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}
    return parsed if isinstance(parsed, dict) else {}


def snapshot_from_actor(actor: dict) -> dict:
    stats = actor.get("stats") or {}
    return {
        "actor": f"{ACTOR_OWNER}/{ACTOR_NAME}",
        "actor_id": actor.get("id"),
        "name": actor.get("name"),
        "title": actor.get("title"),
        "username": actor.get("username"),
        "description": actor.get("description"),
        "categories": actor.get("categories") or [],
        "picture_url": actor.get("pictureUrl") or "",
        "store_url": ACTOR_PRODUCT_URL,
        "markdown_url": ACTOR_PRODUCT_URL + ".md",
        "version": _latest_version(actor),
        "pricing": _current_pricing(actor),
        "example_input": _example_input(actor),
        "stats": {
            "total_runs": stats.get("totalRuns"),
            "total_users": stats.get("totalUsers"),
            "users_30d": stats.get("totalUsers30Days"),
        },
        "generated_at": _now(),
    }


def _input_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "tags": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": MAX_TAG_LENGTH},
                "maxItems": MAX_TAGS,
                "uniqueItems": True,
                "default": [],
                "description": (
                    "Filter by RemoteOK's own job tags, exact match (case-insensitive). "
                    "Examples: devops, programming, marketing, product, customer support, sales, "
                    "design, finance, digital nomad. Multiple values match jobs with any listed tag. "
                    "Empty keeps every job."
                ),
            },
            "company": {
                "type": "string",
                "maxLength": MAX_TEXT_LENGTH,
                "default": "",
                "description": (
                    "Filter by company name, case-insensitive partial match, for example CrowdStrike. "
                    "Empty keeps every company."
                ),
            },
            "location": {
                "type": "string",
                "maxLength": MAX_TEXT_LENGTH,
                "default": "",
                "description": (
                    "Filter by RemoteOK's location label, case-insensitive partial match, for example "
                    "US Only, Europe or Worldwide. Empty keeps every location."
                ),
            },
            "maxResults": {
                "type": "integer",
                "minimum": MIN_RESULTS,
                "maximum": MAX_RESULTS,
                "default": DEFAULT_MAX_RESULTS,
                "description": (
                    "Maximum jobs to return, 1 to 500, default 100. RemoteOK's feed holds its newest "
                    "100 or so jobs, so values above 100 return the available feed rows only."
                ),
            },
        },
        "required": [],
        "additionalProperties": False,
    }


def _search_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "description": (
                        f"One RemoteOK job row with fields {ROW_FIELDS}. salary_min and salary_max are "
                        "annual USD integers published by RemoteOK; 0 means no salary was published. "
                        "date is a UTC ISO 8601 timestamp. description keeps the first 1,000 characters "
                        "of the posting HTML. url and apply_url point to the remoteOK.com job page."
                    ),
                },
            },
            "runId": {"type": "string"},
            "datasetId": {"type": "string"},
            "source": {"type": "string"},
        },
    }


def _summary_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {"type": "array", "items": {"type": "object"}},
            "summary": {
                "type": "object",
                "properties": {
                    "job_count": {"type": "integer"},
                    "company_count": {"type": "integer"},
                    "with_salary_count": {"type": "integer"},
                    "salary_usd_yearly": {
                        "type": "object",
                        "properties": {
                            "jobs_with_salary": {"type": "integer"},
                            "lowest_min": {"type": ["number", "null"]},
                            "highest_max": {"type": ["number", "null"]},
                            "mean_min": {"type": ["number", "null"]},
                            "mean_max": {"type": ["number", "null"]},
                            "median_min": {"type": ["number", "null"]},
                            "median_max": {"type": ["number", "null"]},
                        },
                    },
                    "by_tag": {"type": "object"},
                    "top_tags": {"type": "object"},
                    "top_companies": {"type": "object"},
                    "by_location": {"type": "object"},
                    "description_present_count": {"type": "integer"},
                    "with_apply_url_count": {"type": "integer"},
                    "with_logo_count": {"type": "integer"},
                    "missing_location_count": {"type": "integer"},
                    "newest_date": {"type": ["string", "null"]},
                    "oldest_date": {"type": ["string", "null"]},
                    "first_job": {"type": ["object", "null"]},
                    "note": {"type": "string"},
                },
            },
        },
    }


def _skills() -> list[dict]:
    return [
        {
            "id": SKILL_SEARCH_ID,
            "name": "Search the newest RemoteOK remote jobs with salaries and apply links",
            "description": (
                "Run the RemoteOK Remote Jobs Intelligence Apify Actor and return one row per RemoteOK "
                "job with 13 fields: id, slug, position, company, company_logo, location, tags, "
                "description, salary_min, salary_max, date, url and apply_url. Maps directly to the "
                "Actor input schema: tags (up to 50 RemoteOK job tags, exact case-insensitive match), "
                "company (case-insensitive partial match), location (case-insensitive partial match "
                "on RemoteOK labels such as US Only, Europe or Worldwide) and maxResults (1 to 500, "
                "default 100; the feed holds its newest 100 or so jobs). salary_min and salary_max "
                "are annual USD figures published by RemoteOK, 0 when no salary is shown. No RemoteOK "
                "key is needed; running the Actor requires an Apify token on the server."
            ),
            "tags": [
                "remoteok",
                "remote-jobs",
                "job-board",
                "job-search",
                "hiring",
                "salaries",
                "salary",
                "apply-links",
                "apify",
            ],
            "examples": [
                "Search RemoteOK for devops jobs",
                "Find remote programming jobs at CrowdStrike, limit 5",
                "Show worldwide remote jobs on RemoteOK",
                '{"tags": ["devops"], "location": "US Only", "maxResults": 20}',
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
        {
            "id": SKILL_SUMMARY_ID,
            "name": "Summarize RemoteOK remote jobs by salary, tag, company and location",
            "description": (
                "Run the same RemoteOK Remote Jobs Intelligence request and return deterministic "
                "findings computed only from the returned rows: job count, distinct company count, "
                "rows with a published salary, annual USD salary statistics (jobs with salary, lowest "
                "min, highest max, mean min, mean max, median min, median max), counts by RemoteOK tag "
                "and location, top tags and top companies, description coverage, apply link and logo "
                "coverage, missing location count, newest and oldest posting date and a first-job "
                "digest. No figure is estimated or invented; rows with salary_min and salary_max at 0 "
                "are left out of salary statistics."
            ),
            "tags": [
                "remoteok",
                "remote-jobs-summary",
                "salary-statistics",
                "job-market",
                "hiring-trends",
                "companies",
                "locations",
                "analysis",
                "apify",
            ],
            "examples": [
                "Summarize RemoteOK salary coverage for devops jobs",
                "Breakdown of top tags, companies and locations for programming jobs on RemoteOK",
                '{"skill": "remoteok.jobs_summary", "tags": ["programming"], "maxResults": 100}',
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
    ]


def build_card(snapshot: dict, base_url: str) -> dict:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    card = {
        "name": snapshot["title"],
        "description": snapshot["description"],
        "supportedInterfaces": [
            {"url": clean + A2A_PATH, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
        ],
        "provider": {"organization": PROVIDER_ORG, "url": PROVIDER_URL},
        "version": snapshot["version"],
        "documentationUrl": snapshot["store_url"],
        "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
        "defaultInputModes": ["application/json", "text/plain"],
        "defaultOutputModes": ["application/json", "text/plain"],
        "skills": _skills(),
    }
    if snapshot.get("picture_url"):
        card["iconUrl"] = snapshot["picture_url"]
    return card


def build_agents(snapshot: dict, base_url: str) -> list[dict]:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    input_schema = _input_schema()
    return [
        {
            "name": snapshot["title"],
            "description": snapshot["description"],
            "url": clean + A2A_PATH,
            "version": snapshot["version"],
            "capabilities": [
                {
                    "name": CAPABILITY_SEARCH,
                    "description": (
                        "Search the newest RemoteOK remote jobs through the RemoteOK Remote Jobs "
                        "Intelligence Apify Actor and return rows with salary range, tags, location, "
                        "posting date, job page and apply link."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _search_output_schema(),
                },
                {
                    "name": CAPABILITY_SUMMARY,
                    "description": (
                        "Summarize returned RemoteOK job rows by salary coverage and USD statistics, "
                        "RemoteOK tags, companies, locations, description coverage, dates and missing "
                        "fields."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _summary_output_schema(),
                },
            ],
            "authentication": {"type": "none"},
            "logo_url": snapshot.get("picture_url", ""),
            "agent_card_url": clean + "/.well-known/agent-card.json",
            "documentation_url": snapshot["store_url"],
        }
    ]


def build_schema(snapshot: dict, base_url: str) -> dict:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    offers = []
    for event in snapshot.get("pricing", {}).get("events", []):
        price = event.get("price_usd_free")
        if price is None:
            continue
        price_text = f"{price:.8f}".rstrip("0").rstrip(".")
        offers.append(
            {
                "@type": "Offer",
                "name": f"{event['title']} event (Apify Free tier)",
                "price": price_text,
                "priceCurrency": "USD",
                "description": event.get("description") or event["title"],
                "url": snapshot["store_url"],
            }
        )
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareSourceCode",
                "name": "RemoteOK Remote Jobs Intelligence A2A Server",
                "description": (
                    "Self-hostable A2A v1.0 Agent Card and JSON-RPC 2.0 server for the RemoteOK Remote "
                    "Jobs Intelligence Apify Actor. Exposes skills remoteok.search_jobs and "
                    "remoteok.jobs_summary over the newest RemoteOK remote jobs with salaries, tags, "
                    "locations, posting dates, job pages and apply links."
                ),
                "codeRepository": REPO_URL,
                "license": "https://opensource.org/licenses/MIT",
                "programmingLanguage": "Python",
                "runtimePlatform": "Python 3.9+",
                "datePublished": SCHEMA_DATE,
                "dateModified": SCHEMA_DATE,
                "author": {"@type": "Organization", "name": PROVIDER_ORG, "url": PROVIDER_URL},
                "about": {
                    "@type": "SoftwareApplication",
                    "name": snapshot["title"],
                    "description": snapshot["description"],
                    "applicationCategory": "BusinessApplication",
                    "operatingSystem": "Cloud",
                    "url": snapshot["store_url"],
                    "offers": offers,
                },
            },
            {
                "@type": "SoftwareApplication",
                "name": "RemoteOK Remote Jobs Intelligence A2A Server",
                "description": (
                    "A2A v1.0 agent endpoint serving /.well-known/agent-card.json and JSON-RPC 2.0 "
                    "at /a2a, running the RemoteOK Remote Jobs Intelligence Apify Actor and returning "
                    "remote job rows with salary ranges, tags, locations, apply links and "
                    "deterministic summaries."
                ),
                "applicationCategory": "BusinessApplication",
                "operatingSystem": "Any",
                "softwareVersion": snapshot["version"],
                "url": clean + A2A_PATH,
                "downloadUrl": REPO_URL,
                "isAccessibleForFree": True,
                "offers": offers,
                "provider": {"@type": "Organization", "name": PROVIDER_ORG, "url": PROVIDER_URL},
            },
        ],
    }


def _dump(path: pathlib.Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _stable_snapshot(snapshot: dict) -> dict:
    data = copy.deepcopy(snapshot)
    data.pop("generated_at", None)
    data.pop("stats", None)
    return data


def _committed_base_url() -> str:
    if CARD_PATH.is_file():
        try:
            card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
            url = (card.get("supportedInterfaces") or [{}])[0].get("url") or ""
            if url.endswith(A2A_PATH):
                return url[: -len(A2A_PATH)]
        except ValueError:
            pass
    return os.environ.get("A2A_PUBLIC_URL") or DEFAULT_BASE_URL


def write_all(base_url: str | None = None) -> dict:
    base = (base_url or os.environ.get("A2A_PUBLIC_URL") or _committed_base_url()).rstrip("/")
    snapshot = snapshot_from_actor(fetch_actor())
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _dump(SNAPSHOT_PATH, snapshot)
    _dump(CARD_PATH, build_card(snapshot, base))
    _dump(AGENTS_PATH, build_agents(snapshot, base))
    _dump(SCHEMA_PATH, build_schema(snapshot, base))
    return snapshot


def check(base_url: str | None = None) -> tuple[bool, str]:
    base = (base_url or _committed_base_url()).rstrip("/")
    live = snapshot_from_actor(fetch_actor())
    committed = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    agents = json.loads(AGENTS_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    problems = []
    stable_live = _stable_snapshot(live)
    stable_committed = _stable_snapshot(committed)
    if stable_live != stable_committed:
        for key in sorted(set(stable_live) | set(stable_committed)):
            if stable_live.get(key) != stable_committed.get(key):
                problems.append(f"snapshot field drift: {key}")
    if card != build_card(live, base):
        problems.append("agent-card.json does not match live Store metadata")
    if agents != build_agents(live, base):
        problems.append("agents.json does not match live Store metadata")
    if schema != build_schema(live, base):
        problems.append("schema.jsonld does not match live Store metadata")
    if problems:
        return False, "FAILED: " + "; ".join(problems)
    return True, (
        f"ok: {live['title']} v{live['version']} matches the committed snapshot, "
        f"agent-card.json, agents.json and schema.jsonld (base {base})"
    )


def validate_card(card: dict) -> list[str]:
    errors = []
    for field in ("name", "description", "version"):
        if not isinstance(card.get(field), str) or not card[field].strip():
            errors.append(f"missing required field: {field}")
    interfaces = card.get("supportedInterfaces")
    if not isinstance(interfaces, list) or not interfaces:
        errors.append("supportedInterfaces must be a non-empty array")
    else:
        first = interfaces[0]
        if not isinstance(first, dict):
            errors.append("supportedInterfaces[0] must be an object")
        else:
            if not str(first.get("url", "")).startswith("https://"):
                errors.append("supportedInterfaces[0].url must be an https URL")
            if first.get("protocolBinding") != "JSONRPC":
                errors.append("supportedInterfaces[0].protocolBinding must be JSONRPC")
            if first.get("protocolVersion") != "1.0":
                errors.append("supportedInterfaces[0].protocolVersion must be 1.0")
    provider = card.get("provider")
    if not isinstance(provider, dict) or not provider.get("organization") or not provider.get("url"):
        errors.append("provider.organization and provider.url are required")
    caps = card.get("capabilities")
    if not isinstance(caps, dict) or not all(
        isinstance(caps.get(k), bool) for k in ("streaming", "pushNotifications", "extendedAgentCard")
    ):
        errors.append("capabilities must declare streaming, pushNotifications and extendedAgentCard booleans")
    for mode_field in ("defaultInputModes", "defaultOutputModes"):
        modes = card.get(mode_field)
        if not isinstance(modes, list) or not modes:
            errors.append(f"{mode_field} must be a non-empty array")
    skills = card.get("skills")
    if not isinstance(skills, list) or not skills:
        errors.append("skills must be a non-empty array")
    else:
        for idx, skill in enumerate(skills):
            if not isinstance(skill, dict):
                errors.append(f"skills[{idx}] must be an object")
                continue
            for key in ("id", "name", "description", "tags"):
                if not skill.get(key):
                    errors.append(f"skills[{idx}].{key} is required")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate A2A discovery files for RemoteOK Remote Jobs Intelligence"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate the committed files from the live Store API")
    mode.add_argument("--check", action="store_true", help="verify the committed files match the live Store API")
    parser.add_argument(
        "--base-url", default=None, help="public deployment origin (default from agent-card.json or A2A_PUBLIC_URL)"
    )
    args = parser.parse_args(argv)

    if args.check:
        ok, message = check(args.base_url)
        print(message)
        return 0 if ok else 1

    snapshot = write_all(args.base_url)
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    errors = validate_card(card)
    if errors:
        print("generated card failed validation: " + "; ".join(errors))
        return 1
    print(
        f"wrote agent-card.json, agents.json, schema.jsonld and data/remote-jobs-intelligence-actor.json "
        f"for {snapshot['title']} (v{snapshot['version']}, {len(card['skills'])} skills)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
