import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from mcp.client.stdio import stdio_client
from mcp import ClientSession, StdioServerParameters


load_dotenv()  # Load environment variables from .env file

# timeout/max_retries: fail with a clear error instead of hanging when Gemini is overloaded (503)
llm = ChatGoogleGenerativeAI(
    # gemini-3.8-flash is the newest but was returning 503 (overloaded) on 2026-11-29
    model="gemini-3.5-flash", temperature=0, timeout=60, max_retries=2
)

SERVERS_DIR = Path(__file__).parent / "servers"

# math_server runs over stdio (weather_server uses SSE, so it can't be launched this way)
stdio_server_params = StdioServerParameters(
    command=sys.executable,  # the project's .venv Python, which has `mcp` installed
    args=[str(SERVERS_DIR / "math_server.py")],
)


async def main():
    async with stdio_client(stdio_server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Difference between original tools and mcp tools:
            # original tools are the raw mcp tools,
            # while mcp tools are wrapped in LangChain Tool objects, which can be used by LangChain agents.
            original_tools = await session.list_tools()
            print("Original tools:", [t.name for t in original_tools.tools])

            tools = await load_mcp_tools(session)
            print("Loaded tools:", [t.name for t in tools])

            agent = create_agent(llm, tools)
            result = await agent.ainvoke(
                {"messages": [{"role": "user", "content": "What is (3 + 5) x 12?"}]}
            )
            for msg in result["messages"]:
                if getattr(msg, "tool_calls", None):
                    print("Tool calls:", [(c["name"], c["args"]) for c in msg.tool_calls])
            print("Answer:", result["messages"][-1].text)


if __name__ == "__main__":
    asyncio.run(main())
