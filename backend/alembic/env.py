import asyncio
import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend.app.core.config import settings
from backend.app.core.database import Base
# Import all models to ensure they are registered with Base.metadata
from backend.app.modules.identity.models import User  # noqa: F401
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember  # noqa: F401
from backend.app.modules.audit.models import AuditEvent  # noqa: F401
from backend.app.modules.agents.models import Agent, AgentVersion, ModelProvider  # noqa: F401
from backend.app.modules.tools.models import ToolDefinition  # noqa: F401
from backend.app.modules.gateway.models import (  # noqa: F401
    ExecutionTraceRecord,
    GatewaySession,
    SecurityEventRecord,
    ToolCallRecord,
)
from backend.app.modules.policy.models import Policy, PolicyRule  # noqa: F401
from backend.app.modules.provenance.models import ProvenanceRecord  # noqa: F401
from backend.app.modules.approvals.models import ApprovalRequest  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Override sqlalchemy.url from our Settings
config.set_main_option("sqlalchemy.url", settings.database_url.get_secret_value())


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = settings.database_url.get_secret_value()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
