"""Flexible multi-network, multi-agent, multi-part embodied simulation topology tests in Python."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ncp  # noqa: E402

WORLD_CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{}},"streams":{}}'
)
PART_CONTRACT = ncp.Contract.from_bytes(
    b'{"ncp_contract":1,"application":"part","version":"1","operations":{"sense":{},"act":{}},"streams":{}}'
)


class _Quiet:
    def event(self, event) -> None:
        pass


QUIET = _Quiet()


class _BodyPart:
    def __init__(self, name: str, state: float, *, fail_on_tick: int | None = None) -> None:
        self.name = name
        self.state = state
        self.fail_on_tick = fail_on_tick

    def validate(self, request: ncp.Request) -> None:
        if request.op == "act" and not isinstance(request.body.get("torque"), (int, float)):
            raise ncp.Declined("torque must be numeric")

    def execute(self, request: ncp.Request):
        if self.fail_on_tick is not None and request.body.get("tick") == self.fail_on_tick:
            raise RuntimeError(f"{self.name} failed at tick {self.fail_on_tick}")
        if request.op == "sense":
            import struct

            tick = float(request.body.get("tick", 0))
            arr = ncp.Array("f64", [2], struct.pack("<2d", self.state, tick))
            return {"part": self.name, "readings": arr}
        self.state += float(request.body["torque"])
        return {"part": self.name, "state": self.state}


class FlexibleTopologyTests(unittest.TestCase):
    """Verify 1-to-many, many-to-1, and many-to-many-with-parts embodied simulation meshes."""

    def test_many_networks_to_many_multi_part_agents_over_heterogeneous_channels(self) -> None:
        import struct

        with tempfile.TemporaryDirectory() as tmp:
            # Agent 1: vision + arm (MemoryChannel + TappedChannel)
            # Agent 2: tactile (MemoryChannel) + locomotion (Unix socket!)
            part_threads: list[threading.Thread] = []
            c_vis, o_vis = ncp.channel_pair(capacity=8)
            c_arm, o_arm = ncp.channel_pair(capacity=8)
            c_tac, o_tac = ncp.channel_pair(capacity=8)

            for name, init_state, och in [
                ("agent1.vision", 1.0, o_vis),
                ("agent1.arm", 0.0, o_arm),
                ("agent2.tactile", 2.0, o_tac),
            ]:
                owner = ncp.Owner(PART_CONTRACT, _BodyPart(name, init_state), observer=QUIET)
                t = threading.Thread(target=ncp.serve_channel, args=(owner, och), daemon=True)
                t.start()
                part_threads.append(t)

            sock_path = os.path.join(tmp, "loco.sock")
            loco_srv = ncp.UnixServer(
                lambda: ncp.Owner(PART_CONTRACT, _BodyPart("agent2.locomotion", 10.0), observer=QUIET),
                sock_path,
                observer=QUIET,
            ).start()
            c_loco = ncp.connect_unix(sock_path)

            arm_tap_path = os.path.join(tmp, "agent1_arm.ncp")
            arm_tap = ncp.Tap(arm_tap_path)
            part_clients = [
                ncp.Client(c_vis, PART_CONTRACT),
                ncp.Client(ncp.TappedChannel(c_arm, arm_tap), PART_CONTRACT),
                ncp.Client(c_tac, PART_CONTRACT),
                ncp.Client(c_loco, PART_CONTRACT),
            ]
            for cl in part_clients:
                cl.open()

            def world_step(round_num: int, inputs: list[tuple[str, dict]]) -> dict[str, dict]:
                total_torque = sum(float(body["torque"]) for _, body in inputs)
                sense_res = ncp.call_all(part_clients, "sense", [{"tick": round_num}] * 4)
                sensory_sum = sum(struct.unpack("<2d", r.body["readings"].data)[0] for r in sense_res)
                act_res = ncp.call_all(
                    part_clients,
                    "act",
                    [
                        {"tick": round_num, "torque": total_torque * 0.1},
                        {"tick": round_num, "torque": total_torque},
                        {"tick": round_num, "torque": total_torque * 0.2},
                        {"tick": round_num, "torque": total_torque * 0.5},
                    ],
                )
                arm_state = act_res[1].body["state"]
                loco_state = act_res[3].body["state"]
                return {
                    net: {
                        "round": round_num,
                        "arm_state": arm_state,
                        "loco_state": loco_state,
                        "feedback": ncp.Array("f64", [3], struct.pack("<3d", sensory_sum, arm_state, loco_state)),
                    }
                    for net, _ in inputs
                }

            world = ncp.Rounds(
                WORLD_CONTRACT,
                "step",
                ["net_cortex", "net_cerebellum", "net_reflex"],
                world_step,
                deadline=2.0,
            )

            net_tap_path = os.path.join(tmp, "net_cortex.ncp")
            net_tap = ncp.Tap(net_tap_path)
            records_by_net: dict[str, list[ncp.RoundRecord]] = {}
            errors: list[BaseException] = []

            def run_net(net_name: str, torque: float) -> None:
                c_ch, o_ch = ncp.channel_pair(capacity=8)
                srv_t = threading.Thread(target=ncp.serve_channel, args=(world.owner(), o_ch), daemon=True)
                srv_t.start()
                ch = ncp.TappedChannel(c_ch, net_tap) if net_name == "net_cortex" else c_ch
                try:
                    with ncp.Client(
                        ch, WORLD_CONTRACT, features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}
                    ) as cl:
                        recs = []
                        for rnum in range(1, 5):
                            res = cl.call(
                                "step",
                                {"ncp.round": {"agent": net_name, "round": rnum}, "torque": torque},
                            )
                            rec = ncp.RoundRecord.of(res, net_name, expected_round=rnum)
                            self.assertEqual(rec.agents, ("net_cortex", "net_cerebellum", "net_reflex"))
                            _, arm_s, loco_s = struct.unpack("<3d", res.body["feedback"].data)
                            self.assertAlmostEqual(arm_s, 4.0 * rnum)
                            self.assertAlmostEqual(loco_s, 10.0 + 2.0 * rnum)
                            recs.append(rec)
                        records_by_net[net_name] = recs
                except BaseException as exc:  # noqa: BLE001
                    errors.append(exc)
                finally:
                    srv_t.join(timeout=5)

            net_threads = [
                threading.Thread(target=run_net, args=(n, tq))
                for n, tq in [("net_reflex", 0.5), ("net_cortex", 2.0), ("net_cerebellum", 1.5)]
            ]
            for t in net_threads:
                t.start()
            for t in net_threads:
                t.join(timeout=10)
            self.assertEqual(errors, [])
            self.assertEqual(records_by_net["net_cortex"], records_by_net["net_cerebellum"])
            self.assertEqual(records_by_net["net_cerebellum"], records_by_net["net_reflex"])
            self.assertEqual(world.closed, 4)

            for cl in part_clients:
                cl.close()
            for t in part_threads:
                t.join(timeout=5)
            loco_srv.stop()
            arm_tap.close()
            net_tap.close()

            for path in (arm_tap_path, net_tap_path):
                rep = ncp.verify_transcript(path)
                self.assertTrue(rep.ok, rep.problems)
                self.assertEqual(len(rep.sessions), 1)
                self.assertTrue(next(iter(rep.sessions.values())).complete)

    def test_multi_part_fault_isolation_keeps_healthy_parts_running(self) -> None:
        c_ok, o_ok = ncp.channel_pair(capacity=8)
        c_bad, o_bad = ncp.channel_pair(capacity=8)
        t_ok = threading.Thread(
            target=ncp.serve_channel,
            args=(ncp.Owner(PART_CONTRACT, _BodyPart("arm_left", 0.0), observer=QUIET), o_ok),
            daemon=True,
        )
        t_bad = threading.Thread(
            target=ncp.serve_channel,
            args=(ncp.Owner(PART_CONTRACT, _BodyPart("arm_right", 0.0, fail_on_tick=2), observer=QUIET), o_bad),
            daemon=True,
        )
        t_ok.start()
        t_bad.start()
        cl_ok = ncp.Client(c_ok, PART_CONTRACT)
        cl_bad = ncp.Client(c_bad, PART_CONTRACT)
        cl_ok.open()
        cl_bad.open()
        r1 = ncp.call_all([cl_ok, cl_bad], "act", [{"tick": 1, "torque": 1.0}, {"tick": 1, "torque": 1.0}])
        self.assertEqual(r1[0].body["state"], 1.0)
        self.assertEqual(r1[1].body["state"], 1.0)
        r2 = ncp.call_all([cl_ok, cl_bad], "act", [{"tick": 2, "torque": 1.0}, {"tick": 2, "torque": 1.0}])
        self.assertEqual(r2[0].body["state"], 2.0)
        self.assertIsInstance(r2[1], ncp.Ended)
        self.assertEqual(r2[1].code, "owner_failure")
        self.assertEqual(r2[1].executed, ncp.Executed.UNKNOWN)
        # Healthy part keeps stepping cleanly!
        r3 = cl_ok.call("act", {"tick": 3, "torque": 1.0})
        self.assertEqual(r3.body["state"], 3.0)
        cl_ok.close()
        c_bad.close()
        t_ok.join(timeout=5)
        t_bad.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
