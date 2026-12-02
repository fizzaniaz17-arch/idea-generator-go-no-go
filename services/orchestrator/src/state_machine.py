from enum import Enum


class WorkflowState(str, Enum):
    INTAKE = "INTAKE"
    PROFILE_LOOKUP = "PROFILE_LOOKUP"
    CLARIFY = "CLARIFY"
    EVIDENCE_RETRIEVAL = "EVIDENCE_RETRIEVAL"
    IDEA_DRAFTING = "IDEA_DRAFTING"
    SCORING = "SCORING"
    VERDICT = "VERDICT"
    RESULT = "RESULT"
    FAILED = "FAILED"


_FLOWS = {
    "discover": (
        WorkflowState.INTAKE,
        WorkflowState.PROFILE_LOOKUP,
        WorkflowState.EVIDENCE_RETRIEVAL,
        WorkflowState.IDEA_DRAFTING,
        WorkflowState.SCORING,
        WorkflowState.RESULT,
    ),
    "validate": (
        WorkflowState.INTAKE,
        WorkflowState.CLARIFY,
        WorkflowState.EVIDENCE_RETRIEVAL,
        WorkflowState.SCORING,
        WorkflowState.VERDICT,
        WorkflowState.RESULT,
    ),
}


class WorkflowStateMachine:
    def __init__(self, kind: str):
        if kind not in _FLOWS:
            raise ValueError(f"Unsupported workflow kind: {kind}")
        self._flow = _FLOWS[kind]
        self.state = WorkflowState.INTAKE

    def transition(self, next_state: WorkflowState) -> WorkflowState:
        if next_state == WorkflowState.FAILED:
            if self.state in {WorkflowState.RESULT, WorkflowState.FAILED}:
                raise ValueError(f"Cannot fail a workflow in {self.state.value}")
            self.state = next_state
            return self.state
        current_index = self._flow.index(self.state)
        if current_index + 1 >= len(self._flow) or self._flow[current_index + 1] != next_state:
            raise ValueError(f"Invalid workflow transition: {self.state.value} -> {next_state.value}")
        self.state = next_state
        return self.state
