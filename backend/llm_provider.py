import base64
import json
import mimetypes
import os
import shlex
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path


class ProviderNotConfigured(RuntimeError):
    pass


class BaseLLMProvider(ABC):
    supports_images = False

    def __init__(self) -> None:
        self.warnings: list[str] = []

    @abstractmethod
    def complete(
        self,
        prompt: str,
        images: list[str] | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
    ) -> str:
        raise NotImplementedError


class NullProvider(BaseLLMProvider):
    def complete(
        self,
        prompt: str,
        images: list[str] | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
    ) -> str:
        raise ProviderNotConfigured(
            "No LLM provider is configured. Set LLM_LOCAL_COMMAND or LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL."
        )


class OpenAICompatibleProvider(BaseLLMProvider):
    supports_images = True

    def __init__(self) -> None:
        super().__init__()
        self.base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "")
        self.model = os.getenv("LLM_MODEL", "")
        self.vision_model = os.getenv("LLM_VISION_MODEL", "") or self.model
        self.timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))

    def complete(
        self,
        prompt: str,
        images: list[str] | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
    ) -> str:
        if not self.base_url or not self.api_key or not self.model:
            raise ProviderNotConfigured("LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL must be set for LLM review.")

        user_content: str | list[dict[str, object]] = prompt
        if images:
            user_content = [{"type": "text", "text": prompt}]
            for image in images:
                image_path = Path(image)
                mime_type, _ = mimetypes.guess_type(image_path.name)
                if not mime_type or not mime_type.startswith("image/"):
                    raise ValueError(f"Unsupported image type for multimodal request: {image_path.name}")
                encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
                user_content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                    }
                )

        payload = {
            "model": model or (self.vision_model if images else self.model),
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt
                    or "You are a CAD and manufacturing review assistant. Return only valid JSON.",
                },
                {"role": "user", "content": user_content},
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

    def complete(
        self,
        prompt: str,
        images: list[str] | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
    ) -> str:
        if not self.command:
            raise ProviderNotConfigured("LLM_LOCAL_COMMAND must be set for local command LLM review.")
        if images:
            self.warnings.append("Local command adapter passes image paths in the prompt; no binary images are sent.")
        if system_prompt:
            prompt = f"{system_prompt}\n\n{prompt}"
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


class CodexCLIProvider(BaseLLMProvider):
    supports_images = True

    def __init__(self) -> None:
        super().__init__()
        self.command = os.getenv("CODEX_CLI_COMMAND", "codex")
        self.model = os.getenv("CODEX_CLI_MODEL", "")
        self.timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "180"))

    def complete(
        self,
        prompt: str,
        images: list[str] | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
    ) -> str:
        command = shlex.split(self.command)
        if not command:
            raise ProviderNotConfigured("CODEX_CLI_COMMAND must contain a Codex CLI executable.")
        command.extend(
            [
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--color",
                "never",
            ]
        )
        selected_model = model or self.model
        if selected_model:
            command.extend(["--model", selected_model])
        for image in images or []:
            image_path = Path(image)
            if not image_path.is_file():
                raise ValueError(f"Codex CLI image does not exist: {image_path}")
            command.extend(["--image", str(image_path.resolve())])

        with tempfile.TemporaryDirectory(prefix="codex-cad-") as temp_dir:
            temp_root = Path(temp_dir)
            output_path = temp_root / "last_message.txt"
            temp_codex_home = temp_root / "codex-home"
            temp_codex_home.mkdir()
            source_codex_home = Path(os.getenv("CODEX_HOME", Path.home() / ".codex"))
            for filename in ("auth.json", "config.toml"):
                source = source_codex_home / filename
                if source.is_file():
                    shutil.copy2(source, temp_codex_home / filename)
            command.extend(["--output-last-message", str(output_path), "-"])
            environment = os.environ.copy()
            environment["CODEX_HOME"] = str(temp_codex_home)
            try:
                completed = subprocess.run(
                    command,
                    input=f"{system_prompt}\n\n{prompt}" if system_prompt else prompt,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    check=False,
                    env=environment,
                )
            except FileNotFoundError as exc:
                raise ProviderNotConfigured(
                    f"Codex CLI executable was not found: {command[0]}. Install Codex CLI and run 'codex login'."
                ) from exc
            if completed.returncode != 0:
                raise RuntimeError(
                    f"Codex CLI failed with exit code {completed.returncode}: {completed.stderr.strip()}"
                )
            content = output_path.read_text(encoding="utf-8").strip() if output_path.exists() else ""
            if not content:
                content = completed.stdout.strip()
            if not content:
                raise RuntimeError("Codex CLI returned an empty final response.")
            return content


def provider_from_environment() -> BaseLLMProvider:
    mode = os.getenv("LLM_PROVIDER", "").strip().lower().replace("-", "_")
    if mode in {"none", "null"}:
        return NullProvider()
    if mode in {"local", "local_command"}:
        return LocalCommandProvider()
    if mode in {"codex", "codex_cli"}:
        return CodexCLIProvider()
    if mode in {"openai", "openai_compatible", "http"}:
        return OpenAICompatibleProvider()
    if os.getenv("LLM_LOCAL_COMMAND"):
        return LocalCommandProvider()
    if os.getenv("LLM_BASE_URL") or os.getenv("LLM_MODEL") or os.getenv("LLM_API_KEY"):
        return OpenAICompatibleProvider()
    if shutil.which(os.getenv("CODEX_CLI_COMMAND", "codex").split()[0]):
        return CodexCLIProvider()
    return NullProvider()
