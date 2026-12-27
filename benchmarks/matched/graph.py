"""Synthetic local callbacks for the topology schedule. No network or wire frames."""

from contextlib import contextmanager

from ncp.topology import Owner, Port, Receipt, Route, Stamp, Topology


@contextmanager
def caller(job):
    n, m, s = job["inputs"], job["outputs"], job["seed"]
    if job["layer"] == "direct":

        def direct(req):
            t = req[0]
            counts = [s + t + i for i in range(n)]
            values = [j + sum((i + 1) * x for i, x in enumerate(counts)) for j in range(m)]
            return [t, *counts, *values]

        yield direct
        return

    run = f"trial-{s}"
    port = Port("vision", "retina", 7)
    routes = [[Route(f"k{i}", port, f"w{j}", "arm") for i in range(n)] for j in range(m)]
    owners = [f"k{i}" for i in range(n)] + [f"w{j}" for j in range(m)]

    def kernel(i):
        def sample(stamp, inputs):
            if inputs:
                raise ValueError("unexpected feedback")
            value = s + stamp.tick + i
            return Receipt(stamp, f"{value:064x}", ((port, value),))

        return Owner(f"k{i}", sample)

    def world(j):
        def move(stamp, inputs):
            value = j
            for i, (item, route) in enumerate(zip(inputs, routes[j], strict=True)):
                count = s + stamp.tick + i
                if (
                    item.route != route
                    or item.count != count
                    or item.identity != f"{count:064x}"
                    or item.source != Stamp(run, stamp.tick, 1000, route.kernel)
                ):
                    raise ValueError("routing mismatch")
                value += (i + 1) * item.count
            return Receipt(stamp, f"{value:064x}")

        return Owner(f"w{j}", move)

    with Topology(
        run,
        1000,
        [edge for row in routes for edge in row],
        [kernel(i) for i in range(n)],
        [world(j) for j in range(m)],
        workers=int(job["layer"]),
    ) as graph:

        def step(req):
            t = req[0]
            report = graph.step(t)
            if not report.complete:
                raise ValueError("incomplete topology tick")
            values = [t]
            for i, (o, name) in enumerate(zip(report.outcomes, owners, strict=True)):
                expected = Stamp(run, t, 1000, name)
                counts = ((port, s + t + i),) if i < n else ()
                if o.stamp != expected or o.result.stamp != expected or o.result.counts != counts:
                    raise ValueError("receipt mismatch")
                values.append(int(o.result.identity, 16))
            return values

        yield step
