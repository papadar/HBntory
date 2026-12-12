# HBntory AI Service

ADK, LiteLLM and the MCP client run in Docker. Native Ollama runs on each
teammate's computer and performs model inference using that machine's GPU.
The agent is in `ai_service/my_agent/`; its ADK app name remains `my_agent`.
Docker is assumed to be installed. This setup is for local development and the
presentation, not public hosting.

## First-time model and connection setup

Install native Ollama for your OS and download the agreed model:

```bash
ollama pull qwen3.5:4b
```

The container connects to `http://host.docker.internal:11434`. On Linux,
Compose supplies the host-gateway mapping. Docker Desktop supplies host access
on Windows/macOS. If necessary, override `OLLAMA_BASE_URL` in the root `.env`.
`localhost` inside a container refers to that container, not your computer.

Ollama must listen on an interface reachable from Docker. If it is bound only
to localhost and the connection check below fails:

- Windows: quit Ollama from the system tray, set the user environment variable
  `OLLAMA_HOST` to `0.0.0.0:11434`, then relaunch Ollama. The app's network
  exposure setting is another way to enable a reachable listener.
- macOS: run `launchctl setenv OLLAMA_HOST "0.0.0.0:11434"`, then quit and reopen
  Ollama. Native Ollama enables GPU acceleration on supported Apple Silicon
  Macs; the Ollama Docker container is not used.
- Linux systemd installation: run `sudo systemctl edit ollama`, add the following,
  then run `sudo systemctl daemon-reload` and `sudo systemctl restart ollama`:

```ini
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
```

A wildcard listener can also accept LAN connections. Keep port 11434 restricted
with the host firewall to the local Docker connection; do not forward it from
your router or open it publicly. No browser-to-Ollama CORS setting is needed:
the AI service makes the requests.

See the [Ollama FAQ](https://docs.ollama.com/faq) for platform environment settings
and the [GPU documentation](https://docs.ollama.com/gpu) for supported hardware.
GPU acceleration must be verified individually; Docker does not enable it in
native Ollama. An Intel Mac is not assumed to support this requirement.

## Configuration

Keep existing passwords in the root `.env`; add settings as needed using
`.env.example` as a reference. Compose provides these defaults without requiring
new entries in an existing `.env`:

| Setting | Default | Purpose |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen3.5:4b` | Model must already be downloaded |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Native Ollama address |
| `AGENT_CONTEXT_LENGTH` | `16384` | Per-request context (`num_ctx`) |
| `AGENT_TEMPERATURE` | Unset | Optional sampling temperature |
| `AGENT_MAX_OUTPUT_TOKENS` | Unset | Optional generation limit |
| `AGENT_SEED` | Unset | Optional generation seed |
| `OLLAMA_KEEP_ALIVE` | Unset | Optional model residency, e.g. `30m` |

Only the model and 16K context were agreed. Other values retain model/server
defaults unless configured. Lower temperature can reduce variation; a small
output limit can truncate reasoning or tool calls. Context includes instructions,
conversation and tool results, not just the user's question.

Compose passes these project variables to the container. Agent code reads them
and LiteLLM forwards the corresponding request parameters to Ollama. In particular,
`num_ctx=16384` overrides a local default of 64K for the agent's requests without
changing the Ollama app slider. This does not override drivers, GPU visibility or
server-level concurrency settings, and does not guarantee identical wording or
speed across machines. Other clients can still use different settings.

The MCP address is `http://mcp-server:8001/mcp` inside Compose. Only AI settings
are passed to the AI container, not database passwords. ADK sessions are stored
in the `agent_sessions` volume; native model files stay on the host.

## Daily use and verification

Keep native Ollama running. From the repository root:

```bash
docker compose up -d --build
docker compose ps
```

Check access to Ollama from the AI container:

```bash
docker compose exec ai-service python -c 'import os, urllib.request; print(urllib.request.urlopen(os.environ["OLLAMA_BASE_URL"] + "/api/tags", timeout=10).read().decode())'
```

Open `http://localhost:8080` and ask a product question, for example
“Get details for HB-KBD-4101”. After the model loads, run `ollama ps` on the
host and inspect its processor and context columns: verify GPU acceleration
and 16384 context. CPU-only execution does not meet the demo requirement.
A model may use some CPU if GPU memory is insufficient; resolve that during
machine setup rather than assuming the GPU is being used.

Container health checks verify the Product API, MCP listener and ADK HTTP
server. They do not verify native Ollama, GPU use or model availability; the
connection check and a real question do that. The first question can take longer
while the model loads. Inspect errors with:

```bash
docker compose logs --tail 100 ai-service mcp-server
```

Changes to agent code or dependencies require `docker compose up -d --build`.
Environment changes require `docker compose up -d`. Stop with
`docker compose down`; do not use `-v` unless deliberately deleting persistent
data. A previously started standalone `mcp-server` container must be stopped
before Compose can publish port 8001.

## Python development outside Docker

Install `ai_service/requirements.txt` with `-c ai_service/requirements.lock` into
your venv to use the tested dependency versions. Set
`OLLAMA_BASE_URL=http://localhost:11434` and
`MCP_SERVER_URL=http://localhost:8001/mcp` for direct development. For example:

```bash
source .venv/bin/activate
OLLAMA_BASE_URL=http://localhost:11434 MCP_SERVER_URL=http://localhost:8001/mcp adk api_server --port 8000 --allow_origins "*" --reload_agents ai_service
```

The agent reads the root `.env` without replacing values already in the process
environment. Python development uses the same 16K default and agent code.

## Scope and reproducibility

Current tools are `list_products` and `get_product`. Stock tools and the
backoffice application are separate feature work. Shared settings and
`requirements.lock` constrain the AI service's transitive Python dependencies
to the tested versions. When intentionally updating dependencies, regenerate
the lock from a tested Python 3.12 environment using `python -m pip freeze`.
Base-image tags and the upstream Product API source are not fully locked,
so this is not a bit-for-bit reproducible build. Mac/AMD machines still require
their own GPU and end-to-end verification.

Existing database schema/seed instructions remain in `backoffice/README.md`.
This Docker setup does not reset or automatically reseed your database.
