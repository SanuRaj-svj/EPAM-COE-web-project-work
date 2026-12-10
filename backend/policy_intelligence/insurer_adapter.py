from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class InsurerAdapterContext:
    insurer_name: str
    product_name: str
    pdf_path: str | None = None


class InsurerAdapter(ABC):
    """Optional insurer-specific hooks around the generic policy pipeline."""

    @abstractmethod
    def heading_hints(self) -> tuple[str, ...]:
        """Return optional heading hints for layout-specific documents."""

    @abstractmethod
    def clause_patterns(self) -> tuple[str, ...]:
        """Return optional clause-number patterns."""

    @abstractmethod
    def table_hints(self) -> tuple[str, ...]:
        """Return optional table/header hints."""


class GenericInsurerAdapter(InsurerAdapter):
    def heading_hints(self) -> tuple[str, ...]:
        return ()

    def clause_patterns(self) -> tuple[str, ...]:
        return ()

    def table_hints(self) -> tuple[str, ...]:
        return ()


def get_insurer_adapter(insurer_name: str) -> InsurerAdapter:
    name = insurer_name.strip().lower()
    # Layout-specific adapters may be registered here after validated
    # evidence from that insurer's official wording is available.
    return GenericInsurerAdapter()
