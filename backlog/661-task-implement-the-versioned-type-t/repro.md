1. 1. Create records of every supported type and inspect their persisted workflow identity.
2. Attempt to move a record through a transition belonging to another workflow.
3. Verify the registry rejects the transition before mutation and reports the owning workflow and legal next steps.
4. Verify list/show/doctor/cleanup all report the same workflow identity and version.