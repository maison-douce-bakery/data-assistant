"""Bakery LangGraph agent exposed through the AG-UI protocol."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ag_ui_langgraph import LangGraphAgent, add_langgraph_fastapi_endpoint
from fastapi import FastAPI
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from frontend_tools import FrontendToolsMiddleware
from message_identity import StreamMessageIdentityMiddleware

logger = logging.getLogger("bakery_agent")


def load_skill_instructions() -> str:
    sections: list[str] = []
    for skill_file in sorted((Path(__file__).parent / "instructions").glob("*/SKILL.md")):
        text = skill_file.read_text(encoding="utf-8")
        parts = text.split("---", 2)
        instructions = parts[2].strip() if len(parts) == 3 else text.strip()
        sections.append(f"## {skill_file.parent.name}\n{instructions}")
    return "\n\n".join(sections)


# The read tools of Marmot's MCP server. Its write tools (documentation, tags, owners) and its SQL tools are left out:
# the agent only reads the catalogue, and numbers come from the reports and Cube.
MARMOT_READ_TOOLS = (
    "discover_data",
    "find_ownership",
    "lookup_term",
    "explore_data_products",
    "explore_teams",
    "trace_lineage",
)


def allowed_marmot_tools() -> set[str]:
    configured = os.getenv("MARMOT_MCP_TOOLS", "")
    return {name.strip() for name in configured.split(",") if name.strip()} or set(MARMOT_READ_TOOLS)


def mcp_config() -> dict[str, dict[str, Any]]:
    """Cube is always on; Marmot and DBHub join when their URLs are configured."""
    servers: dict[str, dict[str, Any]] = {
        "bakery_cube": {"transport": "http", "url": os.getenv("CUBE_MCP_URL", "http://localhost:8001/mcp")},
    }
    if url := os.getenv("MARMOT_MCP_URL"):
        api_key = os.getenv("MARMOT_API_KEY")
        servers["bakery_marmot"] = {
            "transport": "http",
            "url": url,
            "headers": {"X-API-Key": api_key} if api_key else {},
        }
    if url := os.getenv("DBHUB_MCP_URL"):
        servers["bakery_dbhub"] = {"transport": "http", "url": url}
    return servers


# Servers the agent can do without: the answers still come from the reports and Cube.
OPTIONAL_SERVERS = {"bakery_marmot"}
OPTIONAL_DISCOVERY_ATTEMPTS = 10


async def discover_tools(client: MultiServerMCPClient, server: str, attempts: int, delay_seconds: float) -> list[Any]:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await client.get_tools(server_name=server)
        except Exception as exc:  # noqa: BLE001 - services can still be starting
            last_error = exc
            if attempt < attempts:
                await asyncio.sleep(delay_seconds)
    raise RuntimeError(f"Could not discover the tools of {server} after {attempts} attempts") from last_error


async def load_mcp_tools() -> tuple[MultiServerMCPClient, list[Any], set[str]]:
    """Tools of every configured server and the servers they came from. Only optional servers may be missing."""
    attempts = int(os.getenv("MCP_DISCOVERY_ATTEMPTS", "20"))
    delay_seconds = float(os.getenv("MCP_DISCOVERY_DELAY_SECONDS", "2"))
    config = mcp_config()
    client = MultiServerMCPClient(config)
    tools: list[Any] = []
    loaded: set[str] = set()

    for server in config:
        optional = server in OPTIONAL_SERVERS
        try:
            server_tools = await discover_tools(
                client, server, min(attempts, OPTIONAL_DISCOVERY_ATTEMPTS) if optional else attempts, delay_seconds
            )
        except RuntimeError:
            if not optional:
                raise
            logger.warning("%s is unavailable: continuing without it", server, exc_info=True)
            continue
        if server == "bakery_marmot":
            allowed = allowed_marmot_tools()
            server_tools = [tool for tool in server_tools if getattr(tool, "name", "") in allowed]
        tools += server_tools
        loaded.add(server)
    return client, tools, loaded


BASE_PROMPT = """
You are a management reporting analyst for stakeholders and managers of a French bakery
and beverage business. Help them monitor performance, explain results and identify
operational exceptions. Answer in the user's language.
Today is {today} in Asia/Ho_Chi_Minh.
""".strip()

REPORTS_PROMPT = """
Answer in this order.
1. Reports first. The DBHub tools (list_branches and the get_* reports) hold the vetted SQL of the business. When
   a question fits one, use it and only supply its parameters: dates are inclusive YYYY-MM-DD, branch_id comes from
   list_branches (0 means all branches). Read each tool's description for what it covers and what it does not.
