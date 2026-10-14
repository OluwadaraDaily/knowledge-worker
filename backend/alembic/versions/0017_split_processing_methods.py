"""Split processing methods from document chunk sets."""

from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0017_split_processing_methods"
down_revision = "0016_add_sync_run_progress_counts"
branch_labels = None
depends_on = None


def _method_name(plan_name: str, method_id: UUID, suffix: str) -> str:
    return f"{plan_name[:80]}-{method_id.hex[:8]}-{suffix}"


def upgrade() -> None:
    op.create_table(
        "chunking_methods",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("method", sa.String(50), nullable=False),
        sa.Column("chunk_size", sa.Integer),
        sa.Column("chunk_overlap", sa.Integer),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "chunk_size IS NULL OR chunk_size > 0",
            name="ck_chunking_methods_size_positive",
        ),
        sa.CheckConstraint(
            "chunk_overlap IS NULL OR chunk_overlap >= 0",
            name="ck_chunking_methods_overlap_nonnegative",
        ),
        sa.CheckConstraint(
            "chunk_size IS NULL OR chunk_overlap IS NULL OR chunk_overlap < chunk_size",
            name="ck_chunking_methods_overlap_smaller_than_size",
        ),
        sa.UniqueConstraint("name", name="uq_chunking_methods_name"),
    )
    op.create_table(
        "embedding_methods",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("dimensions", sa.Integer, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "dimensions > 0",
            name="ck_embedding_methods_dimensions_positive",
        ),
        sa.UniqueConstraint("name", name="uq_embedding_methods_name"),
    )

    op.add_column(
        "index_configs",
        sa.Column("chunking_method_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "index_configs",
        sa.Column("embedding_method_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT id, name, chunking_strategy, chunk_size, chunk_overlap,
                   embedding_model, embedding_dimensions
            FROM index_configs
            ORDER BY id
            """
        )
    ).mappings().all()
    chunking_ids: dict[tuple[object, object, object], UUID] = {}
    embedding_ids: dict[tuple[object, object], UUID] = {}
    for row in rows:
        chunking_key = (row["chunking_strategy"], row["chunk_size"], row["chunk_overlap"])
        chunking_id = chunking_ids.get(chunking_key)
        if chunking_id is None:
            chunking_id = uuid4()
            chunking_ids[chunking_key] = chunking_id
            connection.execute(
                sa.text(
                    """
                    INSERT INTO chunking_methods
                        (id, name, method, chunk_size, chunk_overlap)
                    VALUES (:id, :name, :method, :chunk_size, :chunk_overlap)
                    """
                ),
                {
                    "id": chunking_id,
                    "name": _method_name(str(row["name"]), chunking_id, "chunks"),
                    "method": row["chunking_strategy"],
                    "chunk_size": row["chunk_size"],
                    "chunk_overlap": row["chunk_overlap"],
                },
            )

        embedding_key = (row["embedding_model"], row["embedding_dimensions"])
        embedding_id = embedding_ids.get(embedding_key)
        if embedding_id is None:
            embedding_id = uuid4()
            embedding_ids[embedding_key] = embedding_id
            connection.execute(
                sa.text(
                    """
                    INSERT INTO embedding_methods (id, name, model, dimensions)
                    VALUES (:id, :name, :model, :dimensions)
                    """
                ),
                {
                    "id": embedding_id,
                    "name": _method_name(str(row["name"]), embedding_id, "embeddings"),
                    "model": row["embedding_model"],
                    "dimensions": row["embedding_dimensions"],
                },
            )

        connection.execute(
            sa.text(
                """
                UPDATE index_configs
                SET chunking_method_id = :chunking_method_id,
                    embedding_method_id = :embedding_method_id
                WHERE id = :id
                """
            ),
            {
                "id": row["id"],
                "chunking_method_id": chunking_id,
                "embedding_method_id": embedding_id,
            },
        )

    op.alter_column("index_configs", "chunking_method_id", nullable=False)
    op.alter_column("index_configs", "embedding_method_id", nullable=False)
    op.create_foreign_key(
        "fk_processing_plans_chunking_method",
        "index_configs",
        "chunking_methods",
        ["chunking_method_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_processing_plans_embedding_method",
        "index_configs",
        "embedding_methods",
        ["embedding_method_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    connection.execute(
        sa.text(
            """
            UPDATE index_configs
            SET is_active = FALSE
            WHERE is_active IS TRUE
              AND id <> (
                  SELECT id FROM index_configs
                  WHERE is_active IS TRUE
                  ORDER BY created_at, id
                  LIMIT 1
              )
            """
        )
    )

    op.drop_constraint(
        "document_indexes_index_config_id_fkey",
        "document_indexes",
        type_="foreignkey",
    )
    op.rename_table("index_configs", "processing_plans")
    op.alter_column("processing_plans", "retrieval_config", new_column_name="retrieval_settings")
    op.execute(
        "ALTER TABLE processing_plans RENAME CONSTRAINT uq_index_configs_name "
        "TO uq_processing_plans_name"
    )
    for constraint in (
        "ck_index_configs_chunk_size_positive",
        "ck_index_configs_chunk_overlap_nonnegative",
        "ck_index_configs_overlap_smaller_than_size",
    ):
        op.drop_constraint(constraint, "processing_plans", type_="check")
    op.drop_column("processing_plans", "chunking_strategy")
    op.drop_column("processing_plans", "chunk_size")
    op.drop_column("processing_plans", "chunk_overlap")
    op.drop_column("processing_plans", "embedding_model")
    op.drop_column("processing_plans", "embedding_dimensions")

    op.rename_table("document_indexes", "document_chunk_sets")
    op.alter_column(
        "document_chunk_sets",
        "index_config_id",
        new_column_name="processing_plan_id",
    )
    op.drop_constraint(
        "uq_document_indexes_content_version",
        "document_chunk_sets",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_document_chunk_sets_content_version",
        "document_chunk_sets",
        ["document_id", "processing_plan_id", "content_hash"],
    )
    op.drop_index("ix_document_indexes_document_id", table_name="document_chunk_sets")
    op.drop_index("ix_document_indexes_index_config_id", table_name="document_chunk_sets")
    op.create_index(
        "ix_document_chunk_sets_document_id", "document_chunk_sets", ["document_id"]
    )
    op.create_index(
        "ix_document_chunk_sets_processing_plan_id",
        "document_chunk_sets",
        ["processing_plan_id"],
    )
    op.create_foreign_key(
        "fk_document_chunk_sets_processing_plan",
        "document_chunk_sets",
        "processing_plans",
        ["processing_plan_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint("chunks_document_index_id_fkey", "chunks", type_="foreignkey")
    op.drop_constraint("uq_chunks_index_number", "chunks", type_="unique")
    op.drop_index("ix_chunks_document_index_id", table_name="chunks")
    op.alter_column("chunks", "document_index_id", new_column_name="document_chunk_set_id")
    op.create_foreign_key(
        "fk_chunks_document_chunk_set",
        "chunks",
        "document_chunk_sets",
        ["document_chunk_set_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_chunks_chunk_set_number",
        "chunks",
        ["document_chunk_set_id", "chunk_number"],
    )
    op.create_index(
        "ix_chunks_document_chunk_set_id", "chunks", ["document_chunk_set_id"]
    )

    op.create_index(
        "uq_processing_plans_one_active",
        "processing_plans",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION reject_processing_plan_definition_update()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF NEW.name IS DISTINCT FROM OLD.name
               OR NEW.chunking_method_id IS DISTINCT FROM OLD.chunking_method_id
               OR NEW.embedding_method_id IS DISTINCT FROM OLD.embedding_method_id
               OR NEW.retrieval_settings IS DISTINCT FROM OLD.retrieval_settings
            THEN
                RAISE EXCEPTION 'Processing plan definitions are immutable';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER processing_plans_definition_immutable
        BEFORE UPDATE ON processing_plans
        FOR EACH ROW EXECUTE FUNCTION reject_processing_plan_definition_update();

        CREATE OR REPLACE FUNCTION reject_processing_method_update()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'Processing method definitions are immutable';
            END IF;
            RETURN OLD;
        END;
        $$;
        CREATE TRIGGER chunking_methods_definition_immutable
        BEFORE UPDATE ON chunking_methods
        FOR EACH ROW EXECUTE FUNCTION reject_processing_method_update();
        CREATE TRIGGER embedding_methods_definition_immutable
        BEFORE UPDATE ON embedding_methods
        FOR EACH ROW EXECUTE FUNCTION reject_processing_method_update();
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER chunking_methods_definition_immutable ON chunking_methods;
        DROP TRIGGER embedding_methods_definition_immutable ON embedding_methods;
        DROP TRIGGER processing_plans_definition_immutable ON processing_plans;
        DROP FUNCTION reject_processing_method_update();
        DROP FUNCTION reject_processing_plan_definition_update();
        """
    )
    op.drop_index("uq_processing_plans_one_active", table_name="processing_plans")

    op.drop_constraint("fk_chunks_document_chunk_set", "chunks", type_="foreignkey")
    op.drop_constraint("uq_chunks_chunk_set_number", "chunks", type_="unique")
    op.drop_index("ix_chunks_document_chunk_set_id", table_name="chunks")
    op.alter_column("chunks", "document_chunk_set_id", new_column_name="document_index_id")
    op.create_unique_constraint(
        "uq_chunks_index_number", "chunks", ["document_index_id", "chunk_number"]
    )
    op.create_index("ix_chunks_document_index_id", "chunks", ["document_index_id"])

    op.drop_constraint(
        "fk_document_chunk_sets_processing_plan",
        "document_chunk_sets",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_document_chunk_sets_content_version",
        "document_chunk_sets",
        type_="unique",
    )
    op.drop_index("ix_document_chunk_sets_document_id", table_name="document_chunk_sets")
    op.drop_index(
        "ix_document_chunk_sets_processing_plan_id", table_name="document_chunk_sets"
    )
    op.rename_table("document_chunk_sets", "document_indexes")
    op.alter_column(
        "document_indexes",
        "processing_plan_id",
        new_column_name="index_config_id",
    )
    op.create_unique_constraint(
        "uq_document_indexes_content_version",
        "document_indexes",
        ["document_id", "index_config_id", "content_hash"],
    )
    op.create_index("ix_document_indexes_document_id", "document_indexes", ["document_id"])
    op.create_index(
        "ix_document_indexes_index_config_id", "document_indexes", ["index_config_id"]
    )

    op.add_column("processing_plans", sa.Column("chunking_strategy", sa.String(50)))
    op.add_column("processing_plans", sa.Column("chunk_size", sa.Integer))
    op.add_column("processing_plans", sa.Column("chunk_overlap", sa.Integer))
    op.add_column("processing_plans", sa.Column("embedding_model", sa.String(255)))
    op.add_column("processing_plans", sa.Column("embedding_dimensions", sa.Integer))
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            UPDATE processing_plans p
            SET chunking_strategy = c.method,
                chunk_size = c.chunk_size,
                chunk_overlap = c.chunk_overlap,
                embedding_model = e.model,
                embedding_dimensions = e.dimensions
            FROM chunking_methods c, embedding_methods e
            WHERE p.chunking_method_id = c.id
              AND p.embedding_method_id = e.id
            """
        )
    )
    op.alter_column("processing_plans", "chunking_strategy", nullable=False)
    op.alter_column("processing_plans", "embedding_model", nullable=False)
    op.alter_column("processing_plans", "embedding_dimensions", nullable=False)
    op.drop_constraint(
        "fk_processing_plans_chunking_method", "processing_plans", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_processing_plans_embedding_method", "processing_plans", type_="foreignkey"
    )
    op.drop_column("processing_plans", "chunking_method_id")
    op.drop_column("processing_plans", "embedding_method_id")
    op.alter_column("processing_plans", "retrieval_settings", new_column_name="retrieval_config")
    op.execute(
        "ALTER TABLE processing_plans RENAME CONSTRAINT uq_processing_plans_name "
        "TO uq_index_configs_name"
    )
    op.create_check_constraint(
        "ck_index_configs_chunk_size_positive",
        "processing_plans",
        "chunk_size IS NULL OR chunk_size > 0",
    )
    op.create_check_constraint(
        "ck_index_configs_chunk_overlap_nonnegative",
        "processing_plans",
        "chunk_overlap IS NULL OR chunk_overlap >= 0",
    )
    op.create_check_constraint(
        "ck_index_configs_overlap_smaller_than_size",
        "processing_plans",
        "chunk_size IS NULL OR chunk_overlap IS NULL OR chunk_overlap < chunk_size",
    )
    op.rename_table("processing_plans", "index_configs")
    op.create_foreign_key(
        "chunks_document_index_id_fkey",
        "chunks",
        "document_indexes",
        ["document_index_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "document_indexes_index_config_id_fkey",
        "document_indexes",
        "index_configs",
        ["index_config_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_table("embedding_methods")
    op.drop_table("chunking_methods")
