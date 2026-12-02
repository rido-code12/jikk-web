from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.util import utcnow


class ApiToken(db.Model):
    """Token akses aplikasi Android. Yang disimpan hanya hash SHA-256-nya."""
    __tablename__ = "api_token"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    perangkat: Mapped[str] = mapped_column(String(80), default="")
    pw_tail: Mapped[str] = mapped_column(String(12))  # token mati bila password diganti
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(default=None)
    expires_at: Mapped[datetime]
    dicabut: Mapped[bool] = mapped_column(default=False)

    user = relationship("User")
