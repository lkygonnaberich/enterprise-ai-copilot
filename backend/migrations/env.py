"""迁移由应用传入连接，避免读取另一份数据库配置。"""
from alembic import context

connection = context.config.attributes['connection']
context.configure(connection=connection, target_metadata=None, render_as_batch=True, transaction_per_migration=True)
with context.begin_transaction():
    context.run_migrations()
