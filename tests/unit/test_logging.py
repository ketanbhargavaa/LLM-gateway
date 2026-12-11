import json
import logging

from app.observability.logging import JsonFormatter, configure_logging, request_id_var


def record(msg="hello", level=logging.INFO, **extra):
    r = logging.LogRecord("test.logger", level, __file__, 1, msg, (), None)
    r.__dict__.update(extra)
    return r


def test_json_formatter_basic_fields():
    data = json.loads(JsonFormatter().format(record("something happened")))
    assert data["level"] == "INFO"
    assert data["logger"] == "test.logger"
    assert data["message"] == "something happened"
    assert data["ts"].endswith("+00:00")
    assert "request_id" not in data


def test_extra_fields_become_json_fields():
    data = json.loads(JsonFormatter().format(record(provider="openai", tokens=12)))
    assert data["provider"] == "openai"
    assert data["tokens"] == 12


def test_request_id_comes_from_the_context():
    token = request_id_var.set("req-1234567890")
    try:
        data = json.loads(JsonFormatter().format(record()))
    finally:
        request_id_var.reset(token)
    assert data["request_id"] == "req-1234567890"


def test_exceptions_are_included_and_output_stays_one_line():
    try:
        raise ValueError("boom\nsecond line")
    except ValueError:
        import sys

        r = record("failed")
        r.exc_info = sys.exc_info()
    line = JsonFormatter().format(r)
    assert "\n" not in line  # newlines are escaped, so one log event is always one line
    assert "ValueError" in json.loads(line)["exception"]


def test_unserialisable_extras_do_not_crash_logging():
    line = JsonFormatter().format(record(obj=object()))
    assert "obj" in json.loads(line)


def _ours(root):
    return [h for h in root.handlers if getattr(h, "_llm_gateway_handler", False)]


def test_configure_logging_is_idempotent_and_leaves_foreign_handlers_alone():
    root = logging.getLogger()
    foreign = logging.NullHandler()
    root.addHandler(foreign)
    try:
        configure_logging("INFO", "json")
        configure_logging("DEBUG", "text")
        assert len(_ours(root)) == 1
        assert foreign in root.handlers
        assert root.level == logging.DEBUG
    finally:
        root.removeHandler(foreign)
        for h in _ours(root):
            root.removeHandler(h)
        root.setLevel(logging.WARNING)
