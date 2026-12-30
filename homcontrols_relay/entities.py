"""Home Assistant boundary. Only exposed, supported individual entities leave Core."""
import asyncio
import hashlib
import os

import aiohttp
import extended

ASSISTANTS={"google":"cloud.google_assistant","alexa":"cloud.alexa"}
ENTITY=extended.ENTITY
COLOR_MODES={"brightness","color_temp","hs","rgb","rgbw","rgbww","xy","white"}


def inventory(exposed,states,assistant,expanded=False,unit="°C",actions=(),provider=None):
    rows={}
    for item in states:
        entity=item["entity_id"]
        if not ENTITY.fullmatch(entity) or exposed.get(entity,{}).get(assistant) is not True:
            continue
        attrs=item["attributes"]
        kind=entity.split(".")[0]
        # Groups can indirectly control unexposed members.
        if attrs.get("entity_id") and not (expanded and kind=="scene" and entity in actions):
            continue
        name=str(attrs.get("friendly_name") or entity.split(".")[1].replace("_"," "))[:120]
        row=dict(name=name,kind=kind,online=item["state"] in ("on","off"),on=item["state"]=="on")
        try:
            if kind=="light" and COLOR_MODES.intersection(attrs.get("supported_color_modes") or []):
                row["brightness"]=round(extended.number(attrs.get("brightness") or 0,0,255)*100/255)
            if expanded:
                if not extended.augment(item,row,unit,actions):
                    continue
            elif kind not in ("light","switch","fan"):
                continue
        except (KeyError,ValueError,TypeError,IndexError,OverflowError):
            continue
        if expanded:
            if ((row["kind"]=="metric" and provider=="alexa") or
                (row["kind"]=="percent" and provider=="google")):
                continue
            if kind=="remote" and entity in actions:
                for label,button in extended.KEYS.items():
                    key=hashlib.sha256((entity+"#"+label).encode()).hexdigest()[:32]
                    rows[key]=(entity,dict(kind="scene",name=name[:100]+" "+label,online=row["online"],_button=button,_suffix=label))
            for label,white in extended.white_rows(row):
                key=hashlib.sha256((entity+"#"+label).encode()).hexdigest()[:32]
                white["_suffix"]=label
                rows[key]=(entity,white)
        key=hashlib.sha256(entity.encode()).hexdigest()[:32]
        rows[key]=(entity,row)
    return rows


def public(row):
    return {k:v for k,v in row.items() if not k.startswith("_")}


async def alexa_names(rpc,rows):
    """Only look up eligible parents. Registry data stays local except the chosen name."""
    parents=list(dict.fromkeys(entity for entity,_ in rows.values()))
    if not parents:
        return
    try:
        async with asyncio.timeout(0.8):
            entries=await rpc("config/entity_registry/get_entries",entity_ids=parents)
    except (RuntimeError,TimeoutError):
        # Older Core releases may lack this optional registry command.
        return
    if not isinstance(entries,dict):
        return
    for entity,row in rows.values():
        entry=entries.get(entity)
        aliases=entry.get("aliases") if isinstance(entry,dict) else None
        # A leading null is an explicit choice to use Home Assistant's own name.
        if not isinstance(aliases,list) or not aliases or not isinstance(aliases[0],str):
            continue
        name=aliases[0].strip()[:120]
        if name:
            row["name"]=name[:100]+" "+row["_suffix"] if "_suffix" in row else name


# One confirmation window shared across the entire command batch. A service
# acknowledgement can precede the integration's state update by several reads.
RECHECK_DELAYS = (0, .08, .16, .32, .55, .85)


async def process(rpc,assistant,ops,expanded=False,actions=(),provider=None):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 3.8
    unit=None
    if expanded:
        unit=(await rpc("get_config")).get("unit_system",{}).get("temperature")
    async def snapshot():
        exposed=(await rpc("homeassistant/expose_entity/list"))["exposed_entities"]
        return inventory(exposed,await rpc("get_states"),assistant,expanded,unit,actions,provider)
    current=await snapshot()
    if not ops:
        if provider=="alexa":
            await alexa_names(rpc,current)
        return {key:public(row) for key,(_,row) in current.items()}
    result={}
    targets={}
    blocked=set()
    for op in ops:
        key=op["id"]
        action=op["action"]
        if key in blocked:
            continue
        if key not in current:
            result[key]={"error":"deviceNotFound"}
            continue
        entity,row=current[key]
        if action=="query" or not row["online"]:
            result[key]=public(row)
            continue
        try:
            domain=entity.split(".")[0]
            name,data,expect=extended.command(domain,row,action,op.get("value"))
        except (ValueError,TypeError,KeyError,OverflowError):
            targets.pop(key,None)
            blocked.add(key)
            result[key]={"error":"functionNotSupported"}
            continue
        # Never accept a service, target, area or raw action data from the cloud.
        await rpc("call_service",domain=domain,service=name,target={"entity_id":entity},service_data=data)
        targets.setdefault(key,{}).update(expect)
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
            if extended.matches(row,targets[key]):
                result[key]=public(row)
            else:
                result[key]={"error":"transientError" if row["online"] else "deviceOffline"}
        if all("error" not in result[key] for key in targets):
            break
    return result


async def dispatch(provider,ops,mode,expanded=False,actions=()):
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
            return await process(rpc,assistant,ops,expanded,actions,provider)
