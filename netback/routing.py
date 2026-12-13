"""Read-only path evidence. Baselines never authorize network writes."""
import json
import os
import socket
import tempfile
from pathlib import Path


def baseline_path():
    from .setup import settings_path
    return settings_path().with_name("route-baseline.json")


def identity(e, policy):
    return dict(profile=e.profile, device=e.device, endpoint=policy["endpoint"],
                port=policy["port"], peers={k:v["profile"] for k,v in e.peers.items()})


def remember():
    from .collector import collect, load_policy
    from .setup import settings_path
    from .rules import classify
    p = load_policy(settings_path())
    e = collect(p["repair_device"], p)
    if (classify(e)[0] != "healthy" or e.drift is not False or
            e.approved_dns != "expected" or not e.path.get("gateway") or
            e.path.get("device") != e.device or len(e.default_gateways or []) != 1):
        raise ValueError("Baseline unchanged. First verify healthy trusted DNS and a preferred IPv4 gateway.")
    record = dict(identity=identity(e,p), route=e.default_gateways[0])
    dest = baseline_path()
    with tempfile.NamedTemporaryFile(mode="w",dir=dest.parent,delete=False) as f:
        try:
            json.dump(record,f)
            f.flush()
            os.replace(f.name,dest)
        finally:
            Path(f.name).unlink(missing_ok=True)
    return f"Saved healthy route for {e.device} via {record['route']}. No network settings changed."


def bound_tcp(device, source, policy):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, device.encode("ascii")+b"\0")
            s.bind((source,0))
            try:
                s.connect((policy["endpoint"],policy["port"]))
                return "reachable"
            except TimeoutError:
                return "timeout"
            except ConnectionRefusedError:
                return "refused"
            except OSError:
                return "connection failed"
    except (OSError, AttributeError, UnicodeError):
        return "unverified"


def inspect_route(e, policy, default, competing, ip, nm):
    own, other = default.get("metric",0), competing.get("metric",0)
    e.drift = e.resolvers != policy["resolvers"]
    info = dict(peer=competing["dev"], peer_metric=other, metric=own,
                baseline=None, endpoint_device=None, bound_tcp="unverified",stable=False)
    e.routing = info
    try:
        saved = json.loads(baseline_path().read_text())
        if saved["identity"] == identity(e,policy):
            gateway, metric = saved["route"].rsplit("@",1)
            if gateway == default.get("gateway"):
                info["baseline"] = int(metric)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        pass
    e.metric_auto = nm("ipv4.route-metric","connection","show","uuid",e.profile) == "-1"
    route, = ip("-4","route","get",policy["endpoint"])
    info["endpoint_device"] = route.get("dev")
    forced, = ip("-4","route","get",policy["endpoint"],"oif",e.device)
    source = forced.get("prefsrc")
    if (forced.get("dev")==e.device and source and
            source in [item.split("/")[0] for item in e.addresses]):
        info["bound_tcp"] = bound_tcp(e.device, source, policy)
    final, = ip("-4","route","get",policy["endpoint"])
    info["stable"] = all(route.get(k)==final.get(k) for k in ("dev","gateway","prefsrc","table"))
