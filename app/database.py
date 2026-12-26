from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

engine = create_engine("postgresql+psycopg:///products_db")


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def create_auth_tables() -> None:
    from app.models import APIKey, Base, User

    Base.metadata.create_all(
        engine,
        tables=[User.__table__, APIKey.__table__],
    )
