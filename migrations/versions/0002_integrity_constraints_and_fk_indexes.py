"""integrity constraints and foreign-key indexes

Design-review fixes on top of the original FYP schema:
* index every foreign key used in joins (Postgres does not index FKs automatically)
* one profile per user, unique department names
* CHECK constraints for user role and feedback rating

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

INDEXES = [
    ('ix_case_report_complaint_id', 'case_report', 'complaint_id'),
    ('ix_complaint_detect_id', 'complaint', 'detect_id'),
    ('ix_complaint_user_id', 'complaint', 'user_id'),
    ('ix_notifications_complaint_id', 'notifications', 'complaint_id'),
    ('ix_priority_alert_detect_id', 'priority_alert', 'detect_id'),
]


def upgrade():
    for name, table, column in INDEXES:
        op.create_index(name, table, [column])
    op.create_unique_constraint('department_dept_name_key', 'department', ['dept_name'])
    op.create_unique_constraint('student_profile_user_id_key', 'student_profile', ['user_id'])
    op.create_check_constraint('ck_users_role', 'users', "role IN ('student', 'admin')")
    op.create_check_constraint('ck_feedback_rating', 'user_feedback', 'rating BETWEEN 1 AND 5')


def downgrade():
    op.drop_constraint('ck_feedback_rating', 'user_feedback', type_='check')
    op.drop_constraint('ck_users_role', 'users', type_='check')
    op.drop_constraint('student_profile_user_id_key', 'student_profile', type_='unique')
    op.drop_constraint('department_dept_name_key', 'department', type_='unique')
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
