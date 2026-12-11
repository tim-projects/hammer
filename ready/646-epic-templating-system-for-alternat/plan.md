1. 1. Define the shared workflow-definition schema, versioning rules, and type-to-workflow registry.
2. Define the eight independent workflow contracts and their stage/gate matrices.
3. Implement deterministic workflow selection and record workflow identity/version on new and converted tasks.
4. Implement the generic task workflow.
5. Implement the docs, epic, test, cyber, and goal workflows.
6. Integrate the code workflow from epic 593 and the issue workflow from epic 645.
7. Migrate existing executable task records to code and map other retained records explicitly.
8. Update all CLI help, usage text, agent guidance, errors, examples, README, docs, templates, hooks, and operational guides for the eight types.
9. Add cross-type end-to-end and help-coverage tests proving each type follows only its own workflow and that all public surfaces are accurate.
10. Run focused tests and one exclusive standard validation gate.