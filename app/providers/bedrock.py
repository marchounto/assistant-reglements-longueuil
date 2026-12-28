"""Implémentation AWS Bedrock (ca-central-1 : Titan V2 1024 dim + Claude Haiku)."""

import json

import boto3

from app.config import Settings
from app.providers.base import EmbeddingProvider, EmbeddingResult, LLMProvider, LLMResult


class BedrockEmbeddingProvider(EmbeddingProvider):
    provider_name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self.model_name = settings.bedrock_embedding_model
        self.dimensions = settings.embedding_dimensions

    def _embed_single(self, text: str) -> list[float]:
        body = json.dumps(
            {
                "inputText": text,
                "dimensions": self.dimensions,
                "normalize": True,
            }
        )
        resp = self._client.invoke_model(
            modelId=self.model_name,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        payload = json.loads(resp["body"].read())
        return list(payload["embedding"])

    def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        vectors = [self._embed_single(t) for t in texts]
        return EmbeddingResult(
            vectors=vectors,
            model=self.model_name,
            dimensions=self.dimensions,
        )

    def embed_query(self, text: str) -> list[float]:
        return self._embed_single(text)


class BedrockLLMProvider(LLMProvider):
    provider_name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self.model_name = settings.bedrock_llm_model
        self._input_price = settings.bedrock_input_price_per_million
        self._output_price = settings.bedrock_output_price_per_million

    def _estimate_cost(self, tokens_in: int, tokens_out: int) -> float:
        return (
            tokens_in * self._input_price + tokens_out * self._output_price
        ) / 1_000_000.0

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 800,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResult:
        _ = json_mode  # Bedrock Claude suit le schéma JSON imposé dans le prompt système
        resp = self._client.converse(
            modelId=self.model_name,
            system=[{"text": system_prompt}],
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            inferenceConfig={
                "temperature": temperature,
                "maxTokens": max_tokens,
            },
        )
        content_blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "\n".join(block.get("text", "") for block in content_blocks if "text" in block)
        usage = resp.get("usage", {})
        tokens_in = int(usage.get("inputTokens", 0))
        tokens_out = int(usage.get("outputTokens", 0))
        return LLMResult(
            text=text.strip(),
            model=self.model_name,
            provider=self.provider_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            estimated_cost_usd=round(self._estimate_cost(tokens_in, tokens_out), 6),
        )
