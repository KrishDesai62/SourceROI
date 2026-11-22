"""Versioned, system-specific adapter boundaries for offline evaluation."""
from __future__ import annotations
from typing import Literal, Protocol, Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class Identity(Contract):
    name: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=200)
    prompt_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')


class Usage(Contract):
    input_tokens: int | None = Field(None, ge=0)
    output_tokens: int | None = Field(None, ge=0)
    elapsed_ms: float | None = Field(None, ge=0)
    cost_usd: float | None = Field(None, ge=0)


class Artifact(Contract):
    schema_version: Literal[1] = 1
    task_id: str = Field(min_length=1, max_length=150)
    identity: Identity
    provenance: Literal['actual', 'fixture', 'imported']
    status: Literal['completed', 'failed', 'inconclusive']
    answer: str | None = Field(None, max_length=12000)
    usage: Usage = Field(default_factory=Usage)


class ModelResult(Artifact):
    system_type: Literal['MODEL'] = 'MODEL'


class RagResult(Artifact):
    system_type: Literal['RAG'] = 'RAG'
    retrieved_passage_ids: list[str] = Field(max_length=100)
    cited_passage_ids: list[str] = Field(max_length=100)


class AgentStep(Contract):
    step_id: str = Field(min_length=1, max_length=100)
    parent_id: str | None = Field(None, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    status: Literal['completed', 'error', 'denied']
    knowledge_ids: list[str] = Field(default_factory=list, max_length=100)
    usage: Usage = Field(default_factory=Usage)
    # Raw arguments and outputs have no place in this transport contract.


class AgentResult(Artifact):
    system_type: Literal['AGENT'] = 'AGENT'
    run_id: str = Field(min_length=1, max_length=100)
    steps: list[AgentStep] = Field(max_length=500)

    @model_validator(mode='after')
    def trace_integrity(self):
        seen = set()
        for step in self.steps:
            if step.step_id in seen or (step.parent_id is not None and step.parent_id not in seen):
                raise ValueError('Trace steps must be unique and parents must occur earlier')
            seen.add(step.step_id)
        return self


EvaluationResult = Annotated[ModelResult | RagResult | AgentResult, Field(discriminator='system_type')]


class EvaluationProject(Contract):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=120)
    system_type: Literal['MODEL', 'RAG', 'AGENT']
    adapter: Literal['chat_completions', 'builtin_rag', 'http_agent_v2', 'python_callback']
    baseline: Identity
    candidate: Identity
    source_ids: list[str] = Field(default_factory=list, max_length=100)
    task_ids: list[str] = Field(min_length=1, max_length=500)
    protected_tasks: list[str] = Field(default_factory=list, max_length=500)
    max_calls: int = Field(ge=1, le=1000)
    max_seconds: int = Field(ge=1, le=3600)
    minimum_accuracy: float | None = Field(None, ge=0, le=1)
    maximum_cost_usd: float | None = Field(None, ge=0)
    require_human_review: Literal[True] = True

    @model_validator(mode='after')
    def configuration_integrity(self):
        adapters = {'MODEL': {'chat_completions', 'python_callback'},
                    'RAG': {'builtin_rag', 'http_agent_v2', 'python_callback'},
                    'AGENT': {'http_agent_v2', 'python_callback'}}
        if self.adapter not in adapters[self.system_type]:
            raise ValueError('Adapter does not support this system type')
        if len(set(self.task_ids)) != len(self.task_ids) or not set(self.protected_tasks) <= set(self.task_ids):
            raise ValueError('Tasks must be unique and protected tasks must be registered')
        return self


class EvaluationAdapter(Protocol):
    def evaluate(self, task_id: str, question: str) -> EvaluationResult:
        """Return a typed record through an independently authorized integration."""
