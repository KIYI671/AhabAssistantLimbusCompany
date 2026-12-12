from __future__ import annotations

from module.after_completion_types import ACTION_EXIT_AALC, POWER_ACTION_NONE, POWER_ACTION_SHUTDOWN
from module.start_command import StartRequest, parse_start_command


def test_parse_start_command_supports_exit_modes_and_autodaily():
    assert parse_start_command(["aalc", "--exit", "3"]) == StartRequest()
    assert parse_start_command(["aalc", "start"]) == StartRequest(start=True)
    assert parse_start_command(["aalc", "start", "--exit"]) == StartRequest(
        start=True,
        after_completion=((ACTION_EXIT_AALC.value,), POWER_ACTION_NONE.value),
    )
    assert parse_start_command(["aalc", "start", "--exit", "3"]) == StartRequest(
        start=True,
        after_completion=((), POWER_ACTION_SHUTDOWN.value),
    )
    assert parse_start_command(["aalc", "start", "--exit", "autodaily1"]) == StartRequest(
        start=True,
        schedule_id="autodaily1",
        after_completion=None,
    )
    assert parse_start_command(["aalc", "start", "--exit", "3", "--exit", "autodaily2"]) == StartRequest(
        start=True,
        schedule_id="autodaily2",
        after_completion=None,
    )
