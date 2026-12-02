from typing import Annotated, Literal, NamedTuple

import pytest

from szo import convert
from szo.config import BaseConfig, Secret
from szo.config.args import parse_args
from szo.config.dotenv import parse_dotenv


class Schedule(NamedTuple):
    start_hour: int
    end_hour: int = 22


class Channel(NamedTuple):
    channel_id: Annotated[str, "YouTube channel ID"]
    slug: str
    language: Literal["pl", "en"] = "pl"
    weight: float = 1.0
    schedule: Schedule | None = None
    tags: list[str] = []


class Playlist(NamedTuple):
    name: str
    channels: list[Channel]


class AppConfig(BaseConfig):
    """Test app config."""

    channels: Annotated[list[Channel], "channels to follow"]
    names: list[str] = ["a", "b"]


class ScheduleConfig(BaseConfig):
    schedule: Schedule


CHANNELS_JSON = '[{"channel_id": "UC1", "slug": "first"}, {"channel_id": "UC2", "slug": "second", "language": "en"}]'


def load_app(**environ: str) -> AppConfig:
    return AppConfig(env_prefix="APP", args={}, environ=environ, dotenv={})


def get_error(config: BaseConfig, name: str) -> str | None:
    return config._settings[name].error


class TestScalarLists:
    def test_json_array(self):
        assert convert.to_type('["a", "b"]', list[str]) == ["a", "b"]
        assert convert.to_type("[1, 2]", list[int]) == [1, 2]
        assert convert.to_type("[0.5, 2]", list[float]) == [0.5, 2.0]

    def test_json_array_is_detected_after_whitespace(self):
        assert convert.to_type("   [1, 2]", list[int]) == [1, 2]

    def test_json_array_keeps_commas_inside_an_item(self):
        assert convert.to_type('["string, with, commas", "second"]', list[str]) == ["string, with, commas", "second"]

    def test_comma_form_is_unchanged(self):
        assert convert.to_type("1, 2,3", list[int]) == [1, 2, 3]
        assert convert.to_type("a,,b", list[str]) == ["a", "", "b"]

    def test_empty_json_array(self):
        assert convert.to_type("[]", list[str]) == []

    @pytest.mark.parametrize(
        ("value", "target_type", "message"),
        [
            ("[true]", list[int], "true is not a valid int (item 1 of list)"),
            ('[1, "5"]', list[int], '"5" is not a valid int (item 2 of list)'),
            ("[1.5]", list[int], "1.5 is not a valid int (item 1 of list)"),
            ("[1]", list[str], "1 is not a valid str (item 1 of list)"),
            ("[null]", list[str], "null is not a valid str (item 1 of list)"),
            ('["x"]', list[float], '"x" is not a valid float (item 1 of list)'),
        ],
    )
    def test_json_items_are_type_checked_strictly(self, value: str, target_type: object, message: str):
        with pytest.raises(ValueError) as exc:
            convert.to_type(value, target_type)
        assert str(exc.value) == message

    def test_invalid_json_is_reported_with_its_position(self):
        with pytest.raises(ValueError) as exc:
            convert.to_type('["a", ', list[str])
        assert str(exc.value) == "invalid JSON: Expecting value (line 1, column 7)"


