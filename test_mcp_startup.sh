#!/bin/bash
# Test script to verify MCP server starts exactly as Claude Code would start it

echo "Testing MCP server startup..."
echo "Command: /opt/anaconda3/envs/stock_agent/bin/python -m src.mcp_server"
echo "Working Directory: /Users/antariksa/Project/stock_ai_agent"
echo ""

cd /Users/antariksa/Project/stock_ai_agent

# Start the server in background
timeout 3s /opt/anaconda3/envs/stock_agent/bin/python -m src.mcp_server > /tmp/mcp_startup_test.log 2>&1 &
PID=$!

sleep 1

if ps -p $PID > /dev/null; then
    echo "✓ MCP server started successfully (PID: $PID)"
    kill $PID 2>/dev/null
    echo "✓ Server stopped cleanly"
    echo ""
    echo "Startup log:"
    cat /tmp/mcp_startup_test.log
    exit 0
else
    echo "✗ MCP server failed to start"
    echo ""
    echo "Error log:"
    cat /tmp/mcp_startup_test.log
    exit 1
fi
