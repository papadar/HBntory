from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm

root_agent = Agent(
    model=LiteLlm(model="ollama_chat/qwen3.5:4b"),
    name='root_agent',
    description='A helpful assistant for user questions.',
    instruction='Reply briefly.',
)
