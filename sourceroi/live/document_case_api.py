"""Routes for project-local draft generation and case review."""
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from . import document_cases as cases


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    budget: int = Field(20, ge=1, le=100)
    priority_sources: list[str] = Field(default_factory=list, max_length=100)
    use_case: str = Field('', max_length=500)
    advanced: bool = False


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    case_id: str = Field(pattern=r'^[a-f0-9]{64}$')
    decision: Literal['approve', 'reject', 'edit']
    reviewer: str | None = Field(None, min_length=1, max_length=200)
    question: str | None = Field(None, min_length=1, max_length=6000)
    expected: str | None = Field(None, min_length=1, max_length=3000)
    rationale: str = Field('', max_length=2000)
    critical: bool | None = None


def register(app: FastAPI, config, secured: bool) -> None:
    @app.post('/api/v2/document-cases', status_code=201)
    def generate(params: GenerationRequest):
        cfg = config()
        return cases.save(cfg, cases.generate(cfg, **params.model_dump()))

    @app.get('/api/v2/document-cases/{revision}')
    def inspect(revision: str):
        return cases.get(config(), revision)

    @app.post('/api/v2/document-cases/{revision}/review', status_code=201)
    def review(revision: str, params: ReviewRequest, request: Request):
        cfg = config()
        fields = params.model_dump(exclude={'case_id', 'reviewer'})
        reviewer = params.reviewer
        if secured:
            actor = request.state.principal
            if actor['role'] not in ('reviewer', 'admin') or reviewer not in (None, actor['name']):
                raise HTTPException(403, 'Reviewer must match authenticated reviewer identity')
            reviewer = actor['name']
        result = cases.review(cfg, cases.get(cfg, revision), params.case_id,
                              reviewer=reviewer or '', **fields)
        return cases.save(cfg, result)

    @app.get('/api/v2/document-cases/{revision}/export')
    def export(revision: str):
        cfg = config()
        return {'schema_version': 1, 'revision': revision,
                'cases': cases.export(cfg, cases.get(cfg, revision))}
