"""Dünner Client für die Cube REST API (meta, load, sql)."""

import json
from typing import Any

import httpx

from .config import settings


class CubeError(Exception):
    pass


class CubeClient:
    def __init__(self, base_url: str = settings.cube_api_url, token: str = settings.cube_api_token):
        self._http = httpx.Client(
            base_url=base_url, headers={"Authorization": token}, timeout=60.0
        )

    def meta(self, extended: bool = True) -> dict[str, Any]:
        resp = self._http.get("/meta", params={"extended": "true"} if extended else None)
        resp.raise_for_status()
        return resp.json()

    def load(self, query: dict[str, Any]) -> dict[str, Any]:
        return self._post_query("/load", query)

    def sql(self, query: dict[str, Any]) -> str | None:
        """Das von Cube generierte SQL (nur zur Transparenz im Client)."""
        try:
            result = self._post_query("/sql", query)
            return result.get("sql", {}).get("sql", [None])[0]
        except CubeError:
            return None

    def _post_query(self, path: str, query: dict[str, Any]) -> dict[str, Any]:
        # Cube antwortet bei langen Abfragen mit "Continue wait" -> erneut anfragen
        for _ in range(30):
            resp = self._http.post(path, content=json.dumps({"query": query}),
                                   headers={"Content-Type": "application/json"})
            body = resp.json() if resp.content else {}
            if body.get("error") == "Continue wait":
                continue
            if resp.status_code >= 400 or "error" in body:
                raise CubeError(body.get("error", f"HTTP {resp.status_code}"))
            return body
        raise CubeError("Cube timeout (Continue wait)")


cube = CubeClient()
