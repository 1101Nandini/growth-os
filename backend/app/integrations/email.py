from pydantic import BaseModel


class EmailSendResult(BaseModel):
    status: str  # sent | uncertain | failed
    message_id: str | None = None
    error: str | None = None
    mode: str = "MOCK"


class MockEmailSender:
    """Mock email adapter with idempotent lookup for outbox reconciliation."""

    mode = "MOCK"

    def __init__(self) -> None:
        self._sent: dict[str, str] = {}

    async def send(self, *, idempotency_key: str, to_email: str, subject: str, body: str) -> EmailSendResult:
        if idempotency_key in self._sent:
            return EmailSendResult(status="sent", message_id=self._sent[idempotency_key], mode=self.mode)
        if not to_email or "@" not in to_email:
            return EmailSendResult(status="failed", error="Missing or invalid recipient email", mode=self.mode)
        msg_id = f"mock_email_{idempotency_key[:12]}"
        self._sent[idempotency_key] = msg_id
        return EmailSendResult(status="sent", message_id=msg_id, mode=self.mode)

    async def lookup(self, *, idempotency_key: str) -> EmailSendResult | None:
        msg_id = self._sent.get(idempotency_key)
        if msg_id:
            return EmailSendResult(status="sent", message_id=msg_id, mode=self.mode)
        return None


email_sender = MockEmailSender()
