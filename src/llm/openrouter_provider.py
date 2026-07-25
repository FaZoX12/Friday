"""OpenRouter Provider - Implémentation du LLMProvider.

Modèles par défaut:
- Principal: nvidia/nemotron-3-ultra-550b-a55b:free
- Vision: google/gemini-2.5-flash-lite

CORRECTION v2.3 — latence:
1. BUG CORRIGÉ: `payload["models"]` (liste de fallback OpenRouter) était
   TOUJOURS construite comme `[self._model] + fallback_models`, même quand
   l'appelant demandait explicitement un autre modèle via `generate(...,
   model=...)`. Résultat concret: ConversationTool a beau demander un modèle
   rapide pour les réponses vocales, OpenRouter recevait quand même le
   modèle principal (lent, "ultra" 550B, tier gratuit) en tête de liste de
   routage — l'override n'avait donc aucun effet réel sur la latence.
   Désormais le modèle explicitement demandé est toujours placé en tête.
2. `requests.Session()` réutilisée au lieu d'une connexion neuve à chaque
   appel (évite le handshake TCP/TLS répété).
"""

import json
import logging
from typing import Any, Dict, List, Optional

import requests

from ..agent.interfaces import LLMProvider

logger = logging.getLogger(__name__)


class OpenRouterProvider(LLMProvider):
    """Provider LLM via OpenRouter."""

    BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(
        self,
        api_key: str,
        model: str = "nvidia/nemotron-3-ultra-550b-a55b:free",
        vision_model: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
        timeout: int = 60,
        fallback_models: Optional[List[str]] = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._vision_model = vision_model or "google/gemini-2.5-flash-lite"
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._timeout = timeout
        self._fallback_models = fallback_models or [
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "google/gemini-2.5-flash-lite",
        ]
        # ========== CORRECTION latence: connexion HTTP réutilisée (keep-alive) ==========
        self._session = requests.Session()

        logger.info(f"🧠 LLM Principal: {self._model}")
        logger.info(f"👁️  LLM Vision:    {self._vision_model}")
        if self._fallback_models:
            logger.info(f"🔄 Fallbacks:      {', '.join(self._fallback_models)}")

        if not api_key:
            logger.warning("⚠️  Clé API OpenRouter non configurée")

    def generate(self, prompt: str, **kwargs: Any) -> str:
        """Génère une réponse texte via OpenRouter."""
        messages = [{"role": "user", "content": prompt}]
        return self._chat_completion(messages, **kwargs)

    def generate_structured(
        self, prompt: str, schema: Dict[str, Any], **kwargs: Any
    ) -> Dict[str, Any]:
        """Génère une réponse structurée selon un schéma JSON."""
        structured_prompt = (
            f"{prompt}\n\n"
            f"Tu dois répondre UNIQUEMENT avec un objet JSON valide "
            f"respectant ce schéma: {json.dumps(schema, ensure_ascii=False)}"
        )

        response_text = self.generate(structured_prompt, **kwargs)

        try:
            if "```json" in response_text:
                json_str = response_text.split("```json")[1].split("```")[0]
            elif "```" in response_text:
                json_str = response_text.split("```")[1].split("```")[0]
            else:
                json_str = response_text

            return json.loads(json_str.strip())
        except json.JSONDecodeError as e:
            logger.error(f"Échec parsing JSON: {e}")
            return {"error": "parse_failed", "raw_response": response_text}

    def supports_vision(self) -> bool:
        """Vérifie si le modèle supporte l'analyse d'images."""
        vision_models = ["claude", "gpt-4", "gemini", "llava"]
        return any(vm in self._vision_model.lower() for vm in vision_models)

    def _chat_completion(self, messages: list[dict], **kwargs: Any) -> str:
        """Effectue un appel API chat completion avec gestion d'erreurs."""
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://friday-v2.local",
            "X-Title": "Friday V2",
        }

        # ========== CORRECTION: le modèle explicitement demandé passe en tête ==========
        # Avant: payload["models"] ignorait toujours l'override "model" de l'appelant.
        requested_model = kwargs.get("model", self._model)

        payload = {
            "model": requested_model,
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", self._max_tokens),
            "temperature": kwargs.get("temperature", self._temperature),
        }

        if self._fallback_models:
            ordered_fallbacks = [requested_model] + [
                m for m in self._fallback_models if m != requested_model
            ]
            payload["models"] = ordered_fallbacks

        try:
            response = self._session.post(
                f"{self.BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
                timeout=kwargs.get("timeout", self._timeout),
            )

            if response.status_code == 400:
                error_detail = response.text[:300]
                logger.error(f"❌ ERREUR 400: {error_detail}")
                try:
                    err_json = response.json()
                    msg = err_json.get("error", {}).get("message", "Requête invalide")
                    if "not a valid model ID" in msg:
                        return (
                            f"ERREUR_API: Modèle invalide '{requested_model}'. "
                            f"Vérifie l'ID sur https://openrouter.ai/models"
                        )
                    return f"ERREUR_API: {msg}"
                except Exception:
                    return f"ERREUR_API: Requête invalide (400). {error_detail}"

            if response.status_code == 401:
                return "ERREUR_API: Clé API OpenRouter invalide"

            if response.status_code == 402:
                return "ERREUR_API: Crédits insuffisants"

            if response.status_code == 429:
                return "ERREUR_API: Trop de requêtes"

            if response.status_code >= 500:
                return f"ERREUR_API: Problème serveur ({response.status_code})"

            if response.status_code >= 400:
                return f"ERREUR_API: Erreur client ({response.status_code})"

            response.raise_for_status()

            data = response.json()

            if "choices" not in data or not data["choices"]:
                return "ERREUR_API: Réponse invalide du serveur"

            content = data["choices"][0]["message"]["content"]
            logger.debug(f"Réponse reçue ({len(content)} chars) via {requested_model}")
            return content

        except requests.exceptions.Timeout:
            return "ERREUR_API: Timeout"
        except requests.exceptions.ConnectionError:
            return "ERREUR_API: Pas de connexion Internet"
        except requests.exceptions.RequestException as e:
            return f"ERREUR_API: Problème réseau — {str(e)}"
        except (KeyError, IndexError):
            return "ERREUR_API: Format de réponse inattendu"

    def generate_with_image(self, prompt: str, image_path: str, **kwargs: Any) -> str:
        """Génère une réponse en analysant une image."""
        import base64

        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode("utf-8")

        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{image_data}"
                    }
                }
            ]
        }]

        return self._chat_completion(messages, model=self._vision_model, **kwargs)
