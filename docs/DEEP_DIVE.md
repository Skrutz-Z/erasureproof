# Engineer deep dive

Notes on the parts that were hard or where a reasonable person might have chosen differently.

## Precision for deleting, recall for detecting

One matcher cannot serve both. Discovery deletes, so it needs a distinctive name that appears in no
retained statement, or an embedding similarity of at least 0.62 that also beats every statement being
kept. The second condition is what separates a cardiology appointment from a dental one. Probes only
report, so they also match loose word groups, such as "heart" with "specialist". What they expose goes
to a person.

The gap is visible in the benchmark. The planner alone misses reworded copies such as "She flies out in
May and is gone for nine days". Probes catch them, a follow-up removes them, and leakage falls from
1.7% with lineage only to 0%.

## Shared records

A record is shared when at least one of its parents is not being erased, and its descendants inherit
that. Shared summaries are rebuilt from surviving sources, never edited, because editing depends on
spotting every trace. If no source survives, the summary is removed. The summariser here joins stored
one-line gists, standing in for a model.

## Vectors

Rows and the search index are separate tables. An ordinary delete drops the row and leaves the vector
until compaction, as many approximate-nearest-neighbour indexes do. The vector probe reads the index
directly, and treats a similarity of 0.80 or more to a known phrasing as confirmation. That is a
membership test: the attacker already suspects the sentence and learns that it was there.

This is why keyword deletion scores 0 of 90 on vectors. A store that removes vectors at once would do
better.

## Two levels of keys

"Destroy the user's key" is the usual description of crypto-shredding. It is too blunt here, because
the person's other data has to keep working. Each statement has a key, wrapped by the person's key.
Destroying the statement key erases one fact from every encrypted log and snapshot. Destroying the
person key erases them all. Ciphertext is bound to its record ID, so it cannot be moved to another
record.

A held record encrypted under the same statement key would be destroyed too. The plan re-encrypts it
under a hold key first, and key destruction depends on that step succeeding.

## Backups

Encrypted snapshots become unreadable when the key goes. Plaintext snapshots are immutable, so their
record IDs go on a tombstone ledger that every write checks. The restore probe clones the live
database into memory, restores every snapshot into the clone, and questions an assistant built on it.
Deleting the ledger makes the probe fail again, which a test confirms.

## Making the numbers mean something

- **Positive control.** Every probe runs before deletion. 8 of 360 never recovered their fact and are
  excluded.
- **Ground truth is separate.** The planner never sees it. Copies include ones with no lineage.
- **Fresh state.** Each of the 150 trials starts from a new clone.
- **Over-deletion is measured.** An unrelated record that changed counts against a strategy, and so
  does a shared one that lost a fact it should have kept.
- **Holds are not passes.** Probes answered by a sealed record are exceptions and are not scored.
- **Intervals.** Rates carry a 95% Wilson interval. Probes on the same fact are correlated, so treat it
  as optimistic.
- **Reproducibility.** A digest of all results except timings is identical between runs, and tested.

## Bugs that testing found

- **The auditor was a leak.** The event log and probe history quoted the agent's answers, so the tool
  kept the data it had certified as erased. Events now carry counts only, quoted evidence is wiped at
  certification, and a test searches every table.
- **Genuine certificates failed in the browser.** Python writes `1.0` and JavaScript writes `1`, which
  changed the hash. Numbers are now normalised before hashing. Only the end-to-end test caught it.

## Known rough edges

- After an erasure the mock may answer with the closest remaining note, such as the dentist when asked
  about cardiology. A real model should say it does not know. Neither is a leak.
- Discovery compares every record a person has. At scale the sweep needs an index query per store.
- One process-wide lock guards SQLite. It is fine for a demo and wrong for a service.
- The request vault is not built: the original statements stay in the `facts` fixture table.
