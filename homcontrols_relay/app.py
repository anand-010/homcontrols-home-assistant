"""Single Home Assistant app with Supervisor ingress and an HTTPS voice handler."""
import asyncio
from contextlib import suppress
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

from aiohttp import web, ClientSession, ClientTimeout

from entities import dispatch, ASSISTANTS, ENTITY, inventory

HA_PORT = web.AppKey("home_assistant_port", int)
EXPOSURE = web.AppKey("exposure", str)
EXPOSURE_INFO = {
    "assist": "Assist · Both linked services use your Assist list, including automatically exposed devices.",
    "provider": "Provider · Alexa and Google Home each use their own exposure list.",
    "disabled": "Disabled · No devices are available for voice control through this app.",
}

EXPANDED=False
ACTIONS=()

ROOT=Path("/data")
KIT=ROOT/"gateway"
BIN=Path("/opt/homcontrols")
PORTAL="https://admin.homcontrols.cloud"
CSRF=secrets.token_urlsafe(32)
PAIR_LOCK=asyncio.Lock()
READY=asyncio.Event()


def dashboard_port(value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError("Home Assistant HTTP port must be an integer from 1 to 65535")
    return value


def prepare_gateway(directory, template, caddy, port=8123):
    """Upgrade in place before starting either process. Safe to repeat after a restart."""
    port=dashboard_port(port)
    path=directory/"home.json"
    kit=json.loads(path.read_bytes())
    slug=kit["tenant"]
    if (not re.fullmatch(r"r-[0-9a-f]{32}",slug) or not kit.get("portal")
            or not kit.get("oracle") or not kit.get("portable")
            or not re.fullmatch("[a-f0-9]{64}",kit["voice_key"])):
        raise ValueError("Unrecognized Home Assistant gateway")
    host=slug+".homcontrols.cloud"
    config=template.read_text().replace("__HOME__",host).replace("__HA_PORT__",str(port))
    kit["local_port"]=port
    kit.update(suffix="homcontrols.cloud", endpoint="https://control.homcontrols.cloud:7443",edge_tls=True)
    # Write the listener before the mode flag. A partial write will be retried
    # before FRP starts, so the old HTTP listener can never serve the new route.
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage=Path(tmp)
        (stage/"Caddyfile").write_text(config)
        (stage/"home.json").write_text(json.dumps(kit))
        subprocess.run([str(caddy),"validate","--config",str(stage/"Caddyfile"),"--adapter","caddyfile"],
                       check=True,env={"HOME":str(directory.parent),"PATH":os.environ["PATH"]})
        for name in ("Caddyfile","home.json"):
            if (stage/name).read_bytes()!=(directory/name).read_bytes():
                (stage/name).replace(directory/name)
    return kit


class Voice:
    def __init__(self,key,mode):
        self.key=bytes.fromhex(key)
        self.mode=mode
        self.seen={}

    def verify(self,body,signature):
        if not hmac.compare_digest(hmac.digest(self.key,body,"sha256").hex(),signature):
            raise web.HTTPForbidden()
        msg=json.loads(body)
        now=time.time()
        if (type(msg["ts"]) is not int or abs(msg["ts"]-now)>30
                or msg["provider"] not in ASSISTANTS or not re.fullmatch("[0-9a-f]{32}",msg["nonce"])
                or not isinstance(msg["ops"],list) or len(msg["ops"])>64):
            raise web.HTTPBadRequest()
        self.seen={k:t for k,t in self.seen.items() if t>=now}
        if msg["nonce"] in self.seen:
            raise web.HTTPConflict()
        self.seen[msg["nonce"]]=now+65
        return msg

    async def handle(self,request):
        try:
            msg=self.verify(await request.read(),request.headers.get("X-Homcontrols-Signature",""))
            async with asyncio.timeout(4.5):
                data=await dispatch(msg["provider"],msg["ops"],self.mode,EXPANDED,ACTIONS)
            return web.json_response(data,headers={"Cache-Control":"no-store"})
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable()


def install(archive,slug):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        stage=Path(tmp)/"gateway"
        stage.mkdir(mode=0o700)
        with tarfile.open(fileobj=io.BytesIO(archive),mode="r:gz") as bundle:
            for name in ("device.pem","device.key","fleet-ca.pem","home.json","Caddyfile"):
                file=bundle.getmember(name)
                if not file.isfile() or file.size>65536:
                    raise ValueError
                (stage/name).write_bytes(bundle.extractfile(file).read())
        kit=json.loads((stage/"home.json").read_bytes())
        if (kit["tenant"]!=slug or kit["endpoint"]!="https://control.homcontrols.cloud:7443"
            or not re.fullmatch("[a-f0-9]{64}",kit["voice_key"]) or not kit["portable"]):
            raise ValueError
        stage.rename(KIT)


async def ingress(request):
    if request.remote!="172.30.32.2":
        raise web.HTTPForbidden()
    port=dashboard_port(request.app.get(HA_PORT,8123))
    error=""
    if request.method=="POST":
        form=await request.post()
        if not secrets.compare_digest(form.get("csrf",""),CSRF):
            raise web.HTTPForbidden()
        async with PAIR_LOCK:
            if KIT.exists():
                raise web.HTTPConflict()
            match=re.fullmatch(r"(r-[a-f0-9]{32})\.([A-Za-z0-9_-]{43})",form.get("code","").strip())
            if match:
                try:
                    async with ClientSession(timeout=ClientTimeout(total=20)) as client:
                        async with client.post(PORTAL+"/app/claim/",allow_redirects=False,
                                data={"relay":match[1],"port":str(port)},
                                headers={"Authorization":"Bearer "+match[2]}) as response:
                            if response.status!=200 or response.content_type!="application/gzip":
                                raise ValueError
                            install(await response.read(),match[1])
                            READY.set()
                except Exception:
                    error="Pairing failed. Check membership and get a fresh app code."
            else:
                error="Paste the complete Home Assistant pairing code."
    if KIT.exists():
        kit=json.loads((KIT/"home.json").read_bytes())
        host=kit["tenant"]+".homcontrols.cloud"
        body=f"""<h2>Gateway paired</h2><p>Open the portal to check the tunnel and voice links.</p>
        <p><a href="https://{host}/" target="_blank" rel="noreferrer">Open remote dashboard ↗</a></p>
"""
    else:
        body=f"""<h2>Connect your home</h2>
        <p>Sign in to Homcontrols, choose Get Home Assistant pairing code and paste it here. This publishes your dashboard through HTTPS. Keep Home Assistant login enabled.</p>
        <form method="post"><input type="hidden" name="csrf" value="{CSRF}">
        <label>One-time code<input type="password" autocomplete="off" required name="code"></label>
        <button>Pair this home</button></form><p role="alert">{error}</p>"""
    body+=f"""<h3>Home Assistant dashboard</h3>
    <p>Local HTTP address · <strong>http://homeassistant:{port}</strong></p>
    <p>To change the internal port, open Homcontrols Relay → Configuration → Home Assistant port.
    Save and restart this app. Your pairing stays in place.</p>
    <h3>Voice sharing</h3><p>{EXPOSURE_INFO[request.app[EXPOSURE]]}</p>
    <p>Expanded devices · {"Enabled" if EXPANDED else "Off"}. Review sharing before enabling additional controls.</p>
    <p>Review devices in Settings → Voice assistants → Expose. To change the list source,
    open the app configuration, save your Exposure choice and restart this app.</p>"""
    return web.Response(content_type="text/html",headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
        "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'"},
        text=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Homcontrols</title><style>body{{font:16px/1.6 system-ui;background:#eef6f4;color:#11343a;margin:6% auto;max-width:32rem;padding:1rem}}
        main{{padding:2rem;background:white;border-radius:1.2rem}} a{{color:#006859}}input,button{{font:inherit;box-sizing:border-box;display:block;width:100%;padding:.7rem;border-radius:.6rem;border:1px solid #aacbc7;margin:1rem 0}}button{{color:white;background:#006859}}</style>
        <main><strong>Homcontrols</strong>{body}<a href="{PORTAL}/home/" target="_blank" rel="noreferrer">Open Homcontrols portal ↗</a></main></html>""")


async def listen(host,port,path,handler,mode=None,ha_port=8123):
    app=web.Application(client_max_size=65536)
    app.router.add_post(path,handler)
    if handler is ingress:
        app[EXPOSURE]=mode
        app[HA_PORT]=dashboard_port(ha_port)
        app.router.add_get(path,handler)
    runner=web.AppRunner(app,access_log=None)
    await runner.setup()
    await web.TCPSite(runner,host,port).start()
    return runner


def refresh_message(kit, providers):
    body=json.dumps(dict(home=kit["tenant"],ts=int(time.time()),nonce=secrets.token_hex(16),
                         providers=sorted(providers)),separators=(",",":")).encode()
    signature=hmac.digest(bytes.fromhex(kit["voice_key"]),b"refresh:"+body,"sha256").hex()
    return body,{"Content-Type":"application/json","X-Homcontrols-Signature":signature}


def shared_changes(changes, exposed, mode):
    if mode=="disabled":
        return []
    return [provider for provider,assistant in ASSISTANTS.items()
            if inventory(exposed,changes,"conversation" if mode=="assist" else assistant,EXPANDED,actions=ACTIONS,provider=provider)]


async def watch_once(client,kit,mode):
    # Only local Core receives the Supervisor token. Coalesce a burst before
    # checking exposure. No names, entity IDs or state values in the wake-up.
    async with client.ws_connect("ws://supervisor/core/websocket",heartbeat=30,
                                 max_msg_size=16*1024*1024) as ws:
        async with asyncio.timeout(15):
            if (await ws.receive_json())["type"]!="auth_required":
                raise RuntimeError
            await ws.send_json({"type":"auth","access_token":os.environ["SUPERVISOR_TOKEN"]})
            if (await ws.receive_json())["type"]!="auth_ok":
                raise RuntimeError
            await ws.send_json(dict(type="subscribe_events",event_type="state_changed",id=1))
            if not (await ws.receive_json()).get("success"):
                raise RuntimeError
        pending={}
        number=1
        while True:
            msg=await ws.receive_json()
            if msg.get("type")!="event":
                continue

            def collect(event):
                data=event["event"]["data"]
                row=data.get("new_state") or data.get("old_state")
                if row and ENTITY.fullmatch(row["entity_id"]) and len(pending)<1024:
                    pending[row["entity_id"]]=row
            collect(msg)
            if not pending:
                continue
            await asyncio.sleep(.55)
            number+=1
            async with asyncio.timeout(8):
                await ws.send_json(dict(type="homeassistant/expose_entity/list",id=number))
                while True:
                    msg=await ws.receive_json()
                    if msg.get("type")=="event":
                        collect(msg)
                    elif msg.get("id")==number:
                        break
            providers=shared_changes(pending.values(),msg["result"]["exposed_entities"],mode)
            pending.clear()
            if providers:
                body,headers=refresh_message(kit,providers)
                async with client.post(PORTAL+"/voice/changed/",data=body,headers=headers,
                                       allow_redirects=False) as response:
                    if response.status!=204:
                        raise RuntimeError


async def watch(kit,mode):
    if mode=="disabled":
        return
    delay=2
    while True:
        started=time.monotonic()
        try:
            async with ClientSession(timeout=ClientTimeout(total=8)) as client:
                await watch_once(client,kit,mode)
        except Exception:
            # The portal also reconciles missed updates. Never interrupt FRP.
            if time.monotonic()-started>120:
                delay=2
            print("Voice refresh unavailable. Retrying.",flush=True)
            await asyncio.sleep(delay)
            delay=min(delay*2,120)


async def start():
    global EXPANDED,ACTIONS
    os.umask(0o077)
    options=json.loads((ROOT/"options.json").read_bytes())
    mode=options["exposure"]
    EXPANDED=options.get("expanded_devices") is True
    ACTIONS=frozenset(options.get("allowed_actions") or [])
    port=dashboard_port(options.get("home_assistant_port",8123))
    if mode not in EXPOSURE_INFO:
        raise ValueError("Invalid exposure option")
    ui=await listen("0.0.0.0",8099,"/",ingress,mode,port)
    if not KIT.exists():
        await READY.wait()
    kit=prepare_gateway(KIT,BIN/"Cloud.Caddyfile",BIN/"caddy",port)
    voice=Voice(kit["voice_key"],mode)
    local=await listen("127.0.0.1",17402,"/_homcontrols/voice",voice.handle)
    env={"HOME":str(ROOT),"PATH":os.environ["PATH"]}
    watcher=asyncio.create_task(watch(kit,mode))
    children=[]
    try:
        # Always use the agent and executables bundled with this image.
        shutil.copyfile(BIN/"home.py",KIT/"home.py")
        for name in ("frpc","caddy"):
            link=KIT/name
            link.unlink(missing_ok=True)
            link.symlink_to(BIN/name)
        for command in [(str(BIN/"caddy"),"run","--config","Caddyfile","--adapter","caddyfile"),
                        (sys.executable,"-I","home.py")]:
            children.append(await asyncio.create_subprocess_exec(*command,cwd=KIT,env=env))
        await asyncio.wait([asyncio.create_task(p.wait()) for p in children],return_when=asyncio.FIRST_COMPLETED)
        raise RuntimeError("A gateway process exited")
    finally:
        watcher.cancel()
        await asyncio.gather(watcher,return_exceptions=True)
        for proc in children:
            if proc.returncode is None:
                with suppress(ProcessLookupError):
                    proc.terminate()
        await asyncio.gather(*(p.wait() for p in children))
        await local.cleanup()
        await ui.cleanup()


async def main():
    task=asyncio.create_task(start())
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM,task.cancel)
    with suppress(asyncio.CancelledError):
        await task


if __name__=="__main__":
    asyncio.run(main())
