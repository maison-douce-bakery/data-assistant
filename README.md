# data-assistant

The AI assistant of the data platform: the agent that answers management questions from the semantic layer, and the chat web UI in front of it.

- `agent/`: Python 3.12, FastAPI, LangGraph and the AG-UI protocol, with OpenAI as the model. It reaches Cube through the MCP server (`CUBE_MCP_URL`), and Marmot and DBHub too when `MARMOT_MCP_URL` and `DBHUB_MCP_URL` are set. Other settings: `OPENAI_API_KEY`, `BAKERY_AGENT_MODEL`, `BAKERY_AGENT_REASONING_EFFORT`. It serves `/agent` and `/health` on port 8123 and has no authentication of its own: only the UI is meant to call it. Chat history lives in memory.
- Dependencies and the base image are pinned in `agent/requirements.txt` and `agent/Dockerfile`. To upgrade, change them together.
- Tests: `docker build --target test agent`
- CI runs the tests and builds the image on every PR, and pushes it to ECR (`mdb/bakery-agent`) from `main`.
