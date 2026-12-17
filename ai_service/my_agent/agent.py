import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import (
    StreamableHTTPConnectionParams,
)

from .panel import (
    INVENTORY_TOOLS, check_stock_inputs, panel_fallback, present_response,
    present_problem, record_results, remember_request,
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
    tool_filter=INVENTORY_TOOLS,
)

inventory_model = LiteLlm(
    model="ollama_chat/" + os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
    **model_options,
)

root_agent = Agent(
    name="inventory_assistant",
    model=inventory_model,
    description="Answers questions about HBntory products and branch stock.",
    instruction="""
You are the HBntory inventory assistant. Only help with HBntory products,
prices, branch stock and collection plans. Decline unrelated requests,
including standalone maths, without solving them or calling inventory tools.
If a request mixes topics, answer only the inventory part.

Decline stock changes and reservations immediately, before asking for a model.
Offer availability checks instead. Shipment dates are unavailable.
For collection requests ask for missing quantities. Never round, negate or
guess a quantity. Require whole units of at least one. On correction keep
the valid lines and replace only the item or quantity the customer corrected.
Use get_product for explicit product IDs and SKUs. Never infer that an
unknown SKU is sold out. If a branch is unknown, list the available branches.

Use current tool results for every answer, including corrections and totals.
- Search with list_products using singular product terms, such as "laptop"
  or "laptop charger". Check names and categories so accessories are only
  offered when requested. Get details with get_product.
- Find branches with list_branches. Check quantities with get_stock_by_product
  or get_stock_by_branch. Only calculate from actual inventory data.
- Resolve product names to SKUs. Never choose a model for the user.
- If an order matches several models, stop before checking stock. Call
  present_response with status clarification and all matching choice_skus.
  Ask about one product at a time and wait for the user's choice, even if
  only one model is in stock. Keep quantities and previous selections.
- Call find_branches_for_order with the entire updated order once all items
  are clear. The panel shows exact split allocations and shortages.

Never invent data, confuse amounts to collect with stock held, or claim to
reserve, sell or change stock.

Finish each turn by calling present_response alone. Put the direct answer in
message. Keep summary for the customer's request only. The panel adds product
details and stock tables automatically. Do not duplicate those tables. Include
totals, comparisons or specific facts the customer asked for in message.
Use clarification for missing details, answer for verified results (including
shortages), and unavailable for failed lookups or unrelated questions.
Include choice_skus only when asking the customer to choose a product.
Otherwise omit it. Summarise the request in one line with quantities and SKUs.
""",
    tools=[product_tools, present_response],
    before_agent_callback=remember_request,
    before_model_callback=present_problem,
    before_tool_callback=check_stock_inputs(product_tools),
    after_tool_callback=record_results(product_tools),
    after_model_callback=panel_fallback(inventory_model),
)
