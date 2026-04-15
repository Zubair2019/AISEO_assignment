from abc import ABC, abstractmethod
from app.models.schemas import CheckResult


class BaseCheck(ABC):
    @abstractmethod
    def run(self, content: str) -> CheckResult:
        """Run the check against the given plain-text or HTML content."""
        ...
