# Executive summary

**The problem.** When a customer asks for something to be deleted, most systems delete the original.
An AI assistant has already copied it into memories, summaries, search indexes, caches, logs and
backups. The company reports the deletion as done. The assistant can still repeat the detail.

**The evidence.** In a simulated consumer platform with 30 synthetic personal facts, deleting only the
original left every fact recoverable. Searching by keyword still left leaks in 31% of attempts.
Purging the whole account broke 31% of the data people wanted kept, and destroyed records under legal
hold.

**What ErasureProof does.** It traces every copy, applies the right method in each system, then attacks
the result to see what comes back. In the same test it dealt with 99.6% of copies. None of 349
recovery attempts succeeded, nothing else was damaged, and legal holds stayed intact. Two vaguely
worded copies were missed and are reported.

**What a leader gets.** A signed certificate for each request, showing what was found, what was done,
what could not be deleted and why. It is technical evidence for counsel to use. It is not a compliance
guarantee.

## What to weigh

| Choice | Benefit | Cost |
|---|---|---|
| Targeted deletion over account purge | Keeps the customer's other data and legal evidence | Each store needs a connector |
| Tracking lineage when data is written | Finds 98.5% of copies without searching | Every pipeline has to record its source |
| Human review of uncertain matches | Prevents irreversible mistakes | Some requests wait for a person |
| Encryption per statement | Reaches backups that cannot be edited | More keys to manage |

## Rollout

| Stage | What happens | Move on when |
|---|---|---|
| 1. Measure | Read-only connection to one product, probing synthetic accounts | You know your real leakage rate |
| 2. Shadow | Plans are produced beside today's process and compared | No plan would have deleted the wrong thing |
| 3. Act with approval | Deletion in caches, memories and vectors, each plan approved | False deletions stay at zero |
| 4. Automate | Approval kept only for legal holds and uncertain matches | Leakage stays under the limit you set |

**Main risk.** A system nobody connected is a system nobody checked. Coverage of the data map matters
more than the sophistication of the tool.

**Decision needed.** Choose one product and an accountable owner for stage 1.

*Figures come from a simulation with synthetic data and do not predict results in a live system.*
