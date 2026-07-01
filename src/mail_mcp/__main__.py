"""`python -m mail_mcp` starts the stdio MCP server (what the AI clients launch)."""

from .server import serve

if __name__ == "__main__":
    serve()
