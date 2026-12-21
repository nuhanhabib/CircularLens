import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.answering.service import AnswerService, AnswerUnavailableError
from app.api.deps import AppSettings, CurrentUser, DbSession, Limiter
from app.api.rate_limiting import enforce_rate_limit
from app.schemas.chat import (
    AskRequest,
    AskResponse,
    ConversationOut,
    ConversationSummary,
    MessageOut,
    UsageOut,
)
from app.services import conversations as convo
from app.services.usage import next_reset, record_usage, tokens_used, usage_today

router = APIRouter(tags=["chat"])

NOT_FOUND = "Conversation not found."


@router.post("/chat")
async def ask(
    body: AskRequest,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    limiter: Limiter,
    settings: AppSettings,
) -> AskResponse:
    if len(body.question) > settings.max_question_chars:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Questions can be up to {settings.max_question_chars} characters.",
        )
    await enforce_rate_limit(
        limiter,
        "question",
        f"user:{user.id}",
        settings.question_max_attempts,
        settings.question_window_seconds,
    )
    today = await usage_today(db, settings, user.id)
    if tokens_used(today) >= settings.daily_token_limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You have reached today's usage limit. It resets at midnight "
            f"({settings.usage_timezone}).",
        )

    if body.conversation_id is not None:
        conversation = await convo.get_conversation(db, user.id, body.conversation_id)
        if conversation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
        earlier = await convo.recent_questions(db, user.id, conversation.id)
    else:
        conversation = None
        earlier = []

    service: AnswerService = request.app.state.answer_service
    try:
        outcome = await service.answer(db, user.id, body.question, earlier, body.document_ids)
    except AnswerUnavailableError as exc:
        # Tokens already spent still count towards the limit.
        await record_usage(db, settings, user.id, exc.usage)
        await db.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="An answer could not be produced right now. Please try again.",
        ) from None

    if conversation is None:
        conversation = await convo.start_conversation(db, user.id, body.question)
    question, answer = await convo.add_exchange(db, conversation, body.question, outcome.answer)
    await record_usage(db, settings, user.id, outcome.usage, questions=1)
    await db.commit()
    return AskResponse(
        conversation=ConversationSummary.model_validate(conversation),
        question=MessageOut.model_validate(question),
        answer=MessageOut.model_validate(answer),
    )


@router.get("/conversations")
async def list_conversations(user: CurrentUser, db: DbSession) -> list[ConversationSummary]:
    return [
        ConversationSummary.model_validate(c) for c in await convo.list_conversations(db, user.id)
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ConversationOut:
    conversation = await convo.get_conversation(db, user.id, conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    messages = await convo.list_messages(db, user.id, conversation.id)
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        updated_at=conversation.updated_at,
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> Response:
    if not await convo.delete_conversation(db, user.id, conversation_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/usage/today")
async def get_usage(user: CurrentUser, db: DbSession, settings: AppSettings) -> UsageOut:
    row = await usage_today(db, settings, user.id)
    return UsageOut(
        day=row.day.isoformat(),
        tokens_used=tokens_used(row),
        token_limit=settings.daily_token_limit,
        questions=int(row.questions),
        cost_usd=f"{row.cost_usd:.6f}",
        resets_at=next_reset(settings),
    )
