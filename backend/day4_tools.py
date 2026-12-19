"""MCP host/client + scoped read-only stdio server."""
import asyncio
import json
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP


class ToolFailure(Exception):
    def __init__(self, ledger):
        super().__init__("MCP evidence unavailable")
        self.ledger = ledger


def serve(snapshot_path: str):
    # This path is supplied by the trusted host at process startup.
    # It is NOT an argument available to a model or a tool caller.
    scope = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    server = FastMCP("rootscope-read-only")

    def select(incident_id: str, query: str, source: str, limit: int):
        if incident_id != scope["incident_id"]:
            raise ValueError("Incident outside this tool session")
        if not query.strip() or len(query) > 500:
            raise ValueError("Invalid query")
        words = set(query.lower().split())
        docs = [d for d in scope["documents"]
                if d["source"] == source
                and (source != "log" or
                     d["metadata"]["incident_id"] == incident_id)]
        # Cheap preselection; Day 2 still owns hybrid ranking.
        # Keep zero-match candidates to allow semantic retrieval.
        docs.sort(key=lambda d: (
            -sum(w in d["text"].lower() for w in words), d["id"]
        ))
        return json.dumps({"ids": [d["id"] for d in docs[:limit]]})

    @server.tool()
    def search_incident_logs(incident_id: str, query: str) -> str:
        """Return IDs of scoped, sanitized incident log candidates."""
        return select(incident_id, query, "log", 80)

    @server.tool()
    def find_runbook(incident_id: str, query: str) -> str:
        """Return IDs of approved, read-only runbook candidates."""
        return select(incident_id, query, "runbook", 16)

    # stdout carries MCP protocol messages; don't print diagnostics there.
    server.run(transport="stdio")


async def _collect(path, incident_id, query, ledger):
    # Reuse the interpreter from the current virtual environment.
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), str(path.resolve())]
    )
    ids = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            # Explicit allowlist; no model-chosen arbitrary tool names.
            for name in ("search_incident_logs", "find_runbook"):
                event = {"tool": name, "result": "started"}
                ledger.append(event)
                result = await session.call_tool(name, arguments={
                    "incident_id": incident_id, "query": query
                })
                if result.isError or len(result.content) != 1:
                    raise ValueError("Tool result unavailable")
                payload = json.loads(result.content[0].text)
                values = payload["ids"]
                if (not isinstance(values, list) or len(values) > 80
                        or not all(isinstance(i, str) for i in values)):
                    raise ValueError("Invalid tool payload")
                ids.extend(values)
                event["result"] = "ok"
    return list(dict.fromkeys(ids))


def collect_ids(path, incident_id, query):
    # Called from synchronous graph nodes / FastAPI worker threads.
    ledger = []
    try:
        ids = asyncio.run(asyncio.wait_for(
            _collect(path, incident_id, query, ledger), timeout=15
        ))
        return ids, ledger
    except Exception:
        for event in ledger:
            if event["result"] == "started":
                event["result"] = "error"
        if not ledger:
            ledger.append({"tool": "mcp_session", "result": "error"})
        raise ToolFailure(ledger) from None


if __name__ == "__main__":
    # Exactly one scope file is passed by the host.
    serve(sys.argv[1])
