#!/bin/bash

USER="root"
HOST="45.151.152.215"
REMOTE_DIR="/home/trader/trading-bot"

echo "script..."
scp $USER@$HOST:$REMOTE_DIR/backtester.py .

echo "Download complete."
