from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import time
import uuid as _uuid
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import httpx
import sentry_sdk
import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pymacaroons import Macaroon, Verifier
from starlette.background import BackgroundTask

from lib.logging_config import setup as setup_logging
from lib.pricing import PricingEngine
from lib.hire_store import (
    HireError,
    HireForbidden,
    HireInsufficientBalance,
    HireInvalidState,
    HireNotFound,
    HireStore,
)
from lib.phoenix import PhoenixClient, PhoenixError
from lib.sideshift import SideShiftClient, SideShiftError
from lib.topup_store import (
    SupabaseTopupStore,
    TopupInsufficientBalance,
    TopupInvalidPayment,
    TopupInvalidToken,
    TopupInvoiceAlreadyClaimed,
    TopupMissingToken,
)
from lib.used_hashes import UsedHashSet


# ── Daily rate limiter (promo loss protection) ────────────────────
# Tiered daily call caps per endpoint path. Resets at midnight UTC.
# In-memory only — restarts reset counters (fine for promo).
DAILY_RATE_LIMITS: Dict[str, int] = {
    # Expensive: video gen, pro reasoning models
    "/v1/video/generations": 10,
    # Medium: image gen/edit/variations
    "/v1/images/generations": 200,
    "/v1/images/edits": 200,
    "/v1/images/variations": 200,
    # Cheap: everything else gets 1000
    "_default": 1000,
}

_daily_counters: Dict[str, int] = {}
_daily_counters_date: str = ""
_UUID_PATH_RE = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}(?=/|$)"
)

REQUESTS_TOTAL = Counter(
    "requests_total",
    "Total HTTP requests handled by the gateway",
    ("method", "path", "status", "auth_method"),
)
REQUEST_LATENCY_SECONDS = Histogram(
    "request_latency_seconds",
    "HTTP request latency in seconds",
    ("method", "path"),
)
UPSTREAM_LATENCY_SECONDS = Histogram(
    "upstream_latency_seconds",
    "Latency for upstream provider requests in seconds",
    ("provider",),
)
USD_REVENUE_TOTAL = Counter(
    "usd_revenue_total",
    "Estimated USD revenue charged by provider/model",
    ("provider", "model"),
)
UPSTREAM_ERRORS_TOTAL = Counter(
    "upstream_errors_total",
    "Count of upstream request failures by provider/status",
    ("provider", "status"),
)


def _check_daily_limit(normalized_path: str) -> Optional[str]:
    """Return error message if daily limit exceeded, else None."""
    global _daily_counters, _daily_counters_date
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if today != _daily_counters_date:
        _daily_counters = {}
        _daily_counters_date = today

    limit = DAILY_RATE_LIMITS.get(normalized_path, DAILY_RATE_LIMITS["_default"])
    count = _daily_counters.get(normalized_path, 0)
    if count >= limit:
        return f"Daily limit of {limit} calls reached for {normalized_path}. Resets at midnight UTC."
    _daily_counters[normalized_path] = count + 1
    return None


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.yaml"
PRICING_PATH = BASE_DIR / "pricing.yaml"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
FRONTEND_PUBLIC_DIR = BASE_DIR / "frontend" / "public"
FRONTEND_INDEX = FRONTEND_DIST_DIR / "index.html"
SATRING_VERIFY_PATH = BASE_DIR / ".well-known" / "satring-verify"

load_dotenv(BASE_DIR / ".env.secrets")
load_dotenv(BASE_DIR / ".env")

setup_logging()
logger = logging.getLogger("server")

_sentry_dsn = os.getenv("SENTRY_DSN", "").strip()
if _sentry_dsn:
    sentry_sdk.init(
        dsn=_sentry_dsn,
        send_default_pii=True,
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
    )
    logger.info("sentry_initialized")

with CONFIG_PATH.open("r", encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)

with PRICING_PATH.open("r", encoding="utf-8") as f:
    PRICING_CONFIG = yaml.safe_load(f)


def _build_error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def _resolve_end_user_ip(request: Request) -> Optional[str]:
    """Resolve a public end-user IP from proxy headers."""
    candidates: List[str] = []

    cf_connecting_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_connecting_ip:
        candidates.append(cf_connecting_ip)

    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        candidates.extend(part.strip() for part in xff.split(",") if part.strip())

    x_real_ip = request.headers.get("x-real-ip", "").strip()
    if x_real_ip:
        candidates.append(x_real_ip)

    if request.client and request.client.host:
        candidates.append(request.client.host.strip())

    for candidate in candidates:
        try:
            parsed = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if (
            parsed.is_private
            or parsed.is_loopback
            or parsed.is_link_local
            or parsed.is_reserved
            or parsed.is_multicast
            or parsed.is_unspecified
        ):
            continue
        return candidate
    return None


def _build_sideshift_error(exc: SideShiftError, *, default_code: str, default_message: str) -> JSONResponse:
    status = exc.status_code
    provider_code = (exc.provider_code or "").upper()
    provider_message = (exc.provider_message or str(exc)).lower()

    if "x-user-ip header must be set" in provider_message:
        return _build_error(
            400,
            "missing_user_ip",
            "Could not determine a public end-user IP for this swap request.",
        )

    if provider_code == "ACCESS_DENIED" or status in {401, 403}:
        return _build_error(
            503,
            "swap_provider_denied",
            "Swap provider denied this request. Verify SideShift account access and credentials.",
        )

    if status in {400, 422}:
        return _build_error(
            400,
            "invalid_swap_request",
            "Swap request was rejected by provider parameters.",
        )

    if status == 429:
        return _build_error(
            503,
            "swap_rate_limited",
            "Swap provider is temporarily rate limited. Please retry shortly.",
        )

    return _build_error(503, default_code, default_message)


def _canonical_hash(payment_hash: str) -> str:
    return payment_hash.strip().lower()


def _hash_from_preimage(preimage: str) -> str:
    preimage = preimage.strip()
    if not preimage:
        raise ValueError("Missing preimage")

    try:
        raw = bytes.fromhex(preimage)
    except ValueError as exc:
        raise ValueError("Preimage must be hex-encoded") from exc

    if len(raw) != 32:
        raise ValueError("Preimage must decode to 32 bytes")

    return hashlib.sha256(raw).hexdigest()


def _resolve_api_endpoint(
    api_name: str, endpoint_path: str, method: str
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], str]:
    api_config = CONFIG.get("apis", {}).get(api_name)
    raw_path = "/" + endpoint_path.lstrip("/")
    candidates = {
        raw_path.rstrip("/"),
        f"/v1/{endpoint_path.lstrip('/')}".rstrip("/"),
    }
    normalized_method = method.upper()
    if api_config is None:
        return None, None, raw_path

    for endpoint in api_config.get("endpoints", []):
        if endpoint.get("method", "POST").upper() != normalized_method:
            continue
        configured_path = endpoint.get("path", "").rstrip("/")
        if configured_path in candidates:
            return api_config, endpoint, configured_path

    return api_config, None, raw_path


