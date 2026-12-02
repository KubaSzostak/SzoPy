# Demo: settings that hold several values, written as JSON.
# Uses szo only — no third-party dependencies.
#
# A list of str, int or float is a JSON array, or comma-separated text:
#
#     python list_demo.py --ports '[8080, 8081]'
#     python list_demo.py --ports 8080,8081
#     python list_demo.py --names '["Smith, John", "Doe, Jane"]'
#
# A NamedTuple is a JSON object, and a list of NamedTuples a JSON array of objects:
#
#     python list_demo.py --main-source '{"name": "rivers", "url": "https://example.com/rivers.csv"}'
#     python list_demo.py --sources '[{"name": "lakes", "url": "https://example.com/lakes.csv", "retries": 5}]'
#
# Each of these settings also reads its value from a file:
#
#     echo '[{"name": "lakes", "url": "https://example.com/lakes.csv"}]' > sources.json
#     SOURCES_FILE=sources.json python list_demo.py
#
# A wrong value is reported with its item and field:
#
#     python list_demo.py --sources '[{"name": "lakes"}]'

from typing import Annotated, Literal, NamedTuple

from szo.config import BaseConfig


class Schedule(NamedTuple):
    start_hour: int
    end_hour: int = 22


class Source(NamedTuple):
    name: Annotated[str, "short name of the source"]
    url: str
    format: Literal["csv", "json"] = "csv"
    retries: int = 3
    schedule: Schedule | None = None
    tags: list[str] = []


class AppConfig(BaseConfig):
    """Demo application config: lists and NamedTuples."""

    ports: Annotated[list[int], "ports to listen on"] = [8080]
    names: Annotated[list[str], "names to greet"] = ["Ala", "Ola"]
    main_source: Annotated[Source, "source loaded first"] = Source("demo", "https://example.com/demo.csv")
    sources: Annotated[list[Source], "other sources to load"] = []


def main() -> None:
    config = AppConfig()

    print("---- print_help ----")
    config.print_help()

    print("\n---- print_config ----")
    config.print_config()

    # The everyday pattern: --help exits 0, config errors exit 2, otherwise continue.
    print("\n---- validate_or_exit ----")
    config.validate_or_exit()

    print(f"ports: {config.ports}")
    print(f"names: {config.names}")
    for source in [config.main_source, *config.sources]:
        print(f"source: {source.name} from {source.url} as {source.format}, {source.retries} retries")


if __name__ == "__main__":
    main()
