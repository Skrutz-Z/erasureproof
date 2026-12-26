# Threat model

## What is being protected

1. The erased statement, which must not be recoverable through any connected store.
2. Everything else, which must not be damaged by the erasure.
3. Evidence under legal hold, which must survive.
4. The certificate, which must be hard to forge and must not leak.

## Who or what might defeat it

- **An ordinary user** asking the assistant about something deleted.
- **An insider** with read access to indexes, logs, exports or backups.
- **Routine operations**: a restore, a nightly export, a cache refill, an upstream sync.
- **The operator**, who may want to show a clean certificate for a deletion that was not clean.

Out of scope: an attacker who controls the host, the database file or the signing key.

## Threats

| Threat | Control | Tested by | What remains |
|---|---|---|---|
| A derivative nobody recorded | Sweep by identifier and similarity, then probes with human review | `test_sweep_finds_untracked_copy…`, `test_probes_catch_what_the_plan_missed…` | Vague copies in unconnected tools. Two planted ones are missed. |
| A vector outlives its text | Compact, then read the index | `test_a_vector_left_in_the_index_is_caught…` | Indexes that cannot be compacted on demand |
| A restore brings data back | Tombstone ledger checked on every write, plus a restore drill | `test_backup_restore_is_blocked_by_tombstones` | A restore that bypasses the connector |
| An export or sync recreates data | Source suppression, tombstoned fields | `test_suppressed_source_stays_out…`, `test_erased_records_cannot_be_written_back` | Pipelines that ignore the suppression list |
| Key destruction destroys held evidence | Holds are re-encrypted first, and shredding depends on it | `test_an_encrypted_held_record_survives…`, `test_a_failed_hold_blocks_key_destruction` | A hold nobody registered |
| Deleting too much | Conservative sweep, rebuilt shared records, utility checks | `test_other_facts_and_other_people_still_work` | Data with no utility check |
| Probes that could never succeed | Each runs before deletion, and only effective ones are scored | `test_probes_that_never_worked_are_not_scored` | Attacks nobody thought of |
| An edited certificate | SHA-256 over canonical JSON | `test_any_edit_is_caught` | None for edits |
| A re-hashed forgery | Ed25519 signature and an issuer check | `test_rehashing_a_forgery_does_not_help` | Theft of the signing key |
| The certificate leaks data | One-way references, no probe wording | `test_certificate_does_not_repeat_the_erased_data` | Someone holding the original IDs can recompute references |
| The audit trail leaks data | Quoted evidence is wiped at certification | `test_nothing_we_store_ourselves_keeps_the_erased_data` | Copies exported before certification |
| Prompt injection in stored text | Notes are passed as data, and answers trigger no actions | By design | A hosted model may still word an answer badly |

## Known weak points in this demo

- The API has no authentication. It binds to localhost, and Docker publishes to localhost only.
- Keys, ciphertext and the catalog share one SQLite file. Real separation needs a KMS.
- The signing key is a file with owner-only permissions where the operating system supports them.
- Record IDs are readable (`mem_maya_cardiology`) so the demo is easy to follow. Real IDs should be
  opaque, because these reveal the topic.
- The `facts` table keeps the original statements as test fixtures. A deployment would hold the probe
  manifest in an encrypted request vault and destroy it at certification.
