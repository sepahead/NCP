"""Use protocol 11's trial logic with an explicit loopback-only peer configuration."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from candidate import FAULT, exact, load, require

sys.path.insert(0, str(FAULT / "harness"))
import zenoh_fault7
import zenoh


def local(config):
    targets = json.loads(config.get_json("connect/endpoints"))
    require(len(targets) == 1 and targets[0].startswith("tcp/127.0.0.1:"), "nonlocal Zenoh peer")
    # A peer's default listener is a wildcard even if its connect endpoint is local.
    config.insert_json5("listen/endpoints", '["tcp/127.0.0.1:0"]')
    config.insert_json5("scouting/gossip/enabled", "false")
    require(json.loads(config.get_json("listen/endpoints")) == ["tcp/127.0.0.1:0"]
            and all(json.loads(config.get_json(f"scouting/{kind}/enabled")) is False
                    for kind in ("gossip", "multicast")), "unexpected peer settings")
    return config


class Loopback:
    Config = zenoh.Config

    @staticmethod
    def open(config):
        return zenoh.open(local(config))


def check():
    import fault
    import run7

    config = zenoh.Config()
    config.insert_json5("mode", '"peer"')
    config.insert_json5("scouting/multicast/enabled", "false")
    config.insert_json5("connect/endpoints", '["tcp/127.0.0.1:7447"]')
    local(config)
    require(exact(fault.zenoh_order(run7, False)) == exact(load(FAULT / "results-11/schedule.json")["order"]),
            "historical order")
    require(len(fault.zenoh_order(run7, True)) == 18, "smoke order")
    print("Q1 local peer settings and 960 scheduled identities checked without opening a session")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check()
        sys.exit(0)
    # Limit this adapter to the trial module. The SDK and the owner import Zenoh normally.
    zenoh_fault7.zenoh = Loopback
    zenoh_fault7.main()
