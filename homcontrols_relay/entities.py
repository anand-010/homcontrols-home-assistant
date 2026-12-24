"""Home Assistant boundary. Only exposed, supported individual entities leave Core."""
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


async def process(rpc,assistant,ops):
    async def snapshot():
        exposed=(await rpc("homeassistant/expose_entity/list"))["exposed_entities"]
        return inventory(exposed,await rpc("get_states"),assistant)
    current=await snapshot()
    if not ops:
        return {key:row for key,(_,row) in current.items()}
    result={}
    changed=set()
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
        changed.add(key)
    if changed:
        latest=await snapshot()
        for key in changed:
            result[key]=latest[key][1] if key in latest else {"error":"deviceNotFound"}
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
