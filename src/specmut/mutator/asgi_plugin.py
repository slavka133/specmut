import asyncio
import importlib
import os
import sys
import threading
from pathlib import Path
from typing import Any

import httpx


class SyncASGITransport(httpx.BaseTransport):
    """Bridges synchronous httpx.Client requests directly to an in-memory ASGI app."""

    def __init__(self, app: Any) -> None:
        self._async_transport = httpx.ASGITransport(app=app)
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    async def _dispatch_async(self, request: httpx.Request) -> httpx.Response:
        async_resp = await self._async_transport.handle_async_request(request)
        body = await async_resp.aread()
        await async_resp.aclose()
        return httpx.Response(
            status_code=async_resp.status_code,
            headers=async_resp.headers,
            content=body,
            request=request,
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        future = asyncio.run_coroutine_threadsafe(self._dispatch_async(request), self._loop)
        return future.result(timeout=15.0)

    def close(self) -> None:
        if self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._async_transport.aclose(), self._loop).result(
                timeout=3.0
            )
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=2.0)


_SHARED_TRANSPORT: SyncASGITransport | None = None
_ORIG_CLIENT_INIT = httpx.Client.__init__


def _load_asgi_app(import_path: str) -> Any:
    sandbox_dir = str(Path.cwd().resolve())
    if sandbox_dir in sys.path:
        sys.path.remove(sandbox_dir)
    sys.path.insert(0, sandbox_dir)

    module_name, _, attr_name = import_path.partition(":")
    if not module_name or not attr_name:
        raise ValueError(f"Invalid ASGI import path: {import_path}")

    top_pkg = module_name.split(".", 1)[0]
    for mod_key in list(sys.modules):
        if mod_key == top_pkg or mod_key.startswith(f"{top_pkg}."):
            del sys.modules[mod_key]

    module = importlib.import_module(module_name)
    app = getattr(module, attr_name)
    for part in attr_name.split(".")[1:]:
        app = getattr(app, part)
    return app


def _patched_client_init(self: httpx.Client, *args: Any, **kwargs: Any) -> None:
    if kwargs.get("transport") is None and _SHARED_TRANSPORT is not None:
        kwargs["transport"] = _SHARED_TRANSPORT
    _ORIG_CLIENT_INIT(self, *args, **kwargs)


def pytest_configure(config: Any) -> None:
    global _SHARED_TRANSPORT
    app_import = os.getenv("SPECMUT_ASGI_APP")
    if not app_import:
        return
    app = _load_asgi_app(app_import)
    _SHARED_TRANSPORT = SyncASGITransport(app)
    httpx.Client.__init__ = _patched_client_init  # type: ignore[method-assign]


def pytest_unconfigure(config: Any) -> None:
    global _SHARED_TRANSPORT
    httpx.Client.__init__ = _ORIG_CLIENT_INIT  # type: ignore[method-assign]
    if _SHARED_TRANSPORT is not None:
        _SHARED_TRANSPORT.close()
        _SHARED_TRANSPORT = None
