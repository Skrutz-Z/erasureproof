# API

The live, interactive reference is at `/api/docs`, and the OpenAPI document at `/api/openapi.json`. There is no authentication, so keep the server on localhost.

A request moves through these stages: `created`, `baseline_done` (optional), `planned`, `executing`, `executed`, `verified`, `certified`. A call that does not fit the current stage returns `409` with the reason.

## System

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status, version and which assistant is answering |
| `GET` | `/api/connectors` | Connector manifests, with each store's operations described as tools |
| `POST` | `/api/demo/reset` | Reload the synthetic data and clear all requests. Evaluations are kept |
| `GET` | `/api/jobs/{job_id}` | Progress and outcome of a background job |

## Data

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/users` | The synthetic people |
| `GET` | `/api/facts` | The synthetic facts, with their questions |
| `GET` | `/api/lineage/{user_id}/{fact_id}` | Every known copy of a fact, how each was made, and its current state |
| `POST` | `/api/assistant/ask` | Ask the fictional Northstar assistant a question, as that person |

## Requests

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/requests` | All requests, newest first |
| `POST` | `/api/requests` | Open an erasure request and record what the probes can recover beforehand |
| `GET` | `/api/requests/{request_id}` | Everything about a request: steps, job, probe runs, review queue and headline figures |
| `GET` | `/api/requests/{request_id}/events` | The event trace |
| `POST` | `/api/requests/{request_id}/baseline` | Delete only the original message and file, then probe |
| `POST` | `/api/requests/{request_id}/plan` | Find every copy and choose an action for each |
| `POST` | `/api/requests/{request_id}/execute` | Run the plan in the background. Safe to call again after it finishes |
| `POST` | `/api/requests/{request_id}/verify` | Repeat every probe and the utility checks |
| `POST` | `/api/requests/{request_id}/remediate` | Delete copies the probes exposed, after a person has approved each one |

## Certificates

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/requests/{request_id}/certificate` | Issue a signed certificate and wipe quoted evidence |
| `GET` | `/api/certificates/{certificate_id}` | The certificate as JSON |
| `GET` | `/api/certificates/{certificate_id}/report.html` | A printable version |
| `POST` | `/api/certificates/verify` | Check the hash, signature and issuer of a certificate sent as the body |

## Evaluation

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/evaluation/run` | Start the benchmark, or return the one already running |
| `GET` | `/api/evaluation/latest` | The latest benchmark, or the job producing it if none has finished yet |

## Example

```sh
base=http://127.0.0.1:8000/api
id=$(curl -s $base/requests -H 'Content-Type: application/json' \
  -d '{"user_id":"maya","fact_ids":["maya-cardiology"],"faults":"none"}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["request_id"])')
curl -s -X POST $base/requests/$id/baseline > before.json
curl -s -X POST $base/requests/$id/plan > plan.json
curl -s -X POST $base/requests/$id/execute -H 'Content-Type: application/json' -d '{}' > run.json
sleep 8   # or poll $base/requests/$id until stage is "executed"
curl -s -X POST $base/requests/$id/verify > after.json
curl -s -X POST $base/requests/$id/certificate > certified.json
```

`faults` can be `none`, `transient` (two stores fail once, then recover) or `outage` (analytics fails until you retry with `{"only_unfinished": true}`).

## Errors

| Status | Meaning |
|---|---|
| `404` | Unknown person, fact, request, job or certificate |
| `409` | The workflow is not at the right stage. `detail` says what to do first |
| `422` | The body does not match the schema |
