"""Exact Jaccard components. Use a bounded bitmap only for dense vocabularies."""

import re
from collections import Counter, defaultdict

OVERLAP_STOPWORDS = frozenset(
    (
        "about all also and any based build can check create file files for from "
        "help how into make more must need needs only run should skill skills task "
        "tasks that the this tool tools use user using want wants what when will "
        "with work your "
    ).split()
)


def tokens(row):
    text = f"{row['name']} {row.get('description', '')}"
    tokens = {
        w
        for w in re.findall(r"[a-z0-9]{3,}", text.casefold())
        if w not in OVERLAP_STOPWORDS
    }
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            tokens.add(run[i : i + 2])
    return tokens


def _prefix_edges(active, terms, sizes, digests, threshold, frequency):
    postings = defaultdict(list)
    for i in active:
        words = terms[i]
        size = sizes[i]
        # In a common order the first shared token is in BOTH prefixes.
        need = max(2, int(threshold * size))
        if len(words) < need:
            continue
        candidates = set()
        for word in sorted(words, key=lambda w: (frequency[w], w))[
            : len(words) - need + 1
        ]:
            prior = postings[word]
            candidates.update(prior)
            prior.append(i)
        for j in candidates:
            if digests[i] == digests[j]:
                continue
            common = words & terms[j]
            n = len(common)
            if n < 2:
                continue
            score = n / (size + sizes[j] - n)
            if score >= threshold:
                yield i, j, score, common


def _bitmap_edges(active, terms, sizes, digests, threshold, root):
    """Batch intersections in short, highly repetitive vocabularies."""
    index, lengths, hashes, parts = {}, {}, {}, {}
    for i in active:
        words = terms[i]
        # levels[n] is the set of earlier rows sharing at least n words.
        levels = [-1] + [0] * len(words)
        for end, word in enumerate(words, 1):
            hits = index.get(word, 0)
            for n in range(end, 0, -1):
                levels[n] |= levels[n - 1] & hits

        digest = digests[i]
        forbidden = hashes.get(digest, 0)
        matches, best = 0, 0.0
        for size, mask in lengths.items():
            allowed = mask & ~forbidden
            for n in range(2, len(levels)):
                batch = allowed & levels[n]
                if not batch:
                    break
                score = n / (sizes[i] + size - n)
                if score >= threshold:
                    matches |= batch
                    best = max(best, score)

        # All matching edges contribute evidence, but only one union per
        # connected component is needed, including components formed by cycles.
        bit = 1 << i
        if matches:
            evidence = {w for w in words if index.get(w, 0) & matches}
            linked = bit
            while matches:
                j = (matches & -matches).bit_length() - 1
                group = parts.pop(root(j), 1 << j)
                matches &= ~group
                linked |= group
                yield i, j, best, evidence
            parts[root(i)] = linked
        for word in words:
            index[word] = index.get(word, 0) | bit
        lengths[sizes[i]] = lengths.get(sizes[i], 0) | bit
        hashes[digest] = forbidden | bit


class _Components:
    """Keep the best score and evidence attached to each connected component."""

    def __init__(self, size):
        self.parent = list(range(size))
        self.scores = [0.0] * size
        self.shared = {}

    def root(self, i):
        parent = self.parent
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def collapse(self, terms, sizes, digests, threshold, frequency):
        # A unique token contributes to union size, never to an intersection.
        # Equal (length, shared terms) give exactly the same similarity to outsiders.
        # Collapse only families which meet the threshold internally. Equal hashes
        # alone never create an edge, even inside one of these families.
        families = {}
        for i, words in enumerate(terms):
            size = sizes[i]
            common = frozenset(w for w in words if frequency[w] > 1)
            terms[i] = common
            if size < 3 or len(common) < 2:
                continue
            score = len(common) / (2 * size - len(common))
            if score < threshold:
                continue
            first = families.setdefault((size, common), i)
            if first == i:
                continue
            self.parent[i] = first
            terms[i] = terms[first]
            if first not in self.shared and digests[first] != digests[i]:
                # A family containing two different hashes can match every outsider.
                digests[first] = object()
                self.scores[first] = score
                self.shared[first] = set(common)

        return [
            i
            for i in range(len(terms))
            if self.parent[i] == i and sizes[i] >= 3 and len(terms[i]) >= 2
        ]

    def merge(self, i, j, score, common):
        # Include evidence from cycles as well as spanning-tree edges.
        a, b = self.root(i), self.root(j)
        if a > b:
            a, b = b, a
        if a not in self.shared:
            self.shared[a] = set(common)
        else:
            self.shared[a].update(common)
        if a != b:
            self.parent[b] = a
            if b in self.shared:
                self.shared[a].update(self.shared.pop(b))
        self.scores[a] = max(self.scores[a], self.scores[b], score)

    def groups(self, rows, limit):
        members = defaultdict(list)
        for i, row in enumerate(rows):
            key = self.root(i)
            if key in self.shared:
                members[key].append(row)
        # Stable ties follow scan order, including scores tied after rounding.
        keys = sorted(
            members, key=lambda k: (-len(members[k]), -round(self.scores[k], 2))
        )
        return [
            _group(members[key], self.scores[key], self.shared[key])
            for key in keys[:limit]
        ]


def _edges(active, terms, sizes, digests, threshold, root, frequency):
    # The prefix index stays linear on open vocabularies. Bound bitmap storage
    # for the vocabulary, hashes, lengths and components before using it.
    index_bits = (len(frequency) + 3 * len(active)) * len(terms)
    if (
        len(active) >= 192
        and len(frequency) <= 3 * len(terms)
        and index_bits <= 128 * 1024 * 1024
        and max(len(terms[i]) for i in active) <= 28
    ):
        return _bitmap_edges(active, terms, sizes, digests, threshold, root)
    return _prefix_edges(active, terms, sizes, digests, threshold, frequency)


def _group(members, score, shared):
    fields = ("name", "group", "plugin", "reads", "recent", "est_tokens")
    return dict(
        members=[
            dict(
                {field: m[field] for field in fields},
                history_status=m.get("history_status", "unknown"),
            )
            for m in members
        ],
        max_similarity=round(score, 2),
        used_count=sum(bool(m["reads"]) for m in members),
        unused_count=sum(m.get("history_status") == "no_trace" for m in members),
        lead_count=sum(m.get("history_status") == "lead" for m in members),
        unknown_count=sum(
            not m["reads"] and m.get("history_status", "unknown") == "unknown"
            for m in members
        ),
        shared_terms=sorted(shared)[:5],
    )


def find_overlap_groups(rows, threshold=0.45, *, limit=15):
    terms = [tokens(row) for row in rows]
    frequency = Counter(w for words in terms for w in words)
    sizes = [len(words) for words in terms]
    digests = [row["hash"] for row in rows]
    components = _Components(len(rows))
    active = components.collapse(terms, sizes, digests, threshold, frequency)
    for edge in _edges(
        active, terms, sizes, digests, threshold, components.root, frequency
    ):
        components.merge(*edge)
    return components.groups(rows, limit)
