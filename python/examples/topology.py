"""Two independent kernels drive two worlds. Counts and identities are local fixtures."""

from hashlib import sha256

from ncp.topology import Contribution, Owner, Port, Receipt, Route, Stamp, Topology

EYE = Port("vision", "retina", 7)
ARM = Port("motor", "flexors")


def response(stamp: Stamp, value: int) -> str:
    return sha256(f"{stamp.run}:{stamp.owner}:{stamp.tick}:{value}".encode()).hexdigest()


def kernel(offset: int) -> Owner:
    def sample(stamp: Stamp, inputs: tuple[Contribution, ...]) -> Receipt:
        count = stamp.tick + offset
        return Receipt(stamp, response(stamp, count), ((EYE, count), (ARM, 2 * count)))

    return Owner(f"k{offset}", sample)


def world(name: str) -> Owner:
    def move(stamp: Stamp, inputs: tuple[Contribution, ...]) -> Receipt:
        # An order-sensitive reducer. Apply all parts in one simulator operation here.
        command = sum((i + 1) * item.count for i, item in enumerate(inputs))
        return Receipt(stamp, response(stamp, command))

    return Owner(name, move)


def simulation(workers: int) -> Topology:
    routes = [
        Route("k1", EYE, "east", "grip"),
        Route("k0", ARM, "west", "wrist"),
        Route("k0", EYE, "east", "grip"),
        Route("k1", ARM, "west", "elbow"),
        Route("k1", EYE, "west", "wrist"),
    ]
    return Topology("lab", 1000, routes, [kernel(0), kernel(1)], [world("east"), world("west")], workers=workers)


if __name__ == "__main__":
    with simulation(2) as graph:
        for tick in range(1, 11):
            report = graph.step(tick)
            if not report.complete:
                raise RuntimeError(report)
            for outcome, command in zip(report.outcomes[2:], (3 * tick + 1, 9 * tick + 7), strict=True):
                if outcome.result != Receipt(outcome.stamp, response(outcome.stamp, command)):
                    raise RuntimeError(outcome)
            print(tick, *(o.result.identity for o in report.outcomes if isinstance(o.result, Receipt)))
