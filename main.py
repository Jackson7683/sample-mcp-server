import asyncio
from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file

async def main():
    print("Hello from sample-mcp-server!")


if __name__ == "__main__":
    asyncio.run(main())
