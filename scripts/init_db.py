"""Initialize local schema and configured agent identities."""

from colony_zero.agents import load_agent_definitions
from colony_zero.settings import get_settings
from colony_zero.storage import migrate, seed_agents, reserve_database


def main() -> None:
    settings = get_settings()
    reserve_database(settings.database_path, allow_existing=settings.allow_existing_database)
    definitions = load_agent_definitions(settings.agents_config_path)
    migrate(settings.database_path)
    seed_agents(settings.database_path, definitions)
    print(f"Initialized COLONY ZERO database at {settings.database_path}")


if __name__ == "__main__":
    main()
