#!/bin/bash
# Install clapboard as a system command

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="/usr/local/bin/clapboard"

echo "🎬 Installing clapboard..."

# Make executable
chmod +x "$SCRIPT_DIR/clapboard.py"

# Create wrapper
cat > "$TARGET" << EOF
#!/bin/bash
python3 "$SCRIPT_DIR/clapboard.py" "\$@"
EOF

chmod +x "$TARGET"

# Ensure rich is installed
python3 -c "import rich" 2>/dev/null || pip3 install rich --break-system-packages -q

echo "✅ Installed! Run: clapboard"
echo "   clapboard --watch     # live mode"
echo "   clapboard --missing   # missing content"
echo "   clapboard --search X  # search library"
echo "   clapboard --json      # JSON output"
