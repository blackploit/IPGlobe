import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from ipglobe import asn


@pytest.fixture(autouse=True)
def isolated_cache():
    asn.clear_cache()
    yield
    asn.clear_cache()


def test_large_ipv6_selection_is_compact_and_reused(monkeypatch):
    builds = []

    def build(snapshots, number):
        builds.append(number)
        return asn.ASNSelection(
            number,
            [{"source": "test"}],
            (asn.Evidence(0, 6, n * 256, n * 256 + 255, "Example") for n in range(250_001)),
        )

    monkeypatch.setattr(asn, "_build_selection", build)
    first = asn.select_asn([], 13335)
    assert first.size == 250_001
    assert first.memory_bytes < 15 * 1024**2
    assert asn.select_asn([], 13335) is first
    assert builds == [13335] and asn.cache_info()["hits"] == 1
    assert list(first.intersections(6, 511, 512))[0][:2] == (511, 511)
    assert list(first.intersections(6, 511, 512))[1][:2] == (512, 512)


def test_byte_budget_and_lru_bound_eviction(monkeypatch):
    def build(_, number):
        return asn.ASNSelection(number, [{"source": "test"}], [asn.Evidence(0, 4, number, number, "A")])

    monkeypatch.setattr(asn, "_build_selection", build)
    size = build([], 1).memory_bytes
    monkeypatch.setattr(asn, "MAX_CACHED_BYTES", size * 2)
    first = asn.select_asn([], 1)
    asn.select_asn([], 2)
    assert asn.select_asn([], 1) is first  # ASN 2 is now the eviction candidate.
    asn.select_asn([], 3)
    assert asn.cache_info()["entries"] == 2 and asn.cache_info()["bytes"] <= size * 2
    asn.select_asn([], 2)
    assert asn.cache_info()["misses"] == 4
    monkeypatch.setattr(asn, "MAX_CACHED_BYTES", size - 1)
    asn.clear_cache()
    asn.select_asn([], 1)
    assert asn.cache_info()["entries"] == 0


def test_concurrent_misses_build_once(monkeypatch):
    builds = []
    barrier = threading.Barrier(4)

    def build(_, number):
        builds.append(number)
        time.sleep(0.05)
        return asn.ASNSelection(number, [{"source": "test"}], [asn.Evidence(0, 6, 0, 2**128 - 1, "A")])

    monkeypatch.setattr(asn, "_build_selection", build)

    def query(_):
        barrier.wait(timeout=5)
        return asn.select_asn([], 13335)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(query, range(4)))
    assert builds == [13335] and all(result is results[0] for result in results)
    assert asn.cache_info()["hits"] == 3


def test_duplicate_evidence_is_removed_without_losing_organization_boundaries():
    evidence = asn.Evidence(0, 4, 0, 255, "A")
    selection = asn.ASNSelection(
        13335, [{"source": "test"}], [evidence, evidence, asn.Evidence(0, 4, 64, 127, "B")]
    )
    assert selection.size == 2
    assert [(low, high, len(support)) for low, high, support in selection.intersections(4, 0, 255)] == [
        (0, 63, 1),
        (64, 127, 2),
        (128, 255, 1),
    ]
