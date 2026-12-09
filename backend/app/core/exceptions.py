class GrowthOSError(Exception):
    """Base domain exception."""


class BudgetExceededError(GrowthOSError):
    """Raised when a client's monthly or global daily LLM budget is exhausted."""


class ToolPermissionError(GrowthOSError):
    """Raised when an agent attempts to call an unlisted tool."""


class RunBusyError(GrowthOSError):
    """Raised when a workflow run advisory lock is already held."""


class UnsafeInputError(GrowthOSError):
    """Raised when an external URL or input fails safety validation."""


class TenantAccessError(GrowthOSError):
    """Raised on tenant ownership mismatch."""
