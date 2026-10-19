from abc import ABC, abstractmethod
import logging
from typing import List, Optional

from app.parsing.models import EmailContext, ParsedTransaction

logger = logging.getLogger(__name__)


class BaseTemplateParser(ABC):
    """Abstract base class for merchant-specific receipt template parsers."""
    name: str = "base"

    @abstractmethod
    def can_handle(self, ctx: EmailContext) -> bool:
        """Check if this parser applies to the given email context."""
        pass

    @abstractmethod
    def parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        """Extract structured financial data from the email context."""
        pass


class TemplateRegistry:
    """Registry maintaining active merchant template parsers."""
    def __init__(self):
        self._parsers: List[BaseTemplateParser] = []

    def register(self, parser: BaseTemplateParser) -> None:
        self._parsers.append(parser)
        logger.debug(f"Registered template parser: {parser.name}")

    def match_and_parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        """Try matching template parsers in order. Returns the first successful extraction."""
        for parser in self._parsers:
            try:
                if parser.can_handle(ctx):
                    res = parser.parse(ctx)
                    if res:
                        res.parser_name = parser.name
                        return res
            except Exception as e:
                logger.warning(f"Error in template parser '{parser.name}': {e}")
        return None


registry = TemplateRegistry()
