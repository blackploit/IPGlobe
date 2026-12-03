"""Loopback-only, read-only API and bundled interactive map."""

import socket
import sqlite3
import threading
import webbrowser
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .contract import error_body, load_schema, metadata
from .models import IPGlobeError
from .service import SearchService

WEB_ROOT = Path(__file__).parent / "web"


def create_app(manager, offline=False):
    app = FastAPI(
        title="IPGlobe local API",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    service = SearchService(manager)
    query_lock = threading.Lock()

    def failure(status_code, code, message, fields=(), headers=None):
        return JSONResponse(error_body(code, message, fields), status_code=status_code, headers=headers)

    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        try:
            hostname = request.url.hostname
        except ValueError:
            hostname = None
        if hostname not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            return response_headers(
                failure(400, "host_not_allowed", "This local app does not accept that hostname.")
            )
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return response_headers(
                failure(
                    403, "cross_origin_forbidden", "Cross-origin requests are not accepted by this local app."
                )
            )
        response = await call_next(request)
        return response_headers(response)

    @app.exception_handler(IPGlobeError)
    async def query_error(request, exc):
        return failure(400, "invalid_query", str(exc))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        fields = [".".join(map(str, item["loc"])) for item in exc.errors()]
        return failure(422, "validation_error", "Invalid request parameters.", fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return failure(exc.status_code, code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        return response_headers(
            failure(
                500,
                "internal_error",
                "The local query failed. Inspect the server log and run 'ipglobe doctor'.",
            )
        )

    @app.exception_handler(sqlite3.Error)
    async def database_error(request, exc):
        return failure(
            503,
            "snapshot_unavailable",
            "A local snapshot is unreadable. Run 'ipglobe doctor' and update the affected source.",
        )

    @app.get("/api/status")
    def status():
        sources = manager.status()
        for source in sources:
            source["native_asn"] = source["id"] == "ipgeo-community"
            source["asn_dataset"] = source["kind"] == "network"
        return {
            **metadata(),
            "version": __version__,
            "offline": offline,
            "sources": sources,
            "asn_filter_policy": "any selected ASN dataset; exact inclusive range intersections",
            "map_radius_max_km": 2000,
            "basemap_url": None if offline else "https://tiles.openfreemap.org/styles/dark",
        }

    @app.get("/api/schema", include_in_schema=False)
    def schema():
        return JSONResponse(load_schema())

    @app.get("/api/places")
    def places(q: Annotated[str, Query(min_length=2, max_length=150)]):
        return {**metadata(), "places": service.places(q)}

    @app.get("/api/search")
    def near(
        lat: Annotated[float, Query(ge=-90, le=90, allow_inf_nan=False)],
        lon: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)],
        radius_km: Annotated[float, Query(gt=0, le=2000, allow_inf_nan=False)] = 25,
        family: Literal["both", "ipv4", "ipv6"] = "both",
        source: Annotated[list[str] | None, Query(max_length=20)] = None,
        asn: Annotated[int | None, Query(ge=1, le=4294967295)] = None,
        asn_source: Annotated[list[str] | None, Query(max_length=20)] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 200,
        west: Annotated[float | None, Query(ge=-180, le=180, allow_inf_nan=False)] = None,
        south: Annotated[float | None, Query(ge=-90, le=90, allow_inf_nan=False)] = None,
        east: Annotated[float | None, Query(ge=-180, le=180, allow_inf_nan=False)] = None,
        north: Annotated[float | None, Query(ge=-90, le=90, allow_inf_nan=False)] = None,
    ):
        coordinates = (west, south, east, north)
        bounds = None
        if any(value is not None for value in coordinates):
            if any(value is None for value in coordinates):
                raise IPGlobeError("Supply all four viewport bounds: west, south, east and north.")
            bounds = coordinates
        if not query_lock.acquire(blocking=False):
            return failure(
                429,
                "query_busy",
                "A query is still running. Please retry in a moment.",
                headers={"Retry-After": "1"},
            )
        try:
            return service.near(
                lat,
                lon,
                radius_km,
                family,
                limit,
                asn,
                source,
                include_map=True,
                asn_sources=asn_source,
                bounds=bounds,
            )
        finally:
            query_lock.release()

    app.mount("/", StaticFiles(directory=WEB_ROOT, html=True), name="map")

    def openapi():
        if app.openapi_schema:
            return app.openapi_schema
        document = get_openapi(title=app.title, version=app.version, routes=app.routes)

        def references(value):
            if isinstance(value, dict):
                return {
                    key: (
                        item.replace("#/$defs/", "#/components/schemas/IPGlobeV1_")
                        if key == "$ref"
                        else references(item)
                    )
                    for key, item in value.items()
                }
            if isinstance(value, list):
                return [references(item) for item in value]
            return value

        components = document.setdefault("components", {}).setdefault("schemas", {})
        components.update(
            {"IPGlobeV1_" + key: references(value) for key, value in load_schema()["$defs"].items()}
        )
        for path, success in {
            "/api/search": "search",
            "/api/status": "status",
            "/api/places": "places",
        }.items():
            responses = document["paths"][path]["get"]["responses"]
            responses["200"] = {
                "description": "IPGlobe contract v1",
                "content": {
                    "application/json": {"schema": {"$ref": "#/components/schemas/IPGlobeV1_" + success}}
                },
            }
            for status in (400, 403, 404, 405, 422, 429, 500, 503):
                responses[str(status)] = {
                    "description": "IPGlobe error contract v1",
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/IPGlobeV1_error"}}
                    },
                }
        app.openapi_schema = document
        return document

    app.openapi = openapi
    return app


def serve(manager, port=8765, no_browser=False, offline=False):
    # Bind before opening the browser so an occupied port cannot open an unrelated app.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", port))
        listener.listen(128)
        url = f"http://127.0.0.1:{port}"
        manager.reporter.message(f"IPGlobe map: {url}\nPress Ctrl+C to stop the local server.")
        app = create_app(manager, offline)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
        if not no_browser:
            threading.Timer(1, lambda: webbrowser.open(url)).start()
        uvicorn.Server(config).run(sockets=[listener])
    finally:
        listener.close()
    return 0
