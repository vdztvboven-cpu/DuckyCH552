#!/bin/sh
# Install CH55x ISP udev rules (Linux)
set -e
RULES=/etc/udev/rules.d/99-ch55x.rules
echo "Writing $RULES (needs root)..."
sudo tee "$RULES" >/dev/null << 'EOF'
# CH55x bootloader / ISP
SUBSYSTEM=="usb", ATTRS{idVendor}=="4348", ATTRS{idProduct}=="55e0", MODE="0666"
SUBSYSTEM=="usb", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55e0", MODE="0666"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger --attr-match=idVendor=4348 || sudo udevadm trigger
sudo udevadm trigger --attr-match=idVendor=1a86 || true
echo "Done. Unplug and re-plug the device."
