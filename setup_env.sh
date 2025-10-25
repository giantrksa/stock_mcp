#!/bin/bash

# Setup script for Indonesian Stock MCP Server

echo "Indonesian Stock Analysis MCP Server - Environment Setup"
echo "=========================================================="

# Check if conda is available
if command -v conda &> /dev/null; then
    echo "✓ Conda found"
    echo "Creating conda environment 'stock_agent' with Python 3.11..."
    conda create -n stock_agent python=3.11 -y

    echo ""
    echo "Activating environment..."
    source activate stock_agent || conda activate stock_agent

    echo ""
    echo "Installing dependencies..."
    pip install -r requirements.txt

    echo ""
    echo "=========================================================="
    echo "✓ Setup complete!"
    echo ""
    echo "To activate this environment in the future:"
    echo "  conda activate stock_agent"
    echo ""
    echo "To configure MCP server, add this to your Claude Code config:"
    echo "  cwd: $(pwd)"

else
    echo "⚠ Conda not found. Using Python venv instead..."
    echo ""

    # Check Python version
    PYTHON_CMD=$(command -v python3 || command -v python)
    if [ -z "$PYTHON_CMD" ]; then
        echo "❌ Error: Python not found!"
        exit 1
    fi

    PYTHON_VERSION=$($PYTHON_CMD --version 2>&1 | awk '{print $2}')
    echo "✓ Found Python $PYTHON_VERSION"

    echo ""
    echo "Creating virtual environment..."
    $PYTHON_CMD -m venv venv

    echo ""
    echo "Activating virtual environment..."
    source venv/bin/activate

    echo ""
    echo "Upgrading pip..."
    pip install --upgrade pip

    echo ""
    echo "Installing dependencies..."
    pip install -r requirements.txt

    echo ""
    echo "=========================================================="
    echo "✓ Setup complete!"
    echo ""
    echo "To activate this environment in the future:"
    echo "  source venv/bin/activate"
    echo ""
    echo "To configure MCP server, add this to your Claude Code config:"
    echo "  cwd: $(pwd)"
fi

echo ""
echo "Next steps:"
echo "1. Update mcp_config.json with the correct path"
echo "2. Add the MCP config to Claude Code settings"
echo "3. Restart Claude Code"
echo "4. Ask Claude: 'What's the current price of BBCA?'"
echo ""
