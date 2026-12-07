# data-assistant

The AI assistant of the data platform: the agent that answers management questions from the semantic layer, and the chat web UI in front of it.

- `agent/`: Python 3.12, FastAPI, LangGraph and the AG-UI protocol, with OpenAI as the model. It reaches Cube through the MCP server (`CUBE_MCP_URL`), and Marmot and DBHub too when `MARMOT_MCP_URL` and `DBHUB_MCP_URL` are set. With DBHub it answers from the fixed reports first and queries Cube only when no report fits. From Marmot it exposes only the read tools of the catalogue (`MARMOT_MCP_TOOLS` overrides the list); `MARMOT_API_KEY` is the key of a read-only service account. Other settings: `OPENAI_API_KEY`, `BAKERY_AGENT_MODEL`, `BAKERY_AGENT_REASONING_EFFORT`. It serves `/agent` and `/health` on port 8123 and has no authentication of its own: only the UI is meant to call it. Chat history lives in memory.
- `ui/`: Next.js 16 with assistant-ui, Node 22. The browser only talks to its `/api/agent` route, which forwards to the agent server side (`BAKERY_AGENT_URL`, default `http://localhost:8123/agent`) and streams the answer back. Charts use Perspective, whose WebAssembly files are copied from `node_modules` at build time and served from the app itself. It serves on port 3000, with `/api/health`, and has no login of its own.
- Dependencies and the base images are pinned in `agent/requirements.txt`, `ui/package-lock.json` and the Dockerfiles. To upgrade, change them together.
- Checks: `docker build --target test agent` (unit tests) and `docker build --target typecheck ui` (ESLint and type check); `ruff check .` for the Python code
- CI runs the tests and the type check and builds both images on every PR, and pushes them to ECR (`mdb/bakery-agent`, `mdb/assistant-ui`) from `main`.
