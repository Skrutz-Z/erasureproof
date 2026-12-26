# Architecture

ErasureProof separates four jobs that deletion tools usually blur together: finding copies, deciding
what to do, doing it, and checking. The checker reads the stores itself and never relies on what the
executor reported.

```mermaid
flowchart TB
  UI[React dashboard] --> API[FastAPI routes]
  API --> SVC[ErasureService: workflow and state]
  SVC --> DIS[planner/discovery] --> PLN[planner/planner] --> EXE[executor] --> PRB[probes] --> CRT[certificate]
  SVC --> JOB[jobs: in-process runner]
  EVA[evaluation: harness, strategies, report] --> DIS & PLN & EXE & PRB
  DIS & EXE & PRB --> CON[connectors: one contract, 12 stores]
  EXE --> KEY[crypto: key ring]
  CON --> DB[(SQLite)]
  KEY --> DB
```

## Modules

Under `backend/erasureproof/`:

| Module | Responsibility |
|---|---|
| `domain` | Records, facts, plan steps, probe results and their states. No I/O. |
| `semantics` | Local embeddings, and the rules that decide whether text or a vector gives a fact away |
| `storage` | The database class and repositories. The only code that knows it is SQLite. |
| `crypto` | Person keys wrapping statement keys, and key destruction |
| `connectors` | The store contract and twelve local implementations |
| `planner` | Discovery (lineage and sweep) and the planner that picks actions and order |
| `executor` | Dependencies, retries, transactions, fault injection |
| `probes` | Twelve recovery attempts, the restore drill and utility checks |
| `metrics` | Scoring against ground truth, confidence intervals, residue snapshots |
| `evaluation` | Five strategies, the benchmark and its report |
| `certificate` | Building, signing, verifying and printing |
| `service`, `api` | Workflow state, and a thin HTTP layer |

## Data model

The **catalog** describes every copy: stable ID, person, source, parents, store, creation time,
retention class, key ID, deletion status and verification status. It holds no personal data. The
**stores** hold the content, in separate tables behind connectors. Keeping them apart lets the system
notice when the catalog says "deleted" and the store disagrees.

A **ground-truth table** lists which records really contain which fact, including copies made with no
lineage. Only the benchmark and the seeded demo's lineage view read it. A test deletes it and confirms
that discovery gives the same answer.

## What happens to each kind of record

| Store | Action | Why |
|---|---|---|
| Conversation, memory, document | Hard delete | The agent reads these directly |
| Profile | Tombstone | An empty, marked field stops an upstream sync refilling it |
| Summary | Rebuild from surviving sources | It blends in statements that must stay |
| Vector | Delete, compact, confirm absence | A vector can outlive its row in the index |
| Summary vector | Embed the rebuilt summary | The old vector still encodes the old text |
| Graph | Remove edges, then nodes nothing else uses | A shared place stays |
| Cache | Purge after the readable stores | Otherwise a live answer could refill it |
| Log, plaintext | Redact | Operations still need the line |
| Log or backup, encrypted | Destroy the statement's key | Reaches every replica at once |
| Backup, plaintext | Block at restore | Immutable media cannot be edited |
| Analytics | Delete the row and suppress the source | Tonight's export would recreate it |
| Eval set | Remove the example | It would be replayed in every future test |
| Anything on legal hold | Seal under a separate key | Never deleted, and no longer agent-readable |

## Order

Held records are sealed first, because destroying a key could otherwise destroy evidence. Sources and
derivatives go next, then shared content is rebuilt, then caches and exports are purged. Snapshots are
closed off, and keys are destroyed last. Each step names the steps it depends on, and is blocked if
one of them failed.

## Failure and repetition

A step's store change, tombstone and status commit in one transaction. Transient errors are retried up
to three times. A step that still fails is recorded, steps depending on it are blocked, and everything
else continues. Every action is idempotent, so a plan can be run again after a crash. Writing to a
tombstoned record raises an error, which stops both replays and restores.

## Swapping the simulated parts

| Today | Seam | In production |
|---|---|---|
| SQLite | `storage/database.py` and the repositories | PostgreSQL |
| Local store tables | `connectors/base.StoreConnector` | Memory service, pgvector, Neo4j, Redis, Datadog, Snowflake, S3 |
| Thread pool | `jobs/runner.JobRunner` | SQS, Celery or Temporal |
| Keys in the database | `crypto/keyring.KeyRing` | AWS KMS, Google Cloud KMS or Vault |
| Hashing encoder | `semantics/embedding.embed` | A hosted embedding model |
| Mock assistant | `assistant/models.AnswerModel` | The Claude adapter, already included |

For Neo4j, `GraphConnector` is the adapter boundary: items become nodes and relationships, and the
removal action becomes a Cypher `DELETE`. Each connector also publishes a manifest at
`/api/connectors` in the shape of MCP tool definitions. It is a description, not a running MCP server.

## Dashboard

React and TypeScript, built with Vite, with no component or chart library. One context holds the
current request, and running jobs are polled. The same build has a recorded mode that replays captured
API responses, for hosting without a backend.
