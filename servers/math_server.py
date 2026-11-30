from mcp.server.fastmcp import FastMCP

math_server = FastMCP("Math")

@math_server.tool()
def add(a: float, b: float) -> float:
    """Add two numbers."""
    return a + b

@math_server.tool()
def multiply(a: float, b: float) -> float:
    """Multiply two numbers."""
    return a * b

if __name__ == "__main__":
    math_server.run(transport="stdio")