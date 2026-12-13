1. 1. Child 1 - reject the 31 no-work corrupted records listed in checklist section A (store snapshotted before/after).
2. 2. Child 2 - decide and write the correct state for the 8 `St`=LIVE drift records, the duplicate Id 137, the 357 records with no `St`, and the 68 empty-but-branched records.
3. 3. Child 3 - stamp `Rv` on the surviving records (checklist section C), clean the 227 loose legacy review artifacts (section D), verify section E dirs are patch storage only.
4. 4. Raise a linked bug fix task for every doctor/cleanup defect found; verify each fix before continuing the batch that found it.
5. 5. Final pass: `hammer guard` and `hammer doctor` clean, every record carries `Rv`, full store snapshot matches expectations, epic closes.