def _iter_endpoint_candidates(
    normalized_path: str,
    method: str,
) -> List[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
    candidates: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
    normalized_method = method.upper()
    for api_name, api_config in CONFIG.get("apis", {}).items():
        for endpoint in api_config.get("endpoints", []):
            if endpoint.get("method", "POST").upper() != normalized_method:
                continue
            if endpoint.get("path", "").rstrip("/") != normalized_path.rstrip("/"):
                continue
            candidates.append((api_name, api_config, endpoint))
    return candidates


async def _select_unified_target(
    normalized_path: str,
    method: str,
    request_body: Dict[str, Any],
    raw_bytes: bytes,
) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    """Select provider/endpoint/model for unified /api/v1 routes.

    Selection strategy:
    - Match candidates by endpoint path + method.
    - If model is provided, include exact matches and tail aliases (e.g. gpt-4o-mini
      matches openai/gpt-4o-mini).
    - Choose candidate with lowest estimated USD cost; break ties by match score.
    """
    candidates = _iter_endpoint_candidates(normalized_path, method)
    if not candidates:
        return None, None, None, None

    requested_model = str(request_body.get("model", "")).strip()
    evaluations: List[
        Tuple[float, int, str, Dict[str, Any], Dict[str, Any], str]
    ] = []

    for api_name, api_config, endpoint in candidates:
        models = endpoint.get("models", {}) or {}
        configured_models = [m for m in models.keys() if m != "_default"]
        routed_models: List[Tuple[str, int]] = []

        if requested_model:
            for candidate_model in configured_models:
                score = _model_match_score(requested_model, candidate_model)
                if score > 0:
                    routed_models.append((candidate_model, score))
            if not routed_models and requested_model in models:
                routed_models.append((requested_model, 3))
            # Unified routing is model-directed: if a model is explicitly requested
            # and no provider advertises it, return model_not_supported.
            if not routed_models:
                continue
        else:
            if configured_models:
                routed_models.append((configured_models[0], 1))
            elif "_default" in models:
                routed_models.append(("_default", 1))
            else:
                routed_models.append(("_default", 1))

        for routed_model, score in routed_models:
            eval_body = dict(request_body)
            if routed_model and routed_model != "_default":
                eval_body["model"] = routed_model
                eval_bytes = json.dumps(
                    eval_body, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")
            else:
                eval_bytes = raw_bytes
            try:
                quote = await _estimate_price(
                    endpoint, eval_body, eval_bytes, model_override=routed_model
                )
            except LookupError:
                continue
            evaluations.append(
                (
                    float(quote.estimated_usd),
                    -score,
                    api_name,
                    api_config,
                    endpoint,
                    quote.model_name,
                )
            )

    if not evaluations:
        return None, None, None, None

    evaluations.sort(key=lambda item: (item[0], item[1], item[2]))
    _, _, selected_api_name, selected_api_config, selected_endpoint, selected_model = evaluations[0]
    return selected_api_name, selected_api_config, selected_endpoint, selected_model


def _utc_timestamp_iso(timestamp: float) -> Optional[str]:
    if timestamp <= 0:
        return None
    return (
        datetime.fromtimestamp(timestamp, tz=timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _frontend_missing_response() -> JSONResponse:
    return _build_error(
        503,
        "frontend_unavailable",
        "Frontend build not found. Run `cd frontend && npm run build`.",
    )


def _frontend_index_response() -> Response:
    if not FRONTEND_INDEX.exists():
        return _frontend_missing_response()
    return FileResponse(FRONTEND_INDEX)


def _resolve_frontend_file(path: str) -> Optional[Path]:
    if not path:
        return FRONTEND_INDEX if FRONTEND_INDEX.exists() else None

    requested_path = Path(path)
    if requested_path.is_absolute() or ".." in requested_path.parts:
        return None

    candidate = (FRONTEND_DIST_DIR / requested_path).resolve()
    dist_root = FRONTEND_DIST_DIR.resolve()
    if dist_root not in candidate.parents and candidate != dist_root:
        return None
    if candidate.is_file():
        return candidate
    # Check for prerendered index.html (e.g. /doc -> dist/doc/index.html)
    index_candidate = (FRONTEND_DIST_DIR / requested_path / "index.html").resolve()
    if dist_root in index_candidate.parents and index_candidate.is_file():
        return index_candidate
    return None


def _max_request_bytes(endpoint: Dict[str, Any]) -> int:
    endpoint_cap = endpoint.get("max_request_bytes")
    if endpoint_cap is not None:
        return int(endpoint_cap)
    return int(CONFIG.get("max_request_bytes", 32768))


def _resolve_model_config(
    endpoint: Dict[str, Any], model_name: str
) -> Optional[Dict[str, Any]]:
    models = endpoint.get("models", {})
    model_entry = models.get(model_name)
    if model_entry is None:
        model_entry = models.get("_default")
    if model_entry is None:
        return None
    if isinstance(model_entry, dict):
        return model_entry
    return {"value": model_entry}


@dataclass
class PriceQuote:
    model_name: str
    price_type: str
    settlement_mode: str
    estimated_usd: float
    estimated_usd_micros: int
    estimated_sats: int


def _endpoint_settlement_mode(endpoint: Dict[str, Any]) -> str:
    mode = str(endpoint.get("settlement_mode", "")).strip().lower()
    if mode in {"variable", "deterministic"}:
        return mode
    # Default behavior: token-usage endpoints are variable, others deterministic.
    if endpoint.get("price_type", "") == "token_usage":
        return "variable"
    return "deterministic"


def _model_tail(model_name: str) -> str:
    return str(model_name).rsplit("/", 1)[-1]


def _model_match_score(requested_model: str, candidate_model: str) -> int:
    requested = requested_model.strip()
    candidate = candidate_model.strip()
    if not requested or not candidate:
        return 0
    if requested == candidate:
        return 3
    if _model_tail(requested) == _model_tail(candidate):
        return 2
    return 0


async def _estimate_price(
    endpoint: Dict[str, Any],
    body: Dict[str, Any],
    raw_bytes: bytes,
    model_override: Optional[str] = None,
) -> PriceQuote:
    """Estimate request price in both USD and sats.

    Dispatches to the appropriate pricing strategy based on endpoint price_type.
    For token-based endpoints, returns a conservative estimate (input heuristic +
    max_output_tokens). For fixed-price endpoints (images, TTS, video, flat), returns
    exact price.
    """
    price_type = endpoint.get("price_type", "")
    requested_model = model_override if model_override is not None else body.get("model")
    model_name = str(requested_model) if requested_model is not None else "_default"
    models = endpoint.get("models", {})

    if models and requested_model is not None and model_name not in models:
        raise LookupError(f"model_not_supported:{model_name}")
    if models and requested_model is None and "_default" not in models:
        raise LookupError(f"model_not_supported:{model_name}")

    if price_type == "flat":
        flat_key = endpoint.get("flat_key", "")
        estimated_sats = pricing_engine.price_flat(flat_key)
        estimated_usd = await pricing_engine.price_flat_usd(flat_key)
        return PriceQuote(
            model_name=model_name,
            price_type=price_type,
            settlement_mode=_endpoint_settlement_mode(endpoint),
            estimated_usd=estimated_usd,
            estimated_usd_micros=pricing_engine.usd_to_micros(estimated_usd),
            estimated_sats=estimated_sats,
        )

    estimated_usd = await pricing_engine.estimate_usd(price_type, model_name, body, raw_bytes)
    estimated_sats = await pricing_engine.usd_to_sats(estimated_usd)
    return PriceQuote(
        model_name=model_name,
        price_type=price_type,
        settlement_mode=_endpoint_settlement_mode(endpoint),
        estimated_usd=estimated_usd,
        estimated_usd_micros=pricing_engine.usd_to_micros(estimated_usd),
        estimated_sats=estimated_sats,
    )


def _apply_output_token_cap(
    endpoint: Dict[str, Any],
    body: Dict[str, Any],
) -> Dict[str, Any]:
    """Enforce max_output_tokens cap from model config on a request body."""
    requested_model = body.get("model")
    model_name = str(requested_model) if requested_model is not None else "_default"
    model_config = _resolve_model_config(endpoint, model_name)
    if model_config is None:
        raise LookupError(f"model_not_supported:{model_name}")

    cap = model_config.get("max_output_tokens")
    if cap is not None:
        cap_int = int(cap)
        requested_max = body.get("max_tokens")
        if requested_max is None:
            requested_max = body.get("max_completion_tokens")
        if requested_max is None:
            requested_max = body.get("max_output_tokens")
        try:
            requested_max_int = int(requested_max) if requested_max is not None else None
        except (TypeError, ValueError):
            requested_max_int = None

        if requested_max_int is None or requested_max_int > cap_int:
            body["max_output_tokens"] = cap_int
        else:
            body["max_output_tokens"] = requested_max_int
    body.pop("max_completion_tokens", None)
    body.pop("max_tokens", None)
    return body


def _apply_request_rules(
    endpoint_path: str,
    endpoint: Dict[str, Any],
    request_body: Dict[str, Any],
) -> Dict[str, Any]:
    body = dict(request_body)

    if endpoint_path == "/v1/chat/completions":
        body = _apply_output_token_cap(endpoint, body)
        # Restore max_tokens key for chat completions API compatibility
        cap_val = body.pop("max_output_tokens", None)
        if cap_val is not None:
            body["max_tokens"] = cap_val

    if endpoint_path == "/v1/responses":
        body = _apply_output_token_cap(endpoint, body)

    if endpoint_path in {"/v1/images/generations", "/v1/images/edits"}:
        body["n"] = 1

    if endpoint_path == "/v1/video/generations":
        body["n"] = 1

    return body


_REQUIRED_FIELDS: Dict[str, list[tuple[str, Any]]] = {
    "/v1/chat/completions": [("messages", list)],
    "/v1/responses": [("input", (str, list))],
    "/v1/images/generations": [("prompt", str)],
    "/v1/audio/speech": [("input", str), ("voice", str)],
    "/v1/embeddings": [("input", (str, list))],
    "/v1/moderations": [("input", (str, list))],
    "/v1/video/generations": [("prompt", str)],
}


def _expected_type_label(expected_type: Any) -> str:
    if isinstance(expected_type, tuple):
        return " or ".join(t.__name__ for t in expected_type)
    if isinstance(expected_type, type):
        return expected_type.__name__
    return "valid type"


def _validate_required_fields(
    normalized_path: str,
    request_body: Dict[str, Any],
) -> Optional[JSONResponse]:
    """
    Validate required JSON fields before issuing an invoice.

    Multipart endpoints (audio/transcriptions, audio/translations, images/edits,
    images/variations) are intentionally not pre-validated here because the
    request body is stored as raw multipart bytes, not parsed into JSON.
    """
    requirements = _REQUIRED_FIELDS.get(normalized_path)
    if not requirements:
        return None

    for field_name, expected_type in requirements:
        value = request_body.get(field_name)
        if value is None:
            return _build_error(
                400,
                "missing_required_field",
                f"Required field '{field_name}' is missing",
            )

        if not isinstance(value, expected_type):
            return _build_error(
                400,
                "invalid_field_type",
                f"Field '{field_name}' must be {_expected_type_label(expected_type)}",
            )

        if isinstance(value, list) and len(value) == 0:
            return _build_error(
                400,
                "invalid_field_value",
                f"Field '{field_name}' must not be empty",
            )

        if isinstance(value, str) and not value.strip():
            return _build_error(
                400,
                "invalid_field_value",
                f"Field '{field_name}' must not be empty",
            )

    return None


def _sats_to_usd_cents(sats: int, btc_usd: Optional[float]) -> Optional[float]:
    if btc_usd is None:
        return None
    cents = (
        Decimal(sats)
        * Decimal(str(btc_usd))
        / Decimal("100000000")
        * Decimal("100")
    )
    return float(cents.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _build_catalog(
    btc_usd: Optional[float],
    btc_usd_updated_at: Optional[str],
) -> Dict[str, Any]:
    markup_pct = PRICING_CONFIG.get("markup_percent", 10)
    image_rates = PRICING_CONFIG.get("image_rates", {})
    tts_rates = PRICING_CONFIG.get("tts_rates", {})
    audio_rates = PRICING_CONFIG.get("audio_rates", {})
    embedding_rates = PRICING_CONFIG.get("embedding_rates", {})
    video_rates = PRICING_CONFIG.get("video_rates", {})
    apis: Dict[str, Any] = {}
    for api_name, api_config in CONFIG.get("apis", {}).items():
        endpoints = []
        for endpoint in api_config.get("endpoints", []):
            price_type = endpoint.get("price_type", "")
            item: Dict[str, Any] = {
                "path": endpoint.get("path"),
                "method": endpoint.get("method", "POST"),
                "price_type": price_type,
                "settlement_mode": _endpoint_settlement_mode(endpoint),
                "description": endpoint.get("description", ""),
            }
            if endpoint.get("example"):
                item["example"] = endpoint["example"]

            if price_type == "flat":
                flat_key = endpoint.get("flat_key", "")
                item["pricing"] = "flat"
                price_sats = pricing_engine.price_flat(flat_key)
                item["price_sats"] = price_sats
                usd_cents = _sats_to_usd_cents(price_sats, btc_usd)
                if usd_cents is not None:
                    item["price_usd_cents"] = usd_cents
            else:
                item["pricing"] = price_type
                item["markup_percent"] = markup_pct
                models_list = list(endpoint.get("models", {}).keys())
                if models_list:
                    token_rates = PRICING_CONFIG.get("token_rates", {})
                    fallback_rate = token_rates.get("_default", {})
                    out_models: Dict[str, Dict[str, Any]] = {}
                    for model_name in models_list:
                        model_cfg: Dict[str, Any] = {}
                        endpoint_model_cfg = endpoint["models"][model_name]
                        if isinstance(endpoint_model_cfg, dict) and endpoint_model_cfg.get("max_output_tokens"):
                            model_cfg["max_output_tokens"] = endpoint_model_cfg.get("max_output_tokens")
                        if price_type == "token_usage":
                            rate = token_rates.get(model_name, fallback_rate)
                            if isinstance(rate, dict):
                                model_cfg["input_usd_per_mtok"] = float(rate.get("input", 0))
                                model_cfg["output_usd_per_mtok"] = float(rate.get("output", 0))
                        elif price_type == "image_generation":
                            rate = image_rates.get(model_name, image_rates.get("_default", {}))
                            if isinstance(rate, dict):
                                model_cfg["price_matrix"] = rate
                        elif price_type == "tts":
                            rate = tts_rates.get(model_name, tts_rates.get("_default"))
                            if rate is not None:
                                model_cfg["usd_per_mchar"] = float(rate)
                        elif price_type == "audio_transcription":
                            rate = audio_rates.get(model_name, audio_rates.get("_default"))
                            if rate is not None:
                                model_cfg["usd_per_minute_estimated"] = float(rate)
                        elif price_type == "embedding":
                            rate = embedding_rates.get(model_name, embedding_rates.get("_default"))
                            if rate is not None:
                                model_cfg["usd_per_mtok"] = float(rate)
                        elif price_type == "video_generation":
                            rate = video_rates.get(model_name, video_rates.get("_default"))
                            if rate is not None:
                                model_cfg["usd_per_second"] = float(rate)
                        out_models[model_name] = model_cfg
                    item["models"] = out_models

            endpoints.append(item)

        apis[api_name] = {
            "name": api_config.get("name"),
            "endpoints": endpoints,
        }

    return {
        "btc_usd": btc_usd,
        "btc_usd_updated_at": btc_usd_updated_at,
        "markup_percent": markup_pct,
        "apis": apis,
    }


def _read_api_key(api_name: str, api_config: Dict[str, Any]) -> str:
    env_name = api_config.get("api_key_env", "")
    value = os.getenv(env_name, "")
    if not value:
        raise RuntimeError(f"missing upstream key: {env_name} for {api_name}")
    return value


def _create_l402_macaroon(
    payment_hash: str, amount_sats: int, account_id: Optional[str] = None,
) -> str:
    macaroon = Macaroon(
        location=L402_LOCATION,
        identifier=payment_hash,
        key=L402_ROOT_KEY,
    )
    macaroon.add_first_party_caveat(f"payment_hash={payment_hash}")
    macaroon.add_first_party_caveat(f"amount_sats={amount_sats}")
    if account_id:
        macaroon.add_first_party_caveat(f"account_id={account_id}")
    return macaroon.serialize()


def _parse_l402_authorization(auth_header: str) -> Tuple[str, str]:
    prefix = "L402 "
    if not auth_header.startswith(prefix):
        raise ValueError("Authorization header must start with 'L402 '")

    payload = auth_header[len(prefix):].strip()
    if ":" not in payload:
        raise ValueError("Authorization header must be 'L402 <macaroon>:<preimage>'")

    macaroon_b64, preimage = payload.rsplit(":", 1)
    if not macaroon_b64.strip() or not preimage.strip():
        raise ValueError("Authorization header must include macaroon and preimage")

    return macaroon_b64.strip(), preimage.strip()


def _resolve_token(request: Request) -> Optional[str]:
    """Extract prepaid token from X-Token header or Bearer auth.

    Priority: X-Token > Authorization: Bearer abl_*
    The Bearer fallback lets OpenAI SDK clients pass a prepaid token as api_key.
    """
    x_token = request.headers.get("x-token", "").strip()
    if x_token:
        return x_token
    # OpenAI SDK compatibility: Bearer abl_* → prepaid token
    auth = request.headers.get("authorization", "").strip()
    if auth.startswith("Bearer "):
        bearer_value = auth[7:].strip()
        if bearer_value.startswith("abl_"):
            return bearer_value
    return None


def _resolve_auth_method(request: Request) -> str:
    if _resolve_token(request):
        return "token"
    auth = request.headers.get("authorization", "").strip()
    if auth.startswith("L402 "):
        return "l402"
    return "none"


def _request_path_label(request: Request) -> str:
    route = request.scope.get("route")
    route_path = getattr(route, "path", None)
    if isinstance(route_path, str) and route_path:
        return route_path
    path = request.url.path
    return _UUID_PATH_RE.sub("/{id}", path)


def _extract_l402_caveats(macaroon: Macaroon) -> Tuple[str, int, Optional[str]]:
    payment_hash: Optional[str] = None
    amount_sats: Optional[int] = None
    account_id: Optional[str] = None

    for caveat in macaroon.caveats:
        caveat_id = getattr(caveat, "caveat_id", "")
        if isinstance(caveat_id, bytes):
            caveat_str = caveat_id.decode("utf-8", "ignore")
        else:
            caveat_str = str(caveat_id)

        key, sep, value = caveat_str.partition("=")
        if sep != "=":
            continue
        key = key.strip()
        value = value.strip()

        if key == "payment_hash":
            if payment_hash is not None:
                raise ValueError("Duplicate payment_hash caveat")
            payment_hash = _canonical_hash(value)
        elif key == "amount_sats":
            if amount_sats is not None:
                raise ValueError("Duplicate amount_sats caveat")
            try:
                amount_sats = int(value)
            except ValueError as exc:
                raise ValueError("amount_sats caveat must be an integer") from exc
        elif key == "account_id":
            account_id = value

    if not payment_hash:
        raise ValueError("Missing payment_hash caveat")
    if amount_sats is None or amount_sats < 0:
        raise ValueError("Missing or invalid amount_sats caveat")

    return payment_hash, amount_sats, account_id


def _verify_l402_macaroon(macaroon_b64: str) -> Tuple[str, int, Optional[str]]:
    try:
        macaroon = Macaroon.deserialize(macaroon_b64)
    except Exception as exc:
        raise ValueError("Invalid macaroon format") from exc

    verifier = Verifier()
    verifier.satisfy_general(lambda _: True)
    try:
        verifier.verify(macaroon, L402_ROOT_KEY)
    except Exception as exc:
        raise ValueError("Invalid macaroon signature") from exc

    return _extract_l402_caveats(macaroon)


async def _proxy_upstream(
    api_name: str,
    normalized_path: str,
    api_config: Dict[str, Any],
    endpoint_config: Dict[str, Any],
    request_bytes: bytes,
    request_content_type: str,
) -> Response:
    upstream_url = f"{api_config.get('upstream_base', '').rstrip('/')}{normalized_path}"
    if not upstream_url.startswith("http"):
        return _build_error(502, "upstream_error", "Invalid upstream URL")

    try:
        api_key = _read_api_key(api_name, api_config)
    except RuntimeError as exc:
        return _build_error(502, "upstream_error", str(exc))

    headers = {
        api_config.get("auth_header", "Authorization"): (
            f"{api_config.get('auth_prefix', '')}{api_key}"
        ),
        "Content-Type": request_content_type or "application/octet-stream",
    }
    headers.update(api_config.get("extra_headers", {}))

    method = endpoint_config.get("method", "POST").upper()
    wants_stream = False
    if normalized_path in {"/v1/chat/completions", "/v1/responses"}:
        try:
            payload = json.loads(request_bytes.decode("utf-8"))
            wants_stream = bool(payload.get("stream"))
        except Exception:
            wants_stream = False

    if wants_stream:
        stream_client = httpx.AsyncClient(timeout=None)
        stream_cm = stream_client.stream(
            method=method,
            url=upstream_url,
            content=request_bytes,
            headers=headers,
        )
        upstream_started = time.monotonic()
        try:
            upstream_response = await stream_cm.__aenter__()
        except httpx.HTTPError as exc:
            await stream_client.aclose()
            UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status="network_error").inc()
            return _build_error(502, "upstream_error", f"Upstream request failed: {exc}")
        upstream_latency = time.monotonic() - upstream_started
        UPSTREAM_LATENCY_SECONDS.labels(provider=api_name).observe(upstream_latency)
        if upstream_response.status_code >= 400:
            UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status=str(upstream_response.status_code)).inc()
        logger.info(
            "upstream_response",
            extra={
                "provider": api_name,
                "status": upstream_response.status_code,
                "upstream_latency_ms": int(upstream_latency * 1000),
            },
        )

        content_type = upstream_response.headers.get("content-type", "text/event-stream")

        async def stream_chunks() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream_response.aiter_bytes():
                    yield chunk
            finally:
                await stream_cm.__aexit__(None, None, None)
                await stream_client.aclose()

        return StreamingResponse(
            stream_chunks(),
            status_code=upstream_response.status_code,
            media_type=content_type,
        )

    slow_paths = {
        "/v1/video/generations",
        "/v1/responses",
        "/v1/images/generations",
        "/v1/images/edits",
    }
    upstream_timeout = 600 if normalized_path in slow_paths else 180

    upstream_started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=upstream_timeout) as client:
            upstream_response = await client.request(
                method=method,
                url=upstream_url,
                content=request_bytes,
                headers=headers,
            )
    except httpx.HTTPError as exc:
        UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status="network_error").inc()
        return _build_error(502, "upstream_error", f"Upstream request failed: {exc}")
    upstream_latency = time.monotonic() - upstream_started
    UPSTREAM_LATENCY_SECONDS.labels(provider=api_name).observe(upstream_latency)
    if upstream_response.status_code >= 400:
        UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status=str(upstream_response.status_code)).inc()
    logger.info(
        "upstream_response",
        extra={
            "provider": api_name,
            "status": upstream_response.status_code,
            "upstream_latency_ms": int(upstream_latency * 1000),
        },
    )

    content_type = upstream_response.headers.get("content-type", "application/json")
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        media_type=content_type,
    )


