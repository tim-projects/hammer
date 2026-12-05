1. 1. Build a clean-store workflow matrix from the current release contract.
2. 2. Add negative tests for every removed compatibility path.
3. 3. Run concurrency, push-race, review-integrity, and store-safety regressions.
4. 4. Run the complete pytest suite and `./hammer check all`.
5. 5. Audit remaining fallback and migration code against the approved exception list.
6. 6. Publish the release checklist and close the epic only when every child is DONE.