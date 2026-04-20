"""
AST helpers.
"""

from __future__ import annotations

import ast


def get_ast_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = get_ast_name(node.value)
        return f"{left}.{node.attr}" if left else node.attr
    if isinstance(node, ast.Call):
        return get_ast_name(node.func)
    return ""