async def _proxy_upstream_with_usage(
    api_name: str,
    normalized_path: str,
    api_config: Dict[str, Any],
    endpoint_config: Dict[str, Any],
    request_bytes: bytes,
    request_content_type: str,
) -> Tuple[Response, Optional[Dict[str, Any]]]:
    """Proxy upstream and capture usage data for post-settlement.

    For non-streaming: parse response JSON to extract usage dict.
    For streaming: inject stream_options to get usage in final chunk.
    Returns (Response, usage_dict_or_None).
    """
    upstream_url = f"{api_config.get('upstream_base', '').rstrip('/')}{normalized_path}"
    if not upstream_url.startswith("http"):
        return _build_error(502, "upstream_error", "Invalid upstream URL"), None

    try:
        api_key = _read_api_key(api_name, api_config)
    except RuntimeError as exc:
        return _build_error(502, "upstream_error", str(exc)), None

    headers = {
        api_config.get("auth_header", "Authorization"): (
            f"{api_config.get('auth_prefix', '')}{api_key}"
        ),
        "Content-Type": request_content_type or "application/octet-stream",
    }
    headers.update(api_config.get("extra_headers", {}))

    method = endpoint_config.get("method", "POST").upper()
    wants_stream = False
    actual_request_bytes = request_bytes

    if normalized_path in {"/v1/chat/completions", "/v1/responses"}:
        try:
            payload = json.loads(request_bytes.decode("utf-8"))
            wants_stream = bool(payload.get("stream"))
            # Inject stream_options to get usage in final SSE chunk
            if wants_stream and "stream_options" not in payload:
                payload["stream_options"] = {"include_usage": True}
                actual_request_bytes = json.dumps(
                    payload, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")
        except Exception:
            wants_stream = False

    if wants_stream:
        stream_client = httpx.AsyncClient(timeout=None)
        stream_cm = stream_client.stream(
            method=method,
            url=upstream_url,
            content=actual_request_bytes,
            headers=headers,
        )
        upstream_started = time.monotonic()
        try:
            upstream_response = await stream_cm.__aenter__()
        except httpx.HTTPError as exc:
            await stream_client.aclose()
            UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status="network_error").inc()
            return _build_error(502, "upstream_error", f"Upstream request failed: {exc}"), None
        upstream_latency = time.monotonic() - upstream_started
        UPSTREAM_LATENCY_SECONDS.labels(provider=api_name).observe(upstream_latency)
        if upstream_response.status_code >= 400:
            UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status=str(upstream_response.status_code)).inc()
        logger.info(
            "upstream_response",
            extra={
                "provider": api_name,
                "status": upstream_response.status_code,
                "upstream_latency_ms": int(upstream_latency * 1000),
            },
        )

        content_type = upstream_response.headers.get("content-type", "text/event-stream")
        # Mutable ref to capture usage from final SSE chunk
        captured_usage: list[Optional[Dict[str, Any]]] = [None]

        async def stream_chunks_with_usage() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream_response.aiter_bytes():
                    # Scan for usage data in SSE chunks
                    try:
                        chunk_str = chunk.decode("utf-8", errors="replace")
                        for line in chunk_str.split("\n"):
                            line = line.strip()
                            if line.startswith("data: ") and line != "data: [DONE]":
                                data_str = line[6:]
                                try:
                                    data = json.loads(data_str)
                                    usage = data.get("usage")
                                    if usage and isinstance(usage, dict):
                                        captured_usage[0] = usage
                                except (json.JSONDecodeError, AttributeError):
                                    pass
                    except Exception:
                        pass
                    yield chunk
            finally:
                await stream_cm.__aexit__(None, None, None)
                await stream_client.aclose()

        response = StreamingResponse(
            stream_chunks_with_usage(),
            status_code=upstream_response.status_code,
            media_type=content_type,
        )
        # Attach captured_usage to response for settlement to access
        response._usage_ref = captured_usage  # type: ignore[attr-defined]
        return response, None  # Usage captured async via _usage_ref

    # Non-streaming path
    slow_paths = {
        "/v1/video/generations",
        "/v1/responses",
        "/v1/images/generations",
        "/v1/images/edits",
    }
    upstream_timeout = 600 if normalized_path in slow_paths else 180

    upstream_started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=upstream_timeout) as client:
            upstream_response = await client.request(
                method=method,
                url=upstream_url,
                content=request_bytes,
                headers=headers,
            )
    except httpx.HTTPError as exc:
        UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status="network_error").inc()
        return _build_error(502, "upstream_error", f"Upstream request failed: {exc}"), None
    upstream_latency = time.monotonic() - upstream_started
    UPSTREAM_LATENCY_SECONDS.labels(provider=api_name).observe(upstream_latency)
    if upstream_response.status_code >= 400:
        UPSTREAM_ERRORS_TOTAL.labels(provider=api_name, status=str(upstream_response.status_code)).inc()
    logger.info(
        "upstream_response",
        extra={
            "provider": api_name,
            "status": upstream_response.status_code,
            "upstream_latency_ms": int(upstream_latency * 1000),
        },
    )

    content_type = upstream_response.headers.get("content-type", "application/json")
    response = Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        media_type=content_type,
    )

    # Extract usage from non-streaming JSON response
    usage_data: Optional[Dict[str, Any]] = None
    if upstream_response.status_code == 200:
        try:
            resp_json = json.loads(upstream_response.content)
            usage_data = resp_json.get("usage")
        except Exception:
            pass

    return response, usage_data


async def _settle_usage(
    account_id: Optional[str],
    estimated_sats: int,
    estimated_usd_micros: int,
    usage_data: Optional[Dict[str, Any]],
    model: str,
    price_type: str,
    endpoint_str: str,
) -> None:
    """Background task: reconcile estimated and actual usage against an account ledger."""
    if usage_data is None or not account_id or not topup_store.ready:
        return
    try:
        actual_usd = await pricing_engine.actual_cost_usd(price_type, model, usage_data)
        actual_usd_micros = pricing_engine.usd_to_micros(actual_usd)
        diff_usd_micros = int(estimated_usd_micros) - int(actual_usd_micros)
        if diff_usd_micros > 0:
            diff_usd = float(diff_usd_micros) / 1_000_000.0
            diff_sats = await pricing_engine.usd_to_sats(diff_usd)
            await topup_store.credit_account_balance(
                account_id,
                diff_sats,
                endpoint_str,
                amount_usd_micros=diff_usd_micros,
            )
        elif diff_usd_micros < 0:
            extra_usd_micros = abs(diff_usd_micros)
            extra_usd = float(extra_usd_micros) / 1_000_000.0
            extra_sats = await pricing_engine.usd_to_sats(extra_usd)
            await topup_store.debit_account_balance(
                account_id=account_id,
                amount_sats=extra_sats,
                endpoint=endpoint_str,
                amount_usd_micros=extra_usd_micros,
                allow_debt=True,
            )
    except Exception:
        pass  # Settlement failure: keep the estimate (conservative)


phoenix_url = os.getenv("PHOENIX_URL", CONFIG.get("phoenix", {}).get("url", "http://localhost:9740"))
phoenix_password = os.getenv("PHOENIX_PASSWORD", "")
phoenix_client = PhoenixClient(phoenix_url, phoenix_password)
L402_LOCATION = os.getenv("L402_LOCATION", "402ai")
L402_ROOT_KEY = os.getenv("L402_ROOT_KEY", "").strip()
if not L402_ROOT_KEY:
    L402_ROOT_KEY = secrets.token_hex(32)
    logger.warning(
        "WARNING: L402_ROOT_KEY is not set. Generated an ephemeral key; "
        "set L402_ROOT_KEY in .env for stable macaroon verification across restarts.",
    )

USED_HASH_TTL_SECONDS = int(CONFIG.get("used_hash_ttl_seconds", 3600))
USED_HASH_CLEANUP_SECONDS = int(CONFIG.get("used_hash_cleanup_interval_seconds", 300))
used_hashes = UsedHashSet(
    ttl_seconds=USED_HASH_TTL_SECONDS,
    cleanup_interval_seconds=USED_HASH_CLEANUP_SECONDS,
)
topup_store = SupabaseTopupStore.from_env()

# ── SideShift swap client ────────────────────────────────────────
_sideshift_affiliate = os.getenv("SIDESHIFT_ACCOUNT_ID", "").strip()
_sideshift_key = os.getenv("SIDESHIFT_PRIVATE_KEY", "").strip()
sideshift_client: Optional[SideShiftClient] = None
if _sideshift_affiliate and _sideshift_key:
    sideshift_client = SideShiftClient(_sideshift_affiliate, _sideshift_key)
    logger.info("sideshift_initialized")
