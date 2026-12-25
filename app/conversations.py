"""Saved chats. Each one belongs to one user."""
import time
import uuid

from fastapi import HTTPException

from app.db import Conversation, Session


def _own(s, user, cid) -> Conversation:
    row = s.get(Conversation, cid)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return row


def listing(user) -> list[dict]:
    with Session() as s:
        rows = s.query(Conversation).filter_by(user_id=user.id).order_by(Conversation.updated_at.desc())
        return [{"id": r.id, "title": r.title} for r in rows.limit(30)]


def load(user, cid: str | None, first_message: str = "") -> dict:
    with Session.begin() as s:
        if cid:
            row = _own(s, user, cid)
        else:
            row = Conversation(id=uuid.uuid4().hex, user_id=user.id, title=first_message[:40],
                               messages=[], history=[], pending=None, updated_at=time.time())
            s.add(row)
        return {"id": row.id, "messages": list(row.messages), "history": list(row.history),
                "pending": row.pending}


def save(user, chat: dict):
    with Session.begin() as s:
        row = _own(s, user, chat["id"])
        row.messages, row.history = chat["messages"], chat["history"]
        row.pending, row.updated_at = chat["pending"], time.time()


def delete(user, cid: str):
    with Session.begin() as s:
        s.delete(_own(s, user, cid))
