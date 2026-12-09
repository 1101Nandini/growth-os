from typing import Protocol
from pydantic import BaseModel


class PublishResult(BaseModel):
    status: str  # sent | uncertain | failed
    external_id: str | None = None
    error: str | None = None
    mode: str = "MOCK"


class SocialPublisher(Protocol):
    mode: str

    async def publish(self, *, idempotency_key: str, channel: str, payload: dict) -> PublishResult: ...
    async def lookup(self, *, idempotency_key: str) -> PublishResult | None: ...


class MockSocialPublisher:
    """Mock social publisher with idempotency store and timeout simulation for reconciliation tests."""

    mode = "MOCK"

    def __init__(self) -> None:
        self._sent: dict[str, str] = {}
        self.simulate_timeout_keys: set[str] = set()

    async def publish(self, *, idempotency_key: str, channel: str, payload: dict) -> PublishResult:
        if idempotency_key in self._sent:
            return PublishResult(status="sent", external_id=self._sent[idempotency_key], mode=self.mode)

        ext_id = f"mock_{channel}_{idempotency_key[:12]}"
        if idempotency_key in self.simulate_timeout_keys:
            # Simulate an ambiguous remote timeout where the provider actually accepted the post
            self.simulate_timeout_keys.remove(idempotency_key)
            self._sent[idempotency_key] = ext_id
            return PublishResult(
                status="uncertain",
                error="Simulated upstream timeout after request dispatch",
                mode=self.mode,
            )

        self._sent[idempotency_key] = ext_id
        return PublishResult(status="sent", external_id=ext_id, mode=self.mode)

    async def lookup(self, *, idempotency_key: str) -> PublishResult | None:
        ext_id = self._sent.get(idempotency_key)
        if ext_id:
            return PublishResult(status="sent", external_id=ext_id, mode=self.mode)
        return None


social_publisher = MockSocialPublisher()
