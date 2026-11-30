from mcp.server.fastmcp import FastMCP

weather_server = FastMCP("Weather")

@weather_server.tool()
async def get_weather(location: str) -> str:
    """Get the current weather for a given location."""
    # In a real implementation, you would call a weather API here.
    # For demonstration purposes, we'll return a mock response.
    return f"The current weather in {location} is sunny with a temperature of 25°C."

if __name__ == "__main__":
    weather_server.run(transport="sse")