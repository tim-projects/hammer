1. 1. Run `hammer-factory --json pm-list tasks-ai` and observe that task 431 has no live agent window.
2. Run `hammer-factory --json pm-inject tasks-ai 431 "Start task 431"`.
3. Observe `INJECT_FAILED` with `no agent window for task 431` and confirm no task agent starts.