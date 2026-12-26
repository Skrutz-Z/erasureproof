# Two-minute demo script

Before you start: run the app, open the overview, and wait for the numbers to appear.

| Time | Do | Say |
|---|---|---|
| 0:00 | Overview | "Companies can say an AI agent forgot you. This tests whether that is true. Each square is a copy of something Maya told an assistant. The middle row is what is left after a normal delete." |
| 0:15 | *Start the guided demo* | "She typed one sentence about a cardiology appointment. The agent turned it into 19 records across 12 stores: memory, summaries, vectors, even an eval dataset." |
| 0:30 | *Delete only the source* | "So we do what most delete buttons do. The message is gone and the platform says deleted. We attack it anyway. 23 of 23 probes still get it back." |
| 0:42 | Open *Search nearby vectors* | "Even the embedding is enough. The original file is gone, and its vector still matches the sentence." |
| 0:52 | *Build the deletion plan*, then *Run the plan* | "Each record gets its own method. The summary is rebuilt because it covers other facts. Encrypted backups lose their key. This one is under legal hold, so it is sealed, not deleted. You can see two stores fail and recover." |
| 1:12 | *Probe again* | "Same attacks. Zero of 22." |
| 1:20 | Ask about cardiology, then about Halden Bay | "It no longer knows about the appointment. It still knows about her trip. Forgetting everything would have been easy." |
| 1:32 | *Issue the certificate*, then *Alter one number and verify* | "The evidence is signed and names nobody. Change one number and it fails." |
| 1:45 | *See the full benchmark* | "Across 30 facts and five approaches, this is the only one that leaves nothing recoverable and breaks nothing else. It missed two copies out of 517, and it tells you which." |

## If you are asked

**"Is 0% leakage real?"** It is zero in 349 attempts, so the 95% interval still reaches 1.1%. The stores
are simulated. It shows the method works, not what a live system would score.

**"What did it miss?"** Two support notes with no lineage and vague wording. Better search would not
help. Connecting the tool that wrote them would.

**"Why not delete the whole account?"** She did not ask for that. It also breaks legal holds, and an old
backup still brings the data back.

**"What about the model itself?"** Out of scope. This covers what the agent stores, not what a model
learned in training.

After the certificate is issued, quoted evidence is wiped from the probe history. To show the leaks
again, reset from the deletion run page.
