import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import pytest
from colorama import Back, Fore, Style
import loguru._colorizer

def parse(text, *, strip=False, strict=True):
    parser = loguru._colorizer.AnsiParser()
    parser.feed(text)
    tokens = parser.done(strict=strict)

    if strip:
        return parser.strip(tokens)
    return parser.colorize(tokens, "")


@pytest.mark.parametrize(
    "text, expected",
    [
        (r"\<red>foobar\</red>", "<red>foobar</red>"),
        (r"\\<red>foobar\\</red>", "\\" + Fore.RED + "foobar\\" + Style.RESET_ALL),
        (r"\\\<red>foobar\\\</red>", "\\<red>foobar\\</red>"),
        (r"\\\\<red>foobar\\\\</red>", "\\\\" + Fore.RED + "foobar\\\\" + Style.RESET_ALL),
        (r"<red>foo\</red>bar</red>", Fore.RED + "foo</red>bar" + Style.RESET_ALL),
        (r"<red>foo\<red>bar</red>", Fore.RED + "foo<red>bar" + Style.RESET_ALL),
        (r"\<red>\</red>", "<red></red>"),
        (r"foo\</>bar\</>baz", "foo</>bar</>baz"),
        (r"\a \\b \\\c \\\\d", "\\a \\\\b \\\\\\c \\\\\\\\d"),
    ],
)
def test_escaping(text, expected):
    assert parse(text, strip=False) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("<red>foo</>", Fore.RED + "foo" + Style.RESET_ALL),
        (
            "<green><bold>bar</></green>",
            Fore.GREEN + Style.BRIGHT + "bar" + Style.RESET_ALL + Fore.GREEN + Style.RESET_ALL,
        ),
        (
            "a<yellow>b<b>c</>d</>e",
            "a"
            + Fore.YELLOW
            + "b"
            + Style.BRIGHT
            + "c"
            + Style.RESET_ALL
            + Fore.YELLOW
            + "d"
            + Style.RESET_ALL
            + "e",
        ),
    ],
)
def test_autoclose(text, expected):
    assert parse(text, strip=False) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "<b>1</b><d>2</d>",
            Style.BRIGHT + "1" + Style.RESET_ALL + Style.DIM + "2" + Style.RESET_ALL,
        ),
        (
            "<b>1</b>2<d>3</d>",
            Style.BRIGHT + "1" + Style.RESET_ALL + "2" + Style.DIM + "3" + Style.RESET_ALL,
        ),
        (
            "0<b>1<d>2</d>3</b>4",
            "0"
            + Style.BRIGHT
            + "1"
            + Style.DIM
            + "2"
            + Style.RESET_ALL
            + Style.BRIGHT
            + "3"
            + Style.RESET_ALL
            + "4",
        ),
        (
            "<d>0<b>1<d>2</d>3</b>4</d>",
            Style.DIM
            + "0"
            + Style.BRIGHT
            + "1"
            + Style.DIM
            + "2"
            + Style.RESET_ALL
            + Style.DIM
            + Style.BRIGHT
            + "3"
            + Style.RESET_ALL
            + Style.DIM
            + "4"
            + Style.RESET_ALL,
        ),
    ],
)
def test_nested(text, expected):
    assert parse(text, strip=False) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("<red>foo</red>", "foo"),
        ("<BLACK>bar</BLACK>", "bar"),
        ("<b>baz</b>", "baz"),
        ("<b>1</b>2<d>3</d>", "123"),
        ("<red>foo</>", "foo"),
    ],
)
def test_strip(text, expected):
    assert parse(text, strip=True) == expected
