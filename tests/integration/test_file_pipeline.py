"""Integration tests for file sinks and rotation."""

from __future__ import annotations

import json
import logging

from darwin_logger import configure_logging, get_logger, reconfigure_logging, reset_logging
from darwin_logger.core import _STATE
from darwin_logger.sinks import RotationConfig


def test_text_file_output(tmp_path) -> None:
    target = tmp_path / "logs" / "app.log"
    configure_logging(
        level="INFO",
        fmt="%(levelname)s %(message)s",
        file=target,
        stderr=False,
        from_env=False,
    )
    get_logger("file").info("persisted")
    assert "INFO persisted" in target.read_text(encoding="utf-8")


def test_default_format_file_output(tmp_path) -> None:
    """The default text format carries the console-only %(log_color)s placeholder.

    The file sink must still understand it: a plain logging.Formatter raises
    KeyError('log_color') on the first record, so the file stays empty while
    logging only prints an internal "--- Logging error ---" to stderr.
    """
    target = tmp_path / "default.log"
    configure_logging(level="INFO", file=target, stderr=False, from_env=False)
    get_logger("file").info("persisted")
    body = target.read_text(encoding="utf-8")
    assert "persisted" in body
    assert "INFO" in body


def test_file_output_never_contains_ansi(tmp_path) -> None:
    """A log file must stay plain text, even when colour is forced on.

    The console sink may colourise its output; the file sink shares the same
    format string but must expand the colour placeholders to empty strings
    instead of writing ANSI escapes into the file.
    """
    target = tmp_path / "colored.log"
    configure_logging(
        level="INFO", use_color=True, file=target, stderr=False, from_env=False
    )
    get_logger("file").info("persisted")
    body = target.read_text(encoding="utf-8")
    assert "persisted" in body
    assert "\033[" not in body


def test_rotation_with_default_format(tmp_path) -> None:
    """Rotation must not reintroduce the placeholder problem.

    The rotating handlers share the file-sink formatter, so the default
    format has to survive the rotation path as well. Rotation keeps only the
    most recent backups, so the assertion checks what is still on disk
    rather than a specific record.
    """
    target = tmp_path / "rotated-default.log"
    rotation = RotationConfig(kind="size", max_bytes=200, backup_count=5)
    configure_logging(
        level="INFO", file=target, rotation=rotation, stderr=False, from_env=False
    )
    logger = get_logger("rotate")
    for index in range(30):
        logger.info("message-%03d-payload", index)
    written = "".join(
        path.read_text(encoding="utf-8")
        for path in sorted(tmp_path.glob("rotated-default.log*"))
    )
    assert "message-" in written
    # Every surviving line carries the expanded default format, not a
    # KeyError traceback and not an ANSI escape.
    assert "\033[" not in written
    assert "Logging error" not in written
    assert "[INFO] rotate: message-" in written


def test_file_sink_formatter_supports_colour_placeholders(tmp_path) -> None:
    """The file sink needs a formatter that knows the colour placeholders.

    A plain logging.Formatter cannot expand %(log_color)s, so the file sink
    must not be built with one. ConsoleFormatter derives from
    logging.Formatter, so the check looks at the concrete type.
    """
    from darwin_logger.formatters import ConsoleFormatter

    target = tmp_path / "app.log"
    configure_logging(level="INFO", file=target, stderr=False, from_env=False)
    file_handler = next(
        handler for handler in _STATE.handlers if isinstance(handler, logging.FileHandler)
    )
    assert type(file_handler.formatter) is ConsoleFormatter
    assert file_handler.formatter.use_color is False


def test_json_file_output(tmp_path) -> None:
    target = tmp_path / "app.jsonl"
    configure_logging(level="INFO", json=True, file=target, stderr=False, from_env=False)
    get_logger("json").warning("persisted")
    payload = json.loads(target.read_text(encoding="utf-8").strip())
    assert payload["level"] == "WARNING"
    assert payload["message"] == "persisted"


def test_size_rotation_creates_backup(tmp_path) -> None:
    target = tmp_path / "rotated.log"
    rotation = RotationConfig(kind="size", max_bytes=120, backup_count=2)
    configure_logging(
        level="INFO",
        fmt="%(message)s",
        file=target,
        rotation=rotation,
        stderr=False,
        from_env=False,
    )
    logger = get_logger("rotate")
    for index in range(30):
        logger.info("message-%03d-payload", index)
    assert target.exists()
    assert (tmp_path / "rotated.log.1").exists()


def test_reconfigure_closes_old_file_handler(tmp_path) -> None:
    first = tmp_path / "first.log"
    second = tmp_path / "second.log"
    configure_logging(level="INFO", fmt="%(message)s", file=first, stderr=False, from_env=False)
    old_handler = _STATE.handlers[0]
    reconfigure_logging(level="INFO", fmt="%(message)s", file=second, stderr=False, from_env=False)
    assert old_handler not in _STATE.handlers
    get_logger("switch").info("new")
    assert first.read_text(encoding="utf-8") == ""
    assert "new" in second.read_text(encoding="utf-8")


def test_reset_restores_root_level(tmp_path) -> None:
    from darwin_logger import is_configured

    original = __import__("logging").root.level
    configure_logging(level="CRITICAL", file=tmp_path / "x.log", stderr=False, from_env=False)
    assert is_configured()
    reset_logging()
    assert not is_configured()
    assert __import__("logging").root.level == original
