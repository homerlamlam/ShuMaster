import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import pytest
import os
import io
import sys
from loguru._colorama import should_colorize

class StubStream(io.StringIO):
    def fileno(self):
        return 1


class StreamIsattyTrue(StubStream):
    def isatty(self):
        return True


class StreamIsattyFalse(StubStream):
    def isatty(self):
        return False


class StreamIsattyException(StubStream):
    def isatty(self):
        raise RuntimeError


@pytest.fixture(autouse=True)
def clear_environment():
    env = os.environ.copy()
    os.environ.clear()
    yield
    os.environ.update(env)


def test_stream_is_none():
    assert not should_colorize(None)


def test_is_a_tty():
    assert should_colorize(StreamIsattyTrue())


def test_is_not_a_tty():
    assert not should_colorize(StreamIsattyFalse())


def test_is_a_tty_exception():
    assert not should_colorize(StreamIsattyException())


@pytest.mark.parametrize(
    ("patched", "expected"),
    [
        ("__stdout__", False),
        ("__stderr__", False),
        ("stdout", True),
        ("stderr", True),
        ("", True),
    ],
)
def test_dumb_term_not_colored(monkeypatch, patched, expected):
    stream = StreamIsattyTrue()
    with monkeypatch.context() as context:
        context.setitem(os.environ, "TERM", "dumb")
        context.setattr(sys, patched, stream, raising=False)
        assert should_colorize(stream) is expected


@pytest.mark.parametrize(
    ("patched", "no_color", "expected"),
    [
        ("__stdout__", "1", False),
        ("__stderr__", "1", False),
        ("stdout", "1", False),
        ("stderr", "1", False),
        ("", "1", False),
        # An empty value for NO_COLOR should not be applied:
        ("__stdout__", "", True),
        ("__stderr__", "", True),
        ("stdout", "", True),
        ("stderr", "", True),
        ("", "", True),
    ],
)
def test_honor_no_color_standard(monkeypatch, patched, no_color, expected):
    stream = StreamIsattyTrue()
    with monkeypatch.context() as context:
        context.setitem(os.environ, "NO_COLOR", no_color)
        context.setattr(sys, patched, stream, raising=False)
        assert should_colorize(stream) is expected


@pytest.mark.parametrize(
    ("patched", "force_color", "expected"),
    [
        ("__stdout__", "1", True),
        ("__stderr__", "1", True),
        ("stdout", "1", True),
        ("stderr", "1", True),
        ("", "1", True),
        # An empty value for FORCE_COLOR should not be applied:
        ("__stdout__", "", False),
        ("__stderr__", "", False),
        ("stdout", "", False),
        ("stderr", "", False),
        ("", "", False),
    ],
)
def test_honor_force_color_standard(monkeypatch, patched, force_color, expected):
    stream = StreamIsattyFalse()
    with monkeypatch.context() as context:
        context.setitem(os.environ, "FORCE_COLOR", force_color)
        context.setattr(sys, patched, stream, raising=False)
        assert should_colorize(stream) is expected
