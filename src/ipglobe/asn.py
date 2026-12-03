"""Exact inclusive ASN interval attribution, independent of geographic providers."""

import socket
import threading
from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass

from .storage import readonly


@dataclass(frozen=True, slots=True)
class Evidence:
    source: int
    family: int
    start: int
    end: int
    organization: str


class IntervalTree:
    """Balanced interval tree with subtree maximum ends; nested ranges are supported."""

    def __init__(self, intervals):
        self.intervals = sorted(
            intervals, key=lambda item: (item.start, item.end, item.source, item.organization)
        )
        self.maximum = [0] * len(self.intervals)

        def build(left, right):
            if left >= right:
                return -1
            middle = (left + right) // 2
            end = max(self.intervals[middle].end, build(left, middle), build(middle + 1, right))
            self.maximum[middle] = end
            return end

        build(0, len(self.intervals))

    def overlapping(self, start, end):
        pending = [(0, len(self.intervals))]
        while pending:
            left, right = pending.pop()
            if left >= right:
                continue
            middle = (left + right) // 2
            if self.maximum[middle] < start or self.intervals[left].start > end:
                continue
            interval = self.intervals[middle]
            if interval.start <= end and interval.end >= start:
                yield interval
            pending.append((left, middle))
            if interval.start <= end:
                pending.append((middle + 1, right))


class ASNSelection:
    def __init__(self, asn, sources, evidence):
        evidence = tuple(dict.fromkeys(evidence))
        self.asn = asn
        self.sources = sources
        self.size = len(evidence)
        self.trees = {family: IntervalTree([e for e in evidence if e.family == family]) for family in (4, 6)}

    def intersections(self, family, start, end):
        """Partition only covered addresses, retaining every supporting row boundary."""
        events = {}
        evidence = sorted(
            self.trees[family].overlapping(start, end),
            key=lambda item: (item.source, item.start, item.end, item.organization),
        )
        for index, item in enumerate(evidence):
            first, last = max(start, item.start), min(end, item.end)
            events.setdefault(first, [[], []])[0].append(index)
            # Python integers safely represent the sentinel beyond IPv6's last address.
            events.setdefault(last + 1, [[], []])[1].append(index)
        active = set()
        previous = None
        for position in sorted(events):
            if active and previous is not None and position > previous:
                yield previous, position - 1, tuple(evidence[index] for index in sorted(active))
            additions, removals = events[position]
            active.difference_update(removals)
            active.update(additions)
            previous = position

    def matches(self, intervals):
        result = []
        for item in intervals:
            source = self.sources[item.source]
            result.append(
                {
                    **source,
                    "asn": self.asn,
                    "organization": item.organization,
                    "start_ip": address(item.family, item.start),
                    "end_ip": address(item.family, item.end),
                    "scope": "Entire returned interval",
                }
            )
        return result


def address(family, value):
    return socket.inet_ntop(
        socket.AF_INET if family == 4 else socket.AF_INET6, value.to_bytes(4 if family == 4 else 16)
    )


# Cache only immutable selections keyed by source snapshots and paths. Dataset
# updates/disabling change the key; no database files or stale provider state mutate.
_cache = OrderedDict()
_cache_lock = threading.Lock()
_cached_intervals = 0
MAX_CACHED_INTERVALS = 250_000
MAX_CACHED_SELECTIONS = 4


def select_asn(snapshots, asn):
    global _cached_intervals
    key = (
        asn,
        tuple(
            (s.id, str(path.resolve()), state["fingerprint"], state["version"], s.license, s.attribution)
            for s, path, state in snapshots
        ),
    )
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    sources, evidence = [], []
    organizations = {}
    for source, path, state in snapshots:
        source_index = len(sources)
        sources.append(
            {
                "source": source.id,
                "name": source.name,
                "version": state["version"],
                "snapshot": state["fingerprint"],
                "license": source.license,
                "attribution": source.attribution,
            }
        )
        with closing(readonly(path)) as connection:
            # New imports have an ASN index; existing snapshots remain compatible
            # and are scanned once per uncached ASN, never once per geographic row.
            for row in connection.execute(
                "SELECT family,start,end,organization FROM ranges WHERE asn=?", (asn,)
            ):
                organization = row["organization"] or ""
                organization = organizations.setdefault(organization, organization)
                evidence.append(
                    Evidence(
                        source_index,
                        row["family"],
                        int.from_bytes(row["start"]),
                        int.from_bytes(row["end"]),
                        organization,
                    )
                )
    selection = ASNSelection(asn, sources, evidence)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
        if selection.size <= MAX_CACHED_INTERVALS:
            while _cache and (
                len(_cache) >= MAX_CACHED_SELECTIONS
                or _cached_intervals + selection.size > MAX_CACHED_INTERVALS
            ):
                _, removed = _cache.popitem(last=False)
                _cached_intervals -= removed.size
            _cache[key] = selection
            _cached_intervals += selection.size
    return selection
