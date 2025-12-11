#!/bin/bash

# VPS connection details
USER="root"
HOST="45.151.152.215"
REMOTE_DIR="/home/trader/trading-bot/backtester"

# File list
LIST="filelist.txt"

echo "Uploading files..."

while IFS= read -r file; do
    if [ -f "$file" ]; then
        echo "Uploading $file ..."
        scp "$file" $USER@$HOST:$REMOTE_DIR/
    else
        echo "Skipping $file (not found)"
    fi
done < "$LIST"

echo "Upload complete."