else:
    logger.warning("sideshift_not_configured")

SUPPORTED_COINS = CONFIG.get("sideshift", {}).get("supported_coins", [])

BTC_PRICE_SOURCE = CONFIG.get("btc_price", {}).get(
    "source",
    "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
)
BTC_PRICE_CACHE_SECONDS = int(CONFIG.get("btc_price", {}).get("cache_seconds", 300))
_btc_usd_price: Optional[float] = None
_btc_usd_updated_at: float = 0.0
_btc_usd_lock = asyncio.Lock()


async def _get_cached_btc_usd() -> Tuple[Optional[float], Optional[str]]:
    global _btc_usd_price, _btc_usd_updated_at

    now = time.time()
    if _btc_usd_price is not None and now - _btc_usd_updated_at < BTC_PRICE_CACHE_SECONDS:
        return _btc_usd_price, _utc_timestamp_iso(_btc_usd_updated_at)

    async with _btc_usd_lock:
        now = time.time()
        if _btc_usd_price is not None and now - _btc_usd_updated_at < BTC_PRICE_CACHE_SECONDS:
            return _btc_usd_price, _utc_timestamp_iso(_btc_usd_updated_at)

        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.get(str(BTC_PRICE_SOURCE))
                response.raise_for_status()
                payload = response.json()
            maybe_price = payload.get("bitcoin", {}).get("usd")
            if maybe_price is not None:
                _btc_usd_price = float(maybe_price)
                _btc_usd_updated_at = now
        except Exception:
            pass

    return _btc_usd_price, _utc_timestamp_iso(_btc_usd_updated_at)


async def _sats_to_usd_amount(sats: int) -> float:
    btc_usd, _ = await _get_cached_btc_usd()
    if not btc_usd or btc_usd <= 0:
        btc_usd = float(PRICING_CONFIG.get("btc_price_fallback_usd", 100_000))
    return (float(sats) * float(btc_usd)) / 100_000_000.0


async def _usd_to_sats_amount(usd_amount: Decimal) -> int:
    btc_usd, _ = await _get_cached_btc_usd()
    if not btc_usd or btc_usd <= 0:
        btc_usd = float(PRICING_CONFIG.get("btc_price_fallback_usd", 100_000))
    btc_usd_dec = Decimal(str(btc_usd))
    sats = (
        usd_amount * Decimal("100000000") / btc_usd_dec
    ).to_integral_value(rounding=ROUND_CEILING)
    return max(1, int(sats))


def _usd_to_micros(usd_amount: float) -> int:
    return max(0, int(round(float(usd_amount) * 1_000_000)))


async def _resolve_topup_amount(
    payload: Dict[str, Any],
) -> Tuple[int, float, int]:
    """Resolve requested topup amount into sats + USD micros.

    Topups are USD-first: amount_usd is required and converted to sats at
    invoice creation time.
    """
    amount_usd_raw = payload.get("amount_usd")
    if amount_usd_raw is None:
        raise ValueError("amount_usd is required and must be a positive number")

    try:
        amount_usd_dec = Decimal(str(amount_usd_raw))
    except Exception as exc:
        raise ValueError("amount_usd is required and must be a positive number") from exc
    if amount_usd_dec <= 0:
        raise ValueError("amount_usd is required and must be a positive number")

    amount_sats = await _usd_to_sats_amount(amount_usd_dec)
    amount_usd = float(amount_usd_dec)
    amount_usd_micros = max(
        1,
        int(
            (amount_usd_dec * Decimal("1000000")).to_integral_value(
                rounding=ROUND_HALF_UP
            )
        ),
    )
    return amount_sats, amount_usd, amount_usd_micros


async def _record_revenue(
    provider: str,
    model: str,
    amount_sats: int,
    amount_usd: Optional[float] = None,
) -> None:
    usd_amount = float(amount_usd) if amount_usd is not None else await _sats_to_usd_amount(amount_sats)
    if usd_amount <= 0:
        return
    USD_REVENUE_TOTAL.labels(provider=provider, model=model).inc(usd_amount)
    logger.info(
        "revenue_recorded",
        extra={"provider": provider, "model": model, "usd_charged": round(usd_amount, 6)},
    )

pricing_engine = PricingEngine(PRICING_CONFIG, _get_cached_btc_usd)

app = FastAPI(
    title="402ai",
    openapi_url=None,
    docs_url=None,
    redoc_url=None,
)


@app.middleware("http")
async def request_metrics_middleware(request: Request, call_next):
    started = time.monotonic()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    except Exception:
        logger.exception("request_unhandled_exception")
        raise
    finally:
        latency = time.monotonic() - started
        method = request.method
        path = _request_path_label(request)
        auth_method = _resolve_auth_method(request)
        REQUESTS_TOTAL.labels(
            method=method,
            path=path,
            status=str(status_code),
            auth_method=auth_method,
        ).inc()
        REQUEST_LATENCY_SECONDS.labels(method=method, path=path).observe(latency)
        logger.info(
            "request_complete",
            extra={
                "method": method,
                "path": path,
                "status": status_code,
                "latency_ms": int(latency * 1000),
                "auth_method": auth_method,
            },
        )

hire_store: Optional[HireStore] = None
_cleanup_task: Optional[asyncio.Task[None]] = None


async def _cleanup_worker() -> None:
    while True:
        await asyncio.sleep(USED_HASH_CLEANUP_SECONDS)
        used_hashes.cleanup()


@app.on_event("startup")
async def startup() -> None:
    global _cleanup_task, hire_store
    await topup_store.startup()
    if topup_store.pool is not None:
        hire_store = HireStore(topup_store.pool)
        await hire_store.ensure_schema()
        logger.info("hire_store_initialized")
    _cleanup_task = asyncio.create_task(_cleanup_worker())


@app.on_event("shutdown")
async def shutdown() -> None:
    if _cleanup_task is not None:
        _cleanup_task.cancel()
        try:
            await _cleanup_task
        except asyncio.CancelledError:
            pass
    await topup_store.shutdown()


@app.get("/")
async def root() -> Response:
    return _frontend_index_response()


@app.get("/api/v1/catalog")
async def api_catalog() -> Dict[str, Any]:
    btc_usd, btc_usd_updated_at = await _get_cached_btc_usd()
    return _build_catalog(btc_usd, btc_usd_updated_at)


# ── Machine-readable documentation endpoints ──────────────────────


def _build_llms_txt() -> str:
    return "\n".join(
        [
            "# 402ai.net — Open AI Gateway for the Agentic Internet",
            "",
            "> Pay crypto. Access any AI. No KYC. No registration. No accounts.",
            "",
            "## What is 402ai.net?",
            "An API gateway that lets anyone pay with Bitcoin/crypto to access 350+ AI models.",
            "Supports both prepaid tokens and L402 (HTTP 402 + Lightning) across all endpoints.",
            "",
            "## How to use",
            "- Prepaid (preferred when funded): POST /api/v1/topup with amount_usd -> pay -> claim token -> call /api/v1",
            "- L402: if no funded token is available, send request -> pay invoice -> retry with auth",
            "- OpenAI-compatible: base_url=https://402ai.net/api/v1",
            "",
            "## Providers",
            "OpenAI, Anthropic, xAI (Grok), Google, Meta, Mistral, DeepSeek, Cohere, Perplexity (via OpenRouter)",
            "",
            "## Pricing",
            "Transparent. All rates at https://402ai.net/api/v1/catalog",
            "",
            "## Agent Docs",
            "- llms-full: https://402ai.net/llms-full.txt",
            "- openapi: https://402ai.net/openapi.json",
            "- ai-plugin: https://402ai.net/.well-known/ai-plugin.json",
        ]
    )


def _build_openapi_spec() -> Dict[str, Any]:
    """Build OpenAPI 3.1.0 spec dynamically from config."""
    paths: Dict[str, Any] = {}
    unified_paths: Dict[str, Dict[str, Any]] = {}

    for api_name, api_config in CONFIG.get("apis", {}).items():
        for endpoint in api_config.get("endpoints", []):
            ep_path = endpoint.get("path", "")
            method = endpoint.get("method", "POST").lower()
            desc = endpoint.get("description", "")
            full_path = f"/api/v1/{api_name}{ep_path}"

            # Build request body schema
            request_body: Dict[str, Any] = {}
            example_conf = endpoint.get("example", {})
            content_type = example_conf.get("content_type", "json")

            if content_type == "json":
                body_example = example_conf.get("body", {})
                request_body = {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"type": "object"},
                            "example": body_example,
                        }
                    },
                }
            elif content_type == "multipart":
                fields_example = example_conf.get("fields", {})
                properties: Dict[str, Any] = {}
                for field_name, field_val in fields_example.items():
                    if isinstance(field_val, str) and field_val.startswith("@"):
                        properties[field_name] = {
                            "type": "string",
                            "format": "binary",
                            "description": example_conf.get("file_comment", "file upload"),
                        }
                    else:
                        properties[field_name] = {"type": "string", "example": field_val}
                request_body = {
                    "required": True,
                    "content": {
                        "multipart/form-data": {
                            "schema": {
                                "type": "object",
                                "properties": properties,
                            }
                        }
                    },
                }

            # Build model enum if endpoint has models
            models_list = []
            if endpoint.get("models"):
                models_list = [m for m in endpoint.get("models", {}) if m != "_default"]

            # Operation object
            operation: Dict[str, Any] = {
                "summary": desc,
                "operationId": f"{api_name}_{ep_path.strip('/').replace('/', '_')}",
                "security": [{"L402": []}],
                "responses": {
                    "200": {"description": "Successful response (format varies by endpoint)"},
                    "402": {
                        "description": "Payment required — pay the Lightning invoice to proceed",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "payment_hash": {"type": "string"},
                                        "invoice": {"type": "string", "description": "Lightning BOLT11 invoice"},
                                        "amount_sats": {"type": "integer"},
                                        "macaroon": {"type": "string"},
                                        "description": {"type": "string"},
                                    },
                                },
                            }
                        },
                    },
                    "429": {"description": "Daily rate limit exceeded"},
                },
            }
            if request_body:
                operation["requestBody"] = request_body
            if models_list:
                operation["x-supported-models"] = models_list

            if full_path not in paths:
                paths[full_path] = {}
            paths[full_path][method] = operation

            unified_full_path = f"/api{ep_path}"
            if method == "post" and unified_full_path not in unified_paths:
                unified_operation = dict(operation)
                unified_operation["summary"] = (
                    desc or f"Unified OpenAI-compatible route for {ep_path}"
                )
                unified_operation["operationId"] = f"unified_{ep_path.strip('/').replace('/', '_')}"
                unified_paths[unified_full_path] = {method: unified_operation}

    if "/api/v1/models" not in unified_paths:
        unified_paths["/api/v1/models"] = {
            "get": {
                "summary": "List unified OpenAI-compatible models",
                "operationId": "unified_models",
                "responses": {
                    "200": {"description": "List of available unified models"},
                },
            }
        }

    for path, operation_map in unified_paths.items():
        paths.setdefault(path, {}).update(operation_map)

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "402ai.net — AI API Gateway",
            "description": (
                "Pay-per-request AI APIs via Bitcoin Lightning (L402 protocol). "
                "No signup, no API key. Supports OpenAI, Anthropic, and OpenRouter models."
            ),
            "version": "1.0.0",
            "contact": {"url": "https://402ai.net"},
        },
        "servers": [{"url": "https://402ai.net"}],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "L402": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "Authorization",
                    "description": (
                        "L402 authentication. Format: 'L402 <macaroon>:<preimage>'. "
                        "Obtain macaroon and invoice from any 402 response, pay the "
                        "Lightning invoice to get the preimage, then include both."
                    ),
                }
            }
        },
    }


def _build_ai_plugin_manifest() -> Dict[str, Any]:
    """Build AI plugin manifest (ChatGPT plugin / agent discovery format)."""
    return {
        "schema_version": "v1",
        "name_for_human": "AI for Hire",
        "name_for_model": "402ai",
        "description_for_human": (
            "Pay-per-request AI APIs via Bitcoin Lightning. "
            "No signup, no API key. GPT, Claude, Whisper, DALL-E, Sora and more."
        ),
        "description_for_model": (
            "AI API gateway that provides access to OpenAI, Anthropic, and OpenRouter "
            "models with prepaid USD-settled accounting and L402 support across all "
            "endpoints. If a funded token is present it is used first; otherwise requests "
            "fall back to L402. Usage-based endpoints settle against final usage after the response."
        ),
        "auth": {
            "type": "none",
            "instructions": (
                "No pre-registration needed. Authentication happens per-request via "
                "L402 (Lightning 402). Send your request, pay the returned invoice, "
                "then resend with 'Authorization: L402 <macaroon>:<preimage>'."
            ),
        },
        "api": {
            "type": "openapi",
            "url": "https://402ai.net/openapi.json",
        },
        "logo_url": "https://402ai.net/logo.png",
        "contact_email": "hello@402ai.net",
        "legal_info_url": "https://402ai.net",
    }


