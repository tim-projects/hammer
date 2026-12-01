1. 1. Reproduce the shared-store lock collision.
2. Add a bounded wait-and-retry around locked store writes.
3. Add focused contention and failure-mode tests.
4. Run the project validation gate.