"""Exact inclusive ASN interval attribution, independent of geographic providers."""

import socket
import struct
import sys
import threading
from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass
from types import MappingProxyType

from .storage import readonly


@dataclass(frozen=True, slots=True)
class Evidence:
    source: int
    family: int
    start: int
    end: int
    organization: str


class IntervalTree:
    """Immutable packed intervals and subtree maximum ends, with no per-row objects."""

    def __init__(self, records, family, organizations):
        self.family = family
        self.width = 4 if family == 4 else 16
        self.stride = self.width * 2 + 8
        self.organizations = organizations
        records.sort()
        # Adjacent deduplication avoids a large hash table during construction.
        self.data = b"".join(
            record for index, record in enumerate(records) if not index or record != records[index - 1]
        )
        self.count = len(self.data) // self.stride
        maximum = bytearray(self.count * self.width)

        def build(left, right):
            if left >= right:
                return b""
            middle = (left + right) // 2
            offset = middle * self.stride + self.width
            end = max(self.data[offset : offset + self.width], build(left, middle), build(middle + 1, right))
            maximum[middle * self.width : (middle + 1) * self.width] = end
            return end

        build(0, self.count)
        self.maximum = bytes(maximum)

    def item(self, index):
        offset = index * self.stride
        source, organization = struct.unpack_from(">II", self.data, offset + self.width * 2)
        return Evidence(
            source,
            self.family,
            int.from_bytes(self.data[offset : offset + self.width]),
            int.from_bytes(self.data[offset + self.width : offset + self.width * 2]),
            self.organizations[organization],
        )

    def overlapping(self, start, end):
        start, end = start.to_bytes(self.width), end.to_bytes(self.width)
        pending = [(0, self.count)]
        while pending:
            left, right = pending.pop()
            if left >= right:
                continue
            middle = (left + right) // 2
            maximum = self.maximum[middle * self.width : (middle + 1) * self.width]
            minimum = self.data[left * self.stride : left * self.stride + self.width]
            if maximum < start or minimum > end:
                continue
            offset = middle * self.stride
            first = self.data[offset : offset + self.width]
            last = self.data[offset + self.width : offset + self.width * 2]
            if first <= end and last >= start:
                yield self.item(middle)
            pending.append((left, middle))
            if first <= end:
                pending.append((middle + 1, right))


class ASNSelection:
    def __init__(self, asn, sources, evidence):
        self.asn = asn
        self.sources = tuple(MappingProxyType(dict(source)) for source in sources)
        records = {4: [], 6: []}
        organizations = {}
        for item in evidence:
            organization = organizations.setdefault(item.organization, len(organizations))
            width = 4 if item.family == 4 else 16
            records[item.family].append(
                item.start.to_bytes(width)
                + item.end.to_bytes(width)
                + struct.pack(">II", item.source, organization)
            )
        self.organizations = tuple(organizations)
        self.trees = {}
        for family in (4, 6):
            self.trees[family] = IntervalTree(records.pop(family), family, self.organizations)
        self.size = sum(tree.count for tree in self.trees.values())
        self.memory_bytes = (
            sys.getsizeof(self.organizations)
            + sum(map(sys.getsizeof, self.organizations))
            + sys.getsizeof(self.sources)
            + sum(
                sys.getsizeof(dict(source))
                + sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in source.items())
                for source in self.sources
            )
            + sum(
                sys.getsizeof(tree) + sys.getsizeof(tree.data) + sys.getsizeof(tree.maximum)
                for tree in self.trees.values()
            )
        )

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
_build_lock = threading.Lock()
_cached_bytes = 0
_hits = _misses = 0
MAX_CACHED_BYTES = 64 * 1024**2
MAX_CACHED_SELECTIONS = 4


def _build_selection(snapshots, asn):
    sources = [
        {
            "source": source.id,
            "name": source.name,
            "version": state["version"],
            "snapshot": state["fingerprint"],
            "license": source.license,
            "attribution": source.attribution,
        }
        for source, _, state in snapshots
    ]

    def evidence():
        for source_index, (_, path, _) in enumerate(snapshots):
            with closing(readonly(path)) as connection:
                # New snapshots have an ASN index; older snapshots stay compatible.
                for row in connection.execute(
                    "SELECT family,start,end,organization FROM ranges WHERE asn=?", (asn,)
                ):
                    yield Evidence(
                        source_index,
                        row["family"],
                        int.from_bytes(row["start"]),
                        int.from_bytes(row["end"]),
                        row["organization"] or "",
                    )

    return ASNSelection(asn, sources, evidence())


def cache_info():
    """Internal diagnostics; byte accounting covers owned buffers/tables plus metadata."""
    with _cache_lock:
        return {
            "entries": len(_cache),
            "bytes": _cached_bytes,
            "max_bytes": MAX_CACHED_BYTES,
            "max_entries": MAX_CACHED_SELECTIONS,
            "intervals": sum(s.size for s in _cache.values()),
            "hits": _hits,
            "misses": _misses,
        }


def clear_cache():
    global _cached_bytes, _hits, _misses
    with _build_lock, _cache_lock:
        _cache.clear()
        _cached_bytes = _hits = _misses = 0


def select_asn(snapshots, asn):
    global _cached_bytes, _hits, _misses
    key = (
        asn,
        tuple(
            (
                s.id,
                str(path.resolve()),
                state["fingerprint"],
                state["version"],
                s.name,
                s.license,
                s.attribution,
            )
            for s, path, state in snapshots
        ),
    )
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            _hits += 1
            return _cache[key]
    # Serialize misses to avoid duplicate large builders and temporary memory spikes.
    with _build_lock:
        with _cache_lock:
            if key in _cache:
                _cache.move_to_end(key)
                _hits += 1
                return _cache[key]
            _misses += 1
        selection = _build_selection(snapshots, asn)
        with _cache_lock:
            if selection.memory_bytes <= MAX_CACHED_BYTES:
                while _cache and (
                    len(_cache) >= MAX_CACHED_SELECTIONS
                    or _cached_bytes + selection.memory_bytes > MAX_CACHED_BYTES
                ):
                    _, removed = _cache.popitem(last=False)
                    _cached_bytes -= removed.memory_bytes
                _cache[key] = selection
                _cached_bytes += selection.memory_bytes
        return selection
