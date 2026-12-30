from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app.assistant.model import model_name
from app.assistant.skills import SKILLS, answer, disabled_skills
from app.core.context import CtxDep
from app.core.errors import not_found
from app.core.schemas import In, Ok, Out
from app.models import Conversation, Message
from app.search.service import Citation

router = APIRouter(prefix="/assistant", tags=["assistant"])


class TableOut(Out):
    columns: list[str]
    rows: list[list[str]]
    links: list[str]


class MessageOut(Out):
    id: str
    role: str
    body: str
    mode: str
    machine_written: bool
    table: TableOut | None
    citations: list[Citation]
    created_at: datetime


class ConversationOut(Out):
    id: str
    project_id: str
    title: str
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class SuggestionOut(Out):
    title: str
    prompt: str


class AssistantInfo(Out):
    model: str | None
    suggestions: list[SuggestionOut]


def _message(m: Message) -> MessageOut:
    return MessageOut(
        id=m.id, role=m.role, body=m.body, mode=m.mode, created_at=m.created_at,
        machine_written=m.role == "ASSISTANT" and m.mode not in {"RECORDS", "SEARCH"},
        table=TableOut(**m.table) if m.table else None, citations=[Citation(**c) for c in m.citations],
    )  # fmt: skip


def _detail(c: Conversation) -> ConversationDetail:
    return ConversationDetail(
        id=c.id, project_id=c.project_id, title=c.title, created_at=c.created_at,
        messages=[_message(m) for m in c.messages],
    )  # fmt: skip


def _own(ctx: CtxDep, conversation_id: str) -> Conversation:
    conversation = ctx.db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != ctx.user.id:
        raise not_found("Conversation")
    ctx.project(conversation.project_id)
    return conversation


@router.get("", response_model=AssistantInfo)
def info(ctx: CtxDep):
    off = disabled_skills(ctx)
    return AssistantInfo(
        model=model_name(),
        suggestions=[SuggestionOut(title=s.title, prompt=s.example) for s in SKILLS if s.key not in off],
    )


@router.get("/conversations", response_model=list[ConversationOut])
def conversations(project_id: str, ctx: CtxDep):
    ctx.project(project_id)
    return ctx.db.scalars(
        select(Conversation)
        .where(Conversation.project_id == project_id, Conversation.user_id == ctx.user.id)
        .order_by(Conversation.created_at.desc())
    )


class AskIn(In):
    project_id: str
    conversation_id: str | None = None
    text: str = Field(min_length=2, max_length=2000)


@router.post("/ask", response_model=ConversationDetail)
def ask(body: AskIn, ctx: CtxDep):
    ctx.project(body.project_id)
    if body.conversation_id:
        conversation = _own(ctx, body.conversation_id)
    else:
        conversation = Conversation(project_id=body.project_id, user_id=ctx.user.id, title=body.text[:80])
        ctx.db.add(conversation)
        ctx.db.flush()
    ctx.db.add(Message(conversation_id=conversation.id, role="USER", body=body.text))
    ctx.db.flush()
    reply = answer(ctx, conversation.project_id, body.text)
    ctx.db.add(
        Message(
            conversation_id=conversation.id, role="ASSISTANT", body=reply.body, mode=reply.mode,
            table=asdict(reply.table) if reply.table else None,
            citations=[c.model_dump() for c in reply.citations],
        )
    )  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(conversation)
    return _detail(conversation)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def conversation(conversation_id: str, ctx: CtxDep):
    return _detail(_own(ctx, conversation_id))


@router.delete("/conversations/{conversation_id}", response_model=Ok)
def delete_conversation(conversation_id: str, ctx: CtxDep):
    ctx.db.delete(_own(ctx, conversation_id))
    ctx.db.commit()
    return Ok()