class TestNamedTupleLists:
    def test_array_of_objects(self):
        assert convert.to_type(CHANNELS_JSON, list[Channel]) == [
            Channel("UC1", "first"),
            Channel("UC2", "second", "en"),
        ]

    def test_nested_tuple_and_list_fields(self):
        value = '[{"channel_id": "UC1", "slug": "first", "schedule": {"start_hour": 8}, "tags": ["x", "y"], "weight": 2}]'

        channel = convert.to_type(value, list[Channel])[0]

        assert channel.schedule == Schedule(8, 22)
        assert channel.tags == ["x", "y"]
        assert channel.weight == 2.0 and isinstance(channel.weight, float)

    def test_list_of_tuples_inside_a_tuple(self):
        value = '{"name": "main", "channels": [{"channel_id": "UC1", "slug": "first"}, {"channel_id": "UC2"}]}'

        with pytest.raises(ValueError) as exc:
            convert.to_type(value, Playlist)
        assert str(exc.value) == "channels: item 2: slug is required"

        playlist = convert.to_type(value.replace('{"channel_id": "UC2"}', '{"channel_id": "UC2", "slug": "b"}'), Playlist)
        assert playlist == Playlist("main", [Channel("UC1", "first"), Channel("UC2", "b")])

    def test_null_is_accepted_for_an_optional_field(self):
        value = '[{"channel_id": "UC1", "slug": "first", "schedule": null}]'
        assert convert.to_type(value, list[Channel])[0].schedule is None

    def test_list_default_is_not_shared_between_items(self):
        first, second = convert.to_type(CHANNELS_JSON, list[Channel])
        first.tags.append("x")
        assert second.tags == []
        assert Channel._field_defaults["tags"] == []

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ('[{"channel_id": "UC1"}]', "item 1: slug is required"),
            ('[{"channel_id": "UC1", "slug": "a"}, {"slug": "b"}]', "item 2: channel_id is required"),
            ('[{"channel_id": "UC1", "slug": 5}]', "item 1: slug: 5 is not a valid str"),
            ('[{"channel_id": "UC1", "slug": null}]', "item 1: slug: null is not a valid str"),
            ('[{"channel_id": "UC1", "slug": "a", "language": "de"}]', 'item 1: language: "de" is not one of: pl, en'),
            (
                '[{"channel_id": "UC1", "slug": "a", "name": "x"}]',
                "item 1: unknown field 'name' (fields: channel_id, slug, language, weight, schedule, tags)",
            ),
            (
                '[{"channel_id": "UC1", "slug": "a", "schedule": {"start_hour": "x"}}]',
                'item 1: schedule: start_hour: "x" is not a valid int',
            ),
            (
                '[{"channel_id": "UC1", "slug": "a", "tags": ["x", 2]}]',
                "item 1: tags: 2 is not a valid str (item 2 of list)",
            ),
            ('["UC1"]', 'item 1: "UC1" is not a JSON object'),
            ("UC1:first:pl", "'UC1:first:pl' is not a JSON array of objects"),
        ],
    )
    def test_errors_name_the_item_and_the_field(self, value: str, message: str):
        with pytest.raises(ValueError) as exc:
            convert.to_type(value, list[Channel])
        assert str(exc.value) == message


class TestNamedTupleSetting:
    def test_object(self):
        assert convert.to_type('  {"start_hour": 8, "end_hour": 20}', Schedule) == Schedule(8, 20)

    def test_array_is_not_an_object(self):
        with pytest.raises(ValueError) as exc:
            convert.to_type("[1, 2]", Schedule)
        assert str(exc.value) == "[1, 2] is not a JSON object"

    def test_setting_without_a_value_is_a_config_error(self):
        config = ScheduleConfig(args={}, environ={}, dotenv={})

        assert config.schedule is None
        assert get_error(config, "schedule") == "required config value not provided"

    def test_setting_is_loaded(self):
        config = ScheduleConfig(args={}, environ={"SCHEDULE": '{"start_hour": 8}'}, dotenv={})
        assert config.schedule == Schedule(8, 22)


class TestUnsupportedFields:
    def test_field_type_is_checked_when_the_config_is_constructed(self):
        class Labels(NamedTuple):
            values: dict[str, str]

        class LabelsConfig(BaseConfig):
            labels: list[Labels]

        with pytest.raises(TypeError, match=r"LabelsConfig\.labels: Labels\.values: unsupported field type"):
            LabelsConfig(args={}, environ={}, dotenv={})

    def test_secret_field_is_not_supported(self):
        class Account(NamedTuple):
            password: Secret[str]

        class AccountConfig(BaseConfig):
            account: Account

        with pytest.raises(TypeError, match=r"Account\.password: unsupported field type"):
            AccountConfig(args={}, environ={}, dotenv={})


