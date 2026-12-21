"""MCP host/client with scoped read-only tools and Day 5 observability."""

import asyncio
import json
import sys

from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

# DAY 5 - Observability
from day5_observability import span


# =============================================
# 1. TOOL POLICY
# =============================================

# Only these read-only tools can be invoked.
ALLOWED_TOOLS = (
    "search_incident_logs",
    "find_runbook"
)


# =============================================
# 2. CUSTOM TOOL EXCEPTION
# =============================================

class ToolFailure(Exception):

    def __init__(self, ledger):

        super().__init__("MCP evidence unavailable")

        self.ledger = ledger


# =============================================
# 3. MCP SERVER
# =============================================

def serve(snapshot_path: str):

    # This path is supplied by the trusted host.
    # The LLM cannot provide or modify it.

    scope = json.loads(
        Path(snapshot_path).read_text(
            encoding="utf-8"
        )
    )

    server = FastMCP("rootscope-read-only")


    def select(
        incident_id: str,
        query: str,
        source: str,
        limit: int
    ):

        # Validate incident scope.
        if incident_id != scope["incident_id"]:

            raise ValueError(
                "Incident outside this tool session"
            )

        # Validate query.
        if not query.strip() or len(query) > 500:

            raise ValueError("Invalid query")

        words = set(query.lower().split())

        docs = [

            d for d in scope["documents"]

            if d["source"] == source

            and (
                source != "log"

                or d["metadata"]["incident_id"]
                == incident_id
                and (scope.get("organization_id") is None or
                     d["metadata"].get("organization_id") == scope["organization_id"])
            )
        ]

        # Cheap keyword-based candidate selection.
        # Day 2 still owns hybrid retrieval and ranking.

        docs.sort(
            key=lambda d: (

                -sum(
                    w in d["text"].lower()
                    for w in words
                ),

                d["id"]
            )
        )

        return json.dumps({

            "ids": [
                d["id"]
                for d in docs[:limit]
            ]
        })


    # =========================================
    # TOOL 1: SEARCH INCIDENT LOGS
    # =========================================

    @server.tool()
    def search_incident_logs(
        incident_id: str,
        query: str
    ) -> str:

        """Return scoped, sanitized log candidate IDs."""

        return select(
            incident_id,
            query,
            "log",
            80
        )


    # =========================================
    # TOOL 2: FIND RUNBOOKS
    # =========================================

    @server.tool()
    def find_runbook(
        incident_id: str,
        query: str
    ) -> str:

        """Return approved read-only runbook candidate IDs."""

        return select(
            incident_id,
            query,
            "runbook",
            16
        )


    # stdout is reserved for the MCP protocol.
    # Do not print debugging messages here.

    server.run(transport="stdio")


# =============================================
# 4. MCP CLIENT
# =============================================

async def _collect(
    path,
    incident_id,
    query,
    ledger
):

    with span("mcp_client_execution"):

        # STEP 1: Validate host-side scope.
        with span("mcp_scope_validation"):

            scope = json.loads(
                path.read_text(encoding="utf-8")
            )

            if scope["incident_id"] != incident_id:

                raise ValueError(
                    "Incident outside authorized scope"
                )

        # STEP 2: Configure the MCP subprocess.
        params = StdioServerParameters(

            command=sys.executable,

            args=[

                str(Path(__file__).resolve()),

                str(path.resolve())
            ]
        )

        ids = []

        # STEP 3: Start MCP session.
        with span("mcp_session"):

            async with stdio_client(params) as (
                reader,
                writer
            ):

                async with ClientSession(
                    reader,
                    writer
                ) as session:

                    # STEP 4: Initialize connection.
                    with span("mcp_session_initialization"):

                        await session.initialize()

                    # STEP 5: Execute allowlisted tools.
                    for name in ALLOWED_TOOLS:

                        # DAY 5: Actual host-side execution record.
                        #
                        # 'authorized' means permitted by the
                        # current scoped read-only host policy.
                        # It does not imply successful execution.

                        event = {

                            "tool": name,

                            "result": "started",

                            "authorized": True,

                            "event_type": "mcp_tool_call"
                        }

                        ledger.append(event)

                        # Separate trace for each MCP tool.
                        with span(f"mcp_tool_{name}"):

                            result = await session.call_tool(

                                name,

                                arguments={

                                    "incident_id": incident_id,

                                    "query": query
                                }
                            )

                            # STEP 6: Validate tool response.
                            with span("mcp_response_validation"):

                                if (
                                    result.isError
                                    or len(result.content) != 1
                                ):

                                    raise ValueError(
                                        "Tool result unavailable"
                                    )

                                payload = json.loads(
                                    result.content[0].text
                                )

                                values = payload["ids"]

                                if (
                                    not isinstance(values, list)

                                    or len(values) > 80

                                    or not all(
                                        isinstance(i, str)
                                        for i in values
                                    )
                                ):

                                    raise ValueError(
                                        "Invalid tool payload"
                                    )

                                ids.extend(values)

                                # Mark successful completion.
                                event["result"] = "ok"

        # STEP 7: Remove duplicate evidence IDs.
        with span("mcp_result_deduplication"):

            return list(dict.fromkeys(ids))


# =============================================
# 5. SYNCHRONOUS WORKFLOW ADAPTER
# =============================================

def collect_ids(path, incident_id, query):

    ledger = []

    try:

        # Measures total MCP execution time.
        with span("mcp_collect_ids"):

            ids = asyncio.run(

                asyncio.wait_for(

                    _collect(
                        path,
                        incident_id,
                        query,
                        ledger
                    ),

                    timeout=15
                )
            )

            return ids, ledger

    except Exception:

        # Record failed tool attempts.
        for event in ledger:

            if event["result"] == "started":

                event["result"] = "error"

        if not ledger:

            ledger.append({

                "tool": "mcp_session",

                "result": "error",

                "event_type": "system_error"
            })

        # Never expose internal exception text.
        raise ToolFailure(ledger) from None


# =============================================
# 6. MCP SERVER ENTRY POINT
# =============================================

if __name__ == "__main__":

    serve(sys.argv[1])