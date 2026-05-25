import json
import os
import shlex
import subprocess
import urllib.error
import urllib.request
from abc import ABC, abstractmethod


class ProviderNotConfigured(RuntimeError):
    pass


class BaseLLMProvider(ABC):
    supports_images = False

    def __init__(self) -> None:
        self.warnings: list[str] = []

    @abstractmethod
    def complete(self, prompt: str, images: list[str] | None = None) -> str:
        raise NotImplementedError


class NullProvider(BaseLLMProvider):
    def complete(self, prompt: str, images: list[str] | None = None) -> str:
        raise ProviderNotConfigured(
            "No LLM provider is configured. Set LLM_LOCAL_COMMAND or LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL."
        )


class OpenAICompatibleProvider(BaseLLMProvider):
    def __init__(self) -> None:
        super().__init__()
        self.base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "")
        self.model = os.getenv("LLM_MODEL", "")
        self.timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))

    def complete(self, prompt: str, images: list[str] | None = None) -> str:
        if not self.base_url or not self.api_key or not self.model:
            raise ProviderNotConfigured("LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL must be set for LLM review.")
        if images:
            self.warnings.append("OpenAI-compatible text adapter received images; image files were ignored.")

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a CAD and manufacturing review assistant. Return only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI-compatible LLM request failed: {exc}") from exc

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI-compatible LLM response did not contain choices.")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("OpenAI-compatible LLM response did not contain text content.")
        return content


class LocalCommandProvider(BaseLLMProvider):
    def __init__(self) -> None:
        super().__init__()
        self.command = os.getenv("LLM_LOCAL_COMMAND", "")
        self.timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))

    def complete(self, prompt: str, images: list[str] | None = None) -> str:
        if not self.command:
            raise ProviderNotConfigured("LLM_LOCAL_COMMAND must be set for local command LLM review.")
        if images:
            self.warnings.append("Local command adapter passes image paths in the prompt; no binary images are sent.")
        completed = subprocess.run(
            shlex.split(self.command),
            input=prompt,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"Local LLM command failed with exit code {completed.returncode}: {completed.stderr}")
        if not completed.stdout.strip():
            raise RuntimeError("Local LLM command returned empty stdout.")
        return completed.stdout


def provider_from_environment() -> BaseLLMProvider:
    mode = os.getenv("LLM_PROVIDER", "").strip().lower().replace("-", "_")
    if mode in {"none", "null"}:
        return NullProvider()
    if mode in {"local", "local_command"}:
        return LocalCommandProvider()
    if mode in {"openai", "openai_compatible", "http"}:
        return OpenAICompatibleProvider()
    if os.getenv("LLM_LOCAL_COMMAND"):
        return LocalCommandProvider()
    if os.getenv("LLM_BASE_URL") or os.getenv("LLM_MODEL") or os.getenv("LLM_API_KEY"):
        return OpenAICompatibleProvider()
    return NullProvider()

