#!/bin/bash
# =============================================================================
# DMX Health Monitoring Setup Script (venv version)
# =============================================================================
# Run on Raspberry Pi to install and enable health monitoring
#
# Usage:
#   chmod +x setup_health_monitoring.sh
#   sudo ./setup_health_monitoring.sh
# =============================================================================

set -e

echo "=========================================="
echo "DMX Health Monitoring Setup"
echo "=========================================="

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "Please run as root (sudo)"
    exit 1
fi

DMX_DIR="/home/pi/dmx"
SYSTEMD_DIR="/etc/systemd/system"

# Ensure log directories exist
echo "Creating log directories..."
mkdir -p "$DMX_DIR/logs/health"
chown -R pi:pi "$DMX_DIR/logs"

# Setup Virtual Environment
echo "Setting up virtual environment..."

# Check if python3-venv is installed (sometimes missing on minimal images)
if ! dpkg -s python3-venv >/dev/null 2>&1; then
    echo "Installing python3-venv..."
    apt-get update
    apt-get install -y python3-venv
fi

# Create venv with system-site-packages (REQUIRED for OLA bindings)
if [ ! -d "$DMX_DIR/venv" ]; then
    echo "Creating venv with --system-site-packages..."
    sudo -u pi python3 -m venv --system-site-packages "$DMX_DIR/venv"
fi

# Install dependencies
echo "Installing Python dependencies..."
sudo -u pi "$DMX_DIR/venv/bin/pip" install -r "$DMX_DIR/requirements.txt"

# Copy systemd files
echo "Installing systemd units..."
cp "$DMX_DIR/systemd/dmx-health.service" "$SYSTEMD_DIR/"
cp "$DMX_DIR/systemd/dmx-health.timer" "$SYSTEMD_DIR/"

# Reload systemd
echo "Reloading systemd..."
systemctl daemon-reload

# Enable and start timer
echo "Enabling health check timer..."
systemctl enable dmx-health.timer
systemctl start dmx-health.timer

# Show status
echo ""
echo "=========================================="
echo "Setup Complete!"
echo "=========================================="
echo ""
echo "Virtual Environment located at: $DMX_DIR/venv"
echo "Timer status:"
systemctl status dmx-health.timer --no-pager || true
echo ""
echo "To run health check manually:"
echo "  $DMX_DIR/venv/bin/python3 $DMX_DIR/health_check.py"
echo ""
echo "To run loopback test:"
echo "  $DMX_DIR/venv/bin/python3 $DMX_DIR/loopback_test.py"
echo ""
