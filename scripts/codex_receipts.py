"""Evidence from Codex JS wrappers. No evaluation or access to paths in logs."""

import hashlib
import json
import posixpath
import re

if __package__:
    from .health_common import actions, norm, result_failed
else:
    from health_common import actions, norm, result_failed

# The JS runner, not its shell child, reports "Script completed". For these
# receipts we also require a document fingerprint and a matching requested path.
_SIZE = 128
_HEADER = re.compile(r"--- name: ")
_READER = r"\b(?:get-content|cat|head|sed|more|type)\s+"
# Read complete, literal cat commands before unescaping the surrounding JS.
# The normal shell parser can then separate arguments, quotes and comments.
_EXEC = re.compile(r"\btools\.exec_command\s*\(\s*\{\s*")
_FIELD = re.compile(
    r"""(?x)
    ["']?(?P<key>\w+)["']?\s*:\s*
    (?:(?P<quote>["'\x60])(?P<value>(?:\\.|(?!(?P=quote))[^\\])*)(?P=quote)
     | [\w.-]+)
    \s*(?P<end>[,}])\s*
    """
)
_GET_CONTENT = re.compile(
    r"(?i)\bget-content\s+(?:(?:-encoding\s+[\w-]+|-(?:literalpath|raw|path))\s+)*$"
)
_INERT = re.compile(
    r"""(?ix)
    (?: \b(?:echo|write-(?:host|output)|printf|print|text|console\.log)
        \s*\(?\s*["'\x60]? | \#\s* | //\s* | (?:&&|\|\|)\s* )
    """
    + _READER
)
# Quoted or single-argument paths. In particular, a backup suffix must not
# accidentally reach the original file and spaces require argument boundaries.
_ABS = r"(?:[A-Za-z]:/|/|\$env:USERPROFILE/|\$HOME/|~/)"
_PATH = re.compile(
    rf"""(?ix)
    (?: (?P<q>["'\x60]) (?P<quoted>{_ABS}[^"'\x60\r\n]{{1,2048}}?/SKILL\.md) (?P=q)
      | (?<![^\s,]) (?P<simple>{_ABS}[^\s"'\x60,|;&<>()]{{1,2048}}?/SKILL\.md) )
    (?=$|[\s"'\x60,;)\]|&<>])
    """
)


def _compact(text):
    for escaped in (r"\r", r"\n", r"\t"):
        text = text.replace(escaped, " ")
    return " ".join(text.replace(r"\"", '"').split())


def _digest(text):
    return hashlib.sha256(text[:_SIZE].encode("utf-8", "surrogatepass")).hexdigest()


def document_prefix(text):
    """A transient digest computed only while profiling the actual Skill."""
    head = _compact(text[:4096])
    if len(head) >= _SIZE and _HEADER.match(head):
        return _digest(head)
    return None


def _cat_commands(command, cwd):
    """Extract static JS options only. Never execute JS or shell expressions."""
    for call in _EXEC.finditer(command):
        fields = {}
        pos = call.end()
        while field := _FIELD.match(command, pos):
            pos = field.end()
            raw = field["value"]
            if raw is not None:
                if field["quote"] == "\x60" and "\x24{" in raw:
                    break
                try:
                    fields[field["key"]] = (
                        json.loads(f'"{raw}"') if field["quote"] == '"'
                        else re.sub(r"""\\(["'\x60\\])""", r"\1", raw)
                    )
                except ValueError:
                    break
            if field["end"] == "}" or command.startswith("}", pos):
                shell = fields.get("cmd", "")
                if re.match(r"(?i)^\s*cat\s", shell):
                    root = norm(fields.get("workdir") or cwd)
                    if not re.match(r"^(?:[a-z]:/|/)", root):
                        root = posixpath.join(norm(cwd), root)
                    yield call.start(), pos, shell, root
                break


def _unescape(command):
    cmd = command.replace(r"\\", "\\").replace(r"\"", '"').replace(r"\'", "'")
    return re.sub(r"\\[nrt](?=Get-Content\s)", "\n", cmd, flags=re.I)


