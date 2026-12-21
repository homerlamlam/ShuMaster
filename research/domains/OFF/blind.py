"""Trusted human review lane. A structural fixture never counts as a reference answer."""
from adapter import get, task, prepare, put, inventory, digest
from checks import LOCAL, package, docx, pptx, io, tempfile, Path


def inspect_delivery(tid, directory):
    t = task(tid)
    if t['status'] != 'review':
        raise ValueError(tid)
    _, files, out, j = get(t)
    result = dict(eligible=False, auto={}, human=None, items=len(j['rubrics']))
    observed = inventory(Path(directory))
    b = observed.pop(out, b'')
    checks = result['auto']
    checks['intact_inputs'] = observed == files
    checks['new_file'] = bool(b) and b not in files.values()
    if not all(checks.values()):
        return result
    result['submission'] = digest({out: b})
    try:
        if out.endswith('.pptx'):
            package(b)
            deck = pptx.Presentation(io.BytesIO(b))
            pages = [' '.join(s.text for s in p.shapes if s.has_text_frame) for p in deck.slides]
            checks['readable'] = len(pages) > 1 and all(p.strip() for p in pages)
            if tid.endswith('-26'):
                checks['length'] = len(pages) >= 15
            if tid.endswith('-388'):
                checks['length'] = len(pages) == 10
            text = '\n'.join(pages)
        elif out.endswith('.docx'):
            package(b)
            d = docx.Document(io.BytesIO(b))
            text = '\n'.join([p.text for p in d.paragraphs] +
                             [c.text for table in d.tables for row in table.rows for c in row.cells])
        else:
            text = b.decode('utf-8-sig')
        checks['content'] = len(text.strip()) >= 80 and len(set(text)) >= 20
    except (OSError, MemoryError, ImportError):
        raise
    except Exception:
        checks['readable'] = False
    result['eligible'] = all(checks.values())
    return result


def rubric(tid):
    j = get(task(tid))[3]
    return list(zip(j['rubric_types'], j['rubrics'], strict=True))


def record(tid, directory, submission, decisions):
    """Call from reviewer process only. No decision is read from the candidate directory."""
    result = inspect_delivery(tid, directory)
    if not result['eligible'] or result['submission'] != submission:
        raise ValueError('ineligible delivery or changed since review')
    if len(decisions) != len(rubric(tid)) or any(type(x) is not bool for x in decisions):
        raise ValueError('one boolean per original rubric item required')
    result['human'] = dict(decisions=decisions, met=sum(decisions), total=len(decisions))
    return result


def test_review(tid):
    _, f, out, j = get(task(tid))
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        p = Path(tmp)
        flags = {}
        def probe(name, want=False):
            result = inspect_delivery(tid, p)
            if result['eligible'] != want or result['human'] is not None:
                raise AssertionError(name)
            flags[name] = result['eligible']
        probe('missing')
        prepare(tid, p)
        probe('unchanged')
        for name, data in [('empty', b''), ('copy', next(iter(f.values()))), ('wrong', b'invalid')]:
            put(p, {out: data})
            probe(name)
        b = (LOCAL / 'examples' / out).read_bytes()
        put(p, {out: b})
        probe('reference_preflight', True)
        identity = digest({out: b})
        # Exercise the review boundary without inventing reviewer scores.
        try:
            record(tid, p, identity, [])
        except ValueError:
            pass
        else:
            raise AssertionError('accepted incomplete review')
        flags['example_sha256'] = identity
        flags['rubric_items'] = len(rubric(tid))
        flags['human'] = None
        return flags
