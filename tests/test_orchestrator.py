import pytest

from services.orchestrator.src.state_machine import WorkflowState, WorkflowStateMachine


@pytest.mark.parametrize(
    ("kind", "flow"),
    [
        (
            "discover",
            [
                WorkflowState.PROFILE_LOOKUP,
                WorkflowState.EVIDENCE_RETRIEVAL,
                WorkflowState.IDEA_DRAFTING,
                WorkflowState.SCORING,
                WorkflowState.RESULT,
            ],
        ),
        (
            "validate",
            [
                WorkflowState.CLARIFY,
                WorkflowState.EVIDENCE_RETRIEVAL,
                WorkflowState.SCORING,
                WorkflowState.VERDICT,
                WorkflowState.RESULT,
            ],
        ),
    ],
)
def test_workflow_machine_accepts_only_the_declared_order(kind, flow):
    machine = WorkflowStateMachine(kind)
    for state in flow:
        assert machine.transition(state) is state
    assert machine.state is WorkflowState.RESULT


def test_workflow_machine_rejects_skipped_states_and_invalid_failure():
    machine = WorkflowStateMachine("validate")
    with pytest.raises(ValueError, match="Invalid workflow transition"):
        machine.transition(WorkflowState.EVIDENCE_RETRIEVAL)
    machine.transition(WorkflowState.FAILED)
    with pytest.raises(ValueError, match="Cannot fail"):
        machine.transition(WorkflowState.FAILED)
