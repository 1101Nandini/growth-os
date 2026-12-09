from decimal import Decimal

# USD per 1M tokens (approximate public rates + realistic synthetic mock rate)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-20b": (0.17, 0.36),
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.5-flash-lite": (0.075, 0.30),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.075, 0.30),
    "gemini-2.5-pro": (1.25, 5.00),
    "gemini-embedding-001": (0.01, 0.0),
    "mock-smart": (0.15, 0.60),
    "mock-fast": (0.075, 0.30),
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, (0.15, 0.60))
    cost = (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0
    return Decimal(f"{cost:.6f}")
