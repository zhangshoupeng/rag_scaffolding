import math

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from rag_scaffolding.api.dependencies import EditorDep, PrincipalDep, SessionDep
from rag_scaffolding.models.entities import (
    EvaluationCase,
    EvaluationDataset,
    EvaluationRun,
    Feedback,
    RagApp,
)
from rag_scaffolding.schemas.api import (
    EvaluationCaseCreate,
    EvaluationCaseResponse,
    EvaluationDatasetCreate,
    EvaluationDatasetResponse,
    EvaluationRunRequest,
    EvaluationRunResponse,
    FeedbackRequest,
    FeedbackResponse,
)
from rag_scaffolding.services.retrieval import retrieve

router = APIRouter(tags=["evaluations"])


@router.get("/evaluation-datasets", response_model=list[EvaluationDatasetResponse])
async def list_datasets(session: SessionDep, principal: PrincipalDep) -> list[EvaluationDataset]:
    return list(
        (
            await session.scalars(
                select(EvaluationDataset)
                .where(EvaluationDataset.tenant_id == principal.tenant_id)
                .order_by(EvaluationDataset.created_at.desc())
            )
        ).all()
    )


@router.post(
    "/evaluation-datasets",
    response_model=EvaluationDatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_dataset(
    payload: EvaluationDatasetCreate, session: SessionDep, principal: EditorDep
) -> EvaluationDataset:
    item = EvaluationDataset(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.post(
    "/evaluation-datasets/{dataset_id}/cases",
    response_model=EvaluationCaseResponse,
    status_code=201,
)
async def create_case(
    dataset_id: str,
    payload: EvaluationCaseCreate,
    session: SessionDep,
    principal: EditorDep,
) -> EvaluationCase:
    dataset = await session.scalar(
        select(EvaluationDataset).where(
            EvaluationDataset.id == dataset_id,
            EvaluationDataset.tenant_id == principal.tenant_id,
        )
    )
    if not dataset:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    item = EvaluationCase(
        tenant_id=principal.tenant_id, dataset_id=dataset_id, **payload.model_dump()
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.post(
    "/evaluation-datasets/{dataset_id}/runs",
    response_model=EvaluationRunResponse,
    status_code=201,
)
async def run_evaluation(
    dataset_id: str,
    payload: EvaluationRunRequest,
    session: SessionDep,
    principal: EditorDep,
) -> EvaluationRun:
    app = await session.scalar(
        select(RagApp).where(
            RagApp.id == payload.rag_app_id, RagApp.tenant_id == principal.tenant_id
        )
    )
    cases = (
        await session.scalars(
            select(EvaluationCase).where(
                EvaluationCase.dataset_id == dataset_id,
                EvaluationCase.tenant_id == principal.tenant_id,
            )
        )
    ).all()
    if not app:
        raise HTTPException(status_code=404, detail="RAG app not found")
    if not cases:
        raise HTTPException(status_code=400, detail="Evaluation dataset has no cases")
    run = EvaluationRun(
        tenant_id=principal.tenant_id,
        dataset_id=dataset_id,
        rag_app_id=app.id,
        status="running",
        config_snapshot={
            "app_version": app.version,
            "retrieval_config": app.retrieval_config,
            "chat_model": app.chat_model,
        },
    )
    session.add(run)
    await session.flush()
    recalls: list[float] = []
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []
    for case in cases:
        results = await retrieve(
            session, tenant_id=principal.tenant_id, app=app, query=case.question
        )
        relevant = set(case.relevant_document_ids)
        hits = [1 if item.document_id in relevant else 0 for item in results]
        recalls.append(
            1.0
            if not relevant
            else len({item.document_id for item in results} & relevant) / len(relevant)
        )
        first = next((index for index, hit in enumerate(hits, start=1) if hit), None)
        reciprocal_ranks.append(1 / first if first else 0)
        dcg = sum(hit / math.log2(index + 1) for index, hit in enumerate(hits, start=1))
        ideal_count = min(len(relevant), len(results))
        ideal = sum(1 / math.log2(index + 1) for index in range(1, ideal_count + 1))
        ndcgs.append(dcg / ideal if ideal else 1.0)
    run.metrics = {
        "cases": len(cases),
        "recall_at_k": sum(recalls) / len(recalls),
        "mrr": sum(reciprocal_ranks) / len(reciprocal_ranks),
        "ndcg": sum(ndcgs) / len(ndcgs),
    }
    run.status = "completed"
    await session.commit()
    await session.refresh(run)
    return run


@router.put("/messages/{message_id}/feedback", response_model=FeedbackResponse)
async def upsert_feedback(
    message_id: str,
    payload: FeedbackRequest,
    session: SessionDep,
    principal: PrincipalDep,
) -> Feedback:
    item = await session.scalar(
        select(Feedback).where(
            Feedback.message_id == message_id,
            Feedback.user_id == principal.user_id,
            Feedback.tenant_id == principal.tenant_id,
        )
    )
    if item:
        item.rating = payload.rating
        item.comment = payload.comment
    else:
        item = Feedback(
            tenant_id=principal.tenant_id,
            message_id=message_id,
            user_id=principal.user_id,
            **payload.model_dump(),
        )
        session.add(item)
    await session.commit()
    await session.refresh(item)
    return item
