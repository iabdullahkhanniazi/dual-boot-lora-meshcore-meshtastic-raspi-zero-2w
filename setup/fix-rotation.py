#!/usr/bin/env python3
"""Shows the menu in all 4 orientations and saves the one you pick."""
import subprocess, sys
sys.path.insert(0, "/opt/meshboot")
import mesh_ui as m
subprocess.run(["systemctl", "stop", "mesh-ui", "meshcore-node", "meshtasticd"])
s = m.Screen()
for v in (0xC9, 0x49, 0x89, 0x09):
    s.cmd(0x36, v); s.last = None
    s.show(m.draw_menu("meshtastic", 10))
    if input("Upright AND readable, not mirrored? (y/n): ").strip().lower() == "y":
        m.MADCTL.parent.mkdir(parents=True, exist_ok=True)
        m.MADCTL.write_text(f"{v:02X}\n"); print("Saved"); break
else:
    print("Nothing changed")
s.close()
