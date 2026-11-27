import os
from dataclasses import dataclass, field


def _list(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    # oMLX stellt eine OpenAI-kompatible API bereit
    llm_base_url: str = os.getenv("LLM_BASE_URL", "http://localhost:8000/v1")
    llm_api_key: str = os.getenv("LLM_API_KEY", "omlx")
    llm_models: list[str] = field(
        default_factory=lambda: _list("LLM_MODELS", "Qwen3.5-9B-MLX-4bit,Qwen3.5-4B-MLX-4bit")
    )
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "180"))

    # Cube REST API (Dev-Mode akzeptiert jeden Token)
    cube_api_url: str = os.getenv("CUBE_API_URL", "http://localhost:4000/cubejs-api/v1")
    cube_api_token: str = os.getenv("CUBE_API_TOKEN", "dev-token")

    max_agent_steps: int = int(os.getenv("MAX_AGENT_STEPS", "8"))
    # Wie viele Ergebniszeilen das LLM sieht (der Client bekommt immer alle)
    llm_result_rows: int = int(os.getenv("LLM_RESULT_ROWS", "30"))

    @property
    def default_model(self) -> str:
        return self.llm_models[0]


settings = Settings()
