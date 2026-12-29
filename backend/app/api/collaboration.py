"""只能由本人触发。这里没有创建、修改或审批原工单的入口。"""

import asyncio

from fastapi import APIRouter, Request

from ..schemas.collaboration import (
    FlowHistory,
    ReviewList,
    ReviewRecord,
    Revision,
    RunReview,
    SaveFlow,
)
from ..schemas.contracts import Id
from ..services import reviews
from ..services.auth import User
from ..workflows import collaboration

router = APIRouter(tags=["collaboration"])


@router.get("/review/workflow", operation_id="reviewWorkflow")
def workflow(request: Request, user: User) -> FlowHistory:
    return reviews.history(request.state.db, user)


@router.post("/review/workflow", operation_id="saveReviewWorkflow", status_code=201)
def save(request: Request, user: User, body: SaveFlow) -> Revision:
    return reviews.save(request.state.db, user, body)


@router.get("/tickets/{id}/reviews", operation_id="listReviews")
def records(id: Id, request: Request, user: User) -> ReviewList:
    return reviews.past(request.state.db, user, id)


@router.post("/tickets/{id}/reviews", operation_id="reviewTicket", status_code=201)
async def run(id: Id, body: RunReview, request: Request, user: User) -> ReviewRecord:
    db = request.state.db
    async with request.app.state.review_slots:
        ticket, revision = await asyncio.to_thread(reviews.begin, db, user, id, body)
        result = await collaboration.execute(ticket, revision, body, request.app.state.config)
        await asyncio.to_thread(reviews.publish, db, user, ticket, result)
        return result
