1. 1. Snapshot the store (digests of the 18 target meta.json files, store HEAD, porcelain status).
2. 2. Batch per state folder: READY first (16 records), then PROGRESSING (2 records). Add `Rv: 1` to each record's meta.json, preserving existing keys and formatting.
3. 3. Re-snapshot and diff each batch; commit with a scoped message naming the record ids.
4. 4. Verify with a mutating command on a migrated record, `hammer guard`, `hammer doctor`, and the pinned pytest suite.
5. 5. Record the evidence in this task's notes and promote through the pipeline.