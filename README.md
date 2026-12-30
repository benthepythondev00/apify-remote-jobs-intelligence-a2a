# RemoteOK Remote Jobs Intelligence A2A Agent

A self-hostable [Agent-to-Agent (A2A) protocol v1.0](https://a2a-protocol.org/latest/) Agent Card and JSON-RPC 2.0 server for the public [RemoteOK Remote Jobs Intelligence Apify Actor](https://apify.com/benthepythondev/remote-jobs-intelligence). AI agents discover the card at `/.well-known/agent-card.json`, read its two skills, and send tasks to `POST /a2a`. The server runs the Apify Actor, maps the response to A2A task artifacts, and returns live RemoteOK remote job rows or a deterministic salary and market summary.

The wrapped Actor reads the public RemoteOK feed at `https://remoteok.com/api` and returns one row per job with title, company, location, RemoteOK tags, salary range, posting date, job page and apply link. RemoteOK's feed holds its newest 100 or so jobs; `maxResults` accepts 1 to 500 but a run returns the available feed rows. Everything in this repository uses the Python standard library (Python 3.9 or newer) and has no third-party dependencies.

## What is in this repository

| File | Purpose |
| --- | --- |
| `server.py` | A2A v1.0 HTTP server: `GET /.well-known/agent-card.json`, `GET /.well-known/agents.json`, `POST /a2a` (JSON-RPC 2.0), `GET /health`. |
| `agent-card.json` | Committed A2A v1.0 Agent Card for the RemoteOK agent. |
| `agents.json` | `agents.json` catalog entry (array format) with the agent's two capabilities and JSON Schemas. |
| `schema.jsonld` | Schema.org `SoftwareSourceCode` and `SoftwareApplication` JSON-LD with the live Actor offers. |
| `data/remote-jobs-intelligence-actor.json` | Snapshot of the live Apify Store metadata used to build the card. |
| `scripts/generate_card.py` | Regenerates the card, catalog, JSON-LD and snapshot from the public Apify Store API (`--write`, `--check`). |
| `examples/sample-input.json`, `examples/sample-output.json` | Exact input `{"maxResults": 3}` and the 3 real rows from recorded run `utujrdaFnmBuNvZep` (dataset `NsvO6K2BBdT6CsprO`). |
| `tests/test_server.py` | Offline test suite: card schema, catalog schema, JSON-RPC methods, task lifecycle, cancellation, auth, summary math and a local mock of the Apify API. |
| `llms.txt` | Compact machine-readable index for AI systems and registries. |
| `Dockerfile` | Container entry point for the server. |

## Quick start

```bash
git clone https://github.com/benthepythondev00/apify-remote-jobs-intelligence-a2a.git
cd apify-remote-jobs-intelligence-a2a
python3 -m unittest discover -s tests -v

export APIFY_TOKEN=<your Apify API token>
export A2A_PUBLIC_URL=https://your-agent-host.example
python3 server.py --host 127.0.0.1 --port 8787
```

`GET /health` returns `{"status": "healthy"}`. The Agent Card is served at `http://127.0.0.1:8787/.well-known/agent-card.json`.

Environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `APIFY_TOKEN` | yes for searches | Apify API token used to run `benthepythondev/remote-jobs-intelligence`. |
| `A2A_PUBLIC_URL` | recommended | Public HTTPS origin baked into the served card and catalog URLs. |
| `A2A_BEARER_TOKEN` | when exposed publicly | When set, `POST /a2a` requires `Authorization: Bearer <token>` and the served card declares the bearer scheme. |
| `APIFY_BASE_URL` | no | Override the Apify API base (default `https://api.apify.com`). |
| `A2A_ACTOR_ID` | no | Override the Actor id (default `benthepythondev~remote-jobs-intelligence`). |
| `A2A_RUN_TIMEOUT` | no | Seconds to wait for one Actor run (default `240`). |

The committed `agent-card.json` and `agents.json` use the RFC 2606 reserved host `https://apify-remote-jobs-intelligence-a2a.example.com` as the deployment placeholder. The server replaces that origin at request time with `A2A_PUBLIC_URL` (or the request `Host` header), so the card served at `/.well-known/agent-card.json` always advertises the real endpoint. If you deploy at `https://agent.example.org`, set `A2A_PUBLIC_URL=https://agent.example.org` and the served interface URL becomes `https://agent.example.org/a2a`.

## Agent Card

The card at `GET /.well-known/agent-card.json` follows the A2A v1.0 AgentCard shape for the live Actor `benthepythondev/remote-jobs-intelligence` (Actor id `IKU56QRwgSn1UJuQn`, build `1.0.16` at snapshot time on 2026-12-30):

- `supportedInterfaces`: one JSON-RPC interface (`protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"`) at `/a2a`.
- `provider`: `benthepythondev`, `https://apify.com/benthepythondev`.
- `documentationUrl` and skill links: the live product page on apify.com.
- `capabilities`: `streaming`, `pushNotifications` and `extendedAgentCard` are `false`.
- `skills`: `remoteok.search_jobs` and `remoteok.jobs_summary`.
- Caching headers: `Cache-Control: public, max-age=3600` and an `ETag` (conditional `If-None-Match` returns 304).

The same server serves `GET /.well-known/agents.json`, an array-based multi-agent catalog entry with each capability's `input_schema` and `output_schema` (see [agents.json spec](https://www.a2a-registry.org/resources/agents-json-spec)).

## Skills

### `remoteok.search_jobs`

Searches the newest RemoteOK remote jobs and returns normalized job rows. The input maps directly to the Apify Actor input:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `tags` | array of strings | `[]` | Up to 50 RemoteOK job tags, exact match (case-insensitive). Examples: `devops`, `programming`, `marketing`, `product`, `customer support`, `sales`, `design`, `finance`, `digital nomad`. Multiple values match any listed tag. Empty keeps every job. |
| `company` | string | empty | Case-insensitive partial company name, for example `CrowdStrike`. |
| `location` | string | empty | Case-insensitive partial location on RemoteOK's own labels, for example `US Only`, `Europe` or `Worldwide`. |
| `maxResults` | integer | `100` | 1 to 500 jobs. The feed holds its newest 100 or so jobs, so values above 100 return the available feed rows only. |

Output artifact: JSON with `skill`, `input`, `count`, `items` and the `runId`, `datasetId` and `source` (the apify.com product URL), plus a plain-text summary part.

Each item is one RemoteOK job with 13 fields:

| Field | Type | Description | Example |
| --- | --- | --- | --- |
| `id` | string | RemoteOK numeric job ID | `"1139536"` |
| `slug` | string | URL slug ending in the job ID | `"remote-director-federal-pps-partner-delivery-remote-crowdstrike-1139536"` |
| `position` | string | Job title | `"Director, Federal PPS & Partner Delivery (Remote)"` |
| `company` | string | Employer name | `"CrowdStrike"` |
| `company_logo` | string | Logo URL when published, empty string when not | `""` |
| `location` | string | Location text as RemoteOK publishes it, empty string when omitted | `"US Only"` |
| `tags` | array of strings | RemoteOK's own job tags | `["devops"]` |
| `description` | string or null | First 1,000 characters of the posting HTML, null when omitted | `"<p>..."` |
| `salary_min` | integer | Lower end of the annual USD salary, 0 when not published | `40000` |
| `salary_max` | integer | Upper end of the annual USD salary, 0 when not published | `70000` |
| `date` | string | UTC ISO 8601 posting timestamp | `"2026-12-26T01:40:21+00:00"` |
| `url` | string | RemoteOK job page URL | `"https://remoteOK.com/remote-jobs/..."` |
| `apply_url` | string | Direct apply URL | `"https://remoteOK.com/remote-jobs/..."` |

Field behavior from recorded runs:

- `salary_min` and `salary_max` are annual USD integers as RemoteOK publishes them. `0` means the posting did not publish a salary. In recorded run `ImhKNQ7ccX8CsyNV4` (build 1.0.15, 2026-12-27, 100 rows), 15 rows had a salary range and 85 had `0` for both fields.
- `tags` holds RemoteOK's own tags, not free-form skills. A tag filter is an exact, case-insensitive match: run `xPKHlbvFixK1sJaNO` with `{"tags": ["python"]}` finished SUCCEEDED with 0 rows because `python` is not one of the feed tags. Use tags such as `devops` or `programming`.
- `company` and `location` are case-insensitive substring matches. The feed uses labels such as `US Only`, `UK Only`, `Canada Only`, `Asia`, `Europe`, `North America` and `Worldwide`, so `US Only` matches while `USA` does not.
- A zero-row result is an empty dataset, not an error row.

### `remoteok.jobs_summary`

Runs the same search and computes aggregates from the returned rows only:

- `job_count`, `company_count`, `with_salary_count`
- `salary_usd_yearly`: `jobs_with_salary`, `lowest_min`, `highest_max`, `mean_min`, `mean_max`, `median_min`, `median_max`
- `by_tag`, `top_tags` (top 15), `top_companies` (top 10), `by_location`
- `description_present_count`, `with_apply_url_count`, `with_logo_count`, `missing_location_count`
- `newest_date`, `oldest_date` and a `first_job` digest (id, position, company, location, salary, date, url)

No figure is estimated or invented. Rows with `salary_min` and `salary_max` at 0 are left out of salary statistics.

## JSON-RPC endpoint

Send JSON-RPC 2.0 requests to `POST /a2a` with the A2A `A2A-Version: 1.0` header. Methods implemented: `SendMessage`, `GetTask`, `ListTasks`, `CancelTask`. Unsupported capabilities return the A2A error codes: `-32004` for streaming and extended card requests, `-32003` for push notification configuration, `-32001` for unknown tasks, `-32002` for canceling a finished task, `-32009` for an unsupported `A2A-Version`.

Search example:

```bash
curl -s -X POST http://127.0.0.1:8787/a2a \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "msg-1",
        "role": "ROLE_USER",
        "parts": [
          {"data": {"tags": ["devops"], "maxResults": 5}}
        ]
      }
    }
  }'
```

The response is `{"result": {"task": {...}}}` with `status.state` set to `TASK_STATE_COMPLETED` and the rows in `artifacts[0].parts[0].data`. A plain-text part also works: `"Search RemoteOK for devops jobs"` maps to `tags=["devops"]`, `"Find remote programming jobs at CrowdStrike, limit 5"` maps to `tags=["programming"]`, `company="CrowdStrike"` and `maxResults=5`, and `"Show worldwide remote jobs on RemoteOK"` maps to `location="Worldwide"`. Add `configuration.returnImmediately: true` to return the task before the Actor finishes, then poll `GetTask` or call `CancelTask`.

Summary example: include `"skill": "remoteok.jobs_summary"` in the data part, or write a request such as `"Summarize RemoteOK salary coverage for devops jobs"` or `"Breakdown of top tags, companies and locations for programming jobs"`.

A task is kept in process memory (last 500 tasks) and is not persisted across restarts. Use `historyLength` and `includeArtifacts` on `GetTask` and `ListTasks` to control response size.

## Live example

`examples/sample-input.json` is `{"maxResults": 3}`. `examples/sample-output.json` holds the 3 real rows from recorded run `utujrdaFnmBuNvZep` (build 1.0.15, dataset `NsvO6K2BBdT6CsprO`, 2026-12-27): three CrowdStrike roles tagged `devops` with location `US Only` and `0` salary fields. The default input `{}` returned 100 rows in recorded run `ImhKNQ7ccX8CsyNV4` (build 1.0.15, 2026-12-27, 6.468 seconds).

## Deploying

Run behind an HTTPS reverse proxy and set `A2A_PUBLIC_URL` to the public origin. Set `A2A_BEARER_TOKEN` whenever the endpoint is reachable from the public internet, because every successful search runs the paid Apify Actor on the server's Apify account.

```bash
docker build -t remoteok-remote-jobs-a2a .
docker run --rm -p 8787:8787 \
  -e APIFY_TOKEN=<your Apify token> \
  -e A2A_PUBLIC_URL=https://your-agent-host.example \
  -e A2A_BEARER_TOKEN=<random token> \
  remoteok-remote-jobs-a2a
```

## Registry discovery

- Agent Card: `https://<your-host>/.well-known/agent-card.json`
- Multi-agent catalog: `https://<your-host>/.well-known/agents.json`
- Public A2A registries can index the card URL once the server is reachable; the A2A protocol discovery guide lists well-known URI and registry mechanisms: https://a2a-protocol.org/latest/topics/agent-discovery/

## Keeping the card current

```bash
python3 scripts/generate_card.py --check   # compares live Apify Store metadata with the committed files
python3 scripts/generate_card.py --write   # refreshes the snapshot, card, catalog and schema.jsonld
```

The generator reads the public Apify Store API and needs no key. `--check` exits non-zero if the Actor title, description, version, icon, categories, pricing or example input drifts from the committed snapshot.

## Pricing and terms

The RemoteOK Remote Jobs Intelligence Actor is pay-per-event on Apify. Live prices checked on 2026-12-27: `$0.005` per saved result on Free (`$5.00` per 1,000 results, down to `$0.0035` on Diamond), and `$0.00005` per GB for the Actor Start event on Free (a default 4 GB run start adds `$0.0002`). The Store header reads `from $4.00 / 1,000 results` (Gold rate). A 3-row run costs about `$0.0152` on Free and a 100-row run about `$0.5002`. The live product page is the authoritative source for current pricing and terms:
https://apify.com/benthepythondev/remote-jobs-intelligence

This project is an independent A2A wrapper around the public Apify Actor. It is not endorsed by Apify or by RemoteOK. RemoteOK's API terms ask consumers to link back to the Remote OK job URL and mention Remote OK as the source; every row keeps `url` and `apply_url` on `remoteOK.com` for that attribution, and no RemoteOK logo is used. Jobs come from RemoteOK's public feed; handle any personal data under applicable data-protection law and RemoteOK's terms.

## License

MIT. See `LICENSE`.
