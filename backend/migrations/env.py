from logging.config import fileConfig

from alembic import context

from database import Base, engine
import db_models


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# SQLAlchemy table definitions
target_metadata = Base.metadata

def include_object(obj, name, type_, reflected, compare_to):

    if type_ == "table" and name in {
        "day6_demo_incidents",
        "day6_demo_organizations"
    }:
        return False

    return True


# Protect existing tables not managed by our models
def include_name(name, type_, parent_names):

    if type_ == "table":
        return name in target_metadata.tables

    return True


# Generate SQL without applying it
def run_migrations_offline():

    context.configure(
        url=engine.url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_name=include_name
    )

    with context.begin_transaction():
        context.run_migrations()


# Apply migrations to PostgreSQL
def run_migrations_online():

    with engine.connect() as connection:

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_name=include_name,
            compare_type=True
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()

else:
    run_migrations_online()