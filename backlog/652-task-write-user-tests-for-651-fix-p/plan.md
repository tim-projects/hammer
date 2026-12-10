1. 1. Reproduce the no-agent-window pm-inject path in an isolated factory/dashboard fixture.
2. Trace task-window allocation and compare it with the successful agent-launch path.
3. Fix pm-inject to create or restore the task window through the dashboard API without raw tmux workarounds.
4. Add tests for missing windows, live-window reuse, prompt delivery, and concurrent allocation.
5. Run focused tests and the relevant check suite.