"""Add local hardware inventory, board profiles, events, and diagnostics."""

import sqlalchemy as sa
from alembic import op

revision = "0004_interface"
down_revision = "0003_chronicle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "board_profiles",
        sa.Column("id", sa.String(length=80), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("manufacturer", sa.String(length=120), nullable=True),
        sa.Column("family", sa.String(length=120), nullable=False),
        sa.Column("microcontroller", sa.String(length=120), nullable=True),
        sa.Column("architecture", sa.String(length=80), nullable=True),
        sa.Column("operating_voltage_v", sa.Float(), nullable=True),
        sa.Column("clock_frequency_hz", sa.Integer(), nullable=True),
        sa.Column("flash_bytes", sa.Integer(), nullable=True),
        sa.Column("sram_bytes", sa.Integer(), nullable=True),
        sa.Column("eeprom_bytes", sa.Integer(), nullable=True),
        sa.Column("usb_capabilities", sa.Text(), nullable=False, server_default=""),
        sa.Column("reference_documentation", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("user_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("profile_source", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=64), nullable=False),
        sa.Column("is_bundled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "modified_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_board_profiles_archived", "board_profiles", ["is_archived"])
    op.create_index("ix_board_profiles_bundled", "board_profiles", ["is_bundled"])

    op.create_table(
        "hardware_inventory",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("display_name_user_set", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("observation_key", sa.String(length=512), nullable=True),
        sa.Column("observed_identity", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("assigned_profile_id", sa.String(length=80), nullable=True),
        sa.Column("manufacturer", sa.String(length=160), nullable=True),
        sa.Column("product", sa.String(length=160), nullable=True),
        sa.Column("vendor_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("device_class", sa.Integer(), nullable=True),
        sa.Column("device_subclass", sa.Integer(), nullable=True),
        sa.Column("device_protocol", sa.Integer(), nullable=True),
        sa.Column("connection_location", sa.String(length=240), nullable=True),
        sa.Column("serial_port_name", sa.String(length=240), nullable=True),
        sa.Column("interface_count", sa.Integer(), nullable=True),
        sa.Column("usb_version", sa.String(length=32), nullable=True),
        sa.Column("identification_confidence", sa.String(length=32), nullable=False),
        sa.Column("confidence_evidence", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_connected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_favorite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "modified_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["assigned_profile_id"], ["board_profiles.id"], ondelete="SET NULL"
        ),
    )
    for column in (
        "last_observed_at",
        "assigned_profile_id",
        "is_connected",
        "is_archived",
    ):
        op.create_index(f"ix_hardware_inventory_{column}", "hardware_inventory", [column])
    op.create_index(
        "uq_hardware_inventory_observation_key",
        "hardware_inventory",
        ["observation_key"],
        unique=True,
    )

    op.create_table(
        "hardware_connection_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("inventory_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column(
            "observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("connection_location", sa.String(length=240), nullable=True),
        sa.Column("serial_port_name", sa.String(length=240), nullable=True),
        sa.Column("observation_result", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["inventory_id"], ["hardware_inventory.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_hardware_connection_events_observed_at",
        "hardware_connection_events",
        ["observed_at"],
    )
    op.create_index(
        "ix_hardware_connection_events_type_time",
        "hardware_connection_events",
        ["event_type", "observed_at"],
    )

    op.create_table(
        "hardware_diagnostic_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("inventory_id", sa.String(length=36), nullable=True),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("diagnostic_type", sa.String(length=48), nullable=False),
        sa.Column("observation_summary", sa.String(length=1000), nullable=False, server_default=""),
        sa.Column("local_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["inventory_id"], ["hardware_inventory.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_hardware_diagnostic_sessions_started_at",
        "hardware_diagnostic_sessions",
        ["started_at"],
    )
    op.create_index(
        "ix_hardware_diagnostic_sessions_status",
        "hardware_diagnostic_sessions",
        ["status"],
    )

    op.execute(
        """
        CREATE TRIGGER protect_bundled_board_profile_update
        BEFORE UPDATE ON board_profiles
        WHEN OLD.is_bundled = 1
        BEGIN
            SELECT RAISE(ABORT, 'bundled board profiles are protected');
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER protect_bundled_board_profile_delete
        BEFORE DELETE ON board_profiles
        WHEN OLD.is_bundled = 1
        BEGIN
            SELECT RAISE(ABORT, 'bundled board profiles are protected');
        END
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS protect_bundled_board_profile_delete")
    op.execute("DROP TRIGGER IF EXISTS protect_bundled_board_profile_update")
    op.drop_table("hardware_diagnostic_sessions")
    op.drop_table("hardware_connection_events")
    op.drop_table("hardware_inventory")
    op.drop_table("board_profiles")
