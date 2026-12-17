"""Project only the positions from the already pinned 1.0 Atlas observation."""
import hashlib
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def project(raw, evidence):
    digest = hashlib.sha256(raw).hexdigest()
    if digest != evidence["sha256"]:
        raise ValueError("The Atlas export does not match data/atlas-1.0.json")
    tree = json.loads(raw)
    constants = tree["constants"]
    positions = {}
    for skill, record in evidence["nodes"].items():
        node = tree["nodes"][skill]
        if node["id"] != record["id"]:
            raise ValueError(f"Different Atlas node at {skill}")
        group = tree["groups"][str(node["group"])]
        orbit = node["orbit"]
        radius = constants["orbitRadii"][orbit]
        # All orbits in this Atlas use evenly spaced slots, clockwise from north.
        angle = math.tau * node["orbitIndex"] / constants["skillsPerOrbit"][orbit]
        positions[skill] = [round(group["x"] + radius * math.sin(angle)),
                            round(group["y"] - radius * math.cos(angle))]
    return {"source": evidence["source"], "sha256": digest, "positions": positions}


if __name__ == "__main__":
    atlas = json.loads((ROOT / "data/atlas-1.0.json").read_bytes())["atlas"]
    output = project((ROOT / ".cache/atlas-skill-tree-1.0.json").read_bytes(), atlas)
    (ROOT / "data/atlas-layout-1.0.json").write_text(
        json.dumps(output, sort_keys=True, separators=(",", ":")) + "\n", "utf8", newline="\n")
