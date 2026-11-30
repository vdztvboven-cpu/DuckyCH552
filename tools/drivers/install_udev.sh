#!/bin/sh
# Install CH55x ISP udev rules (Linux)
set -e
RULES=/etc/udev/rules.d/99-ch55x.rules
echo "Writing $RULES (needs root)..."
sudo tee "$RULES" >/dev/null << 'EOF'
# CH55x bootloader / ISP
SUBSYSTEM=="usb", ATTR{idVendor}=="4348", ATTR{idProduct}=="55e0", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="55e0", MODE="0666"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
echo "Done. Unplug and re-plug the device."
