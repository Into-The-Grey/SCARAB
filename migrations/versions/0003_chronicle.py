"""Add immutable Chronicle history, research revisions, and audit metadata."""

import hashlib
import json
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0003_chronicle"
down_revision = "0002_repository"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("scripts") as batch:
        batch.add_column(
            sa.Column("supported_boards", sa.Text(), nullable=False, server_default="[]")
        )
        batch.add_column(
            sa.Column("required_libraries", sa.Text(), nullable=False, server_default="[]")
        )
        batch.add_column(
            sa.Column("expected_behavior", sa.Text(), nullable=False, server_default="")
        )

    with op.batch_alter_table("script_revisions") as batch:
        batch.add_column(sa.Column("previous_revision_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("author_label", sa.String(length=120), nullable=True))
        batch.add_column(
            sa.Column(
                "creation_reason", sa.String(length=32), nullable=False, server_default="legacy"
            )
        )
        batch.add_column(sa.Column("restoration_source_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("metadata_checksum", sa.String(length=64), nullable=True))
        batch.create_foreign_key(
            "fk_script_revisions_previous",
            "script_revisions",
            ["previous_revision_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_script_revisions_restoration_source",
            "script_revisions",
            ["restoration_source_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.execute(
        """
        UPDATE script_revisions AS current
        SET previous_revision_id = (
            SELECT previous.id
            FROM script_revisions AS previous
            WHERE previous.script_id = current.script_id
              AND previous.revision_number = current.revision_number - 1
        )
        """
    )

    with op.batch_alter_table("research_records") as batch:
        batch.add_column(
            sa.Column("current_revision", sa.Integer(), nullable=False, server_default="1")
        )

    op.create_table(
        "research_revisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("research_record_id", sa.String(length=36), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("previous_revision_id", sa.String(length=36), nullable=True),
        sa.Column("creation_reason", sa.String(length=32), nullable=False),
        sa.Column("restoration_source_id", sa.String(length=36), nullable=True),
        sa.Column("author_label", sa.String(length=120), nullable=True),
        sa.Column("metadata_snapshot", sa.Text(), nullable=False),
        sa.Column("metadata_checksum", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_summary", sa.String(length=500), nullable=False),
        sa.ForeignKeyConstraint(
            ["research_record_id"], ["research_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["previous_revision_id"], ["research_revisions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["restoration_source_id"], ["research_revisions.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "research_record_id", "revision_number", name="uq_research_revision_number"
        ),
    )
    op.create_index("ix_research_revisions_record_id", "research_revisions", ["research_record_id"])
    connection = op.get_bind()
    existing_research = connection.execute(
        sa.text(
            "SELECT id, title, description, observed_behavior, risk_level, reference_urls, "
            "attack_ids, defensive_observations, detection_considerations, mitigation_notes, "
            "review_status, research_restrictions, created_at "
            "FROM research_records ORDER BY id"
        )
    ).mappings()
    for record in existing_research:
        metadata = {
            "title": record["title"],
            "description": record["description"],
            "observed_behavior": record["observed_behavior"],
            "risk_level": record["risk_level"],
            "reference_urls": json.loads(record["reference_urls"]),
            "attack_ids": json.loads(record["attack_ids"]),
            "defensive_observations": record["defensive_observations"],
            "detection_considerations": record["detection_considerations"],
            "mitigation_notes": record["mitigation_notes"],
            "review_status": record["review_status"],
            "research_restrictions": record["research_restrictions"],
        }
        snapshot = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        connection.execute(
            sa.text(
                "INSERT INTO research_revisions "
                "(id, research_record_id, revision_number, previous_revision_id, "
                "creation_reason, restoration_source_id, author_label, metadata_snapshot, "
                "metadata_checksum, created_at, change_summary) "
                "VALUES (:id, :record_id, 1, NULL, 'migration', NULL, NULL, :snapshot, "
                ":checksum, :created_at, 'Migrated existing research documentation')"
            ),
            {
                "id": str(uuid4()),
                "record_id": record["id"],
                "snapshot": snapshot,
                "checksum": hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
                "created_at": record["created_at"],
            },
        )

    op.create_table(
        "revision_titles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("script_revision_id", sa.String(length=36), nullable=True),
        sa.Column("research_revision_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_titles_single_target",
        ),
        sa.ForeignKeyConstraint(
            ["script_revision_id"], ["script_revisions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["research_revision_id"], ["research_revisions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("script_revision_id", name="uq_revision_titles_script"),
        sa.UniqueConstraint("research_revision_id", name="uq_revision_titles_research"),
    )

    op.create_table(
        "history_checkpoints",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("record_type", sa.String(length=16), nullable=False),
        sa.Column("script_id", sa.String(length=36), nullable=True),
        sa.Column("research_record_id", sa.String(length=36), nullable=True),
        sa.Column("script_revision_id", sa.String(length=36), nullable=True),
        sa.Column("research_revision_id", sa.String(length=36), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("annotation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(record_type = 'script' AND script_id IS NOT NULL AND "
            "research_record_id IS NULL AND script_revision_id IS NOT NULL AND "
            "research_revision_id IS NULL) OR "
            "(record_type = 'research' AND research_record_id IS NOT NULL AND "
            "script_id IS NULL AND research_revision_id IS NOT NULL AND "
            "script_revision_id IS NULL)",
            name="ck_history_checkpoints_target",
        ),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["research_record_id"], ["research_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["script_revision_id"], ["script_revisions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["research_revision_id"], ["research_revisions.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_history_checkpoints_script", "history_checkpoints", ["script_id"])
    op.create_index(
        "ix_history_checkpoints_research", "history_checkpoints", ["research_record_id"]
    )
    op.create_index(
        "uq_history_checkpoints_script_name",
        "history_checkpoints",
        ["script_id", sa.text("lower(name)")],
        unique=True,
        sqlite_where=sa.text("script_id IS NOT NULL"),
    )
    op.create_index(
        "uq_history_checkpoints_research_name",
        "history_checkpoints",
        ["research_record_id", sa.text("lower(name)")],
        unique=True,
        sqlite_where=sa.text("research_record_id IS NOT NULL"),
    )

    op.create_table(
        "revision_bookmarks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("script_revision_id", sa.String(length=36), nullable=True),
        sa.Column("research_revision_id", sa.String(length=36), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_bookmarks_target",
        ),
        sa.ForeignKeyConstraint(
            ["script_revision_id"], ["script_revisions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["research_revision_id"], ["research_revisions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("script_revision_id", name="uq_revision_bookmark_script"),
        sa.UniqueConstraint("research_revision_id", name="uq_revision_bookmark_research"),
    )
    op.create_index("ix_revision_bookmarks_created", "revision_bookmarks", ["created_at"])

    op.create_table(
        "revision_annotations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("script_revision_id", sa.String(length=36), nullable=True),
        sa.Column("research_revision_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author_label", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_annotations_target",
        ),
        sa.ForeignKeyConstraint(
            ["script_revision_id"], ["script_revisions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["research_revision_id"], ["research_revisions.id"], ondelete="CASCADE"
        ),
    )
    op.create_index(
        "ix_revision_annotations_script", "revision_annotations", ["script_revision_id"]
    )
    op.create_index(
        "ix_revision_annotations_research", "revision_annotations", ["research_revision_id"]
    )

    with op.batch_alter_table("audit_events") as batch:
        batch.add_column(sa.Column("event_category", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("action", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("record_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("revision_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("severity", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("result", sa.String(length=24), nullable=True))
    op.execute(
        """
        UPDATE audit_events
        SET event_category = CASE
                WHEN event_type LIKE 'research-%' THEN 'Documentation'
                WHEN event_type LIKE '%revision%' THEN 'Revision'
                WHEN event_type LIKE '%classification%' THEN 'Classification'
                WHEN event_type LIKE '%review%' THEN 'Review'
                WHEN event_type LIKE '%draft%' THEN 'Recovery'
                WHEN event_type LIKE '%import%' THEN 'Import'
                WHEN event_type LIKE '%export%' THEN 'Export'
                WHEN event_type LIKE '%setting%' THEN 'Settings'
                WHEN event_type LIKE 'record-%' OR event_type LIKE 'category-%'
                    OR event_type LIKE 'tag-%' THEN 'Repository'
                ELSE 'Application'
            END,
            action = event_type,
            severity = 'info',
            result = 'success'
        """
    )

    for table, immutable_columns, prefix in (
        (
            "script_revisions",
            (
                "id",
                "script_id",
                "revision_number",
                "previous_revision_id",
                "author_label",
                "creation_reason",
                "restoration_source_id",
                "source_snapshot",
                "metadata_snapshot",
                "created_at",
                "change_summary",
                "content_checksum",
                "metadata_checksum",
            ),
            "script",
        ),
        (
            "research_revisions",
            (
                "id",
                "research_record_id",
                "revision_number",
                "previous_revision_id",
                "creation_reason",
                "restoration_source_id",
                "author_label",
                "metadata_snapshot",
                "metadata_checksum",
                "created_at",
                "change_summary",
            ),
            "research",
        ),
    ):
        changed = " OR ".join(f"NEW.{column} IS NOT OLD.{column}" for column in immutable_columns)
        op.execute(
            f"""
            CREATE TRIGGER {prefix}_revisions_immutable
            BEFORE UPDATE ON {table}
            WHEN {changed}
            BEGIN
                SELECT RAISE(ABORT, 'historical revisions are immutable');
            END
            """
        )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS research_revisions_immutable")
    op.execute("DROP TRIGGER IF EXISTS script_revisions_immutable")
    op.drop_index("ix_revision_annotations_research", table_name="revision_annotations")
    op.drop_index("ix_revision_annotations_script", table_name="revision_annotations")
    op.drop_table("revision_annotations")
    op.drop_index("ix_revision_bookmarks_created", table_name="revision_bookmarks")
    op.drop_table("revision_bookmarks")
    op.drop_index("uq_history_checkpoints_research_name", table_name="history_checkpoints")
    op.drop_index("uq_history_checkpoints_script_name", table_name="history_checkpoints")
    op.drop_index("ix_history_checkpoints_research", table_name="history_checkpoints")
    op.drop_index("ix_history_checkpoints_script", table_name="history_checkpoints")
    op.drop_table("history_checkpoints")
    op.drop_table("revision_titles")
    op.drop_index("ix_research_revisions_record_id", table_name="research_revisions")
    op.drop_table("research_revisions")
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_column("result")
        batch.drop_column("severity")
        batch.drop_column("revision_id")
        batch.drop_column("record_id")
        batch.drop_column("action")
        batch.drop_column("event_category")
    with op.batch_alter_table("research_records") as batch:
        batch.drop_column("current_revision")
    with op.batch_alter_table("script_revisions") as batch:
        batch.drop_constraint("fk_script_revisions_restoration_source", type_="foreignkey")
        batch.drop_constraint("fk_script_revisions_previous", type_="foreignkey")
        batch.drop_column("metadata_checksum")
        batch.drop_column("restoration_source_id")
        batch.drop_column("creation_reason")
        batch.drop_column("author_label")
        batch.drop_column("previous_revision_id")
    op.execute("DROP TRIGGER IF EXISTS categories_restricted_update")
    op.execute("DROP TRIGGER IF EXISTS scripts_restricted_update")
    op.execute("DROP TRIGGER IF EXISTS scripts_restricted_insert")
    with op.batch_alter_table("scripts") as batch:
        batch.drop_column("expected_behavior")
        batch.drop_column("required_libraries")
        batch.drop_column("supported_boards")
    op.execute(
        """
        CREATE TRIGGER scripts_restricted_insert
        BEFORE INSERT ON scripts
        WHEN NEW.risk_level = 5 OR
             COALESCE((SELECT restricted FROM categories WHERE identifier = NEW.category_id), 0) = 1
        BEGIN
            SELECT RAISE(ABORT, 'restricted research cannot be stored as executable source');
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER scripts_restricted_update
        BEFORE UPDATE OF risk_level, category_id ON scripts
        WHEN NEW.risk_level = 5 OR
             COALESCE((SELECT restricted FROM categories WHERE identifier = NEW.category_id), 0) = 1
        BEGIN
            SELECT RAISE(ABORT, 'restricted research cannot be stored as executable source');
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER categories_restricted_update
        BEFORE UPDATE OF restricted ON categories
        WHEN NEW.restricted = 1 AND EXISTS (
            SELECT 1 FROM scripts WHERE scripts.category_id = NEW.identifier
        )
        BEGIN
            SELECT RAISE(ABORT, 'a category assigned to script records cannot become restricted');
        END
        """
    )