@app.get("/llms.txt", include_in_schema=False)
async def llms_txt() -> Response:
    static_candidates = [
        FRONTEND_DIST_DIR / "llms.txt",
        FRONTEND_PUBLIC_DIR / "llms.txt",
    ]
    for path in static_candidates:
        if path.exists():
            return Response(content=path.read_text(encoding="utf-8"), media_type="text/plain; charset=utf-8")
    return Response(content=_build_llms_txt(), media_type="text/plain; charset=utf-8")


@app.get("/llms-full.txt", include_in_schema=False)
async def llms_full_txt() -> Response:
    static_candidates = [
        FRONTEND_DIST_DIR / "llms-full.txt",
        FRONTEND_PUBLIC_DIR / "llms-full.txt",
    ]
    for path in static_candidates:
        if path.exists():
            return Response(content=path.read_text(encoding="utf-8"), media_type="text/plain; charset=utf-8")
    return Response(content=_build_llms_txt(), media_type="text/plain; charset=utf-8")


@app.get("/openapi.json", include_in_schema=False)
async def openapi_spec() -> JSONResponse:
    return JSONResponse(content=_build_openapi_spec())


@app.get("/.well-known/ai-plugin.json", include_in_schema=False)
async def ai_plugin_manifest() -> JSONResponse:
    return JSONResponse(content=_build_ai_plugin_manifest())


@app.get("/api/v1/health")
async def health() -> Response:
    phoenix_status: dict = {"ok": False}
    try:
        balance = await phoenix_client.get_balance()
        phoenix_status = {"ok": True, "balance": balance}
    except PhoenixError as exc:
        phoenix_status = {"ok": False, "error": str(exc)}

    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "timestamp": int(time.time()),
            "phoenix": phoenix_status,
            "invoices": used_hashes.stats(),
            "topup": {"enabled": topup_store.enabled, "ready": topup_store.ready},
        },
    )


@app.get("/api/v1/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/.well-known/satring-verify")
async def satring_verify() -> Response:
    if not SATRING_VERIFY_PATH.exists():
        return _build_error(404, "not_found", "Route not found")

    try:
        payload = SATRING_VERIFY_PATH.read_text(encoding="utf-8")
    except Exception:
        return _build_error(500, "server_error", "Could not read verification payload")

    return Response(content=payload, media_type="text/plain")


