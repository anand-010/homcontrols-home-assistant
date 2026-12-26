"""Supervise frpc on the home gateway. Credentials never enter process arguments."""
import json
import base64
import hashlib
import http.client
import logging
import os
import random
import re
import signal
import ssl
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def config(kit, address, certdir=Path("."), rotated=None):
    certificate = rotated or certdir/"device.pem"
    private = rotated or certdir/"device.key"
    q = json.dumps
    lines = [f'serverAddr = {q(address)}', 'serverPort = 7000',
             f'user = {q(kit["tenant"])}', f'metadatas.ticket = {q(kit["ticket"] if kit.get("portal") else kit["token"])}',
             'transport.tcpMux = true', 'transport.tcpMuxKeepaliveInterval = 25',
             'transport.tls.enable = true', 'transport.tls.certFile = '+q(certificate.as_posix()),
             'transport.tls.keyFile = '+q(private.as_posix()),
             'transport.tls.trustedCaFile = '+q((certdir/"fleet-ca.pem").as_posix()),
             f'transport.tls.serverName = {q("peer."+kit["suffix"])}', 'loginFailExit = true']
    if kit.get("portal"):
        lines += ['transport.heartbeatInterval = 20', 'transport.heartbeatTimeout = 60']
    if kit.get("oracle"):
        lines += ['webServer.addr = "127.0.0.1"', 'webServer.port = 17400', 'webServer.user = "home"',
                  'webServer.password = ' + q(monitor_password(kit))]
    for kind, port in (("http", 18080), ("https", 18443)):
        lines.extend(("[[proxies]]", f'name = "{kind}"', f'type = "{kind}"', 'localIP = "127.0.0.1"',
                      f'localPort = {port}', f'customDomains = [{q(kit["tenant"]+"."+kit["suffix"])}]'))
    return "\n".join(lines) + "\n"


def monitor_password(kit):
    return hashlib.sha256(("local-dashboard:" + kit["token"]).encode()).hexdigest()


def connected(kit, port=17400):
    auth = base64.b64encode(("home:" + monitor_password(kit)).encode()).decode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/status", headers={"Authorization":"Basic "+auth})
    try:
        with urllib.request.urlopen(req, timeout=3) as result:
            status = json.load(result)
        return all(any(p.get("status") == "running" for p in status.get(kind) or [])
                   for kind in ("http", "https"))
    except (OSError, ValueError):
        return False


def counters(text, port):
    stats = dict(port=port, requests=0, client_errors=0, server_errors=0, response_bytes=0)
    for line in text.splitlines():
        metric, _, rest = line.partition("{")
        if metric not in ("caddy_http_requests_total", "caddy_http_request_duration_seconds_count",
                          "caddy_http_response_size_bytes_sum"):
            continue
        labels, _, value = rest.partition("} ")
        if 'server="gateway"' not in labels or 'handler="subroute"' not in labels:
            continue
        n = int(float(value))
        if metric == "caddy_http_requests_total":
            stats["requests"] += n
        elif metric == "caddy_http_response_size_bytes_sum":
            stats["response_bytes"] += n
        elif re.search(r'code="4[0-9]{2}"', labels):
            stats["client_errors"] += n
        elif re.search(r'code="5[0-9]{2}"', labels):
            stats["server_errors"] += n
    return stats


def report_usage(kit, ticket, context):
    # Best effort. Never send headers, paths, IPs or raw Prometheus output.
    local = http.client.HTTPConnection("127.0.0.1", 17401, timeout=2)
    try:
        local.request("GET", "/metrics")
        response = local.getresponse()
        data = response.read(2**21)
        if response.status != 200 or len(data) == 2**21 or b"caddy_" not in data:
            return
        stats = counters(data.decode(), kit.get("local_port", 0))
    finally:
        local.close()
    url = urlsplit(kit["endpoint"])
    conn = http.client.HTTPSConnection(url.hostname, url.port, context=context, timeout=4)
    try:
        conn.request("POST", "/usage/"+kit["tenant"], json.dumps(stats),
                     {"Authorization":"Bearer "+ticket, "Content-Type":"application/json"})
        if conn.getresponse().status != 200:
            logging.warning("Gateway stats were not accepted")
    finally:
        conn.close()


def client_tls(combined=None):
    context=ssl.create_default_context(cafile="fleet-ca.pem")
    context.load_cert_chain(combined or "device.pem", combined or "device.key")
    return context


def rotate_request(kit, action, context):
    if kit.get("endpoint")!="https://control.homcontrols.cloud:7443":
        raise ValueError("Unrecognized renewal endpoint")
    conn=http.client.HTTPSConnection("control.homcontrols.cloud",7443,context=context,timeout=12)
    try:
        conn.request("POST","/"+action+"/"+kit["tenant"],b"{}",
                     {"Authorization":"Bearer "+kit["token"],"Content-Type":"application/json"})
        response=conn.getresponse()
        if response.status!=200:
            return response.status,{}
        return 200,json.loads(response.read(4096))
    finally:
        conn.close()


