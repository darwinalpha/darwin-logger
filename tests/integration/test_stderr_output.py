"""Integration tests for stderr and JSON output."""

from __future__ import annotations

import io
import json
import logging
import sys

from darwin_logger import (
    bind_context,
    clear_context,
    configure_logging,
    get_logger,
    set_log_level,
)


def test_text_output_goes_to_stderr(capsys) -> None:
    configure_logging(level="INFO", fmt="%(levelname)s %(message)s", use_color=False, from_env=False)
    get_logger("cli").info("started")
    captured = capsys.readouterr()
    assert captured.err == "INFO started\n"
    assert captured.out == ""


def test_debug_hidden_and_then_enabled(capsys) -> None:
    configure_logging(level="INFO", fmt="%(message)s", use_color=False, from_env=False)
    logger = get_logger("cli")
    logger.debug("hidden")
    set_log_level("DEBUG")
    logger.debug("visible")
    captured = capsys.readouterr()
    assert "hidden" not in captured.err
    assert "visible" in captured.err


def test_json_output_is_ingestible(capsys) -> None:
    configure_logging(
        level="INFO", json=True, service="fetch", env="test", use_color=False, from_env=False
    )
    token = bind_context(run_id="run-42", source="tushare")
    try:
        get_logger("worker").info("fetched", extra={"rows": 120})
    finally:
        clear_context(token)
    line = capsys.readouterr().err.strip()
    payload = json.loads(line)
    assert payload["level"] == "INFO"
    assert payload["logger"] == "worker"
    assert payload["message"] == "fetched"
    assert payload["service"] == "fetch"
    assert payload["env"] == "test"
    assert payload["run_id"] == "run-42"
    assert payload["source"] == "tushare"
    assert payload["rows"] == 120


def test_logger_does_not_duplicate_after_reconfigure(capsys) -> None:
    configure_logging(level="INFO", fmt="one %(message)s", use_color=False, from_env=False)
    configure_logging(force=True, level="INFO", fmt="two %(message)s", use_color=False, from_env=False)
    get_logger("once").info("hello")
    lines = [line for line in capsys.readouterr().err.splitlines() if "hello" in line]
    assert len(lines) == 1
    assert lines[0].startswith("two ")


def test_named_logger_level(capsys) -> None:
    from darwin_logger import set_logger_level

    configure_logging(level="INFO", fmt="%(message)s", use_color=False, from_env=False)
    set_logger_level("noisy", logging.WARNING)
    logger = get_logger("noisy")
    logger.info("hidden")
    logger.warning("shown")
    captured = capsys.readouterr()
    assert "hidden" not in captured.err
    assert "shown" in captured.err


def test_console_follows_stderr_redirect() -> None:
    """The console handler must resolve sys.stderr at write time.

    A handler that snapshots the stream object keeps writing to the old
    stream, so every record is lost once stderr is replaced -- which is what
    pytest's capsys, CI capture and shell redirection all do.
    """
    configure_logging(level="INFO", fmt="%(levelname)s %(message)s", use_color=False, from_env=False)
    original = sys.stderr
    replacement = io.StringIO()
    sys.stderr = replacement
    try:
        get_logger("cli").info("after redirect")
    finally:
        sys.stderr = original
    assert "after redirect" in replacement.getvalue()


def test_console_survives_closed_stderr() -> None:
    """A closed stderr must not turn into an internal logging error.

    When the captured stream is closed before the next record is emitted, a
    snapshot-based handler raises ValueError inside logging, which is only
    reported as an internal error and silently drops the record.
    """
    configure_logging(level="INFO", fmt="%(levelname)s %(message)s", use_color=False, from_env=False)
    original = sys.stderr
    closed = io.StringIO()
    sys.stderr = closed
    try:
        get_logger("cli").info("before close")
        closed.close()
        get_logger("cli").info("after close")
    finally:
        sys.stderr = original


def test_console_leaves_foreign_handlers_alone() -> None:
    """Only the handlers this library installs may be re-pointed.

    pytest's LogCaptureHandler is a StreamHandler too, and caplog reads its
    stream with getvalue(). Swapping the stream of every root handler would
    break the caller's own capture, so a handler added by the caller must
    keep writing to its own stream.
    """
    configure_logging(level="INFO", fmt="%(message)s", use_color=False, from_env=False)
    foreign_buffer = io.StringIO()
    foreign = logging.StreamHandler(foreign_buffer)
    logging.root.addHandler(foreign)
    original = sys.stderr
    sys.stderr = io.StringIO()
    try:
        get_logger("cli").info("shared record")
    finally:
        sys.stderr = original
        logging.root.removeHandler(foreign)
    # The foreign handler still owns its stream and received the record.
    assert foreign.stream is foreign_buffer
    assert "shared record" in foreign_buffer.getvalue()
