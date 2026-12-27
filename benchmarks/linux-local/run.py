#!/usr/bin/env python3
"""Two isolated Linux endpoints on one Docker engine. No image pulls or builds."""

import argparse
import contextlib
import io
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import (
    HERE,
    IMAGE,
    MODES,
    ROLES,
    WHEELS,
    check,
    check_mode,
    decode,
    digest,
    exact,
    inputs,
    require,
    schedule,
)

ROOT = HERE.parents[1]
LABEL = "ncp.linux-local"
GATEWAY = "com.docker.network.bridge.gateway_mode_ipv4"
CLI = ["docker"]


def docker(*args, timeout=30):
    return subprocess.check_output([*CLI, *args], timeout=timeout)


def inspect(obj, template):
    return docker("inspect", "--format", template, obj).decode().strip()


def save(path, data):
    raw = data if isinstance(data, bytes) else (exact(data) + "\n").encode()
    with path.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    require(path.read_bytes() == raw, "output readback")


def prerequisites(scratch):
    try:
        require(os.getuid() != 0 and shutil.which("openssl"), "need a non-root user and OpenSSL 3")
        require(subprocess.check_output(["openssl", "version"]).startswith(b"OpenSSL 3."), "need OpenSSL 3")
        context = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").decode().strip()
        require(
            context.startswith("unix://") and not os.environ.get("DOCKER_HOST"),
            "need a local Unix Docker context",
        )
        # Use a dedicated CLI config: do not inherit registry credentials or proxy settings.
        isolated = scratch / "docker"
        isolated.mkdir()
        CLI.extend(["--config", str(isolated), "--host", context])
        system, arch, version = (
            docker("version", "--format", "{{.Server.Os}} {{.Server.Arch}} {{.Server.Version}}")
            .decode()
            .split()
        )
        require(
            system == "linux" and arch in WHEELS and int(version.split(".")[0]) >= 28,
            "need local Linux Docker Engine 28+ on arm64 or amd64",
        )
        actual = docker("image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", IMAGE).decode().strip()
        require(actual == f"linux/{arch}", "need pinned native Python image")
        return arch, version
    except (ValueError, OSError, AttributeError, subprocess.SubprocessError) as error:
        print(f"NOT RUN: {error}", file=sys.stderr)
        raise SystemExit(3) from error


