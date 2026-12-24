"""${message}"""
from alembic import op
import sqlalchemy as sa

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}


def upgrade(schema=None):
    ${upgrades if upgrades else "pass"}


def downgrade(schema=None):
    ${downgrades if downgrades else "pass"}
