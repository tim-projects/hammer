---
Task: 591-task-introduce-the-epic-task-type-w
---

- Progress: Implemented first-class epic type across validation, creation, display, conversion, parenting, guards, docs, and user tests; focused and full checks pass.
- Findings: Epic creation now allocates one ID and writes one record; normal task and issue pairing remains intact.
- Mitigations: Metadata Ty is authoritative for converted records so identity, relationships, directory, and history remain unchanged.
