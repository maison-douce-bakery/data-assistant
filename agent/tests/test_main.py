"""Configuration and prompt composition, without a model API key or external services."""
import os
import sys
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main


class McpConfigTests(unittest.TestCase):
    def test_only_cube_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(list(main.mcp_config()), ["bakery_cube"])

    def test_marmot_and_dbhub_join_when_configured(self):
        env = {
            "CUBE_MCP_URL": "http://cube-mcp.mdb.internal:8001/mcp",
            "MARMOT_MCP_URL": "https://marmot.example/api/v1/mcp",
            "MARMOT_API_KEY": "key",
            "DBHUB_MCP_URL": "http://dbhub.mdb.internal:8080/mcp",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            config = main.mcp_config()
        self.assertEqual(list(config), ["bakery_cube", "bakery_marmot", "bakery_dbhub"])
        self.assertEqual(config["bakery_cube"]["url"], "http://cube-mcp.mdb.internal:8001/mcp")
        self.assertEqual(config["bakery_marmot"]["headers"], {"X-API-Key": "key"})


class FakeTool:
    def __init__(self, name):
        self.name = name


class FakeClient:
    """Stands in for MultiServerMCPClient: every server offers the tools listed below."""

    offered: ClassVar = {
        "bakery_cube": ["inspect_cube_model", "run_cube_query"],
        "bakery_dbhub": ["list_branches", "get_sales_summary"],
        "bakery_marmot": ["discover_data", "trace_lineage", "update_documentation", "manage_tags", "query_data",
                          "a_tool_added_by_a_newer_marmot"],
    }

    unavailable: ClassVar[set[str]] = set()

    def __init__(self, config):
        self.config = config

    async def get_tools(self, *, server_name):
        if server_name in self.unavailable:
            raise ConnectionError(server_name)
        return [FakeTool(name) for name in self.offered[server_name]]


class ToolLoadingTests(unittest.IsolatedAsyncioTestCase):
    env: ClassVar = {
        "CUBE_MCP_URL": "http://127.0.0.1:8001/mcp",
        "DBHUB_MCP_URL": "http://127.0.0.1:8081/mcp",
        "MARMOT_MCP_URL": "http://127.0.0.1:8080/api/v1/mcp",
        "MARMOT_API_KEY": "key",
    }

    async def load(self, env, unavailable=()):
        env = {**env, "MCP_DISCOVERY_ATTEMPTS": "2", "MCP_DISCOVERY_DELAY_SECONDS": "0"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(main, "MultiServerMCPClient", FakeClient), \
                mock.patch.object(FakeClient, "unavailable", set(unavailable)):
            _, tools, servers = await main.load_mcp_tools()
        return [tool.name for tool in tools], servers

    async def test_marmot_only_exposes_its_read_tools_even_when_it_offers_more(self):
        names, servers = await self.load(self.env)
        self.assertEqual(set(names), {"inspect_cube_model", "run_cube_query", "list_branches", "get_sales_summary",
                                      "discover_data", "trace_lineage"})
        self.assertEqual(servers, {"bakery_cube", "bakery_marmot", "bakery_dbhub"})

    async def test_the_marmot_tool_list_can_be_set_by_the_environment(self):
        names, _ = await self.load({**self.env, "MARMOT_MCP_TOOLS": "trace_lineage"})
        self.assertIn("trace_lineage", names)
        self.assertNotIn("discover_data", names)

    async def test_the_agent_starts_without_marmot_when_it_is_unavailable(self):
        names, servers = await self.load(self.env, unavailable={"bakery_marmot"})
        self.assertEqual(servers, {"bakery_cube", "bakery_dbhub"})
        self.assertNotIn("discover_data", names)

    async def test_a_missing_report_or_cube_server_stops_the_start(self):
        with self.assertRaises(RuntimeError):
            await self.load(self.env, unavailable={"bakery_dbhub"})


class PromptTests(unittest.TestCase):
    def test_cube_only_prompt_has_no_marmot_or_report_section(self):
        prompt = main.build_system_prompt({"bakery_cube"}, "2026-11-29")
        self.assertIn("Today is 2026-11-29", prompt)
        self.assertIn("inspect_cube_model", prompt)
        self.assertNotIn(main.MARMOT_PROMPT, prompt)
        self.assertNotIn(main.REPORTS_PROMPT, prompt)

    def test_reports_come_before_cube_when_dbhub_is_configured(self):
        prompt = main.build_system_prompt({"bakery_cube", "bakery_marmot", "bakery_dbhub"}, "2026-11-29")
        self.assertIn("Marmot is your authoritative", prompt)
        self.assertLess(prompt.index(main.REPORTS_PROMPT), prompt.index(main.CUBE_PROMPT))
        self.assertIn("Reports first", prompt)
        self.assertNotIn("execute_sql", prompt)


if __name__ == "__main__":
    unittest.main()
