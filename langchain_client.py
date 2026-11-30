import asyncio
from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_react_agent

load_dotenv()  # Load environment variables from .env file

llm = ChatGoogleGenerativeAI(model="gpt-4o", temperature=0)

async def main():
    # Create a MultiServerMCPClient instance
    mcp_client = MultiServerMCPClient()

    # Add the Math and Weather servers to the client
    mcp_client.add_server("Math", "http://localhost:8000")
    mcp_client.add_server("Weather", "http://localhost:8001")

    # Create a React agent with the LLM and the MCP client
    agent = create_react_agent(llm, mcp_client)

    # Example usage of the agent
    user_input = "What is 5 plus 3?"
    response = await agent.arun(user_input)
    print(f"Agent response: {response}")

if __name__ == "__main__":
    asyncio.run(main())