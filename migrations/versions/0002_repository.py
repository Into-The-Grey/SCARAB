"""Add ordinary records, tags, revisions, drafts, and documentation-only research."""

import logging

import sqlalchemy as sa
from alembic import op
from sqlalchemy.exc import OperationalError

revision = "0002_repository"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None

logger = logging.getLogger(__name__)


def _create_fts_table(name: str, columns: str) -> None:
    try:
        op.execute(f"CREATE VIRTUAL TABLE {name} USING fts5({columns}, tokenize='unicode61')")
    except OperationalError as error:
        logger.warning(
            "SQLite FTS5 unavailable; %s search will use the LIKE fallback: %s", name, error
        )


def upgrade() -> None:
    with op.batch_alter_table("categories") as batch:
        batch.add_column(
            sa.Column("system_defined", sa.Boolean(), nullable=False, server_default=sa.true())
        )

    op.create_table(
        "tags",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("normalized_name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("normalized_name", name="uq_tags_normalized_name"),
    )
    op.create_index("ix_tags_name", "tags", ["name"])

    op.create_table(
        "scripts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category_id", sa.String(length=48), nullable=False),
        sa.Column("platform", sa.String(length=100), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.Integer(), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("is_favorite", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("is_draft", sa.Boolean(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_status_before_archive", sa.String(length=32), nullable=True),
        sa.Column("author", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["categories.identifier"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["risk_level"], ["risk_classifications.level"], ondelete="RESTRICT"
        ),
    )
    for column in (
        "name",
        "category_id",
        "risk_level",
        "review_status",
        "is_favorite",
        "is_archived",
        "deleted_at",
        "modified_at",
        "last_opened_at",
    ):
        op.create_index(f"ix_scripts_{column}", "scripts", [column])

    op.create_table(
        "script_tags",
        sa.Column("script_id", sa.String(length=36), nullable=False),
        sa.Column("tag_id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("script_id", "tag_id"),
    )
    op.create_table(
        "script_revisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("script_id", sa.String(length=36), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("source_snapshot", sa.Text(), nullable=False),
        sa.Column("metadata_snapshot", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_summary", sa.String(length=500), nullable=False),
        sa.Column("content_checksum", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("script_id", "revision_number", name="uq_script_revision_number"),
    )
    op.create_index("ix_script_revisions_script_id", "script_revisions", ["script_id"])

    op.create_table(
        "script_drafts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("script_id", sa.String(length=36), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("metadata_snapshot", sa.Text(), nullable=False),
        sa.Column("last_autosaved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recovery_status", sa.String(length=24), nullable=False),
        sa.Column("base_revision", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("script_id", name="uq_script_draft_script_id"),
    )
    op.create_index("ix_script_drafts_autosaved_at", "script_drafts", ["last_autosaved_at"])

    op.create_table(
        "research_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("observed_behavior", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.Integer(), nullable=False),
        sa.Column("reference_urls", sa.Text(), nullable=False),
        sa.Column("attack_ids", sa.Text(), nullable=False),
        sa.Column("defensive_observations", sa.Text(), nullable=False),
        sa.Column("detection_considerations", sa.Text(), nullable=False),
        sa.Column("mitigation_notes", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("research_restrictions", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["risk_level"], ["risk_classifications.level"], ondelete="RESTRICT"
        ),
    )
    for column in ("title", "risk_level", "review_status", "modified_at"):
        op.create_index(f"ix_research_records_{column}", "research_records", [column])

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

    _create_fts_table(
        "script_search",
        "record_id UNINDEXED, name, description, tags, category, platform, notes, source_text",
    )
    _create_fts_table(
        "research_search",
        "record_id UNINDEXED, title, description, observed_behavior, attack_ids, "
        "reference_urls, defensive_observations, detection_considerations, mitigation_notes, "
        "research_restrictions",
    )


def downgrade() -> None:
    connection = op.get_bind()
    for name in ("script_search", "research_search"):
        exists = connection.execute(
            sa.text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
            {"name": name},
        ).first()
        if exists:
            op.execute(f"DROP TABLE {name}")

    op.execute("DROP TRIGGER IF EXISTS categories_restricted_update")
    op.execute("DROP TRIGGER IF EXISTS scripts_restricted_update")
    op.execute("DROP TRIGGER IF EXISTS scripts_restricted_insert")
    op.drop_index("ix_research_records_modified_at", table_name="research_records")
    op.drop_index("ix_research_records_review_status", table_name="research_records")
    op.drop_index("ix_research_records_risk_level", table_name="research_records")
    op.drop_index("ix_research_records_title", table_name="research_records")
    op.drop_table("research_records")
    op.drop_index("ix_script_drafts_autosaved_at", table_name="script_drafts")
    op.drop_table("script_drafts")
    op.drop_index("ix_script_revisions_script_id", table_name="script_revisions")
    op.drop_table("script_revisions")
    op.drop_table("script_tags")
    for column in (
        "last_opened_at",
        "modified_at",
        "deleted_at",
        "is_archived",
        "is_favorite",
        "risk_level",
        "category_id",
        "name",
    ):
        op.drop_index(f"ix_scripts_{column}", table_name="scripts")
    op.drop_table("scripts")
    op.drop_index("ix_tags_name", table_name="tags")
    op.drop_table("tags")
    with op.batch_alter_table("categories") as batch:
        batch.drop_column("system_defined")
