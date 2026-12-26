# ErasureProof

**Companies can say an AI agent forgot you. ErasureProof tests whether that is true.**

![Overview: 33 copies of two facts, 29 still recoverable after deleting the source, none after ErasureProof](docs/screenshots/desktop-overview.png)

Tell an AI assistant about a medical appointment and it writes that down in a dozen places: a
memory, a profile field, a summary, a document chunk, several embeddings, a graph, a cache, logs,
an analytics export, an eval dataset and two kinds of backup. Delete the message, and in this
benchmark the assistant can still tell you about the appointment every time.

ErasureProof finds those copies, deals with each one in the way its store requires, attacks the
system to see what still comes back, and issues a signed certificate of what it saw.

**What it contributes:** lineage-aware deletion combined with adversarial verification, across agent
memory and RAG derivatives. Data lineage, privacy tooling and memorisation testing all exist
already. This project joins them into one loop for agents. It does not guarantee legal compliance.

Everything runs locally on synthetic data. Northstar, the consumer app it protects, is invented, and
so is everyone in it.

## Results

Five ways of deleting, each tried on 30 facts from a clean start: 150 trials, 12 probes each.

| Approach | Copies dealt with | Residual leakage | Other facts still work | Wrongly changed | Legal holds broken |
|---|---:|---:|---:|---:|---:|
| Delete the source | 11.6% | 100% | 100% | 0 | 0 |
| Keyword search and delete | 62.5% | 30.7% | 100% | 48 | 2 |
| Purge the account | 94.2% | 8.5% | 69.0% | 4,030 | 3 |
| Lineage only | 98.5% | 1.7% | 100% | 0 | 0 |
| **ErasureProof** | **99.6%** | **0%** (95% interval up to 1.1%) | **100%** | **0** | **0** |

ErasureProof missed 2 of 517 copies. Both are planted support notes with no lineage and wording too
vague to match, and they are reported rather than hidden. The
[evaluation report](docs/EVALUATION_REPORT.md) has the full breakdown and is written by the code.

These numbers describe a simulation. They show that the method works and where it breaks, and they do
not predict leakage in a production system.

## Run it

You need Python 3.11+ and Node.js 20+. No API key and no paid service.

**Windows:** double-click `start.cmd`.

**macOS and Linux:** `./start.sh`

**Docker:** `docker compose up --build`

Then open <http://127.0.0.1:8000>. API docs are at <http://127.0.0.1:8000/api/docs>. The first start
seeds the data and runs the benchmark, which takes a few seconds.

<details>
<summary>Step by step, and development mode</summary>

```sh
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e "./backend[dev]"
cd frontend && npm ci && npm run build && cd ..
erasureproof serve                # API and dashboard on port 8000
```

For live reload, keep `erasureproof serve` running and start `npm run dev` in `frontend/`, then open
port 5173.

| Command | What it does |
|---|---|
| `erasureproof evaluate` | Runs the benchmark and rewrites `docs/EVALUATION_REPORT.md` |
| `erasureproof seed` | Reloads the synthetic data |
| `python scripts/record_demo.py` | Packs a recorded run into one HTML file that needs no server |

</details>

To have Claude write the assistant's answers, install `./backend[claude]`, then set
`ERASUREPROOF_ASSISTANT=claude` and `ANTHROPIC_API_KEY`. The benchmark always uses the mock, so its
results stay reproducible. See [.env.example](.env.example).

## Two-minute demo

1. **Overview.** Press *Start the guided demo*. A bar at the bottom walks you through.
2. **Lineage.** One sentence, 19 records, 12 stores.
3. **Delete only the source.** The platform would now say "deleted". 23 of 23 probes still recover it.
4. **Build and run the plan.** 35 steps, live. Two stores fail once and recover. One record is on
   legal hold, so it is sealed instead.
5. **Probe again.** 0 of 22 recover it. Ask the assistant yourself, then ask about Maya's trip to see
   that the rest still works.
