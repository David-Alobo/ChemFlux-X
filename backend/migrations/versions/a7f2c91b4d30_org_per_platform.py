"""Give each LTI platform an organisation

Organisation visibility needs a question's author and its viewer to be placed in the same
institution. A launch names the institution only through the platform it came from, so one
organisation is created per registered platform and courses hang off it.

Nullable, and no backfill: a platform registered before this migration gets its
organisation the next time someone launches from it (see _org_for in routers/lti.py), and
courses adopt it then. Until that happens those courses have no organisation and simply
never satisfy org visibility, which fails closed.

Revision ID: a7f2c91b4d30
Revises: c81bd5303f7a
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7f2c91b4d30"
down_revision: str | Sequence[str] | None = "c81bd5303f7a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add lti_platforms.org_id.

    Batch mode because SQLite cannot ALTER a table to add a constraint; alembic emulates
    it by copying the table. On PostgreSQL this is a plain ALTER.
    """
    with op.batch_alter_table("lti_platforms") as batch:
        batch.add_column(sa.Column("org_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_lti_platforms_org_id", "orgs", ["org_id"], ["id"])


def downgrade() -> None:
    """Drop lti_platforms.org_id.

    The orgs rows themselves are left alone: courses still point at them, and dropping
    them would take the course links with them.
    """
    with op.batch_alter_table("lti_platforms") as batch:
        batch.drop_constraint("fk_lti_platforms_org_id", type_="foreignkey")
        batch.drop_column("org_id")
