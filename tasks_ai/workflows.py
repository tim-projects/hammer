"""Versioned task-type workflow definitions and deterministic routing."""

from dataclasses import dataclass

from .constants import DEFAULT_ALLOWED_TRANSITIONS, TASK_TYPES

WORKFLOW_TYPES = (
    "task",
    "code",
    "issue",
    "docs",
    "epic",
    "test",
    "cyber",
    "goal",
)

WORKFLOW_ID_KEY = "Wf"
WORKFLOW_VERSION_KEY = "Wv"


@dataclass(frozen=True)
class WorkflowStage:
    """One semantic stage in a type-specific workflow."""

    name: str
    state: str
    required_artifacts: tuple[str, ...] = ()
    gates: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorkflowTransition:
    """A legal transition owned by a workflow definition."""

    source: str
    target: str


@dataclass(frozen=True)
class WorkflowDefinition:
    """Immutable contract for one public task type."""

    identity: str
    version: int
    task_type: str
    stages: tuple[WorkflowStage, ...]
    transitions: tuple[WorkflowTransition, ...]
    roles: tuple[str, ...]
    completion_semantics: tuple[str, ...]
    cleanup_behavior: tuple[str, ...]

    def allowed_targets(self, state: str) -> tuple[str, ...]:
        """Return legal targets from a physical pipeline state."""
        state = state.upper()
        return tuple(
            transition.target
            for transition in self.transitions
            if transition.source == state
        )


class WorkflowError(ValueError):
    """Raised when a workflow identity, version, or type is invalid."""


def _code_stage(name, state, artifacts=(), gates=()):
    return WorkflowStage(name, state, artifacts, gates)


def _definition(
    identity,
    task_type,
    stages,
    roles,
    completion,
    cleanup,
    transitions=None,
):
    transition_rows = transitions or tuple(
        WorkflowTransition(source, target)
        for source, targets in DEFAULT_ALLOWED_TRANSITIONS.items()
        for target in targets
    )
    return WorkflowDefinition(
        identity=identity,
        version=1,
        task_type=task_type,
        stages=tuple(stages),
        transitions=transition_rows,
        roles=tuple(roles),
        completion_semantics=tuple(completion),
        cleanup_behavior=tuple(cleanup),
    )


_WORKFLOW_DEFINITIONS = (
    _definition(
        "generic-task-workflow",
        "task",
        (
            _code_stage("planning", "BACKLOG", ("story", "plan")),
            _code_stage("execution", "PROGRESSING", ("progress", "criteria")),
            _code_stage("evidence-review", "REVIEW", ("evidence",)),
            _code_stage("completion", "DONE", ("acceptance",)),
        ),
        ("owner", "reviewer"),
        ("criteria-complete", "evidence-reviewed"),
        ("retain-record",),
    ),
    _definition(
        "code-delivery-workflow",
        "code",
        (
            _code_stage("implementation", "PROGRESSING", ("plan", "progress")),
            _code_stage("validation", "TESTING", ("test-evidence",)),
            _code_stage("patch-review", "REVIEW", ("patch",)),
            _code_stage("delivery", "PROVISIONING", ("approved-patch",)),
        ),
        ("implementer", "reviewer", "approver"),
        ("tests-passed", "patch-reviewed", "patch-approved"),
        ("merge-to-main", "retain-review-evidence"),
    ),
    _definition(
        "issue-resolution-workflow",
        "issue",
        (
            _code_stage("triage", "BACKLOG", ("repro",)),
            _code_stage("investigation", "PROGRESSING", ("impact",)),
            _code_stage("verification", "TESTING", ("regression-evidence",)),
            _code_stage("closure", "DONE", ("resolution-evidence",)),
        ),
        ("triage-owner", "investigator", "verifier"),
        ("reproduced-or-impacted", "verified", "regression-protected"),
        ("retain-issue-evidence",),
    ),
    _definition(
        "documentation-workflow",
        "docs",
        (
            _code_stage("outline", "BACKLOG", ("outline",)),
            _code_stage("draft", "PROGRESSING", ("draft",)),
            _code_stage("editorial-review", "REVIEW", ("editorial-review",)),
            _code_stage("publication", "DONE", ("publication-verification",)),
        ),
        ("author", "editor", "publisher"),
        ("editorial-reviewed", "documentation-validated", "publication-verified"),
        ("retain-publication-evidence",),
    ),
    _definition(
        "epic-delivery-workflow",
        "epic",
        (
            _code_stage("scope", "BACKLOG", ("scope",)),
            _code_stage("decomposition", "READY", ("child-map",)),
            _code_stage("delivery-review", "REVIEW", ("child-evidence",)),
            _code_stage("outcome-verification", "DONE", ("outcome-evidence",)),
        ),
        ("owner", "child-owners", "reviewer"),
        ("children-complete", "outcomes-verified"),
        ("retain-child-map", "retain-outcome-evidence"),
    ),
    _definition(
        "test-delivery-workflow",
        "test",
        (
            _code_stage("scope-and-oracle", "BACKLOG", ("oracle",)),
            _code_stage("implementation", "PROGRESSING", ("test-design",)),
            _code_stage("isolated-execution", "TESTING", ("execution-log",)),
            _code_stage("closure", "DONE", ("result-analysis",)),
        ),
        ("test-designer", "tester", "reviewer"),
        ("result-analyzed", "defect-handoff-recorded"),
        ("retain-execution-evidence",),
    ),
    _definition(
        "cybersecurity-assessment-workflow",
        "cyber",
        (
            _code_stage("scope-and-authorization", "BACKLOG", ("authorization",)),
            _code_stage("risk-assessment", "PROGRESSING", ("threat-model",)),
            _code_stage("security-retest", "TESTING", ("retest-evidence",)),
            _code_stage("closure", "DONE", ("evidence-review",)),
        ),
        ("security-lead", "assessor", "retester"),
        ("authorized", "evidence-classified", "remediation-retested"),
        ("retain-classified-evidence", "apply-sensitive-data-retention"),
    ),
    _definition(
        "goal-achievement-workflow",
        "goal",
        (
            _code_stage("outcome-definition", "BACKLOG", ("measures",)),
            _code_stage("initiative-tracking", "PROGRESSING", ("initiative-map",)),
            _code_stage("progress-review", "REVIEW", ("progress-review",)),
            _code_stage("outcome-closure", "DONE", ("outcome-evidence",)),
        ),
        ("sponsor", "initiative-owners", "reviewer"),
        ("measures-defined", "progress-reviewed", "outcomes-verified"),
        ("retain-outcome-evidence",),
    ),
)

