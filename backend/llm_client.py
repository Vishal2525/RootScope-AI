"""Provider boundary with Day 5 reliability and observability."""

import os
import time

from typing import Protocol

import httpx

# Day 5 imports
from day5_observability import span
from day5_reliability import retry_read


# =============================================
# 1. CUSTOM EXCEPTIONS
# =============================================

class ProviderFailure(RuntimeError):
    pass


class ProviderTimeout(ProviderFailure):
    pass


class ProviderConfigurationError(ProviderFailure):
    pass


class InvalidModelOutput(RuntimeError):
    pass


# Internal exception for temporary provider failures.
# Only these failures will be retried.
class TemporaryProviderFailure(ProviderFailure):
    pass


# =============================================
# 2. LLM INTERFACE
# =============================================

class LLMClient(Protocol):

    model_id: str

    def generate(
        self,
        system_instruction: str,
        user_prompt: str
    ) -> str:

        """Return raw model text."""

        ...


# =============================================
# 3. GROQ CLIENT
# =============================================

class GroqClient:

    url = "https://api.groq.com/openai/v1/chat/completions"

    # Temporary HTTP failures eligible for retries.
    RETRYABLE_STATUS_CODES = {
        408, 429, 500, 502, 503, 504
    }

    def __init__(
        self,
        api_key: str,
        model_id: str,
        transport=None
    ):

        if not api_key or not model_id:

            raise ProviderConfigurationError(
                "Configure GROQ_API_KEY and GROQ_MODEL"
            )

        self.api_key = api_key
        self.model_id = model_id

        # Enables offline HTTP testing.
        self.transport = transport


    # =========================================
    # 4. SINGLE API REQUEST
    # =========================================

    def _make_request(self, client, body):

        if not isinstance(self.transport, httpx.MockTransport):
            reserve_provider(body)
        # Each attempt gets an individual trace span.
        with span("groq_api_attempt"):

            try:

                response = client.post(
                    self.url,
                    headers={
                        "Authorization": f"Bearer {self.api_key}"
                    },
                    json=body
                )

            except httpx.TimeoutException:

                raise ProviderTimeout(
                    "Inference timed out"
                ) from None

            except httpx.RequestError:

                raise TemporaryProviderFailure(
                    "Inference unavailable"
                ) from None

            # Temporary server or rate-limit failure.
            if response.status_code in self.RETRYABLE_STATUS_CODES:

                raise TemporaryProviderFailure(
                    "Inference temporarily unavailable"
                )

            # Permanent errors must not be retried.
            if response.is_error:

                raise ProviderFailure(
                    "Inference request rejected"
                )

            # Validate provider response.
            with span("groq_response_validation"):

                try:

                    choice = response.json()["choices"][0]

                    content = choice["message"]["content"]

                    if choice.get("finish_reason") != "stop":

                        raise InvalidModelOutput(
                            "Incomplete model response"
                        )

                    if not isinstance(content, str) or not content.strip():

                        raise InvalidModelOutput(
                            "Empty model response"
                        )

                    return content

                except (KeyError, IndexError, TypeError, ValueError):

                    raise InvalidModelOutput(
                        "Unexpected provider response"
                    ) from None


    # =========================================
    # 5. GENERATE WITH RETRY AND TIMEOUT
    # =========================================

    def generate(self, system_instruction, user_prompt):

        body = {
            "model": self.model_id,

            "messages": [
                {
                    "role": "system",
                    "content": system_instruction
                },
                {
                    "role": "user",
                    "content": user_prompt
                }
            ],

            "temperature": 0.1,
            "max_completion_tokens": 2400,

            "response_format": {
                "type": "json_object"
            }
        }

        # Parent span for all inference attempts.
        with span("groq_inference"):

            with httpx.Client(
                timeout=httpx.Timeout(
                    15.0,
                    connect=5.0
                ),
                transport=self.transport
            ) as client:

                # DAY 5:
                # Bounded retry with exponential backoff
                # and randomized jitter.
                return retry_read(

                    lambda: self._make_request(
                        client,
                        body
                    ),

                    # Preserve existing two-attempt behavior.
                    attempts=2,

                    base=0.25,
                    cap=4.0,

                    # Retry only temporary failures.
                    retryable=(
                        ProviderTimeout,
                        TemporaryProviderFailure
                    ),

                    sleep=time.sleep
                )


# =============================================
# 6. LLM CLIENT FACTORY
# =============================================

def get_llm_client():

    # Lazy initialization prevents missing LLM
    # configuration from breaking Day 1/2 startup.

    return GroqClient(
        os.getenv("GROQ_API_KEY", ""),
        os.getenv("GROQ_MODEL", "")
    )

def reserve_provider(body, factory=None):
    """Charge a conservative estimate for every attempt, including retries."""
    from database import SessionLocal
    from db_models import ProviderBudget as Budget
    from sqlalchemy import update
    from sqlalchemy.exc import SQLAlchemyError
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    day = int(time.time()) // 86400
    tokens = 256 + body["max_completion_tokens"] + sum(
        len(msg["content"].encode()) for msg in body["messages"])
    # Configure an upper bound covering the higher of prompt and completion prices.
    rate = int(os.getenv("MAX_MICRO_USD_PER_TOKEN", "10"))
    cost = tokens * rate
    if rate < 1:
        raise ProviderConfigurationError("Invalid token price")
    try:
        with (factory or SessionLocal).begin() as db:
            insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
            db.execute(insert(Budget).values(day=day, tokens=0, micro_usd=0)
                       .on_conflict_do_nothing(index_elements=["day"]))
            result = db.execute(update(Budget).where(
                Budget.day == day,
                Budget.tokens <= int(os.getenv("GLOBAL_DAILY_TOKENS", "250000")) - tokens,
                Budget.micro_usd <= int(os.getenv("GLOBAL_DAILY_MICRO_USD", "2500000")) - cost
            ).values(tokens=Budget.tokens + tokens, micro_usd=Budget.micro_usd + cost))
            if result.rowcount != 1:
                raise ProviderFailure("Daily provider budget exhausted")
    except SQLAlchemyError:
        raise ProviderFailure("Provider accounting unavailable") from None
