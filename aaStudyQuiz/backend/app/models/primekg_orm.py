"""
PrimeKG ORM models for the local SQLite store. Separate DeclarativeBase
from app.models.orm.Base (the Postgres one) so PrimeKGSQLiteBase.metadata
.create_all() only creates these two tables against the SQLite engine -
it never touches ResourceChunk's pgvector column, which SQLite can't
represent.
"""
from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class PrimeKGSQLiteBase(DeclarativeBase):
    pass


class PrimeKGNode(PrimeKGSQLiteBase):
    __tablename__ = "primekg_node"

    node_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    node_id: Mapped[str] = mapped_column(Text, nullable=False)
    node_type: Mapped[str] = mapped_column(Text, nullable=False)
    node_name: Mapped[str] = mapped_column(Text, nullable=False)
    node_source: Mapped[str | None] = mapped_column(Text, nullable=True)


class PrimeKGEdge(PrimeKGSQLiteBase):
    __tablename__ = "primekg_edge"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    relation: Mapped[str] = mapped_column(Text, nullable=False)
    display_relation: Mapped[str | None] = mapped_column(Text, nullable=True)
    x_index: Mapped[int] = mapped_column(Integer, ForeignKey("primekg_node.node_index"), nullable=False)
    y_index: Mapped[int] = mapped_column(Integer, ForeignKey("primekg_node.node_index"), nullable=False)
