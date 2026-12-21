"""Per-job reservations, consent checks and ephemeral result cache."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from threading import Lock

from .contracts import Provider, Request, Response, Usage
from .service import OUTPUT_LIMIT, payload


class OpenAI:
    external = True

    def __init__(self, model, rate):
        if not model or type(rate) is not int or rate <= 0:
            raise ValueError("Configure model and maximum micro-USD per token")
        self.model = model
        self.version = "openai:" + model
        self.rate = rate

    def usage(self, tokens):
        return Usage(calls=1, tokens=tokens, micro_usd=tokens * self.rate)

    def estimate(self, request):
        # Reserve one token per serialized byte plus framing and capped completion.
        return self.usage(
            len(json.dumps(payload(request, self.model)).encode()) + 2048 + OUTPUT_LIMIT
        )

    def infer(self, request):
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError("Missing provider configuration")
        process = subprocess.run(
            [sys.executable, "-m", "backend.ai.service"],
            env={
                **{
                    k: os.environ[k]
                    for k in (
                        "PATH",
                        "SYSTEMROOT",
                        "TEMP",
                        "TMP",
                        "OPENAI_API_KEY",
                        "SSL_CERT_FILE",
                    )
                    if k in os.environ
                },
                "BOOKHIIV_MODEL": self.model,
            },
            input=request.model_dump_json().encode(),
            capture_output=True,
            timeout=20,
            check=True,
        )
        result = json.loads(process.stdout)
        return result["response"], self.usage(result["tokens"])


class Session:
    def __init__(self, provider: Provider, limits: Usage, *, consent=False):
        self.provider = provider
        self.limits = limits.model_copy()
        self.consent = consent
        self.used = Usage()
        self.cache = {}
        self.hits = 0
        self.stopped = None
        self.lock = Lock()

    def ask(self, request: Request):
        with self.lock:
            if self.provider.external and not self.consent:
                self.stopped = "consent_required"
            if self.stopped:
                return None
            key = sha256(
                (self.provider.version + request.model_dump_json()).encode()
            ).digest()
            if key in self.cache:
                self.hits += 1
                return self.cache[key].model_copy(deep=True)
            before = self.used
            try:
                reservation = self.provider.estimate(request)
                if reservation.calls != 1 or not before.plus(reservation).fits(
                    self.limits
                ):
                    self.stopped = "budget_exhausted"
                    return None
                self.used = before.plus(reservation)
                raw, actual = self.provider.infer(request)
                if actual.calls != 1 or not actual.fits(reservation):
                    self.used = before.plus(actual)
                    self.stopped = "usage_overrun"
                    return None
                self.used = before.plus(actual)
                response = Response.model_validate_json(raw).checked(request)
                self.cache[key] = response.model_copy(deep=True)
                return response
            except (TimeoutError, subprocess.TimeoutExpired):
                self.stopped = "timeout"
            except (OSError, subprocess.SubprocessError, KeyError, RuntimeError):
                self.stopped = "provider_unavailable"
            except (ValueError, TypeError):
                self.stopped = "invalid_response"
            return None


def external_session(consent):
    if not consent:
        raise ValueError(
            "OpenAI may receive up to six short excerpts per call and layout flags. Use --allow-external-ai to consent."
        )
    try:
        provider = OpenAI(
            os.environ["BOOKHIIV_MODEL"],
            int(os.environ["BOOKHIIV_MAX_MICRO_USD_PER_TOKEN"]),
        )
        limits = Usage(
            calls=int(os.environ["BOOKHIIV_MAX_CALLS"]),
            tokens=int(os.environ["BOOKHIIV_MAX_TOKENS"]),
            micro_usd=int(os.environ["BOOKHIIV_MAX_MICRO_USD"]),
        )
    except (KeyError, ValueError) as exc:
        raise ValueError(
            "Configure the OpenAI model, rate and all job budgets first"
        ) from exc
    return Session(provider, limits, consent=True)
