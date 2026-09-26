"""§10.3 Visual Learning — diagrams — 3 tables.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Native enum types first used by this revision (P3-D8), created before and
# dropped after its tables.
ENUMS = (
    postgresql.ENUM(
        "flowchart",
        "hierarchy",
        "relationship_map",
        "process",
        "timeline",
        "comparison",
        "concept_map",
        "decision_tree",
        "power_map",
        "article_graph",
        name="visual_module_type",
    ),
)


def upgrade() -> None:
    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind, checkfirst=False)
    op.create_table(
        "visual_module",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "type", postgresql.ENUM(name="visual_module_type", create_type=False), nullable=True
        ),
        sa.Column("topic", sa.Text(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Text(), nullable=True),
        sa.Column(
            "verification_status",
            postgresql.ENUM(name="verification_status", create_type=False),
            nullable=False,
        ),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["user.id"],
            name=op.f("fk_visual_module_reviewer_id_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["content_source.id"],
            name=op.f("fk_visual_module_source_id_content_source"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visual_module")),
    )
    op.create_table(
        "visual_node",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("visual_module_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("node_type", sa.Text(), nullable=True),
        sa.Column("position", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("text_alternative", sa.Text(), nullable=False),
        sa.Column(
            "related_content_type",
            postgresql.ENUM(name="content_type", create_type=False),
            nullable=True,
        ),
        sa.Column("related_content_id", sa.Uuid(), nullable=True),
        sa.Column("order_index", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["visual_module_id"],
            ["visual_module.id"],
            name=op.f("fk_visual_node_visual_module_id_visual_module"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visual_node")),
    )
    op.create_table(
        "visual_edge",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("visual_module_id", sa.Uuid(), nullable=False),
        sa.Column("source_node_id", sa.Uuid(), nullable=False),
        sa.Column("target_node_id", sa.Uuid(), nullable=False),
        sa.Column("relation_type", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_node_id <> target_node_id", name=op.f("ck_visual_edge_distinct_nodes")
        ),
        sa.ForeignKeyConstraint(
            ["source_node_id"],
            ["visual_node.id"],
            name=op.f("fk_visual_edge_source_node_id_visual_node"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_node_id"],
            ["visual_node.id"],
            name=op.f("fk_visual_edge_target_node_id_visual_node"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["visual_module_id"],
            ["visual_module.id"],
            name=op.f("fk_visual_edge_visual_module_id_visual_module"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visual_edge")),
    )


def downgrade() -> None:
    op.drop_table("visual_edge")
    op.drop_table("visual_node")
    op.drop_table("visual_module")
    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind, checkfirst=False)
