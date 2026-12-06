import asyncio
from pathlib import Path
import sys

from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.llm import get_llm_provider


class PlanCheck(BaseModel):
    topic: str
    sub_questions: list[str]


async def main() -> None:
    provider = get_llm_provider()

    print("--- Test 1: generate_text ---")
    res_text = await provider.generate_text(
        prompt="Provide a clear 1-sentence definition of 'Multi-Agent System'."
    )
    print("text:", res_text.text.strip())
    print("input_tokens:", res_text.input_tokens)
    print("output_tokens:", res_text.output_tokens)
    print("latency_ms:", res_text.latency_ms)

    print("\n--- Test 2: generate_structured ---")
    res_struct = await provider.generate_structured(
        prompt="Generate exactly 2 concise research sub-questions for the topic 'Future of AI in India'.",
        response_schema=PlanCheck,
    )
    print("parsed:", res_struct.parsed)

    print("\n--- Test 3: embed_text ---")
    embedding = await provider.embed_text("Synaphex autonomous research platform")
    assert len(embedding) == 768, f"Expected 768 dimensions, got {len(embedding)}"
    print(f"embedding_dim: {len(embedding)}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"Gemini smoke test failed ({type(exc).__name__}): {exc}")
        raise SystemExit(1)
