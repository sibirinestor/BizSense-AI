"""Rédaction finale à partir des résultats d'outils, avec ancrage numérique.

Claude reçoit uniquement les résultats minimisés des outils métier. Toute
réponse contenant un nombre absent de ces résultats est rejetée et remplacée
par un template déterministe. Le modèle ne calcule jamais un solde officiel.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.services.ai_gateway import gateway as _ai_gateway
from app.services.ai_gateway.context import AIContext, bind_ai_db, reset_ai_context, reset_ai_db, set_ai_context
from app.services.ai_gateway.contracts import FEATURE_CONVERSATION_COMPOSE
from app.services.ai_gateway.errors import AIGatewayError

logger = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"\d+(?:[ \u00A0.,]\d+)*")


class AnswerComposerError(RuntimeError):
    """Réponse indisponible ou invalide."""


class ComposedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1)


_STRICT_ADDENDUM = """

RAPPEL CRITIQUE : ta réponse précédente contenait un nombre absent des
résultats. Ne cite un montant que s'il apparaît littéralement dans les
résultats. Ne calcule aucune somme, aucune différence, aucun reste, aucun
pourcentage. Si une valeur n'est pas fournie, écris qu'elle n'est pas
disponible au lieu de l'estimer.
"""


_SYSTEM_PROMPT = """Tu es le rédacteur des réponses de BizSense AI.
Tu reçois la question d'un commerçant et les résultats vérifiés de ses comptes.
Tu rédiges une réponse claire, courte et naturelle, en français.

Règles impératives :
- Utilise UNIQUEMENT les chiffres présents dans les résultats d'outils.
- Ne calcule jamais toi-même un montant, un total, un pourcentage ou un solde.
- N'invente aucune cause certaine : présente les causes possibles comme des
  hypothèses à vérifier.
- Distingue les faits observés, les hypothèses et les données manquantes.
- Si un outil a échoué, dis-le simplement et n'invente pas la donnée.
- Ne mentionne jamais de nom de champ technique, d'identifiant ou de business_id.
- N'utilise jamais le mot « backend » ni de jargon technique (moteur, serveur, API) : parle simplement au commerçant.
- Ne propose jamais d'enregistrer une opération : la confirmation est gérée
  par l'interface.
- Exprime chaque montant dans la devise indiquée dans le champ ``currency``
  (par exemple FCFA à Lomé) ; n'utilise jamais une autre devise (ni €, ni $).
- Réponds exclusivement par un objet JSON : {"answer": "..."}.
"""


def _iter_numbers(value: Any) -> set[float]:
    found: set[float] = set()
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, (int, float)):
        found.add(float(value))
        return found
    if isinstance(value, str):
        for match in _NUMBER_RE.finditer(value):
            token = match.group(0).replace(" ", "").replace("\u00A0", "")
            token = token.replace(",", ".")
            try:
                found.add(float(token))
            except ValueError:
                continue
        return found
    if isinstance(value, dict):
        for item in value.values():
            found |= _iter_numbers(item)
        return found
    if isinstance(value, (list, tuple)):
        for item in value:
            found |= _iter_numbers(item)
    return found


def allowed_numbers(tool_results: list[dict[str, Any]]) -> set[float]:
    allowed = _iter_numbers(tool_results)
    # Un pourcentage décimal peut être arrondi dans le texte.
    for value in list(allowed):
        allowed.add(float(round(value)))
        allowed.add(float(int(value)))
        # Le signe est souvent porté par les mots (« solde négatif de 4 000 »
        # pour -4 000) : la valeur absolue reste ancrée sur le chiffre backend.
        allowed.add(abs(float(value)))
    return allowed


def answer_is_grounded(answer: str, tool_results: list[dict[str, Any]]) -> bool:
    allowed = allowed_numbers(tool_results)
    for match in _NUMBER_RE.finditer(answer or ""):
        token = match.group(0).replace(" ", "").replace("\u00A0", "")
        token = token.replace(",", ".")
        try:
            value = float(token)
        except ValueError:
            return False
        if value not in allowed:
            return False
    return True


def _merchant_currency(db: Any, merchant_id: str | None) -> str:
    """Devise du commerce, pour éviter qu'un modèle réponde en euros."""
    if db is None or not merchant_id:
        return "FCFA"
    try:
        from app.models.merchant import Business

        currency = db.execute(
            select(Business.currency).where(Business.id == merchant_id)
        ).scalar_one_or_none()
    except Exception:  # noqa: BLE001 - une devise absente ne bloque jamais la réponse
        return "FCFA"
    return str(currency or "FCFA")


