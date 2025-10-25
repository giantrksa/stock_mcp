#!/usr/bin/env python3
"""
Test script to verify MCP server works correctly
"""
import json
import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

async def test_mcp_server():
    """Test the MCP server initialization and tool listing"""
    print("=" * 60)
    print("Testing Indonesian Stock Analysis MCP Server")
    print("=" * 60)

    try:
        # Import the server
        from src.mcp_server import app, list_tools
        print("✓ Successfully imported MCP server")

        # Test tool listing
        tools = await list_tools()
        print(f"\n✓ MCP server has {len(tools)} tools:")
        for tool in tools:
            print(f"  - {tool.name}: {tool.description[:60]}...")

        # Test imports
        print("\n✓ Checking dependencies:")
        import yfinance
        print(f"  - yfinance: {yfinance.__version__}")
        import pandas
        print(f"  - pandas: {pandas.__version__}")
        import mcp
        print(f"  - mcp: installed")
        import ta
        print(f"  - ta: installed")

        print("\n" + "=" * 60)
        print("✓ MCP SERVER IS WORKING CORRECTLY!")
        print("=" * 60)

        return True

    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    result = asyncio.run(test_mcp_server())
    sys.exit(0 if result else 1)
