#!/bin/bash

# VPS connection details
USER="root"
HOST="45.151.152.215"
REMOTE_DIR="/home/trader/trading-bot/backtester"

# Local script paths
file="backtester.py"

echo "Uploading script..."
scp "$file" $USER@$HOST:$REMOTE_DIR/

echo "Upload complete."
