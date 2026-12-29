"""In-app product feedback and administrator inbox."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.auth import get_current_user, require_role
from app.database import get_db
from app.models import UserRole
from app.postgres.database import get_postgres_session
from app.postgres.models import ApplicationDocument

router = APIRouter()


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    topic: Literal["AI results", "Usability", "Technical issue", "Suggestion"]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


@router.post("/feedback", status_code=201)
async def submit_feedback(payload: Feedback, user: dict = Depends(get_current_user)):
    await get_db().feedback.insert_one({
        **payload.model_dump(),
        "author_id": str(user["_id"]),
        "name": user.get("str_name", ""),
        "login": user.get("str_login_id", ""),
    })
    return {"submitted": True}


@router.get("/admin/feedback", dependencies=[Depends(require_role(UserRole.ADMIN))])
async def list_feedback(response: Response, skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    response.headers["Cache-Control"] = "no-store"
    # Page by insertion time in SQL so only the current page of messages is loaded.
    doc = ApplicationDocument
    query = (
        select(doc.dict_document, doc.dt_created_at)
        .where(doc.str_collection == "feedback")
        .order_by(doc.dt_created_at.desc(), doc.str_id.desc())
        .offset(skip).limit(limit + 1)
    )
    async with get_postgres_session() as session:
        rows = (await session.execute(query)).all()
    return {
        "items": [{**data, "created_at": created} for data, created in rows[:limit]],
        "has_more": len(rows) > limit,
    }