def persist(path, data):
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp=Path(folder)/"staged"
        with tmp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    sync_parent(path)


def sync_parent(path):
    if os.name=="posix":
        fd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def renew_device(kit, active, context):
    # Persist first. Activation is idempotent after network failure or power loss.
    pending=active.with_suffix(".pending")
    if not pending.exists():
        status,reply=rotate_request(kit,"renew",context)
        if status!=200:
            raise OSError("Renewal check refused")
        if reply.get("due") is False:
            return context
        if reply.get("due") is not True or not isinstance(reply.get("bundle"),str):
            raise ValueError("Unrecognized renewal response")
        persist(pending,reply["bundle"].encode("ascii"))
    candidate=client_tls(pending)
    status,reply=rotate_request(kit,"activate",candidate)
    if status==403:
        pending.unlink()
        raise OSError("Staged certificate no longer valid")
    if status!=200 or reply.get("active") is not True:
        raise OSError("Activation unavailable")
    pending.replace(active)
    sync_parent(active)
    logging.info("Renewed gateway certificate")
    return candidate


def retry_window(current, last_online, now):
    # Keep jitter during a worker outage. A home that has never connected,
    # or a prolonged outage, still backs off to the original one-minute cap.
    recent = last_online is not None and 0 <= now - last_online < 120
    return min(16 if recent else 60, current * 2)


def agent():
    os.chdir(ROOT)
    os.umask(0o077)
    kit = json.loads(Path("home.json").read_text())
    if kit.get("portal") and kit.get("edge_tls") and kit.get("suffix") != "homcontrols.cloud":
        raise ValueError("Update the gateway configuration before connecting")
    context = None
    state = ROOT if kit.get("portable") else Path.home()
    rotate = kit.get("portal") and kit.get("edge_tls") and kit.get("oracle")
    active = state/("identity-"+hashlib.sha256(kit["token"].encode()).hexdigest()[:24]+".pem") if rotate else None
    if kit.get("oracle"):
        context = client_tls(active if active and active.exists() else None)
    due=0
    def maintain():
        nonlocal due, context
        if rotate and time.monotonic()>=due:
            try:
                context=renew_device(kit,active,context)
                due=time.monotonic()+random.uniform(18,24)*3600
            except (OSError,ValueError,KeyError,http.client.HTTPException) as exc:
                logging.warning("Device renewal delayed (%s)",type(exc).__name__)
                due=time.monotonic()+random.uniform(90,300)
    child, owner, backoff = None, None, 2
    last_online = None
    def stop(*args):
        raise SystemExit
    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            try:
                maintain()
                request = urllib.request.Request(kit["endpoint"] + "/assign/" + kit["tenant"], method="POST",
                                                 data=b'{"mode":"cloud-v1"}' if kit.get("portal") and kit.get("edge_tls") else None,
                                                 headers={"Authorization": "Bearer " + kit["token"]})
                with urllib.request.urlopen(request, timeout=12, context=context) as result:
                    assignment = json.load(result)
                if owner != assignment or child is None or child.poll() is not None:
                    if child and child.poll() is None:
                        child.terminate()
                        child.wait(10)
                    temp = state / "agent.tmp"
                    config_path = state / "agent.toml"
                    session = dict(kit, ticket=assignment["ticket"]) if kit.get("portal") else kit
                    temp.write_text(config(session, assignment["address"], ROOT, active if active and active.exists() else None))
                    temp.replace(config_path)
                    binary = "frpc.exe" if os.name == "nt" else "frpc"
                    child = subprocess.Popen([str(ROOT / binary), "-c", str(config_path)])
                    owner = assignment
                # OCI checks the local frpc status until the connection needs reassignment.
                try:
                    if kit.get("oracle"):
                        while child.poll() is None:
                            try:
                                child.wait(timeout=12 if kit.get("portal") else random.randint(20, 30))
                            except subprocess.TimeoutExpired:
                                if not connected(kit):
                                    child.terminate()
                                    child.wait(10)
                                    break
                                backoff = 2
                                if kit.get("portal"):
                                    last_online = time.monotonic()
                                    try:
                                        maintain()
                                        report_usage(kit, assignment["ticket"], context)
                                    except (OSError, ValueError, OverflowError, http.client.HTTPException):
                                        logging.warning("Gateway stats unavailable, will retry")
                    else:
                        child.wait(timeout=random.randint(65, 95))
                except subprocess.TimeoutExpired:
                    backoff = 2
                    continue
            except Exception as error:
                logging.warning("Assignment unavailable (%s), retrying", type(error).__name__)
            time.sleep(random.uniform(backoff / 2, backoff))
            backoff = retry_window(backoff, last_online, time.monotonic())
    finally:
        if child and child.poll() is None:
            child.terminate()
            child.wait(10)


if __name__ == "__main__":
    agent()
