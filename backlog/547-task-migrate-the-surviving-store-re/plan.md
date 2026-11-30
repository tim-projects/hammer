1. 1. Batch the surviving records by state folder (backlog, ready, progressing, review, done, archived, rejected).
2. 2. For each batch: snapshot, add `Rv` to each record's meta.json, commit the store with the batch scope in the message, re-snapshot and diff.
3. 3. Clean the 227 loose legacy review artifacts in their own snapshotted batch.
4. 4. Verify with guard and doctor; raise linked bug fix tasks for anything they surface and verify each fix before continuing.