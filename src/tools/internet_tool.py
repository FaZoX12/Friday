"""Internet Tool - Recherche web et requêtes HTTP."""

import logging
from typing import Any, Dict

import requests

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class InternetTool(BaseTool):
    """Outil d'accès Internet.

    Actions: search, download, http_get, http_post.
    Niveau de risque: MEDIUM (téléchargement = HIGH).
    """

    name = "internet"
    description = "Recherche web, téléchargement, requêtes HTTP"
    risk_level = RiskLevel.MEDIUM

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "search")

        if action == "search":
            return self._search(params)
        elif action == "http_get":
            return self._http_get(params)
        elif action == "download":
            return self._download(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action internet inconnue: {action}"
            )

    def _search(self, params: Dict[str, Any]) -> ExecutionResult:
        query = params.get("query", "")

        try:
            # Utiliser DuckDuckGo HTML (pas d'API key nécessaire)
            from duckduckgo_search import DDGS

            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=5))

            formatted = [
                {"title": r["title"], "href": r["href"], "body": r["body"]}
                for r in results
            ]

            logger.info(f"Recherche effectuée: {query}")
            return ExecutionResult.success_result(
                "SEARCH_SUCCESS", "", {"search_results": formatted, "query": query}
            )

        except ImportError:
            # Fallback simple avec requests
            logger.warning("duckduckgo_search non installé, fallback basique")
            return ExecutionResult.success_result(
                "SEARCH_FALLBACK", "", 
                {"query": query, "message": "Module duckduckgo_search recommandé"}
            )
        except Exception as e:
            return ExecutionResult.failure_result("SEARCH_ERROR", "", str(e))

    def _http_get(self, params: Dict[str, Any]) -> ExecutionResult:
        url = params.get("url", "")
        timeout = params.get("timeout", 30)

        try:
            response = requests.get(url, timeout=timeout)
            response.raise_for_status()

            return ExecutionResult.success_result(
                "HTTP_SUCCESS", "",
                {"status": response.status_code, "content_length": len(response.text)}
            )
        except Exception as e:
            return ExecutionResult.failure_result("HTTP_ERROR", "", str(e))

    def _download(self, params: Dict[str, Any]) -> ExecutionResult:
        url = params.get("url", "")
        path = params.get("path", "downloads/file")

        try:
            response = requests.get(url, stream=True, timeout=60)
            response.raise_for_status()

            from pathlib import Path
            dest = Path(path)
            dest.parent.mkdir(parents=True, exist_ok=True)

            with open(dest, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)

            return ExecutionResult.success_result(
                "DOWNLOAD_SUCCESS", "", {"path": str(dest), "size": dest.stat().st_size}
            )
        except Exception as e:
            return ExecutionResult.failure_result("DOWNLOAD_ERROR", "", str(e))

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["search", "http_get", "download"]
        return action in valid_actions