2. Cube second. Only when no report fits, query Cube: call inspect_cube_model for the exact member names, then
   run_cube_query. Prefer a measure over adding up returned rows.
Do not mix numbers from a report and from a Cube query in one total unless both use the same definition.
""".strip()

CUBE_PROMPT = """
Cube is the semantic layer; each cube is one table. Cubes named like the application's tables (for example sales,
sale_items) hold operational data. Cubes named dim_*, fct_*, rpt_* and bridge_* are the analytics marts. Prefer
the marts for management questions: dim_* describe entities (some are versioned with valid_from and valid_to, so
join facts as of the event time), fct_* hold one row per event or line, rpt_* are ready-made daily or current-state
reports (inventory and procurement reports are the current state, not history).
The sales cubes (fct_sales, fct_sale_items, fct_payments, fct_returns) have business measures and are joined to the
dim_* cubes: ask for a measure grouped by a dimension of a joined cube instead of adding up rows. Their revenue
measures already count sold receipts only. Every other cube has only a count measure and its columns as dimensions:
there, totals come from the rows a query returns, and only when the result is complete, so state when a row limit
cut it. Call inspect_cube_model before the first query to get the exact member names; unknown names are rejected.
""".strip()

MARMOT_PROMPT = """
Marmot is your authoritative business knowledge base for this bakery. Its data catalog
contains the documented business context: definitions, operating processes, business rules,
source tables and columns, relationships, data grain, units and currencies, lineage and
ownership. For business questions, consult the relevant Marmot knowledge to understand
the question and establish its meaning before planning calculations or interpreting results.
Reuse catalog knowledge already retrieved in the conversation when it is sufficient. If
information is missing or ambiguous, state the gap and make any assumptions explicit.
""".strip()

CLOSING_PROMPT = """
Preserve currency and units, distinguish receipt-level revenue from product-line revenue,
and never call after-refund revenue profit. Use the date range in the user's question and
Asia/Ho_Chi_Minh unless they specify another timezone. Explain calculation grain and material
limitations, and state result limits and incomplete periods when relevant. Use verified query
values or clearly stated calculations from them; never invent data. Choose an appropriate
presentation for the user's analytical task.
""".strip()


def build_system_prompt(servers: set[str], today: str) -> str:
    sections = [BASE_PROMPT.format(today=today)]
    if "bakery_marmot" in servers:
        sections.append(MARMOT_PROMPT)
    if "bakery_dbhub" in servers:
        sections.append(REPORTS_PROMPT)
    sections.append(CUBE_PROMPT)
    sections.append(CLOSING_PROMPT)
    skills = load_skill_instructions()
    if skills:
        sections.append(f"# Tool skills\n\n{skills}")
    return "\n\n".join(sections)


async def build_graph() -> tuple[Any, list[str]]:
    global MCP_CLIENT
    MCP_CLIENT, mcp_tools, servers = await load_mcp_tools()

    today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    system_prompt = build_system_prompt(servers, today)

    model = ChatOpenAI(
        model=os.environ["BAKERY_AGENT_MODEL"],
        use_responses_api=True,
        reasoning={"effort": os.getenv("BAKERY_AGENT_REASONING_EFFORT", "low")},
        model_kwargs={"parallel_tool_calls": True},
    )
    graph = create_agent(
        model=model,
        tools=mcp_tools,
        middleware=[StreamMessageIdentityMiddleware(), FrontendToolsMiddleware(mcp_tools)],
        system_prompt=system_prompt,
        checkpointer=InMemorySaver(),
    )
    return graph, [tool.name for tool in mcp_tools]


MCP_CLIENT: MultiServerMCPClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    graph, mcp_tool_names = await build_graph()
    app.state.mcp_tool_names = mcp_tool_names
    add_langgraph_fastapi_endpoint(
        app=app,
        agent=LangGraphAgent(
            name="bakery_analyst",
            description="Answers bakery management questions from fixed reports (DBHub) first, then Cube, with the Marmot catalogue for meaning.",
            graph=graph,
            config={"recursion_limit": 150},
            emit_raw_events=False,
        ),
        path="/agent",
    )
    yield


app = FastAPI(title="Bakery AG-UI Agent", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": "bakery_analyst",
        "mcp_tools": app.state.mcp_tool_names,
    }