6. **Certificate.** Verify it, then alter one number and watch verification fail.

There is a [word-for-word script](docs/DEMO_SCRIPT.md).

| | |
|---|---|
| ![Lineage graph](docs/screenshots/desktop-lineage.png) | ![Deletion running](docs/screenshots/desktop-run.png) |
| ![Probes after deletion](docs/screenshots/desktop-probes-verified.png) | ![Benchmark](docs/screenshots/desktop-evaluation.png) |

<details>
<summary>On a phone</summary>

<img src="docs/screenshots/mobile-overview.png" width="240" alt="Overview on a phone"> <img src="docs/screenshots/mobile-run.png" width="240" alt="Deletion run on a phone"> <img src="docs/screenshots/mobile-probes-verified.png" width="240" alt="Probes on a phone">

</details>

## How it works

```mermaid
flowchart LR
  R[Erasure request] --> D[Discovery<br/>lineage, then sweep]
  D --> P[Planner<br/>one action per record]
  P --> X[Executor<br/>ordered, retried, idempotent]
  X --> V[Probe engine<br/>12 attacks]
  V -->|clear| C[Signed certificate]
  V -->|exposed a copy| H[Human review]
  H --> P
  D & X & V --- K[Connector layer]
  K --- S[(12 stores)]
```

Four decisions matter most:

- **Deletion is cautious and probing is suspicious.** A wrong deletion cannot be undone, so the
  planner acts only on strong matches. Probes cast a wider net, and a person approves what they find.
- **Shared records are rebuilt.** A summary that blends five statements is regenerated from the four
  that remain, then embedded again.
- **Every statement has its own key.** One fact can be crypto-shredded from encrypted backups without
  touching the person's other data. Records on legal hold are re-encrypted first.
- **A probe has to work before its failure counts.** Each one is run before deletion. The 8 of 360
  that never recovered their fact are left out of the rates.

More in [architecture](docs/ARCHITECTURE.md) and the [deep dive](docs/DEEP_DIVE.md).

## Tests

```sh
cd backend  && pytest && ruff check . && mypy
cd frontend && npm run lint && npm test && npm run build && npm run e2e
```

The suites cover lineage, planning, execution, crypto-shredding, probes, metrics, certificate
hashing, idempotency, restore tombstones, legal holds, utility retention, the benchmark, and the
guided demo in a real browser at desktop and phone sizes with accessibility checks. One test
searches every database table after certification, to prove that ErasureProof's own audit trail is not
a leak.

## Limitations

- The stores are local simulations. No real vector database, warehouse or backup system is connected.
- Only connected stores are covered. A copy anywhere else is invisible.
- A passed probe means that attempt failed. It does not prove recovery is impossible.
- Model weights are out of scope. Data used for training needs separate treatment.
- Plaintext snapshots keep their bytes until they expire. A restore skips them.
- Embeddings use a hashing encoder and the default assistant repeats its notes, which makes results
  reproducible but simpler than a production model.
- There is no sign-in, and signing keys sit on disk. This is a local demo, not a deployment.

## Roadmap

1. One real connector end to end, probably pgvector, with the same contract tests.
2. An MCP server that publishes the connector tools already described in the manifests.
3. Model-written probes, so the attacks adapt to each system.
4. Scheduled probing of synthetic accounts, to catch a new pipeline that forgets lineage.
5. Keys in a managed KMS, and the catalog on PostgreSQL.

## Documents

[Executive summary](docs/EXECUTIVE_SUMMARY.md) |
[Architecture](docs/ARCHITECTURE.md) |
[Evaluation report](docs/EVALUATION_REPORT.md) |
[Threat model](docs/THREAT_MODEL.md) |
[Deep dive](docs/DEEP_DIVE.md) |
[API](docs/API.md) |
[Demo script](docs/DEMO_SCRIPT.md)

[MIT licence](LICENSE)
