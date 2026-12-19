"""File tools and the sandbox path guard they all share."""

from assistant.config import Settings
from assistant.tools.list_files import build_list_files_tool
from assistant.tools.read_file import build_read_file_tool
from assistant.tools.registry import ToolRegistry
from assistant.tools.rename_file import ConfirmRename, build_rename_file_tool

__all__ = ["ConfirmRename", "build_default_registry"]


def build_default_registry(
    settings: Settings,
    confirm_rename: ConfirmRename | None = None,
) -> ToolRegistry:
    """Build a fresh ToolRegistry wired with the three sandboxed file tools."""
    registry = ToolRegistry()
    root = settings.sandbox_root
    registry.register(*build_list_files_tool(root, settings.max_list_entries))
    registry.register(*build_read_file_tool(root, settings.max_read_bytes, settings.max_file_chars))
    registry.register(*build_rename_file_tool(root, confirm=confirm_rename))
    return registry
