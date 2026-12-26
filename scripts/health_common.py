"""Shared path normalizers and read-command extractors for offline session parsers."""

import datetime as dt
import posixpath
import re
import shlex

LOG_ERRORS = (ValueError, TypeError, KeyError, AttributeError, RecursionError)


def norm(x):
    """Match native drive/UNC paths without merging distinct POSIX files."""
    path = str(x).replace("\\", "/")
    windows = path.startswith("//") or re.match(r"^[A-Za-z]:/", path)
    if path[:8].upper() == "//?/UNC/":
        path = "//" + path[8:]
    elif re.match(r"^//\?/[A-Za-z]:/", path):
        path = path[4:]
    if windows:
        path = path.lower()
    prefix = "//" if path.startswith("//") else ""
    return prefix + re.sub("/+", "/", path[len(prefix):])


def bench(x):
    v = "/" + norm(x).casefold().strip("/") + "/"
    return bool(
        re.search(
            r"/(?:\.cli-native|pilot30|advanced-v2|official13|work27|review27|skill-ab|tri-replay|benchmark-research)/|/runs/[^/]+/(?:on|off)/|/skillbench30/runs/|/shumaster[^/]*/runs/|/shunative/runs/",
            v,
        )
    )


def stamp(x):
    try:
        return (
            dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
            .astimezone()
            .date()
            .isoformat()
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def utc_key(value):
    """Sort rollouts by instant even when their UTC offsets differ."""
    try:
        instant = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return instant.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def contents(v):
    if isinstance(v, list):
        return "\n".join(
            t.get("text", "")
            for t in v
            if isinstance(t, dict) and isinstance(t.get("text"), str)
        )
    return v if isinstance(v, str) else ""


def logical(x):
    # Same plugin across upgrades; keep its registry and plugin identity.
    return re.sub(
        r"(/plugins/cache/[^/]+/[^/]+)/[^/]+/skills/", r"\1/*/skills/", norm(x)
    )


def read_only_open(tail):
    # Only count calls with a known read mode. Never evaluate recorded code.
    return (
        re.match(
            r"""(?x)["']\s*
        (?:,\s*(?:mode\s*=\s*)?["'](?:r[bt]?|[bt]r)["']\s*)?
        (?:,\s*(?:encoding|errors|newline|buffering)\s*=\s*[^,)]+)*
        ,?\s*\)""",
            tail,
        )
        is not None
    )


def _target(raw, cwd):
    if not re.match(r"^(?:[A-Za-z]:/|/)", raw):
        raw = posixpath.join(norm(cwd), raw)
    return norm(posixpath.normpath(raw))


def actions(cmd, home, cwd):
    cmd = str(cmd).replace(chr(92), "/")

    def expand_home(path):
        # Expand after separating arguments, so a space in the home directory
        # cannot split one path into two or join unrelated shell arguments.
        return re.sub(
            r"(?i)^(?:\$env:USERPROFILE|\$HOME|~)(?=/)", lambda _: home.as_posix(), path
        )

    # Tokenize a direct cat call. A single successful command can read several
    # documents, and quoted fragments can be concatenated with a backup suffix.
    if re.match(r"(?i)^\s*cat\s", cmd) and not compound_command(cmd):
        try:
            args = shlex.split(cmd, comments=True)
        except ValueError:
            return
        options = args[1:args.index("--")] if "--" in args else args[1:]
        if "--help" in options or "--version" in options:
            return
        if not any("<" in arg or ">" in arg for arg in args):
            for arg in args[1:]:
                if not arg.startswith("-") and posixpath.basename(arg).lower() == "skill.md":
                    yield _target(expand_home(arg), cwd)
        return
    if re.match(r"(?i)^\s*(?:echo|printf|write-output|write-host|git commit)\b", cmd):
        return
    # Recognise commands at execution boundaries, not examples in prose or comments.
    # A JS tool wrapper can carry a literal command as its cmd field.
    for m in re.finditer(
        r"""(?imx)
        (?:^|[;|&]|\b(?:cmd|command)["']?\s*:\s*["'\x60]|
          (?:python3?|node)\s+-(?:c|e)\s+["']|(?:await|return)\s+|
          \b(?:print|console\.log)\s*\(\s*(?=(?:open|Path)\s*\())
        [ \t]*(?:
            (?:Get-Content|cat|type|head|more)\s+
            (?:(?:--|-literalpath|-path|-raw|-encoding\s+\w+|-n\s+\d+)\s+)*
            |sed\s+-n\s+(?:-e\s+)?(?P<expr>["']?)\d+(?:,(?:\d+|\$))?p(?P=expr)\s+(?:--\s+)?
            |(?:Get-Content|cat|(?:fs\.)?readfileSync|(?:fs\.)?readfile|(?P<open>open)|(?P<pathlib>path))\s*\(\s*[ru]?(?=["'])
        )
        (?P<quote>["'\x60]?)
        (?P<path>(?:[^"'\x60\r\n;|<>]{1,1024}?/)?SKILL\.md)
        (?=$|[\s"'\x60,);|&<>])""",
        cmd,
    ):
        raw = m["path"].strip()
        if not m["quote"] and (re.search(r"\s", raw) or any(ch in raw for ch in "()=")):
            continue
        if m["quote"]:
            if not cmd.startswith(m["quote"], m.end()):
                continue
            if re.match(r"[\w.-]", cmd[m.end() + 1 : m.end() + 2]):
                continue
        if m["open"] and not read_only_open(
            cmd[m.end() : m.end() + 512]
        ):
            continue
        if m["pathlib"] and not re.match(
            r"""["']\s*\)\.read_(?:text|bytes)""", cmd[m.end() :]
        ):
            continue
        yield _target(expand_home(raw), cwd)


def compound_command(command):
    # A pipeline or command list has a single exit status. Even with a single
    # detected path this cannot prove the reader ran or succeeded. Keep inner
    # JS tool command strings in scope, but ignore literal quoted file paths.
    text = re.sub(r"""(?i)(["'])(?:[a-z]:|\.{0,2})[\\/][^"'\r\n]*?SKILL\.md\1""",
                  "", command.strip())
    return bool(re.search(r"[;&|\r\n]", text.rstrip(";")))


def _status_head(out):
    # Text emitted by the command can itself be a Skill about exit codes.
    return re.split(r"(?im)^(?:output:|---\s*$)", out[:1800], maxsplit=1)[0]


def result_failed(out):
    head = _status_head(out)
    return bool(re.search(
        r"(?i)script failed|aborted by user|access is denied|cannot find path|"
        r"permission denied|no such file or directory|cannot open file|"
        r"(?:exit code: |exit_code.{1,4}|exited with code )-?[1-9]",
        head,
    ) or re.search(
        r"(?im)^(?:cat|head|sed|Get-Content)(?:\.exe)?:[^\n]*"
        r"(?:permission denied|no such file|access is denied|cannot find path|cannot open)",
        out[:1800].split("---", 1)[0],
    ))


def result_ok(out):
    head = _status_head(out)
    if result_failed(out):
        return False
    return bool(
        re.search(r'(?im)(?:^\s*exit code:\s*|["\x27]?exit_code["\x27]?\s*:\s*|^process exited with code )0\b', head)
        or (
            "Script completed" in head
            and re.search(r"(?i)\b(?:name|description)\s*:", out[:1800])
        )
    )