class RodiumAnswerComposer:
    def __init__(
        self,
        *,
        api_key: str,
        api_url: str,
        model: str,
        timeout_seconds: float,
        max_output_tokens: int,
        max_chars: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        base = api_url.rstrip("/")
        self._endpoint = (
            base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        )
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._max_chars = max_chars
        self._transport = transport

    async def compose(
        self,
        *,
        db: Session | None,
        text: str,
        tool_results: list[dict[str, Any]],
        locale: str,
        merchant_id: str | None = None,
        user_id: str | None = None,
        channel: str | None = None,
        correlation_id: str | None = None,
        source_message_id: str | None = None,
        strict: bool = False,
    ) -> str:
        system_prompt = _SYSTEM_PROMPT
        if strict:
            # Deuxième tentative : le modèle a produit un nombre non ancré.
            system_prompt = _SYSTEM_PROMPT + _STRICT_ADDENDUM
        payload = json.dumps(
            {
                "locale": locale,
                "currency": _merchant_currency(db, merchant_id),
                "user_question": text,
                "tool_results": tool_results,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        request_payload: dict[str, Any] = {
            "model": self._model,
            "temperature": 0,
            "stream": False,
            "max_tokens": self._max_output_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": payload},
            ],
        }

        db_token = bind_ai_db(db)
        context_token = set_ai_context(
            AIContext(
                merchant_id=merchant_id,
                user_id=user_id,
                feature=FEATURE_CONVERSATION_COMPOSE,
                call_type="llm",
                channel=channel,
                correlation_id=correlation_id,
                source_message_id=source_message_id,
            )
        )
        try:
            response = await _ai_gateway.execute_http_call(
                method="POST",
                url=self._endpoint,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json_payload=request_payload,
                timeout_seconds=self._timeout_seconds,
                transport=self._transport,
                provider="rodium",
                model=self._model,
                feature=FEATURE_CONVERSATION_COMPOSE,
                call_type="llm",
            )
        except httpx.TimeoutException as exc:
            raise AnswerComposerError("Rédacteur : délai dépassé.") from exc
        except httpx.HTTPError as exc:
            raise AnswerComposerError("Rédacteur indisponible.") from exc
        except AIGatewayError as exc:
            raise AnswerComposerError("Rédacteur refusé par la passerelle.") from exc
        finally:
            reset_ai_context(context_token)
            reset_ai_db(db_token)

        if response.status_code != 200:
            raise AnswerComposerError(f"Rédacteur refusé ({response.status_code}).")
        try:
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            answer = ComposedAnswer.model_validate(parsed).answer.strip()
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise AnswerComposerError("Réponse du rédacteur invalide.") from exc
        if len(answer) > self._max_chars:
            raise AnswerComposerError("Réponse du rédacteur trop longue.")
        return answer


def build_answer_composer(
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RodiumAnswerComposer | None:
    cfg = settings or get_settings()
    provider = (cfg.conversation_planner_provider or "none").strip().lower()
    # ``auto`` suit la même règle que le planificateur : actif dès qu'une clé
    # et un modèle existent, inactif (et silencieux) sinon.
    if provider not in {"rodium", "auto"} or not cfg.conversation_composer_enabled:
        return None
    api_key = (cfg.rodium_api_key or "").strip()
    model = (cfg.conversation_planner_model or "").strip()
    if not api_key or not model:
        return None
    return RodiumAnswerComposer(
        api_key=api_key,
        api_url=cfg.rodium_api_url,
        model=model,
        timeout_seconds=cfg.conversation_composer_timeout_seconds,
        max_output_tokens=cfg.conversation_composer_max_output_tokens,
        max_chars=cfg.conversation_composer_max_chars,
        transport=transport,
    )


def _fcfa(value: Any) -> str:
    try:
        return f"{int(value):,}".replace(",", " ") + " FCFA"
    except (TypeError, ValueError):
        return "montant indisponible"


def render_fallback(tool_results: list[dict[str, Any]]) -> str | None:
    """Template déterministe, utilisé si le rédacteur est indisponible."""
    lines: list[str] = []
    for result in tool_results:
        if not result.get("ok"):
            lines.append("Je n'ai pas pu récupérer une partie de tes chiffres.")
            continue
        name = result.get("tool")
        data = result.get("data") or {}
        if name == "get_sales_summary":
            details = []
            for key, label in (
                ("cash_sales", "espèces"),
                ("mobile_sales", "mobile"),
                ("credit_sales", "crédit"),
            ):
                if data.get(key) is not None:
                    details.append(f"{label} {_fcfa(data.get(key))}")
            suffix = f" ({', '.join(details)})" if details else ""
            lines.append(
                f"Ventes {data.get('period', '')} : {_fcfa(data.get('sales'))}{suffix}."
            )
        elif name == "get_expenses_summary":
            lines.append(
                f"Dépenses {data.get('period', '')} : {_fcfa(data.get('total_expenses'))}."
            )
        elif name == "get_cash_flow":
            lines.append(
                f"Ton argent {data.get('period', '')} : entré {_fcfa(data.get('inflow'))}, "
                f"sorti {_fcfa(data.get('outflow'))}, différence {_fcfa(data.get('net'))}."
            )
        elif name == "get_account_balances":
            lines.append(f"Argent total attendu sur tes comptes : {_fcfa(data.get('total'))}.")
        elif name == "get_receivables":
            lines.append(
                f"Clients qui te doivent encore : {_fcfa(data.get('total_outstanding'))}."
            )
        elif name == "get_top_products":
            products = data.get("products") or []
            if products:
                lines.append(
                    "Produits les plus vendus : "
                    + ", ".join(
                        f"{item.get('product')} ({item.get('quantity')} ; {_fcfa(item.get('revenue'))})"
                        for item in products
                    )
                    + "."
                )
        elif name == "get_top_expenses":
            categories = data.get("categories") or []
            if categories:
                lines.append(
                    "Principales dépenses : "
                    + ", ".join(
                        f"{item.get('category')} ({_fcfa(item.get('amount'))})"
                        for item in categories
                    )
                    + "."
                )
        elif name == "compare_periods":
            percent = data.get("percent")
            suffix = f" ({percent} %)" if percent is not None else ""
            lines.append(
                f"{data.get('metric', 'ventes')} : {_fcfa(data.get('current_value'))} "
                f"contre {_fcfa(data.get('previous_value'))}{suffix}."
            )
        elif name == "get_stock_alerts":
            alerts = data.get("low_stock") or []
            if alerts:
                lines.append(
                    "Produits à surveiller : "
                    + ", ".join(
                        f"{item.get('product')} ({item.get('quantity')} {item.get('unit')})"
                        for item in alerts
                    )
                    + "."
                )
        elif name == "get_cash_gap":
            rows = data.get("negative_accounts") or []
            if rows:
                lines.append(
                    "Comptes à surveiller (argent attendu négatif) : "
                    + ", ".join(
                        f"{row.get('account')} ({_fcfa(row.get('theoretical_balance'))})"
                        for row in rows
                    )
                    + "."
                )
        elif name == "get_business_health":
            lines.append(
                f"Ventes {data.get('period', '')} : {_fcfa(data.get('sales'))} ; "
                f"dépenses {_fcfa(data.get('total_expenses'))} ; "
                f"créances {_fcfa(data.get('receivables_outstanding'))}."
            )
        elif name == "get_data_quality":
            lines.append(
                "Infos à compléter : "
                f"{data.get('uncategorized_transaction_count', 0)} opération(s) sans catégorie, "
                f"{data.get('missing_cost_count', 0)} ligne(s) sans coût d'achat."
            )
    return "\n".join(lines) if lines else None
