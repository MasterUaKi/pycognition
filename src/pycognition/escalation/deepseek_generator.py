# File: src/pycognition/escalation/deepseek_generator.py
# Version: 1.4.4 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: DeepSeek LLM code generator adapter for multi-tier System 2 skill synthesis and self-healing.
# DE: DeepSeek-LLM-Codegenerator-Adapter für mehrstufige System-2-Skill-Synthese und Self-Healing.

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Tuple
import httpx

from pycognition.escalation.policy import EscalationTier, TierStrategy


DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_FAST_MODEL = "deepseek-chat"
DEFAULT_REASONING_MODEL = "deepseek-reasoner"


def _load_dotenv_key(var_name: str = "DEEPSEEK_API_KEY") -> str:
    """
    EN: Reads a key from nearby .env files (stripping UTF-8 BOM) if unset in os.environ.
    DE: Liest einen Schlüssel aus naheliegenden .env-Dateien (inkl. BOM-Bereinigung), falls er in os.environ fehlt.
    """
    candidates = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[3] / ".env",
    ]
    for env_path in candidates:
        if not env_path.is_file():
            continue
        raw_text = env_path.read_text(encoding="utf-8-sig")
        for raw_line in raw_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == var_name:
                return v.strip().strip('"').strip("'")
    return ""


class DeepSeekSkillGenerator:
    """
    EN: Calls DeepSeek Chat Completions API using DEEPSEEK_API_KEY to synthesize or repair
        deterministic System 1 Python skills across escalation tiers.
    DE: Ruft die DeepSeek-Chat-Completions-API mit DEEPSEEK_API_KEY auf, um deterministische
        System-1-Python-Skills über Eskalationsstufen zu synthetisieren oder zu reparieren.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
        fast_model: str = DEFAULT_FAST_MODEL,
        reasoning_model: str = DEFAULT_REASONING_MODEL,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        env_key = os.getenv("DEEPSEEK_API_KEY", "").strip() or _load_dotenv_key("DEEPSEEK_API_KEY")
        self.api_key = (api_key or env_key).strip()
        self.base_url = base_url.rstrip("/")
        self.fast_model = fast_model
        self.reasoning_model = reasoning_model
        self._external_client = client

    def _select_model(self, tier: EscalationTier) -> str:
        if tier.model_name:
            return tier.model_name
        if tier.strategy == TierStrategy.REASONING_LLM:
            return self.reasoning_model
        return self.fast_model

    async def generate(
        self,
        tier: EscalationTier,
        prompt: str,
        sample_preview: str,
        prior_diagnostics: list[str],
    ) -> Tuple[str, int]:
        """
        EN: Executes a DeepSeek chat completion request and returns (raw_response_text, total_tokens).
        DE: Führt eine DeepSeek-Chat-Completion-Anfrage aus und gibt (Antworttext, Tokens) zurück.
        """
        if not self.api_key:
            raise RuntimeError(
                "EN: DEEPSEEK_API_KEY is missing. DE: DEEPSEEK_API_KEY fehlt in der Umgebung."
            )

        model = self._select_model(tier)
        endpoint = f"{self.base_url}/chat/completions"

        system_msg = (
            "EN: You are a deterministic Python skill synthesizer for PyCognition System 1. "
            "Output ONLY clean, self-contained Python code without markdown fences unless requested. "
            "DE: Du bist ein deterministischer Python-Skill-Synthesizer für PyCognition System 1."
        )

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            "temperature": tier.temperature,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        own_client = self._external_client is None
        http = self._external_client or httpx.AsyncClient(timeout=tier.timeout_sec)
        try:
            resp = await http.post(endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            content = str(data["choices"][0]["message"]["content"])
            usage = data.get("usage") or {}
            tokens = int(usage.get("total_tokens", 0))
            return content, tokens
        finally:
            if own_client:
                await http.aclose()