WORKFLOW_REGISTRY = {
    definition.task_type: definition for definition in _WORKFLOW_DEFINITIONS
}


def workflow_for_type(task_type: str) -> WorkflowDefinition:
    """Return the sole workflow definition for a public task type."""
    try:
        return WORKFLOW_REGISTRY[task_type]
    except KeyError as error:
        raise WorkflowError(f"unknown task type: {task_type}") from error


def workflow_by_identity(identity: str, version: int) -> WorkflowDefinition:
    """Return a workflow by persisted identity and version."""
    for definition in WORKFLOW_REGISTRY.values():
        if definition.identity == identity and definition.version == version:
            return definition
    raise WorkflowError(f"unknown workflow: {identity}@{version}")


def workflow_for_metadata(metadata: dict) -> WorkflowDefinition:
    """Resolve the workflow selected by record metadata.

    New records persist both identity and version. Existing records without that
    metadata are mapped explicitly by their canonical type until the migration
    task persists the identity; they never inherit another type's workflow.
    """
    identity = metadata.get(WORKFLOW_ID_KEY)
    version = metadata.get(WORKFLOW_VERSION_KEY)
    if identity is None and version is None:
        return workflow_for_type(metadata.get("Ty", "task"))
    if identity is None or version is None:
        raise WorkflowError("workflow identity and version must both be present")
    try:
        version = int(version)
    except (TypeError, ValueError) as error:
        raise WorkflowError(f"invalid workflow version: {version}") from error
    definition = workflow_by_identity(identity, version)
    task_type = metadata.get("Ty")
    if task_type != definition.task_type:
        raise WorkflowError(
            f"workflow {identity}@{version} does not own task type {task_type}"
        )
    return definition


def workflow_metadata(task_type: str) -> dict:
    """Return persisted workflow identity and version for a task type."""
    definition = workflow_for_type(task_type)
    return {
        WORKFLOW_ID_KEY: definition.identity,
        WORKFLOW_VERSION_KEY: definition.version,
    }


def validate_public_task_types(task_types=WORKFLOW_TYPES) -> None:
    """Ensure every public type has exactly one registered workflow."""
    registered = set(WORKFLOW_REGISTRY)
    expected = set(task_types)
    if registered != expected:
        raise WorkflowError(
            f"workflow registry types {sorted(registered)} do not match {sorted(expected)}"
        )


validate_public_task_types(TASK_TYPES)
