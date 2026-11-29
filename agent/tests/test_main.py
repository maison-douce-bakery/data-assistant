"""Configuration and prompt composition, without a model API key or external services."""
import os
import sys
import unittest
from pathlib import Path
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


class PromptTests(unittest.TestCase):
    def test_cube_only_prompt_has_no_marmot_or_dbhub_section(self):
        prompt = main.build_system_prompt({"bakery_cube"}, "2026-11-29")
        self.assertIn("Today is 2026-11-29", prompt)
        self.assertIn("inspect_cube_model", prompt)
        self.assertNotIn(main.MARMOT_PROMPT, prompt)
        self.assertNotIn(main.DBHUB_PROMPT, prompt)

    def test_prompt_follows_the_configured_servers(self):
        prompt = main.build_system_prompt({"bakery_cube", "bakery_marmot", "bakery_dbhub"}, "2026-11-29")
        self.assertIn("Marmot is your authoritative", prompt)
        self.assertIn("execute_sql", prompt)


if __name__ == "__main__":
    unittest.main()
