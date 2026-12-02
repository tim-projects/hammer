1. 1. Reconfirm the three reported test helpers have no live callers.
2. 2. Remove the dead helpers and their unref baseline entries.
3. 3. Preserve and narrowly scope the two confirmed false-positive overrides.
4. 4. Run the affected test modules and `unref`.
5. 5. Run project validation.