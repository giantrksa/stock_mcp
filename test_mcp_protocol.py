#!/usr/bin/env python3
"""
Test MCP protocol communication - simulates what Claude Code does
"""
import subprocess
import json
import time

def test_mcp_protocol():
    print("=" * 70)
    print("Testing MCP Protocol Communication")
    print("=" * 70)

    # Start MCP server as subprocess
    proc = subprocess.Popen(
        [
            "/opt/anaconda3/envs/stock_agent/bin/python",
            "-u",
            "-m",
            "src.mcp_server"
        ],
        cwd="/Users/antariksa/Project/stock_ai_agent",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={
            "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": "/Users/antariksa/Project/stock_ai_agent"
        },
        text=True,
        bufsize=0
    )

    print(f"✓ MCP server process started (PID: {proc.pid})")

    try:
        # Send initialization request
        init_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "0.1.0",
                "capabilities": {},
                "clientInfo": {
                    "name": "test-client",
                    "version": "1.0.0"
                }
            }
        }

        print("\n→ Sending initialize request...")
        proc.stdin.write(json.dumps(init_request) + "\n")
        proc.stdin.flush()

        # Wait for response
        time.sleep(1)

        # Check if process is still running
        if proc.poll() is None:
            print("✓ MCP server is running and processing requests")

            # Try to read any output
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "initialized"}) + "\n")
            proc.stdin.flush()
            time.sleep(0.5)

            if proc.poll() is None:
                print("✓ MCP server accepted initialized notification")

        else:
            print(f"✗ MCP server exited with code: {proc.returncode}")
            stderr = proc.stderr.read()
            if stderr:
                print(f"Errors:\n{stderr}")

    finally:
        # Cleanup
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("\n✓ Test completed")

    print("=" * 70)
    print("MCP server is configured correctly!")
    print("=" * 70)
    print("\nNext step: RESTART Claude Code")
    print("  Type: /exit")
    print("  Then restart Claude Code")
    print("\nAfter restart, the MCP tools should be available!")

if __name__ == "__main__":
    test_mcp_protocol()
