import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import (
    StreamableHTTPConnectionParams,
)

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

context_length = int(os.getenv("AGENT_CONTEXT_LENGTH", "16384"))
if context_length <= 0:
    raise ValueError("AGENT_CONTEXT_LENGTH must be positive")

model_options = {
    "api_base": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    "num_ctx": context_length,
}
# Unset optional values retain the model/server defaults.
for variable, parameter, convert in (
    ("AGENT_TEMPERATURE", "temperature", float),
    ("AGENT_MAX_OUTPUT_TOKENS", "max_tokens", int),
    ("AGENT_SEED", "seed", int),
):
    value = os.getenv(variable)
    if value:
        model_options[parameter] = convert(value)
if os.getenv("OLLAMA_KEEP_ALIVE"):
    model_options["keep_alive"] = os.environ["OLLAMA_KEEP_ALIVE"]

product_tools = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp"),
    ),
    tool_filter=["list_products", "get_product"],
)

root_agent = Agent(
    name="inventory_assistant",
    model=LiteLlm(
        model="ollama_chat/" + os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
        **model_options,
    ),
    description="Answers questions about the HBntory product catalog.",
    instruction="""
You are the HBntory inventory assistant.

Use list_products to search for products.
Use get_product to retrieve a specific product's details.
Base product facts on tool results.
Never invent products, prices, SKUs or stock quantities.

If a request matches multiple products, ask which product the user means.
If a tool fails, explain that the information is currently unavailable.

The current tools provide product information only.
For branch availability or stock quantities, explain that stock lookup
is not connected yet.

Keep answers brief and clear.
""",
    tools=[product_tools],
)
