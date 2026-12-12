1. 1. Review `recovered/tracked-changes.patch` and `recovered/index-changes.patch`, then identify which changes are valid, incomplete, or unsafe.
2. 2. Add focused regression tests for listing numeric review artifacts, Git ancestry reconciliation, bounded cleanup behavior, and state-aware doctor checks.
3. 3. Implement the smallest source changes that pass the new regressions without importing unrelated documentation edits.
4. 4. Run the focused tests and inspect the complete diff for safety regressions.
5. 5. Run the repository validation suite and record the results in this task.