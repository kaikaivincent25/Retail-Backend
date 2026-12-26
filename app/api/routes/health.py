from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import settings

router = APIRouter(tags=["Health"])


def require_internal_health_token(x_health_token: str | None = Header(default=None)) -> None:
    """Keep database/schema details off the public internet in production."""
    if settings.ENVIRONMENT.lower() not in {"production", "prod"}:
        return
    if not settings.HEALTHCHECK_TOKEN or x_health_token != settings.HEALTHCHECK_TOKEN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.get("/health/db", dependencies=[Depends(require_internal_health_token)])
def db_health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@router.get("/health/ready", dependencies=[Depends(require_internal_health_token)])
def readiness_check(db: Session = Depends(get_db)):
    """Verify that the schema required by authentication is available."""
    db.execute(text("SELECT id, password_hash, role, is_active FROM users LIMIT 1"))
    return {"status": "ok", "database": "ready"}