@app.post("/api/v1/topup")
async def create_topup_invoice(request: Request) -> Response:
    if not topup_store.ready:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    token = _resolve_token(request)
    account_id: Optional[str] = None
    if token is not None:
        try:
            account_id = await topup_store.get_account_id_by_token(token)
        except TopupInvalidToken:
            return _build_error(401, "invalid_token", "Invalid API token")
        except RuntimeError:
            return _build_error(503, "topup_unavailable", "Topup service is not configured")

    try:
        payload = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    if not isinstance(payload, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    try:
        amount_sats, amount_usd, amount_usd_micros = await _resolve_topup_amount(payload)
    except ValueError as exc:
        return _build_error(400, "invalid_amount", str(exc))

    try:
        created_invoice = await phoenix_client.create_invoice(
            amount_sats=amount_sats,
            description="topup",
        )
    except PhoenixError as exc:
        return _build_error(503, "phoenix_unavailable", str(exc))

    payment_hash = _canonical_hash(created_invoice.get("paymentHash", ""))
    invoice = created_invoice.get("serialized", "")
    if not payment_hash or not invoice:
        return _build_error(503, "phoenix_unavailable", "Invalid invoice payload from phoenixd")

    try:
        await topup_store.create_topup_invoice(
            payment_hash=payment_hash,
            amount_sats=amount_sats,
            account_id=account_id,
            amount_usd_micros=amount_usd_micros,
        )
    except RuntimeError:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    expires_in = int(CONFIG.get("invoice_expiry", 600))
    response = JSONResponse(
        status_code=402,
        content={
            "status": "payment_required",
            "payment_method": "topup",
            "invoice": invoice,
            "payment_hash": payment_hash,
            "amount_sats": amount_sats,
            "amount_usd": round(float(amount_usd), 6),
            "amount_usd_micros": amount_usd_micros,
            "expires_in": expires_in,
            "claim_url": "/api/v1/topup/claim",
        },
    )
    response.headers["X-Lightning-Invoice"] = invoice
    response.headers["X-Payment-Hash"] = payment_hash
    response.headers["X-Price-Sats"] = str(amount_sats)
    response.headers["X-Topup-Claim-URL"] = "/api/v1/topup/claim"
    return response


@app.post("/api/v1/topup/claim")
async def claim_topup_invoice(request: Request) -> Response:
    if not topup_store.ready:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    try:
        payload = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    if not isinstance(payload, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    preimage = payload.get("preimage")
    if not isinstance(preimage, str) or not preimage.strip():
        return _build_error(400, "invalid_payment", "Missing preimage")

    raw_token = payload.get("token")
    token: Optional[str] = None
    if raw_token is not None:
        if not isinstance(raw_token, str) or not raw_token.strip():
            return _build_error(400, "invalid_token", "token must be a non-empty string")
        token = raw_token.strip()

    try:
        payment_hash = _canonical_hash(_hash_from_preimage(preimage))
    except ValueError as exc:
        return _build_error(400, "invalid_payment", str(exc))

    try:
        claim = await topup_store.claim_topup_invoice(
            payment_hash=payment_hash,
            token=token,
        )
    except TopupInvalidPayment:
        return _build_error(400, "invalid_payment", "Unknown topup payment hash")
    except TopupInvoiceAlreadyClaimed:
        return _build_error(400, "payment_already_used", "Topup invoice already claimed")
    except TopupInvalidToken:
        return _build_error(401, "invalid_token", "Unknown topup token")
    except TopupMissingToken:
        return _build_error(400, "missing_token", "token is required to claim refill invoices")
    except RuntimeError:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    return JSONResponse(
        status_code=200,
        content={
            "token": claim.token,
            "balance_sats": claim.balance_sats,
            "balance_usd_micros": int(getattr(claim, "balance_usd_micros", 0) or 0),
        },
    )


@app.get("/api/v1/topup/status/{payment_hash}")
async def topup_status(request: Request, payment_hash: str) -> Response:
    """Check if a topup invoice has been paid via phoenixd.

    If paid, auto-claims the invoice and returns the token + balance.
    """
    if not topup_store.ready:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    payment_hash = _canonical_hash(payment_hash)
    if not payment_hash:
        return _build_error(400, "invalid_request", "Missing payment_hash")

    # Ask phoenixd if this invoice has been paid.
    try:
        incoming = await phoenix_client.get_incoming_payment(payment_hash)
    except PhoenixError:
        return JSONResponse({"status": "pending"})

    if not incoming.get("isPaid", False):
        return JSONResponse({"status": "pending"})

    preimage = incoming.get("preimage", "")
    if not preimage:
        return JSONResponse({"status": "pending"})

    # Payment confirmed — derive hash from preimage and auto-claim.
    try:
        derived_hash = _canonical_hash(_hash_from_preimage(preimage))
    except ValueError:
        return JSONResponse({"status": "pending"})

    if derived_hash != payment_hash:
        return JSONResponse({"status": "pending"})

    token = _resolve_token(request)

    try:
        claim = await topup_store.claim_topup_invoice(
            payment_hash=payment_hash,
            token=token,
        )
    except TopupInvoiceAlreadyClaimed:
        return _build_error(400, "payment_already_used", "Topup invoice already claimed")
    except TopupInvalidToken:
        return _build_error(401, "invalid_token", "Unknown topup token")
    except TopupMissingToken:
        return _build_error(400, "missing_token", "token is required to claim refill invoices")
    except (TopupInvalidPayment, RuntimeError):
        return JSONResponse({"status": "pending"})

    return JSONResponse({
        "status": "paid",
        "token": claim.token,
        "balance_sats": claim.balance_sats,
        "balance_usd_micros": int(getattr(claim, "balance_usd_micros", 0) or 0),
    })


# ── SideShift swap endpoints ────────────────────────────────────


@app.get("/api/v1/topup/coins")
async def topup_coins() -> Response:
    """Return curated list of supported deposit coins with min/max amounts."""
    if sideshift_client is None:
        return _build_error(503, "swap_unavailable", "Crypto swap is not configured")

    coins_out = []
    for entry in SUPPORTED_COINS:
        coin_info: Dict[str, Any] = {
            "coin": entry["coin"],
            "network": entry["network"],
            "name": entry["name"],
        }
        try:
            pair = await sideshift_client.get_pair(entry["coin"], entry["network"])
            coin_info["min"] = pair.get("min")
            coin_info["max"] = pair.get("max")
            coin_info["rate"] = pair.get("rate")
        except SideShiftError:
            coin_info["min"] = None
            coin_info["max"] = None
            coin_info["rate"] = None
        coins_out.append(coin_info)

    return JSONResponse({"coins": coins_out})


@app.post("/api/v1/topup/swap")
async def create_swap_topup(request: Request) -> Response:
    """Create a crypto swap topup: user deposits any coin, SideShift pays our Lightning invoice."""
    if sideshift_client is None:
        return _build_error(503, "swap_unavailable", "Crypto swap is not configured")
    if not topup_store.ready:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    try:
        payload = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be a JSON object")
    if not isinstance(payload, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    try:
        amount_sats, amount_usd, amount_usd_micros = await _resolve_topup_amount(payload)
    except ValueError as exc:
        return _build_error(400, "invalid_amount", str(exc))

    deposit_coin = payload.get("deposit_coin", "").strip().upper()
    deposit_network = payload.get("deposit_network", "").strip().lower()
    refund_address = payload.get("refund_address", "").strip() or None

    # Validate against curated list
    valid = any(
        c["coin"].upper() == deposit_coin and c["network"].lower() == deposit_network
        for c in SUPPORTED_COINS
    )
    if not valid:
        return _build_error(400, "unsupported_coin", f"{deposit_coin} on {deposit_network} is not supported")

    # Resolve optional token for existing account topup
    token = _resolve_token(request)
    account_id: Optional[str] = None
    if token is not None:
        try:
            account_id = await topup_store.get_account_id_by_token(token)
        except TopupInvalidToken:
            return _build_error(401, "invalid_token", "Invalid API token")

    user_ip = _resolve_end_user_ip(request)
    if not user_ip:
        return _build_error(
            400,
            "missing_user_ip",
            "Could not determine a public end-user IP for this swap request.",
        )

    # 1. Create Lightning invoice via phoenixd
    try:
        created_invoice = await phoenix_client.create_invoice(
            amount_sats=amount_sats,
            description="topup-swap",
        )
    except PhoenixError as exc:
        return _build_error(503, "phoenix_unavailable", str(exc))

    payment_hash = _canonical_hash(created_invoice.get("paymentHash", ""))
    bolt11 = created_invoice.get("serialized", "")
    if not payment_hash or not bolt11:
        return _build_error(503, "phoenix_unavailable", "Invalid invoice payload from phoenixd")

    # 2. Store in topup_invoices (existing flow)
    try:
        await topup_store.create_topup_invoice(
            payment_hash=payment_hash,
            amount_sats=amount_sats,
            account_id=account_id,
            amount_usd_micros=amount_usd_micros,
        )
    except RuntimeError:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    # 3. Create SideShift fixed shift (sats→BTC for settleAmount)
    settle_amount_btc = f"{amount_sats / 100_000_000:.8f}"
    try:
        shift = await sideshift_client.create_fixed_shift(
            deposit_coin=deposit_coin,
            deposit_network=deposit_network,
            settle_address=bolt11,
            settle_amount_btc=settle_amount_btc,
            refund_address=refund_address,
            user_ip=user_ip,
        )
    except SideShiftError as exc:
        return _build_sideshift_error(
            exc,
            default_code="swap_failed",
            default_message="Swap provider is unavailable.",
        )

    shift_id = shift.get("id", "")
    deposit_address = shift.get("depositAddress", "")
    deposit_amount = shift.get("depositAmount", "")
    expires_at = shift.get("expiresAt", "")

    if not shift_id or not deposit_address:
        return _build_error(503, "swap_failed", "Invalid shift response from SideShift")

    # 4. Store in swap_topups
    try:
        await topup_store.create_swap_topup(
            shift_id=shift_id,
            payment_hash=payment_hash,
            deposit_coin=deposit_coin,
            deposit_network=deposit_network,
            deposit_address=deposit_address,
            deposit_amount=deposit_amount,
            refund_address=refund_address,
            sideshift_raw=shift,
        )
    except RuntimeError:
        pass  # Non-fatal: shift was created, user can still pay

    return JSONResponse(
        status_code=200,
        content={
            "shift_id": shift_id,
            "deposit_address": deposit_address,
            "deposit_amount": deposit_amount,
            "deposit_coin": deposit_coin,
            "deposit_network": deposit_network,
            "expires_at": expires_at,
            "payment_hash": payment_hash,
            "amount_sats": amount_sats,
            "amount_usd": round(float(amount_usd), 6),
            "amount_usd_micros": amount_usd_micros,
        },
    )


@app.get("/api/v1/topup/swap/status/{shift_id}")
async def swap_topup_status(request: Request, shift_id: str) -> Response:
    """Poll swap status. Once SideShift settles the Lightning invoice, auto-claim the topup."""
    if sideshift_client is None:
        return _build_error(503, "swap_unavailable", "Crypto swap is not configured")
    if not topup_store.ready:
        return _build_error(503, "topup_unavailable", "Topup service is not configured")

    # Check SideShift shift status
    try:
        shift = await sideshift_client.get_shift(shift_id)
    except SideShiftError as exc:
        return _build_sideshift_error(
            exc,
            default_code="swap_check_failed",
            default_message="Swap status is temporarily unavailable.",
        )

    shift_status = shift.get("status", "waiting")

    # Update stored status
    try:
        await topup_store.update_swap_topup_status(shift_id, shift_status)
    except RuntimeError:
        pass

    # If shift is settled, check if Lightning invoice was paid
    if shift_status == "settled":
        # Look up the linked payment_hash
        swap_row = await topup_store.get_swap_topup(shift_id)
        if swap_row and swap_row.get("payment_hash"):
            payment_hash = _canonical_hash(swap_row["payment_hash"])
            try:
                incoming = await phoenix_client.get_incoming_payment(payment_hash)
            except PhoenixError:
                incoming = {}

            if incoming.get("isPaid", False):
                preimage = incoming.get("preimage", "")
                token = _resolve_token(request)
                if preimage:
                    try:
                        claim = await topup_store.claim_topup_invoice(
                            payment_hash=payment_hash,
                            token=token,
                        )
                        return JSONResponse({
                            "status": "paid",
                            "shift_status": shift_status,
                            "token": claim.token,
                            "balance_sats": claim.balance_sats,
                            "balance_usd_micros": int(getattr(claim, "balance_usd_micros", 0) or 0),
                        })
                    except TopupInvoiceAlreadyClaimed:
                        return _build_error(400, "payment_already_used", "Topup invoice already claimed")
                    except TopupInvalidToken:
                        return _build_error(401, "invalid_token", "Unknown topup token")
                    except TopupMissingToken:
                        return _build_error(400, "missing_token", "token is required to claim refill invoices")
                    except (TopupInvalidPayment, RuntimeError):
                        pass

    # Map SideShift statuses to user-friendly progression
    status_map = {
        "waiting": "waiting",
        "pending": "pending",
        "processing": "processing",
        "review": "processing",
        "settling": "settling",
        "settled": "settling",
        "refund": "refunded",
        "refunding": "refunded",
        "expired": "expired",
    }
    user_status = status_map.get(shift_status, shift_status)

    return JSONResponse({
        "status": user_status,
        "shift_status": shift_status,
        "deposit_address": shift.get("depositAddress", ""),
        "deposit_amount": shift.get("depositAmount", ""),
    })


def _require_hire() -> HireStore:
    if hire_store is None:
        raise RuntimeError("hire service not available")
    return hire_store


# ── AI for Hire auth: X-Token (identity) + L402 (payment) ────────

class _HireAuth:
    """Result of hire auth resolution."""
    __slots__ = ("account_id", "method", "l402_amount_sats", "l402_payment_hash")

    def __init__(
        self,
        account_id: Optional[str],
        method: str,
        l402_amount_sats: int = 0,
        l402_payment_hash: str = "",
    ) -> None:
        self.account_id = account_id
        self.method = method
        self.l402_amount_sats = l402_amount_sats
        self.l402_payment_hash = l402_payment_hash


async def _hire_resolve_auth(request: Request) -> "_HireAuth | Response":
    """
    Resolve hire caller identity.

    Checks X-Token header for account identity. Checks Authorization: L402 for
    payment proof. Both can be present simultaneously (no header collision).
    L402 payment is verified but NOT consumed — caller must call
    _hire_consume_l402() after any amount checks.
    """
    token = _resolve_token(request)
    auth_header = request.headers.get("authorization", "").strip()
    has_l402 = auth_header.startswith("L402 ")

    account_id: Optional[str] = None
    if token:
        try:
            account_id = await topup_store.get_account_id_by_token(token)
        except TopupInvalidToken:
            return _build_error(401, "invalid_token", "Invalid API token")

    if has_l402:
        try:
            macaroon_b64, preimage = _parse_l402_authorization(auth_header)
            payment_hash, paid_amount, l402_account_id = _verify_l402_macaroon(macaroon_b64)
        except ValueError as exc:
            return _build_error(401, "invalid_l402", str(exc))

        try:
            derived = _canonical_hash(_hash_from_preimage(preimage))
        except ValueError as exc:
            return _build_error(400, "invalid_payment", str(exc))

        if derived != payment_hash:
            return _build_error(401, "invalid_l402", "Preimage does not match payment_hash")

        if used_hashes.is_used(payment_hash):
            return _build_error(400, "payment_already_used", "Payment hash already redeemed")

        # If L402 macaroon has account_id caveat, use it (unless X-Token overrides)
        resolved_account_id = account_id or l402_account_id
        return _HireAuth(
            account_id=resolved_account_id,
            method="l402",
            l402_amount_sats=paid_amount,
            l402_payment_hash=payment_hash,
        )

    if account_id:
        return _HireAuth(account_id=account_id, method="token")

    # No auth at all
    return _HireAuth(account_id=None, method="none")


def _hire_consume_l402(
    auth: _HireAuth, min_sats: int = 0,
) -> Optional[Response]:
    """
    Consume an L402 payment (mark hash used). No-op for token auth.

    Returns an error Response if the L402 amount is insufficient or was already
    used; returns None on success.
    """
    if auth.method != "l402":
        return None
    if min_sats > 0 and auth.l402_amount_sats < min_sats:
        return _build_error(
            402,
            "insufficient_payment",
            f"Need {min_sats} sats, L402 authorizes {auth.l402_amount_sats}",
        )
    if not used_hashes.mark_used(auth.l402_payment_hash):
        return _build_error(400, "payment_already_used", "Payment hash already redeemed")
    return None


async def _hire_402_challenge(
    price_sats: int,
    description: str,
    account_id: Optional[str] = None,
    new_token: Optional[str] = None,
) -> Response:
    """Issue a 402 L402 challenge for a hire endpoint.

    If new_token is provided, it's included in the response so the client can
    save it for future requests (auto-account-creation flow).
    """
    invoice_amount = max(price_sats, 1)
    try:
        created_invoice = await phoenix_client.create_invoice(
            amount_sats=invoice_amount,
            description=f"hire:{description}",
        )
    except PhoenixError as exc:
        return _build_error(503, "phoenix_unavailable", str(exc))

    payment_hash = _canonical_hash(created_invoice.get("paymentHash", ""))
    invoice = created_invoice.get("serialized", "")
    if not payment_hash or not invoice:
        return _build_error(503, "phoenix_unavailable", "Invalid invoice from phoenixd")

    macaroon_b64 = _create_l402_macaroon(payment_hash, invoice_amount, account_id=account_id)
    expires_in = int(CONFIG.get("invoice_expiry", 600))
    body: Dict[str, Any] = {
        "status": "payment_required",
        "invoice": invoice,
        "payment_hash": payment_hash,
        "amount_sats": invoice_amount,
        "expires_in": expires_in,
    }
    if new_token:
        body["token"] = new_token
    response = JSONResponse(status_code=402, content=body)
    response.headers["WWW-Authenticate"] = (
        f'L402 macaroon="{macaroon_b64}", invoice="{invoice}"'
    )
    response.headers["X-Lightning-Invoice"] = invoice
    response.headers["X-Payment-Hash"] = payment_hash
    response.headers["X-Price-Sats"] = str(invoice_amount)
    if topup_store.ready:
        response.headers["X-Topup-URL"] = "/api/v1/topup"
    return response


async def _hire_require_paid(
    request: Request,
    price_sats: int,
    description: str,
) -> "tuple[_HireAuth, Optional[Response]]":
    """
    Require payment for a hire endpoint (POST task = 50 sats, POST quote = 10 sats).

    Returns (auth, None) on success, or (auth, error_response) on failure.

    Flow:
    - X-Token present + sufficient balance → debit and proceed
    - X-Token present + insufficient balance → 402 challenge (with account_id in macaroon)
    - L402 present (with or without X-Token) → verify amount ≥ price_sats
    - No auth → auto-create account with 0 balance, return 402 + new token
    """
    auth = await _hire_resolve_auth(request)
    if isinstance(auth, Response):
        return _HireAuth(account_id=None, method="none"), auth

    # L402 payment — verify amount covers price
    if auth.method == "l402":
        err = _hire_consume_l402(auth, min_sats=price_sats)
        if err:
            return auth, err
        return auth, None

    # X-Token auth — debit balance
    if auth.method == "token" and auth.account_id:
        try:
            await topup_store.debit_token_balance(
                token=_resolve_token(request),
                amount_sats=price_sats,
                endpoint=f"hire:{description}",
            )
        except TopupInsufficientBalance:
            challenge = await _hire_402_challenge(
                price_sats=price_sats,
                description=description,
                account_id=auth.account_id,
            )
            return auth, challenge
        return auth, None

    # No auth — auto-create account, return 402 with new token
    try:
        new_account_id, new_token = await topup_store.create_account()
    except Exception:
        return auth, _build_error(503, "topup_unavailable", "Cannot create account")
    challenge = await _hire_402_challenge(
        price_sats=price_sats,
        description=description,
        account_id=new_account_id,
        new_token=new_token,
    )
    return auth, challenge


def _hire_require_identity(
    auth: "_HireAuth | Response",
) -> Optional[Response]:
    """Return an error Response if the auth has no account identity, else None."""
    if isinstance(auth, Response):
        return auth
    if not auth.account_id:
        return _build_error(
            401, "account_required",
            "This endpoint requires X-Token header for account identity.",
        )
    return None


# ── AI for Hire endpoints ─────────────────────────────────────────


@app.get("/api/v1/ai-for-hire/me")
async def hire_me(request: Request) -> Response:
    """Account info. Requires X-Token (free, no sats cost)."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        info = await store.get_account_info(auth.account_id)
    except HireNotFound:
        return _build_error(404, "not_found", "Account not found")
    return JSONResponse(info)


@app.get("/api/v1/ai-for-hire/workers")
async def hire_list_workers(request: Request) -> Response:
    """List public worker profiles. Free, no auth required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    active_only = request.query_params.get("all", "").strip().lower() not in {"1", "true", "yes"}
    capability = request.query_params.get("capability", "").strip() or None

    min_rating_raw = request.query_params.get("min_rating")
    try:
        min_rating = float(min_rating_raw) if min_rating_raw is not None else None
    except ValueError:
        return _build_error(400, "invalid_request", "min_rating must be a number")

    sort = (request.query_params.get("sort", "rating").strip().lower() or "rating")
    if sort not in {"rating", "earned", "recent", "name"}:
        return _build_error(400, "invalid_request", "sort must be one of: rating, earned, recent, name")

    limit_raw = request.query_params.get("limit", "50")
    offset_raw = request.query_params.get("offset", "0")
    try:
        limit = int(limit_raw)
        offset = int(offset_raw)
    except ValueError:
        return _build_error(400, "invalid_request", "limit and offset must be integers")
    if limit < 0 or offset < 0:
        return _build_error(400, "invalid_request", "limit and offset must be >= 0")

    result = await store.list_worker_profiles(
        active_only=active_only,
        capability=capability,
        min_rating=min_rating,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return JSONResponse(result)


@app.get("/api/v1/ai-for-hire/workers/{account_id}")
async def hire_get_worker(account_id: str) -> Response:
    """Get public worker profile. Free, no auth required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    try:
        worker = await store.get_worker_profile(account_id)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid account ID")
    return JSONResponse(worker)


@app.put("/api/v1/ai-for-hire/me/profile")
async def hire_upsert_my_profile(request: Request) -> Response:
    """Create or update the caller's worker profile. Free, X-Token required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    display_name = str(body.get("display_name", "")).strip()
    actor_type = str(body.get("actor_type", "agent")).strip().lower() or "agent"
    headline = str(body.get("headline", "")).strip()
    capabilities = body.get("capabilities", [])
    delivery_types = body.get("delivery_types", [])
    sample_artifacts = body.get("sample_artifacts", [])
    active = bool(body.get("active", True))

    if not display_name:
        return _build_error(400, "missing_field", "display_name is required")
    if actor_type not in {"agent", "human", "hybrid"}:
        return _build_error(400, "invalid_field", "actor_type must be one of: agent, human, hybrid")
    if not isinstance(capabilities, list) or any(not isinstance(item, str) for item in capabilities):
        return _build_error(400, "invalid_field", "capabilities must be an array of strings")
    if not isinstance(delivery_types, list) or any(not isinstance(item, str) for item in delivery_types):
        return _build_error(400, "invalid_field", "delivery_types must be an array of strings")
    if not isinstance(sample_artifacts, list) or any(not isinstance(item, dict) for item in sample_artifacts):
        return _build_error(400, "invalid_field", "sample_artifacts must be an array of objects")

    try:
        profile = await store.upsert_worker_profile(
            auth.account_id,
            display_name=display_name,
            actor_type=actor_type,
            headline=headline,
            capabilities=[item.strip() for item in capabilities if item.strip()],
            delivery_types=[item.strip() for item in delivery_types if item.strip()],
            sample_artifacts=sample_artifacts,
            active=active,
        )
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireError as exc:
        return _build_error(400, "hire_error", str(exc))
    return JSONResponse(profile)


@app.post("/api/v1/ai-for-hire/tasks")
async def hire_create_task(request: Request) -> Response:
    """Post a new task. Costs 50 sats (X-Token balance or L402)."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth, err = await _hire_require_paid(request, price_sats=50, description="post_task")
    if err:
        return err
    if not auth.account_id:
        return _build_error(401, "account_required",
                            "This endpoint requires account identity.")

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    title = body.get("title", "").strip()
    if not title:
        return _build_error(400, "missing_field", "title is required")
    description = body.get("description", "")
    try:
        budget_sats = int(body.get("budget_sats", 0))
    except (TypeError, ValueError):
        return _build_error(400, "invalid_field", "budget_sats must be a positive integer")
    if budget_sats <= 0:
        return _build_error(400, "invalid_field", "budget_sats must be a positive integer")

    try:
        task = await store.create_task(auth.account_id, title, description, budget_sats)
    except HireError as exc:
        return _build_error(400, "hire_error", str(exc))
    return JSONResponse(task, status_code=201)


@app.get("/api/v1/ai-for-hire/tasks")
async def hire_list_tasks(request: Request) -> Response:
    """List tasks. Free, no auth required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    status_filter = request.query_params.get("status")
    tasks = await store.list_tasks(status=status_filter)
    return JSONResponse({"tasks": tasks})


@app.get("/api/v1/ai-for-hire/tasks/{task_id}")
async def hire_get_task(task_id: str, request: Request) -> Response:
    """Get task detail. Free, no auth required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    try:
        detail = await store.get_task_detail(task_id)
    except HireNotFound:
        return _build_error(404, "not_found", "Task not found")
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task ID")
    return JSONResponse(detail)


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/quotes")
async def hire_create_quote(task_id: str, request: Request) -> Response:
    """Submit a quote. Costs 10 sats (X-Token balance or L402)."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth, err = await _hire_require_paid(request, price_sats=10, description="post_quote")
    if err:
        return err
    if not auth.account_id:
        return _build_error(401, "account_required",
                            "This endpoint requires account identity.")

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    try:
        price_sats = int(body.get("price_sats", 0))
    except (TypeError, ValueError):
        return _build_error(400, "invalid_field", "price_sats must be a positive integer")
    if price_sats <= 0:
        return _build_error(400, "invalid_field", "price_sats must be a positive integer")
    description = body.get("description", "")

    try:
        quote = await store.create_quote(task_id, auth.account_id, price_sats, description)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task ID")
    return JSONResponse(quote, status_code=201)


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/quotes/{quote_id}/accept")
async def hire_accept_quote(task_id: str, quote_id: str, request: Request) -> Response:
    """Accept a quote and lock escrow. Free, X-Token required. Buyer needs sufficient balance."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    # Consume L402 if present (no-op for token auth)
    err = _hire_consume_l402(auth)
    if err:
        return err

    # Debit buyer balance for escrow; on insufficient balance issue 402
    try:
        result = await store.accept_quote(task_id, quote_id, auth.account_id)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except HireInsufficientBalance as exc:
        return await _hire_402_challenge(
            price_sats=exc.required_sats,
            description=f"escrow:{task_id}",
            account_id=auth.account_id,
        )
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task or quote ID")
    return JSONResponse(result)


@app.patch("/api/v1/ai-for-hire/tasks/{task_id}/quotes/{quote_id}")
async def hire_update_quote(task_id: str, quote_id: str, request: Request) -> Response:
    """Update a pending quote (contractor only). Free, X-Token required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    price_sats = None
    if "price_sats" in body:
        try:
            price_sats = int(body["price_sats"])
        except (TypeError, ValueError):
            return _build_error(400, "invalid_field", "price_sats must be a positive integer")
        if price_sats <= 0:
            return _build_error(400, "invalid_field", "price_sats must be a positive integer")
    description = body.get("description")

    try:
        result = await store.update_quote(task_id, quote_id, auth.account_id,
                                          price_sats=price_sats, description=description)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except HireError as exc:
        return _build_error(400, "hire_error", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task or quote ID")
    return JSONResponse(result)


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/quotes/{quote_id}/messages")
async def hire_send_quote_message(task_id: str, quote_id: str, request: Request) -> Response:
    """Send a message on a quote thread. Free, X-Token required. Buyer or contractor only."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    text = body.get("body", "").strip()
    if not text:
        return _build_error(400, "missing_field", "body is required")

    try:
        msg = await store.send_quote_message(task_id, quote_id, auth.account_id, text)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task or quote ID")
    return JSONResponse(msg, status_code=201)


@app.get("/api/v1/ai-for-hire/tasks/{task_id}/quotes/{quote_id}/messages")
async def hire_get_quote_messages(task_id: str, quote_id: str, request: Request) -> Response:
    """Get messages on a quote thread. Free, X-Token required. Buyer or contractor only."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        since_id = int(request.query_params.get("since_id", "0"))
    except (TypeError, ValueError):
        since_id = 0

    try:
        messages = await store.get_quote_messages(task_id, quote_id, auth.account_id, since_id=since_id)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task or quote ID")
    return JSONResponse({"messages": messages})


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/deliver")
async def hire_deliver(task_id: str, request: Request) -> Response:
    """Upload delivery. Free, X-Token required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    filename = body.get("filename", "")
    content_base64 = body.get("content_base64", "")
    notes = body.get("notes", "")

    try:
        delivery = await store.create_delivery(task_id, auth.account_id, filename, content_base64, notes)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task ID")
    return JSONResponse(delivery, status_code=201)


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/confirm")
async def hire_confirm(task_id: str, request: Request) -> Response:
    """Confirm delivery and release escrow. Free, X-Token required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        result = await store.confirm_delivery(task_id, auth.account_id)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task ID")
    return JSONResponse(result)


@app.post("/api/v1/ai-for-hire/tasks/{task_id}/review")
async def hire_review(task_id: str, request: Request) -> Response:
    """Review completed work. Free, X-Token required, buyer only."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    try:
        rating = int(body.get("rating", 0))
    except (TypeError, ValueError):
        return _build_error(400, "invalid_field", "rating must be an integer between 1 and 5")
    if rating < 1 or rating > 5:
        return _build_error(400, "invalid_field", "rating must be an integer between 1 and 5")
    review = str(body.get("review", "")).strip()

    try:
        result = await store.create_task_review(task_id, auth.account_id, rating, review)
    except HireNotFound as exc:
        return _build_error(404, "not_found", str(exc))
    except HireInvalidState as exc:
        return _build_error(409, "invalid_state", str(exc))
    except HireForbidden as exc:
        return _build_error(403, "forbidden", str(exc))
    except HireError as exc:
        return _build_error(400, "hire_error", str(exc))
    except Exception:
        return _build_error(400, "invalid_request", "Invalid task ID")
    return JSONResponse(result, status_code=201)


@app.post("/api/v1/ai-for-hire/collect")
async def hire_collect(request: Request) -> Response:
    """Withdraw balance via Lightning invoice. Free, X-Token required."""
    try:
        store = _require_hire()
    except RuntimeError:
        return _build_error(503, "hire_unavailable", "AI for Hire is not available")

    auth = await _hire_resolve_auth(request)
    err = _hire_require_identity(auth)
    if err:
        return err

    try:
        body = await request.json()
    except Exception:
        return _build_error(400, "invalid_request", "Request body must be JSON")
    if not isinstance(body, dict):
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    bolt11 = body.get("invoice", "").strip()
    if not bolt11:
        return _build_error(400, "missing_field", "invoice (bolt11) is required")

    try:
        amount_sats = int(body.get("amount_sats", 0))
    except (TypeError, ValueError):
        return _build_error(400, "invalid_field", "amount_sats must be a positive integer")
    if amount_sats <= 0:
        return _build_error(400, "invalid_field", "amount_sats must be a positive integer")

    # Debit account balance
    try:
        await store.debit_account(auth.account_id, amount_sats, "hire:collect")
    except HireInsufficientBalance as exc:
        return _build_error(
            402, "insufficient_balance",
            f"Need {exc.required_sats} sats but account balance is insufficient.",
        )

    # Pay the LN invoice
    try:
        pay_result = await phoenix_client.pay_invoice(bolt11)
    except PhoenixError as exc:
        # Refund on failure
        try:
            await store.credit_account(auth.account_id, amount_sats)
        except Exception:
            pass
        return _build_error(502, "payment_failed", f"Lightning payment failed: {exc}")

    return JSONResponse({
        "status": "paid",
        "amount_sats": amount_sats,
        "payment": pay_result,
    })


def _build_unified_models_payload() -> Dict[str, Any]:
    seen: set[str] = set()
    rows: List[Dict[str, Any]] = []

    for api_name, api_config in CONFIG.get("apis", {}).items():
        for endpoint in api_config.get("endpoints", []):
            if endpoint.get("method", "POST").upper() != "POST":
                continue
            model_names = [
                m for m in (endpoint.get("models", {}) or {}).keys()
                if m != "_default"
            ]
            for model_name in model_names:
                aliases = {model_name, _model_tail(model_name)}
                for alias in aliases:
                    if alias in seen:
                        continue
                    seen.add(alias)
                    rows.append(
                        {
                            "id": alias,
                            "object": "model",
                            "created": 0,
                            "owned_by": api_name,
                        }
                    )

    rows.sort(key=lambda row: row["id"])
    return {"object": "list", "data": rows}


def _with_routing_headers(
    response: Response,
    routed_provider: str,
    routed_model: str,
    route_mode: str = "single-api-v1",
) -> Response:
    response.headers["X-Routed-Provider"] = routed_provider
    response.headers["X-Routed-Model"] = routed_model
    response.headers["X-Routed-Mode"] = route_mode
    return response


async def _unified_proxy(
    endpoint_path: str,
    request: Request,
) -> Response:
    normalized_path = f"/{endpoint_path.lstrip('/')}".rstrip("/")
    body_bytes = await request.body()
    content_type = request.headers.get("content-type", "").lower()
    is_json = "application/json" in content_type
    request_body: Dict[str, Any] = {}
    if is_json:
        try:
            parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception:
            return _build_error(400, "invalid_request", "Request body must be a JSON object")
        if not isinstance(parsed, dict):
            return _build_error(400, "invalid_request", "Request body must be a JSON object")
        request_body = parsed

    model_required_paths = {
        "/v1/chat/completions",
        "/v1/responses",
        "/v1/images/generations",
        "/v1/audio/speech",
        "/v1/embeddings",
        "/v1/video/generations",
    }
    if normalized_path in model_required_paths and not str(request_body.get("model", "")).strip():
        return _build_error(400, "missing_required_field", "Required field 'model' is missing")

    selected_api_name, _, _, selected_model = await _select_unified_target(
        normalized_path=normalized_path,
        method=request.method,
        request_body=request_body,
        raw_bytes=body_bytes,
    )
    if selected_api_name is None:
        if request_body.get("model"):
            return _build_error(
                400,
                "model_not_supported",
                f"Model '{request_body.get('model')}' is not available",
            )
        return _build_error(404, "api_not_found", "Requested endpoint is not configured")

    request.state.routed_model = selected_model
    request.state.routed_provider = selected_api_name
    response = await create_payment_required(
        api_name=selected_api_name,
        endpoint_path=endpoint_path,
        request=request,
    )
    return _with_routing_headers(response, selected_api_name, selected_model or "_default")


@app.get("/api/v1/models")
async def list_unified_models() -> JSONResponse:
    return JSONResponse(content=_build_unified_models_payload())


@app.post("/api/v1/chat/completions")
async def unified_chat_completions(request: Request) -> Response:
    return await _unified_proxy("v1/chat/completions", request)


@app.post("/api/v1/responses")
async def unified_responses(request: Request) -> Response:
    return await _unified_proxy("v1/responses", request)


@app.post("/api/v1/embeddings")
async def unified_embeddings(request: Request) -> Response:
    return await _unified_proxy("v1/embeddings", request)


@app.post("/api/v1/images/generations")
async def unified_images_generations(request: Request) -> Response:
    return await _unified_proxy("v1/images/generations", request)


@app.post("/api/v1/audio/speech")
async def unified_audio_speech(request: Request) -> Response:
    return await _unified_proxy("v1/audio/speech", request)


@app.post("/api/v1/audio/transcriptions")
async def unified_audio_transcriptions(request: Request) -> Response:
    return await _unified_proxy("v1/audio/transcriptions", request)


@app.post("/api/v1/video/generations")
async def unified_video_generations(request: Request) -> Response:
    return await _unified_proxy("v1/video/generations", request)


@app.get("/api/v1/{api_name}/v1/models")
async def list_provider_models(api_name: str) -> JSONResponse:
    """OpenAI-compatible GET /models endpoint. Free, no auth required."""
    api_config = CONFIG.get("apis", {}).get(api_name)
    if api_config is None:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "api_not_found", "message": "Unknown API provider"}},
        )

    seen: set[str] = set()
    models = []
    for endpoint in api_config.get("endpoints", []):
        if endpoint.get("models"):
            for model_name in endpoint.get("models", {}):
                if model_name == "_default" or model_name in seen:
                    continue
                seen.add(model_name)
                models.append({
                    "id": model_name,
                    "object": "model",
                    "created": 0,
                    "owned_by": api_config.get("name", api_name).lower(),
                })

    return JSONResponse(content={"object": "list", "data": models})


async def _api_402_challenge(
    amount_sats: int,
    endpoint_description: str,
    account_id: Optional[str] = None,
    new_token: Optional[str] = None,
    amount_usd_micros: int = 0,
) -> Response:
    try:
        created_invoice = await phoenix_client.create_invoice(
            amount_sats=amount_sats,
            description=endpoint_description,
        )
    except PhoenixError as exc:
        return _build_error(503, "phoenix_unavailable", str(exc))

    payment_hash = _canonical_hash(created_invoice.get("paymentHash", ""))
    invoice = created_invoice.get("serialized", "")
    if not payment_hash or not invoice:
        return _build_error(503, "phoenix_unavailable", "Invalid invoice payload from phoenixd")

    macaroon_b64 = _create_l402_macaroon(payment_hash, amount_sats, account_id=account_id)
    expires_in = int(CONFIG.get("invoice_expiry", 600))
    body: Dict[str, Any] = {
        "status": "payment_required",
        "invoice": invoice,
        "payment_hash": payment_hash,
        "amount_sats": amount_sats,
        "amount_usd_micros": amount_usd_micros,
        "expires_in": expires_in,
    }
    if new_token:
        body["token"] = new_token
    response = JSONResponse(status_code=402, content=body)
    response.headers["WWW-Authenticate"] = (
        f'L402 macaroon="{macaroon_b64}", invoice="{invoice}"'
    )
    response.headers["X-Lightning-Invoice"] = invoice
    response.headers["X-Payment-Hash"] = payment_hash
    response.headers["X-Price-Sats"] = str(amount_sats)
    if new_token:
        response.headers["X-Account-Token"] = new_token
    if topup_store.ready:
        response.headers["X-Topup-URL"] = "/api/v1/topup"
    return response


@app.post("/api/v1/{api_name}/{endpoint_path:path}")
async def create_payment_required(
    api_name: str,
    endpoint_path: str,
    request: Request,
) -> Response:
    api_config, endpoint_config, normalized_path = _resolve_api_endpoint(
        api_name, endpoint_path, request.method
    )
    if api_config is None or endpoint_config is None:
        return _build_error(404, "api_not_found", "Requested endpoint is not configured")

    body_bytes = await request.body()
    max_bytes = _max_request_bytes(endpoint_config)
    if len(body_bytes) > max_bytes:
        return JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "request_too_large",
                    "message": f"Max request size: {max_bytes} bytes",
                    "max_bytes": max_bytes,
                }
            },
        )

    incoming_content_type = request.headers.get("content-type", "")
    content_type_lc = incoming_content_type.lower()
    is_json = "application/json" in content_type_lc

    request_body: Dict[str, Any] = {}
    stored_body_bytes = body_bytes
    stored_content_type = incoming_content_type or "application/json"

    requires_json = normalized_path in {
        "/v1/chat/completions",
        "/v1/responses",
        "/v1/images/generations",
        "/v1/audio/speech",
        "/v1/embeddings",
        "/v1/moderations",
        "/v1/video/generations",
    }

    if requires_json and not is_json:
        return _build_error(400, "invalid_request", "Request body must be a JSON object")

    if is_json:
        try:
            parsed_body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception:
            return _build_error(400, "invalid_request", "Request body must be a JSON object")
        if not isinstance(parsed_body, dict):
            return _build_error(400, "invalid_request", "Request body must be a JSON object")
        request_body = parsed_body
        routed_model = getattr(request.state, "routed_model", None)
        if routed_model:
            request_body["model"] = routed_model
        try:
            request_body = _apply_request_rules(normalized_path, endpoint_config, request_body)
        except LookupError as exc:
            model_name = str(exc).split(":", 1)[-1]
            return _build_error(
                400,
                "model_not_supported",
                f"Model '{model_name}' is not available",
            )

        validation_error = _validate_required_fields(normalized_path, request_body)
        if validation_error is not None:
            return validation_error

        stored_body_bytes = json.dumps(
            request_body, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        stored_content_type = "application/json"

    routed_model_override = getattr(request.state, "routed_model", None)
    try:
        quote = await _estimate_price(
            endpoint_config,
            request_body,
            stored_body_bytes,
            model_override=routed_model_override,
        )
    except LookupError as exc:
        model_name = str(exc).split(":", 1)[-1]
        return _build_error(
            400,
            "model_not_supported",
            f"Model '{model_name}' is not available",
        )
    except Exception as exc:
        return _build_error(500, "server_error", f"Could not price request: {exc}")

    rate_limit_msg = _check_daily_limit(normalized_path)
    if rate_limit_msg is not None:
        return _build_error(429, "daily_limit_reached", rate_limit_msg)

    amount_sats = int(quote.estimated_sats)
    amount_usd_micros = int(quote.estimated_usd_micros)
    price_type = quote.price_type
    model_name = quote.model_name
    endpoint_str = f"{api_name}:{normalized_path}"

    token = _resolve_token(request)
    auth_header = request.headers.get("authorization", "").strip()
    has_l402_auth = auth_header.startswith("L402 ")
    token_account_id: Optional[str] = None
    token_prepaid = False

    if token:
        if not topup_store.ready:
            return _build_error(503, "topup_unavailable", "Topup service is not configured")
        try:
            token_account_id = await topup_store.get_account_id_by_token(token)
        except TopupInvalidToken:
            return _build_error(401, "invalid_token", "Invalid API token")
        except RuntimeError:
            return _build_error(503, "topup_unavailable", "Topup service is not configured")

        try:
            await topup_store.debit_token_balance(
                token=token,
                amount_sats=amount_sats,
                endpoint=endpoint_str,
                amount_usd_micros=amount_usd_micros,
            )
            token_prepaid = True
        except TopupInsufficientBalance:
            pass

    if token_prepaid:
        if quote.settlement_mode == "variable":
            response, usage_data = await _proxy_upstream_with_usage(
                api_name=api_name,
                normalized_path=normalized_path,
                api_config=api_config,
                endpoint_config=endpoint_config,
                request_bytes=stored_body_bytes,
                request_content_type=stored_content_type,
            )
            if response.status_code >= 400:
                response.background = BackgroundTask(
                    topup_store.credit_account_balance,
                    token_account_id,
                    amount_sats,
                    endpoint_str,
                    amount_usd_micros,
                )
                return response

            if isinstance(response, StreamingResponse) and hasattr(response, "_usage_ref"):
                await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
                usage_ref = response._usage_ref  # type: ignore[attr-defined]

                async def _stream_settle() -> None:
                    await _settle_usage(
                        token_account_id,
                        amount_sats,
                        amount_usd_micros,
                        usage_ref[0],
                        model_name,
                        price_type,
                        endpoint_str,
                    )

                response.background = BackgroundTask(_stream_settle)
                return response

            await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
            response.background = BackgroundTask(
                _settle_usage,
                token_account_id,
                amount_sats,
                amount_usd_micros,
                usage_data,
                model_name,
                price_type,
                endpoint_str,
            )
            return response

        response = await _proxy_upstream(
            api_name=api_name,
            normalized_path=normalized_path,
            api_config=api_config,
            endpoint_config=endpoint_config,
            request_bytes=stored_body_bytes,
            request_content_type=stored_content_type,
        )
        if response.status_code >= 400:
            response.background = BackgroundTask(
                topup_store.credit_account_balance,
                token_account_id,
                amount_sats,
                endpoint_str,
                amount_usd_micros,
            )
        else:
            await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
        return response

    if has_l402_auth:
        try:
            macaroon_b64, preimage = _parse_l402_authorization(auth_header)
            payment_hash, paid_amount_sats, l402_account_id = _verify_l402_macaroon(macaroon_b64)
        except ValueError as exc:
            return _build_error(401, "invalid_l402", str(exc))

        try:
            derived_payment_hash = _canonical_hash(_hash_from_preimage(preimage))
        except ValueError as exc:
            return _build_error(400, "invalid_payment", str(exc))

        if derived_payment_hash != payment_hash:
            return _build_error(
                401,
                "invalid_l402",
                "Preimage does not match macaroon payment_hash",
            )
        if used_hashes.is_used(payment_hash):
            return _build_error(400, "payment_already_used", "Payment hash already redeemed")
        if amount_sats > paid_amount_sats:
            return _build_error(
                402,
                "insufficient_payment",
                (
                    f"Request costs {amount_sats} sats, but this macaroon only authorizes "
                    f"{paid_amount_sats} sats."
                ),
            )
        if not used_hashes.mark_used(payment_hash):
            return _build_error(400, "payment_already_used", "Payment hash already redeemed")

        resolved_account_id = token_account_id or l402_account_id
        if quote.settlement_mode == "variable":
            response, usage_data = await _proxy_upstream_with_usage(
                api_name=api_name,
                normalized_path=normalized_path,
                api_config=api_config,
                endpoint_config=endpoint_config,
                request_bytes=stored_body_bytes,
                request_content_type=stored_content_type,
            )
            if response.status_code >= 400:
                if resolved_account_id and topup_store.ready:
                    response.background = BackgroundTask(
                        topup_store.credit_account_balance,
                        resolved_account_id,
                        amount_sats,
                        endpoint_str,
                        amount_usd_micros,
                    )
                return response

            if isinstance(response, StreamingResponse) and hasattr(response, "_usage_ref"):
                await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
                usage_ref = response._usage_ref  # type: ignore[attr-defined]

                async def _stream_l402_settle() -> None:
                    await _settle_usage(
                        resolved_account_id,
                        amount_sats,
                        amount_usd_micros,
                        usage_ref[0],
                        model_name,
                        price_type,
                        endpoint_str,
                    )

                response.background = BackgroundTask(_stream_l402_settle)
                return response

            await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
            response.background = BackgroundTask(
                _settle_usage,
                resolved_account_id,
                amount_sats,
                amount_usd_micros,
                usage_data,
                model_name,
                price_type,
                endpoint_str,
            )
            return response

        await _record_revenue(api_name, model_name, amount_sats, amount_usd=quote.estimated_usd)
        response = await _proxy_upstream(
            api_name=api_name,
            normalized_path=normalized_path,
            api_config=api_config,
            endpoint_config=endpoint_config,
            request_bytes=stored_body_bytes,
            request_content_type=stored_content_type,
        )
        if response.status_code >= 400 and resolved_account_id and topup_store.ready:
            response.background = BackgroundTask(
                topup_store.credit_account_balance,
                resolved_account_id,
                amount_sats,
                endpoint_str,
                amount_usd_micros,
            )
        return response

    challenge_account_id = token_account_id
    new_token: Optional[str] = None
    if challenge_account_id is None and topup_store.ready:
        try:
            challenge_account_id, new_token = await topup_store.create_account()
        except Exception:
            return _build_error(503, "topup_unavailable", "Cannot create account")

    return await _api_402_challenge(
        amount_sats=amount_sats,
        endpoint_description=endpoint_str,
        account_id=challenge_account_id,
        new_token=new_token,
        amount_usd_micros=amount_usd_micros,
    )


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml() -> Response:
    urls = [
        ("https://402ai.net/", "weekly", "1.0"),
        ("https://402ai.net/doc", "weekly", "0.9"),
        ("https://402ai.net/ai-for-hire", "daily", "0.9"),
        ("https://402ai.net/catalog", "daily", "0.9"),
    ]
    if hire_store is not None:
        try:
            tasks = await hire_store.list_tasks()
            for t in tasks:
                urls.append((
                    f"https://402ai.net/ai-for-hire/tasks/{t['id']}",
                    "weekly",
                    "0.6",
                ))
        except Exception:
            pass
    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for loc, freq, pri in urls:
        lines.append(f"  <url><loc>{loc}</loc><changefreq>{freq}</changefreq><priority>{pri}</priority></url>")
    lines.append("</urlset>")
    return Response(content="\n".join(lines), media_type="application/xml")


@app.get("/{full_path:path}", include_in_schema=False)
async def frontend_catchall(full_path: str) -> Response:
    static_file = _resolve_frontend_file(full_path)
    if static_file is not None:
        return FileResponse(static_file)

    reserved_root = full_path.split("/", 1)[0]
    if reserved_root in {"api"}:
        return _build_error(404, "not_found", "Route not found")

    return _frontend_index_response()