def wrapped_targets(command, home, cwd):
    """Candidates only. Several files can share one JS invocation and receipt."""
    cmd = _unescape(command)
    if (
        _INERT.search(cmd)
        or not re.search(_READER, cmd, re.I)
        or not re.search(r"\b(?:await\s+|tools\.exec_command\s*\()", cmd)
    ):
        return set()
    targets = set()
    rest = []
    offset = 0
    for start, end, shell, root in _cat_commands(command, cwd):
        targets.update(actions(shell, home, root))
        rest.append(command[offset:start])
        offset = end
    if offset:
        cmd = _unescape(" ".join([*rest, command[offset:]]))
    targets.update(actions(cmd, home, cwd))
    # JS often collects filenames in an array or PowerShell comma list before
    # passing them to Get-Content. Never assume that every list item ran.
    command = cmd.replace("\\", "/")
    loop = re.search(r"\.map\(|\bfor\s*\(", command) and re.search(
        r"(?i)\bget-content\s+[^;\n|)]{0,256}\$", command
    )
    previous = -1
    for m in _PATH.finditer(command):
        before = command[max(0, m.start() - 512) : m.start()]
        if not (
            _GET_CONTENT.search(before)
            or previous >= 0
            and re.fullmatch(r"\s*,\s*", command[previous : m.start()])
            or loop
            and re.search(r"\[\s*$", before)
        ):
            continue
        previous = m.end()
        raw = m["quoted"] or m["simple"]
        path = re.sub(
            r"(?i)^(?:\$env:USERPROFILE|\$HOME|~)(?=/)", lambda _: home.as_posix(), raw
        )
        targets.add(norm(path))
        if len(targets) >= 64:
            break
    return targets


def _results(obj, depth=0):
    """Promise.all can nest shell results under a value or other runner label."""
    if depth > 5:
        return
    if isinstance(obj, dict):
        code = obj.get("exit_code")
        if (
            code is not None
            and (type(code) is not int or code != 0)
            or obj.get("error")
            or obj.get("is_error")
            or obj.get("isError")
            or obj.get("success") is False
            or obj.get("status") in ("failed", "error", "cancelled", "canceled")
        ):
            return
        if isinstance(obj.get("output"), str):
            yield obj["output"]
            return
        obj = obj.values()
    elif not isinstance(obj, list):
        return
    for child in obj:
        if isinstance(child, (dict, list)):
            yield from _results(child, depth + 1)
        elif isinstance(obj, list) and isinstance(child, str):
            # Some JS wrappers return just the stdout from each child process.
            yield child


def _outputs(body):
    """Unwrap host-printed execution results, including consecutive objects."""
    decoder = json.JSONDecoder()
    body = body.strip()
    offset = 0
    spaces = re.compile(r"\s*")
    while body.startswith(("{", "["), offset):
        try:
            obj, end = decoder.raw_decode(body, offset)
        except (ValueError, RecursionError):
            return
        yield from _results(obj)
        offset = spaces.match(body, end).end()
    if offset < len(body):
        yield body[offset:]


def receipt_prefixes(out, command, successful_exit=False):
    """Cache only digests, never tool output. A prefix in the request can be an echo."""
    match = re.match(
        r"(?i)^\s*Script completed[^\n]*\n(?:Wall time[^\n]*\n)?Output:\s*", out
    )
    if not match and not successful_exit:
        return []
    body = out[match.end() if match else 0 :][: 512 * 1024]
    compact_command = _compact(command)
    found = set()
    for text in _outputs(body):
        if result_failed(text):
            continue
        compact = _compact(text)
        for start in _HEADER.finditer(compact):
            part = compact[start.start() : start.start() + _SIZE]
            if len(part) == _SIZE and part not in compact_command:
                found.add(_digest(part))
            if len(found) >= 64:
                break
    return sorted(found)
