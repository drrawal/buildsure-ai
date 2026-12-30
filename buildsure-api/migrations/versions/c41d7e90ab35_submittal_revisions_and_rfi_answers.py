"""submittal revisions and rfi answers

Revision ID: c41d7e90ab35
Revises: ed99e0dcab5b
"""
from alembic import op
import sqlalchemy as sa


revision = 'c41d7e90ab35'
down_revision = 'ed99e0dcab5b'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('submittals', schema=None) as batch_op:
        batch_op.add_column(sa.Column('needed_on_site', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('lead_time_weeks', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('revision', sa.Integer(), server_default='0', nullable=False))
    if op.get_bind().dialect.name == 'sqlite':
        # Adding a foreign key separately would make SQLite rebuild a table that other tables point to.
        op.execute('ALTER TABLE submittals ADD COLUMN supersedes_id VARCHAR(36) REFERENCES submittals (id)')
    else:
        op.add_column('submittals', sa.Column('supersedes_id', sa.String(length=36), nullable=True))
        op.create_foreign_key('fk_submittals_supersedes_id', 'submittals', 'submittals', ['supersedes_id'], ['id'])
    op.create_index(op.f('ix_submittals_supersedes_id'), 'submittals', ['supersedes_id'], unique=False)

    with op.batch_alter_table('rfis', schema=None) as batch_op:
        batch_op.add_column(sa.Column('proposed_answer', sa.Text(), server_default='', nullable=False))
        batch_op.add_column(sa.Column('cost_impact', sa.String(length=10), server_default='UNKNOWN', nullable=False))
        batch_op.add_column(sa.Column('schedule_impact', sa.String(length=10), server_default='UNKNOWN', nullable=False))
        batch_op.add_column(sa.Column('schedule_days', sa.Integer(), nullable=True))

    # Every response recorded so far marked its RFI as answered, so it was an official answer.
    with op.batch_alter_table('rfi_responses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('official', sa.Boolean(), server_default='1', nullable=False))


def downgrade() -> None:
    sqlite = op.get_bind().dialect.name == 'sqlite'
    if sqlite:  # columns are removed by rebuilding the tables, which the links between them would block
        with op.get_context().autocommit_block():
            op.execute('PRAGMA foreign_keys=OFF')

    with op.batch_alter_table('rfi_responses', schema=None) as batch_op:
        batch_op.drop_column('official')

    with op.batch_alter_table('rfis', schema=None) as batch_op:
        batch_op.drop_column('schedule_days')
        batch_op.drop_column('schedule_impact')
        batch_op.drop_column('cost_impact')
        batch_op.drop_column('proposed_answer')

    with op.batch_alter_table('submittals', schema=None) as batch_op:
        if not sqlite:  # SQLite did not name it; it goes away with the column
            batch_op.drop_constraint('fk_submittals_supersedes_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_submittals_supersedes_id'))
        batch_op.drop_column('supersedes_id')
        batch_op.drop_column('revision')
        batch_op.drop_column('lead_time_weeks')
        batch_op.drop_column('needed_on_site')

    if sqlite:
        with op.get_context().autocommit_block():
            op.execute('PRAGMA foreign_keys=ON')
