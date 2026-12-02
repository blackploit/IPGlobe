from dataclasses import dataclass, field


class IPGlobeError(Exception):
    """An actionable error suitable for display without a traceback."""


@dataclass(frozen=True)
class Artifact:
    name: str
    url: str
    format: str
    sha256: str | None = None
    unpacked_sha256: str | None = None
    size: int | None = None


@dataclass(frozen=True)
class Release:
    version: str
    artifacts: tuple[Artifact, ...]
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    kind: str
    license: str
    homepage: str
    attribution: str
    refresh_hours: int
    upstream: tuple[str, ...] = ()
    blocked_reason: str | None = None


@dataclass
class Record:
    start: str
    end: str
    country: str = ""
    region: str = ""
    city: str = ""
    latitude: float | None = None
    longitude: float | None = None
    asn: int | None = None
    organization: str = ""
    accuracy: str | None = None