class TestSources:
    def test_environ(self):
        config = load_app(APP_CHANNELS=CHANNELS_JSON)

        assert config.is_valid()
        assert config.channels == [Channel("UC1", "first"), Channel("UC2", "second", "en")]
        assert config.names == ["a", "b"]

    def test_environ_value_on_several_lines(self):
        value = '[\n  {"channel_id": "UC1", "slug": "first"},\n  {"channel_id": "UC2", "slug": "second"}\n]\n'

        config = load_app(APP_CHANNELS=value)

        assert [channel.slug for channel in config.channels] == ["first", "second"]

    def test_dotenv_without_quotes(self, tmp_path):
        dotenv_file = tmp_path / ".env"
        dotenv_file.write_text(f"CHANNELS={CHANNELS_JSON}\n", encoding="utf-8")

        config = AppConfig(args={}, environ={}, dotenv=parse_dotenv(dotenv_file))

        assert [channel.slug for channel in config.channels] == ["first", "second"]

    def test_args(self):
        config = AppConfig(args=parse_args(["--channels", CHANNELS_JSON]), environ={}, dotenv={})
        assert [channel.slug for channel in config.channels] == ["first", "second"]

    def test_dotenv_with_single_quotes(self, tmp_path):
        dotenv_file = tmp_path / ".env"
        dotenv_file.write_text(f"CHANNELS='{CHANNELS_JSON}'\n", encoding="utf-8")

        config = AppConfig(args={}, environ={}, dotenv=parse_dotenv(dotenv_file))

        assert [channel.slug for channel in config.channels] == ["first", "second"]

    def test_file(self, tmp_path):
        channels_file = tmp_path / "channels.json"
        channels_file.write_text(
            '[\n  {"channel_id": "UC1", "slug": "first"},\n  {"channel_id": "UC2", "slug": "second"}\n]\n',
            encoding="utf-8",
        )

        config = load_app(APP_CHANNELS_FILE=str(channels_file))

        assert [channel.slug for channel in config.channels] == ["first", "second"]
        assert config._settings["channels"].source == "env"

    def test_file_of_a_scalar_list(self, tmp_path):
        names_file = tmp_path / "names.json"
        names_file.write_text('["x, y", "z"]\n', encoding="utf-8")

        config = load_app(APP_CHANNELS=CHANNELS_JSON, APP_NAMES_FILE=str(names_file))

        assert config.names == ["x, y", "z"]

    def test_file_of_a_scalar_list_in_the_comma_form(self, tmp_path):
        names_file = tmp_path / "names.txt"
        names_file.write_text("x, y,z\n", encoding="utf-8")

        config = load_app(APP_CHANNELS=CHANNELS_JSON, APP_NAMES_FILE=str(names_file))

        assert config.names == ["x", "y", "z"]

    def test_value_wins_over_file(self, tmp_path):
        config = load_app(APP_CHANNELS=CHANNELS_JSON, APP_CHANNELS_FILE=str(tmp_path / "missing.json"))

        assert config.is_valid()
        assert len(config.channels) == 2

    def test_invalid_item_is_a_config_error(self):
        config = load_app(APP_CHANNELS='[{"channel_id": "UC1"}]')

        assert not config.is_valid()
        assert get_error(config, "channels") == "item 1: slug is required"
        assert config.channels == []


class TestDefaults:
    def test_class_default(self):
        class DefaultedConfig(BaseConfig):
            channels: list[Channel] = [Channel("UC1", "first")]
            schedule: Schedule = Schedule(8)

        config = DefaultedConfig(args={}, environ={}, dotenv={})

        assert config.channels == [Channel("UC1", "first")]
        assert config.channels is not DefaultedConfig.channels
        assert config.schedule == Schedule(8, 22)

    def test_constructor_default(self):
        config = AppConfig(args={}, environ={}, dotenv={}, channels=[Channel("UC1", "first")])
        assert config.is_valid()
        assert config.channels == [Channel("UC1", "first")]

    def test_constructor_default_of_another_type_is_rejected(self):
        with pytest.raises(TypeError, match=r"AppConfig\.channels: default .* \(item 1 of list\)"):
            AppConfig(args={}, environ={}, dotenv={}, channels=[("UC1", "first")])


class TestOutput:
    def test_help_shows_the_fields_and_the_file_form(self, capsys):
        load_app().print_help()
        out = capsys.readouterr().out

        assert "channels to follow" in out
        assert "list[Channel] | fields: channel_id, slug, language, weight, schedule, tags | required" in out
        assert "env: APP_CHANNELS | APP_CHANNELS_FILE" in out
        assert "list[str] | optional (default: a,b)" in out
        assert "env: APP_NAMES | APP_NAMES_FILE" in out

    def test_help_shows_a_tuple_default_as_json(self, capsys):
        class DefaultedConfig(BaseConfig):
            schedule: Schedule = Schedule(8)

        DefaultedConfig(args={}, environ={}, dotenv={}).print_help()

        assert """Schedule | fields: start_hour, end_hour | optional (default: '{"start_hour": 8, "end_hour": 22}')""" in (
            capsys.readouterr().out
        )

    def test_config_print_shows_a_list_as_json_only_when_an_item_has_a_comma(self, capsys):
        load_app(APP_CHANNELS=CHANNELS_JSON, APP_NAMES='["x, y", "z"]').print_config()
        assert '["x, y", "z"]' in capsys.readouterr().out

        load_app(APP_CHANNELS=CHANNELS_JSON, APP_NAMES='["x", "y"]').print_config()
        out = capsys.readouterr().out
        assert "x,y" in out and '["x"' not in out

    def test_config_print_shows_the_items_as_json(self, capsys):
        load_app(APP_CHANNELS='[{"channel_id": "UC1", "slug": "first", "schedule": {"start_hour": 8}}]').print_config()
        out = capsys.readouterr().out

        assert (
            '[{"channel_id": "UC1", "slug": "first", "language": "pl", "weight": 1.0, '
            '"schedule": {"start_hour": 8, "end_hour": 22}, "tags": []}]'
        ) in out
        assert "source: env (APP_CHANNELS)" in out