def stage(tmp, sdk, wheel, arch, version, pilot):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=sdk, text=True).strip()

    revision, clean = git("rev-parse", "HEAD"), not git("status", "--porcelain")
    require(pilot or (sdk == ROOT and clean), "full run needs the clean committed SDK and harness")
    blob = wheel.read_bytes()
    require(digest(blob) == WHEELS[arch], "wrong wheel")
    base = tmp / "common"
    base.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        archive.extractall(base)
    for name, path in inputs(sdk).items():
        require(not path.is_symlink() and path.is_file(), "missing or linked input: " + name)
        (base / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(path, base / name)
    files = {
        p.relative_to(base).as_posix(): digest(p.read_bytes()) for p in sorted(base.rglob("*")) if p.is_file()
    }
    require("ncp/calls.py" in files and "ncp_zenoh/__init__.py" in files, "missing integrated SDK")
    plan = dict(
        run=secrets.token_hex(8),
        pilot=pilot,
        order=schedule(pilot),
        source=digest(exact(files).encode()),
        revision=revision,
        clean=clean,
        protocol=digest((HERE / "PROTOCOL.md").read_bytes()),
        runner=digest((HERE / "run.py").read_bytes()),
        files=files,
        wheel=WHEELS[arch],
        image=IMAGE,
        arch=arch,
        engine=version,
        kernel=docker("version", "--format", "{{.Server.KernelVersion}}").decode().strip(),
    )
    save(base / "plan.json", plan)
    return plan


def materials(root, base):
    root.mkdir()

    def openssl(*args):
        subprocess.run(
            ["openssl", *args], cwd=root, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )

    key = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-noenc"]
    openssl(
        "req",
        "-new",
        "-x509",
        *key,
        "-days",
        "1",
        "-subj",
        "/CN=ncp-local-ca",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-keyout",
        "ca.key",
        "-out",
        "ca.pem",
    )
    for role in ROLES:
        dest = root / role
        shutil.copytree(base, dest)
        shutil.copyfile(root / "ca.pem", dest / "ca.pem")
        name = f"ncp-{role}"
        (root / "usage").write_text(
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth,clientAuth\n"
            + f"subjectAltName=DNS:{name}\n"
        )
        openssl("req", "-new", *key, "-subj", f"/CN={name}", "-keyout", f"{role}/peer.key", "-out", "peer.csr")
        openssl(
            "x509",
            "-req",
            "-in",
            "peer.csr",
            "-CA",
            "ca.pem",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-days",
            "1",
            "-extfile",
            "usage",
            "-out",
            f"{role}/cert.pem",
        )


def event(out, **fields):
    with (out / "objects.jsonl").open("ab") as f:
        f.write((exact(fields) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())


def capture(out, mode, role, cid, run):
    require(inspect(cid, '{{index .Config.Labels "ncp.linux-local"}}') == run, "refuse foreign container")
    path = out / f"{mode}-{role}.jsonl"
    if inspect(cid, "{{.State.Status}}") == "created":
        save(path.with_suffix(".startup"), dict(error=inspect(cid, "{{.State.Error}}")))
        docker("rm", cid)
        event(out, action="removed-before-start", id=cid)
        return
    if inspect(cid, "{{.State.Running}}") == "true":
        save(path.with_suffix(".partial"), docker("logs", cid))
        docker("stop", "--timeout", "2", cid)
    record = subprocess.run([*CLI, "logs", cid], capture_output=True, timeout=30, check=True)
    save(path, record.stdout)
    save(path.with_suffix(".stderr"), record.stderr)
    code = int(inspect(cid, "{{.State.ExitCode}}"))
    event(out, action="captured", id=cid, exit=code, mode=mode, role=role, sha256=digest(record.stdout))
    docker("rm", cid)
    event(out, action="removed", id=cid)


@contextlib.contextmanager
def network(out, run):
    name = f"ncp-local-{run}"
    net = (
        docker(
            "network",
            "create",
            "--driver",
            "bridge",
            "--internal",
            "--opt",
            f"{GATEWAY}=isolated",
            "--label",
            f"{LABEL}={run}",
            name,
        )
        .decode()
        .strip()
    )
    event(out, action="network", id=net, name=name, run=run)
    try:
        info = decode(docker("network", "inspect", net))[0]
        require(
            info["Internal"] is True and info["Options"][GATEWAY] == "isolated" and not info["Containers"],
            "network isolation",
        )
        yield name
    finally:
        info = decode(docker("network", "inspect", net))[0]
        require(info["Labels"][LABEL] == run and not info["Containers"], "refuse occupied or foreign network")
        docker("network", "rm", net)
        event(out, action="removed", id=net)


def pair(out, root, plan, mode, net):
    run = plan["run"]
    with contextlib.ExitStack() as stack:
        ids = {}
        address = None
        for role in ROLES:
            require(role == "owner" or address is not None, "missing owner address")
            name = f"{net}-{mode}-{role}"
            host = [] if role == "owner" else ["--add-host", f"ncp-owner:{address}"]
            cid = (
                docker(
                    "create",
                    "--pull=never",
                    "--name",
                    name,
                    "--hostname",
                    f"ncp-{role}",
                    "--network",
                    net,
                    "--label",
                    f"{LABEL}={run}",
                    "--user",
                    f"{os.getuid()}:{os.getgid()}",
                    "--cpus=1",
                    "--memory=1g",
                    "--memory-swap=1g",
                    "--pids-limit=96",
                    "--read-only",
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges",
                    "--log-driver=local",
                    "--log-opt=max-size=32m",
                    "--log-opt=max-file=1",
                    "--log-opt=compress=false",
                    "--mount",
                    f"type=bind,src={root / role},dst=/input,readonly",
                    *host,
                    IMAGE,
                    "python",
                    "-OIBS" if mode else "-IBS",
                    "/input/endpoint.py",
                    role,
                    run,
                    str(mode),
                )
                .decode()
                .strip()
            )
            ids[role] = cid
            stack.callback(capture, out, mode, role, cid, run)
            event(out, action="created", id=cid, name=name, role=role, mode=mode, run=run)
            docker("start", cid)
            config = decode(inspect(cid, "{{json .HostConfig}}"))
            networks = decode(inspect(cid, "{{json .NetworkSettings.Networks}}"))
            mounts = decode(inspect(cid, "{{json .Mounts}}"))
            require(
                not config["Privileged"]
                and not config["PortBindings"]
                and config["ReadonlyRootfs"]
                and config["NanoCpus"] == 10**9
                and config["Memory"] == 2**30
                and set(networks) == {net}
                and len(mounts) == 1
                and not mounts[0]["RW"]
                and mounts[0]["Destination"] == "/input",
                "endpoint limits",
            )
            if role == "owner":
                address = networks[net]["IPAddress"]
                require(address, "no isolated IP")
                deadline = time.monotonic() + 20
                while not docker("logs", cid).strip():
                    require(
                        time.monotonic() < deadline and inspect(cid, "{{.State.Running}}") == "true",
                        "owner startup",
                    )
                    time.sleep(0.15)
        for role in ("client", "owner"):
            require(docker("wait", ids[role], timeout=300).strip() == b"0", f"{role} failed")
    check_mode(out, plan, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pilot", "full"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--sdk", type=Path, default=ROOT, help="integrated SDK checkout for pilot only")
    parser.add_argument("--pilot", type=Path, help="required before full run")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    out, pilot = args.out.resolve(), args.mode == "pilot"
    if not args.check:
        if not args.wheel or not args.wheel.is_file():
            print("NOT RUN: supply the pinned native wheel", file=sys.stderr)
            raise SystemExit(3)
        require(not out.is_relative_to(ROOT) and not out.exists(), "use new external output")
        with tempfile.TemporaryDirectory(prefix="ncp-linux-", dir="/tmp") as scratch:
            tmp = Path(scratch).resolve()
            arch, version = prerequisites(tmp)
            plan = stage(tmp, args.sdk.resolve(), args.wheel, arch, version, pilot)
            if not pilot:
                require(args.pilot is not None, "run the pilot first")
                check(args.pilot, True, ROOT)
                before = decode((args.pilot / "plan.json").read_bytes())
                require(
                    before["clean"] is True
                    and all(plan[k] == before[k] for k in ("revision", "source", "runner", "engine", "arch")),
                    "pilot changed",
                )
            out.mkdir()
            save(out / "plan.json", plan)
            with network(out, plan["run"]) as net:
                for mode in MODES:
                    root = tmp / str(mode)
                    materials(root, tmp / "common")
                    pair(out, root, plan, mode, net)
    result = check(out, pilot, args.sdk.resolve())
    if args.check:
        require(exact(decode((out / "summary.json").read_bytes())) == exact(result), "summary")
    else:
        save(out / "summary.json", result)
    print(exact(result))


if __name__ == "__main__":
    main()
