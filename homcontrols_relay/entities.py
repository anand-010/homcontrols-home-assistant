"""Home Assistant boundary. Only exposed, supported individual entities leave Core."""
import asyncio
import hashlib
import os
import re

import aiohttp

ASSISTANTS={"google":"cloud.google_assistant","alexa":"cloud.alexa"}
ENTITY=re.compile(r"(light|fan|switch)\.[a-z0-9_]+")
COLOR_MODES={"brightness","color_temp","hs","rgb","rgbw","rgbww","xy","white"}


def inventory(exposed,states,assistant):
    rows={}
    for item in states:
        entity=item["entity_id"]
        if not ENTITY.fullmatch(entity) or exposed.get(entity,{}).get(assistant) is not True:
            continue
        attrs=item["attributes"]
        kind=entity.split(".")[0]
        # Groups can indirectly control unexposed members.
        if attrs.get("entity_id"):
            continue
        name=str(attrs.get("friendly_name") or entity.split(".")[1].replace("_"," "))[:120]
        row=dict(name=name,kind=kind,online=item["state"] in ("on","off"),on=item["state"]=="on")
        if kind=="light" and COLOR_MODES.intersection(attrs.get("supported_color_modes") or []):
            row["brightness"]=round((attrs.get("brightness") or 0)*100/255)
        key=hashlib.sha256(entity.encode()).hexdigest()[:32]
        rows[key]=(entity,row)
    return rows


def service(entity,row,action,value):
    domain=entity.split(".")[0]
    if action=="power" and type(value) is bool:
        return domain,"turn_on" if value else "turn_off",{}
    if "brightness" in row and type(value) is int:
        if action=="adjust" and -100<=value<=100:
            value=min(100,max(0,row["brightness"]+value))
        elif action!="brightness" or not 0<=value<=100:
            raise ValueError
        return domain,"turn_on" if value else "turn_off",{"brightness_pct":value} if value else {}
    raise ValueError


# One confirmation window shared across the entire command batch. A service
# acknowledgement can precede the integration's state update by several reads.
RECHECK_DELAYS = (0, .08, .16, .32, .55, .85)


def confirmed(row, target):
    power, level = target
    if not row["online"] or row["on"] != power:
        return False
    # Allow integer conversion between Home Assistant's 0..255 and percentages.
    return level is None or ("brightness" in row and abs(row["brightness"]-level) <= 1)


async def process(rpc,assistant,ops):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 3.8
    async def snapshot():
        exposed=(await rpc("homeassistant/expose_entity/list"))["exposed_entities"]
        return inventory(exposed,await rpc("get_states"),assistant)
    current=await snapshot()
    if not ops:
        return {key:row for key,(_,row) in current.items()}
    result={}
    targets={}
    for op in ops:
        key=op["id"]
        action=op["action"]
        if key not in current:
            result[key]={"error":"deviceNotFound"}
            continue
        entity,row=current[key]
        if action=="query" or not row["online"]:
            result[key]=row
            continue
        try:
            domain,name,data=service(entity,row,action,op.get("value"))
        except ValueError:
            result[key]={"error":"functionNotSupported"}
            continue
        # Never accept a service, target, area or raw action data from the cloud.
        await rpc("call_service",domain=domain,service=name,target={"entity_id":entity},service_data=data)
        targets[key]=(name=="turn_on",data.get("brightness_pct"))
    if not targets:
        return result
    for key in targets:
        result[key]={"error":"transientError"}
    # Only repeat reads. Recheck exposure and use the last requested target for
    # each device. Never echo the desired state as if it had been observed.
    for delay in RECHECK_DELAYS:
        if loop.time()+delay >= deadline:
            break
        try:
            async with asyncio.timeout_at(deadline):
                if delay:
                    await asyncio.sleep(delay)
                latest=await snapshot()
        except TimeoutError:
            break
        for key in list(targets):
            if key not in latest:
                result[key]={"error":"deviceNotFound"}
                del targets[key]
                continue
            row=latest[key][1]
            if confirmed(row,targets[key]):
                result[key]=row
            else:
                result[key]={"error":"transientError" if row["online"] else "deviceOffline"}
        if all("error" not in result[key] for key in targets):
            break
    return result


async def dispatch(provider,ops,mode):
    if mode=="disabled":
        return {}
    assistant="conversation" if mode=="assist" else ASSISTANTS[provider]
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("ws://supervisor/core/websocket",max_msg_size=16*1024*1024) as ws:
            if (await ws.receive_json())["type"]!="auth_required":
                raise RuntimeError("Unexpected Supervisor response")
            await ws.send_json({"type":"auth","access_token":os.environ["SUPERVISOR_TOKEN"]})
            if (await ws.receive_json())["type"]!="auth_ok":
                raise RuntimeError("Home Assistant authentication failed")
            number=0
            async def rpc(kind,**data):
                nonlocal number
                number+=1
                await ws.send_json(dict(type=kind,id=number,**data))
                reply=await ws.receive_json()
                if reply.get("id")!=number or not reply.get("success"):
                    raise RuntimeError("Home Assistant refused the operation")
                return reply["result"]
            return await process(rpc,assistant,ops)
