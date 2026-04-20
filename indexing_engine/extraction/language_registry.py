"""
Language registry for parser selection.
"""

from __future__ import annotations

from .interfaces import LanguageRegistryProtocol, ParserProtocol


class LanguageRegistry(LanguageRegistryProtocol):
    def __init__(self, default_parser: ParserProtocol) -> None:
        self._default_parser = default_parser
        self._parsers: dict[str, ParserProtocol] = {}

    def register(self, language: str, parser: ParserProtocol) -> None:
        self._parsers[language.casefold()] = parser

    def get_parser(self, language: str) -> ParserProtocol:
        return self._parsers.get(language.casefold(), self._default_parser)

    def supports(self, language: str) -> bool:
        return language.casefold() in self._parsers
