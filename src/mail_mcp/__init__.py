"""mail-mcp: a local MCP server exposing Gmail and Outlook mailboxes to AI agents.

Current capabilities: read-only + draft creation. Send/delete/label are gated off
(see capabilities.py) but the provider contract already declares them so they can be
switched on later without rearchitecting.
"""

__version__ = "0.1.0"
