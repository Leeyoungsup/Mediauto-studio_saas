"""Browser routes and caching policy for the Studio frontend."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

PAGE_ROUTES = {
    "home": "home.html",
    "project": "project.html",
    "ai": "app.html",
    "annotation": "annotation.html",
    "tissue-annotation": "annotation.html",
    "cell-annotation": "cell-annotation.html",
    "admin": "admin.html",
    "login": "login.html",
    "profile": "profile.html",
    "version": "version.html",
    "upload": "upload.html",
}


class NoCacheStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        str_lower = path.lower()
        if str_lower.endswith((".js", ".mjs", ".html", ".css")):
            # All deployed JS/CSS imports carry an explicit version query
            # parameter (for example ``app.js?v=...``).  Those immutable
            # assets do not need a conditional request on every page change;
            # revalidating them through the public domain added ~200–300 ms
            # per asset before the browser could execute the page.
            query = scope.get("query_string", b"")
            bool_versioned_asset = b"v=" in query
            if bool_versioned_asset and not str_lower.endswith(".html"):
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


def _page_handler(filename: str):
    async def serve_page():
        return FileResponse(FRONTEND_DIR / filename, headers={"Cache-Control": "no-cache, must-revalidate"})

    return serve_page


def _legacy_handler(page: str):
    async def redirect_page(request: Request):
        query = request.url.query
        return RedirectResponse(f"/{page}" + (f"?{query}" if query else ""), status_code=308)

    return redirect_page


def mount_frontend(app: FastAPI) -> None:
    """Register after the API routers so static assets cannot mask endpoints."""
    registered_files = set()
    for page, filename in PAGE_ROUTES.items():
        app.get(f"/{page}", include_in_schema=False)(_page_handler(filename))
        if filename not in registered_files:
            app.get(f"/{filename}", include_in_schema=False)(_legacy_handler(page))
            registered_files.add(filename)

    @app.get("/data-linkage", include_in_schema=False)
    @app.get("/data-linkage.html", include_in_schema=False)
    async def retired_linkage():
        return RedirectResponse("/project", status_code=308)

    if FRONTEND_DIR.exists():
        app.mount("/", NoCacheStaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
