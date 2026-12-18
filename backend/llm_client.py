"""Provider boundary. Tests can substitute any object with this protocol."""
import os
import time
from typing import Protocol
import httpx

class ProviderFailure(RuntimeError):
    pass

class ProviderTimeout(ProviderFailure):
    pass

class ProviderConfigurationError(ProviderFailure):
    pass

class InvalidModelOutput(RuntimeError):
    pass

class LLMClient(Protocol):
    model_id: str
    def generate(self, system_instruction: str, user_prompt: str) -> str:
        """Return raw model text; never perform remediation."""
        ...

class GroqClient:
    """Local development inference adapter using the chat-completions API."""
    url = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model_id: str, transport=None):
        if not api_key or not model_id:
            raise ProviderConfigurationError("Configure GROQ_API_KEY and GROQ_MODEL")
        self.api_key = api_key
        self.model_id = model_id
        self.transport = transport  # Allows an offline HTTP transport in tests.

    def generate(self, system_instruction, user_prompt):
        body = {
            "model": self.model_id,
            "messages": [{"role": "system", "content": system_instruction},
                         {"role": "user", "content": user_prompt}],
            "temperature": 0.1,
            "max_completion_tokens": 2400,
            "response_format": {"type": "json_object"},
        }
        # At most two attempts; do not retry authentication or bad requests.
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0),
                          transport=self.transport) as client:
            for attempt in range(2):
                try:
                    response = client.post(
                        self.url,
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=body,
                    )
                except httpx.TimeoutException:
                    if attempt:
                        raise ProviderTimeout("Inference timed out") from None
                except httpx.RequestError:
                    if attempt:
                        raise ProviderFailure("Inference unavailable") from None
                else:
                    if response.status_code in (408, 429, 500, 502, 503, 504):
                        if attempt:
                            raise ProviderFailure("Inference temporarily unavailable")
                    elif response.is_error:
                        # Never leak the provider response body or request headers.
                        raise ProviderFailure("Inference request rejected")
                    else:
                        try:
                            choice = response.json()["choices"][0]
                            content = choice["message"]["content"]
                            if choice.get("finish_reason") != "stop":
                                raise InvalidModelOutput("Incomplete model response")
                            if not isinstance(content, str) or not content.strip():
                                raise InvalidModelOutput("Empty model response")
                            return content
                        except (KeyError, IndexError, TypeError, ValueError):
                            raise InvalidModelOutput("Unexpected provider response") from None
                time.sleep(0.25)
        raise ProviderFailure("Inference unavailable")

def get_llm_client():
    # Lazy: missing configuration should not break Day 1/2 startup.
    return GroqClient(os.getenv("GROQ_API_KEY", ""), os.getenv("GROQ_MODEL", ""))
