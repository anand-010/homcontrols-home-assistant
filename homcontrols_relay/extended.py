"""Local capability detection and fixed service mappings for opt-in voice features."""
import colorsys
import math
import re

ENTITY = re.compile(r"(light|switch|fan|input_boolean|climate|cover|sensor|binary_sensor|"
                    r"humidifier|media_player|vacuum|remote|scene|script|button|input_button|"
                    r"water_heater|input_select|select|number|input_number|automation)\.[a-z0-9_]+")
ACTIONS = {"scene":"turn_on","script":"turn_on","button":"press","input_button":"press"}
KEYS={"Home":"HOME","Back":"BACK","Up":"DPAD_UP","Down":"DPAD_DOWN","Left":"DPAD_LEFT",
      "Right":"DPAD_RIGHT","OK":"DPAD_CENTER","Play Pause":"MEDIA_PLAY_PAUSE"}
MEDIA={"Play":(16384,"media_play"),"Pause":(1,"media_pause"),"Stop":(4096,"media_stop"),
       "Next":(32,"media_next_track"),"Previous":(16,"media_previous_track")}
SHADES = {"blind","curtain","shade","shutter","awning"}
MODES = {"heat","cool","auto","off","dry","fan_only"}
MODE_FIELDS={
    "media_player":("sound_mode_list","sound_mode","select_sound_mode","Sound mode"),
    "input_select":("options","option","select_option","Option"),
    "select":("options","option","select_option","Option"),
    "fan":("preset_modes","preset_mode","set_preset_mode","Preset"),
    "light":("effect_list","effect","turn_on","Effect"),
    "climate":("fan_modes","fan_mode","set_fan_mode","Fan mode"),
    "humidifier":("available_modes","mode","set_mode","Mode"),
}
METRICS={"aqi":("AirQuality","AQI",("AQI",None,"")),
         "carbon_dioxide":("CarbonDioxideLevel","PARTS_PER_MILLION",("ppm",)),
         "carbon_monoxide":("CarbonMonoxideLevel","PARTS_PER_MILLION",("ppm",)),
         "pm25":("PM2.5","MICROGRAMS_PER_CUBIC_METER",("µg/m³","μg/m³")),
         "pm10":("PM10","MICROGRAMS_PER_CUBIC_METER",("µg/m³","μg/m³")),
         "volatile_organic_compounds":("VolatileOrganicCompounds","PARTS_PER_MILLION",("ppm",))}
COLOR = {"hs","rgb","rgbw","rgbww","xy"}


def number(x,lo,hi):
    if type(x) not in (int,float) or not lo<=x<=hi or not math.isfinite(x):
        raise ValueError
    return x


def unit_c(x,unit):
    x=number(x,-300,1000)
    return round((x-32)*5/9 if unit in ("°F","F") else x,2)


def hsv(attrs):
    hs=attrs.get("hs_color")
    if hs:
        return [round(number(hs[0],0,360),2),round(number(hs[1],0,100)/100,4)]
    rgb=attrs.get("rgb_color") or attrs.get("rgbw_color") or attrs.get("rgbww_color")
    if rgb:
        h,s,_=colorsys.rgb_to_hsv(*(number(x,0,255)/255 for x in rgb[:3]))
        return [round(h*360,2),round(s,4)]
    return None


def augment(item,row,unit,actions):
    domain=item["entity_id"].split(".")[0]
    a=item["attributes"]
    state=item["state"]
    feature=a.get("supported_features") or 0
    device=a.get("device_class")
    available=state not in ("unknown","unavailable",None)
    if domain in MODE_FIELDS:
        options,field,_,label=MODE_FIELDS[domain]
        choices=[x for x in (a.get(options) or []) if isinstance(x,str) and x.isprintable() and 0<len(x)<=48]
        if 1<=len(choices)<=40:
            row.update(choices=list(dict.fromkeys(choices)),choiceLabel=label)
            selected=state if field=="option" else a.get(field)
            if selected in choices:
                row["choice"]=selected
    if domain=="light":
        modes=set(a.get("supported_color_modes") or [])
        if COLOR & modes:
            row["colorCap"]=True
            if color:=hsv(a):
                row["hs"]=color
        if "color_temp" in modes and a.get("min_color_temp_kelvin") and a.get("max_color_temp_kelvin"):
            row["kelvinRange"]=[a["min_color_temp_kelvin"],a["max_color_temp_kelvin"]]
            if a.get("color_temp_kelvin") and a.get("color_mode")=="color_temp":
                row["kelvin"]=a["color_temp_kelvin"]
        # Local-only raw channels are stripped at the dispatch boundary.
        for mode,n in (("rgbw",4),("rgbww",5)):
            if mode in modes:
                channels=a.get(mode+"_color")
                if channels is not None and len(channels)==n:
                    channels=[round(number(x,0,255)) for x in channels]
                else:
                    channels=None
                row["_mode"]=mode
                row["_channels"]=channels
                if channels and any(channels[:3]):
                    row["hs"]=hsv({"rgb_color":channels[:3]})
                break
    elif domain=="fan":
        if feature & 1 and a.get("percentage") is not None:
            row["speed"]=round(number(a["percentage"],0,100))
            row["_step"]=a.get("percentage_step") or 1
    elif domain=="switch":
        pass
    elif domain in ("select","input_select"):
        if "choices" not in row or item["entity_id"] not in actions:
            return False
        row.pop("on")
        row.update(kind="selector",online=available)
    elif domain in ("input_number","number"):
        if item["entity_id"] not in actions or a.get("min")!=0 or a.get("max")!=100 or a.get("unit_of_measurement")!="%":
            return False
        row.pop("on")
        row.update(kind="percent",online=available,percent=round(number(float(state),0,100)) if available else 0)
    elif domain=="automation" and item["entity_id"] in actions:
        row.update(kind="switch")
    elif domain in ("input_boolean","remote"):
        row["kind"]="switch"
    elif domain in ACTIONS:
        if item["entity_id"] not in actions or a.get("device_class") in ("restart","update","identify"):
            return False
        row.pop("on")
        row.update(kind="scene",online=state!="unavailable")
    elif domain=="cover" and device in SHADES and feature & 3 == 3:
        row.pop("on")
        continuous=bool(feature & 4 and a.get("current_position") is not None)
        pos=round(number(a["current_position"],0,100)) if continuous else (0 if state=="closed" else 100)
        row.update(kind="blind",online=available,position=pos,continuous=continuous,_motion=state)
    elif domain=="climate":
        supported=[m for m in a.get("hvac_modes",[]) if m in MODES]
        if not supported or not feature & 1 or unit not in ("°C","°F","F","C"):
            return False
        row.pop("on")
        row.update(online=available and state in supported,mode=state if state in supported else None,
                   modes=supported,bounds=[unit_c(a["min_temp"],unit),unit_c(a["max_temp"],unit)],
                   _unit=unit,_step=a.get("target_temp_step") or 0.5)
        if feature & 384 == 384 and "off" in supported:
            row["on"]=state!="off"
        if a.get("temperature") is not None:
            row["target"]=unit_c(a["temperature"],unit)
        if a.get("current_temperature") is not None:
            row["ambient"]=unit_c(a["current_temperature"],unit)
    elif domain=="humidifier" and a.get("humidity") is not None:
        row.update(humidity=round(number(a["humidity"],0,100)),
                   limits=[a.get("min_humidity",0),a.get("max_humidity",100)])
        if a.get("current_humidity") is not None:
            row["moisture"]=round(number(a["current_humidity"],0,100))
    elif domain=="media_player":
        row.update(kind={"tv":"tv","receiver":"receiver"}.get(device,"speaker"),online=available,on=state not in ("off","standby"))
        playback=[key for key,(flag,_) in MEDIA.items() if feature & flag]
        if playback:
            row["playback"]=playback
        sources=[x for x in (a.get("source_list") or []) if isinstance(x,str) and 0<len(x)<=80 and x.isprintable()]
        if feature & 2048 and sources:
            row["inputs"]=list(dict.fromkeys(sources))[:50]
            if a.get("source") in row["inputs"]:
                row["input"]=a["source"]
        if feature & 128 == 0 or feature & 256 == 0:
            row.pop("on")
        if feature & 4 and a.get("volume_level") is not None:
            row["volume"]=round(number(a["volume_level"],0,1)*100)
            if feature & 8 and type(a.get("is_volume_muted")) is bool:
                row["muted"]=a["is_volume_muted"]
        if not any(k in row for k in ("on","volume","inputs","playback")):
            return False
    elif domain=="vacuum" and feature & 8192 and feature & 8:
        row.update(online=available and state!="error",on=state=="cleaning")
    elif domain=="binary_sensor" and device in ("motion","occupancy","presence","door","window","opening","garage_door"):
        row.update(kind="motion" if device in ("motion","occupancy","presence") else "contact",
                   detected=row.pop("on"))
    elif domain=="sensor" and device in METRICS:
        name,metricUnit,valid=METRICS[device]
        if a.get("unit_of_measurement") not in valid:
            return False
        row.pop("on")
        row.update(kind="metric",online=available,metric=name,metricUnit=metricUnit)
        if available:
            row["reading"]=number(float(state),0,1000000)
    elif (domain=="sensor" and device in ("temperature","humidity")) or domain=="water_heater":
        row.pop("on")
        row.update(kind="temperature" if domain=="water_heater" else device,online=available)
        if available:
            if row["kind"]=="temperature":
                raw=a["current_temperature"] if domain=="water_heater" else float(state)
                source=unit if domain=="water_heater" else a.get("unit_of_measurement")
                if source not in ("°C","°F","C","F"):
                    return False
                row["ambient"]=unit_c(raw,source)
            else:
                row["moisture"]=round(number(float(state),0,100))
    else:
        return False
    return True


def white_rows(row):
    mode=row.get("_mode")
    if not mode:
        return
    raw=row["_channels"]
    for idx,label in enumerate(["White"] if mode=="rgbw" else ["Cold White","Warm White"],3):
        power=row["on"]
        value=raw[idx] if power and raw else 0
        yield label,dict(kind="light",name=row["name"][:100]+" "+label,
            online=row["online"] and (not power or raw is not None),on=value>0,
            brightness=round(value*100/255),_index=idx,_channels=raw if power else None,
            _mode=mode,_parent=power)


def command(domain,row,action,value):
    """Return a fixed service, arguments and required observed state."""
    if action=="choice" and domain in MODE_FIELDS and value in row.get("choices",[]):
        _,field,service,_=MODE_FIELDS[domain]
        return service,{field:value},{"choice":value}
    if action=="percent" and row["kind"]=="percent":
        val,relative=value
        val=number(val,-100 if relative else 0,100)
        if relative:
            val=max(0,min(100,row["percent"]+val))
        return "set_value",{"value":val},{"percent":round(val)}
    if action=="activate" and "_button" in row and domain=="remote":
        return "send_command",{"command":[row["_button"]]},{}
    if action=="transport" and domain=="media_player" and value in row.get("playback",[]):
        return MEDIA[value][1],{},{}
    if action=="source" and domain=="media_player" and value in row.get("inputs",[]):
        return "select_source",{"source":value},{"input":value}
    if action=="run" and domain=="vacuum":
        action="power"
    if row["kind"]=="scene" and action=="activate" and domain in ACTIONS:
        return ACTIONS[domain],{},{}
    if action=="power" and type(value) is bool and "on" in row:
        if domain=="vacuum":
            return ("start" if value else "stop"),{},{"on":value}
        if "_index" not in row:
            return ("turn_on" if value else "turn_off"),{},{"on":value}
        action,value="brightness",100 if value else 0
    if action in ("brightness","adjust") and "brightness" in row:
        level=number(value,-100 if action=="adjust" else 0,100)
        if action=="adjust":
            level=max(0,min(100,row["brightness"]+level))
        level=round(level)
        expect={"on":level>0}
        if level:
            expect["brightness"]=level
        if "_index" in row:
            mode=row["_mode"]
            channels=list(row["_channels"] or [0]*len(mode))
            channels[row["_index"]]=round(level*255/100)
            if any(channels):
                data={mode+"_color":channels}
                if not row["_parent"]:
                    data["brightness"]=255
                return "turn_on",data,expect
        return ("turn_on" if level else "turn_off"),({"brightness_pct":level} if level else {}),expect
    if action=="color" and row.get("colorCap"):
        h,s,b=value
        h=number(h,0,360)
        s=number(s,0,1)
        data={"hs_color":[h,s*100]}
        if "_mode" in row:
            mode=row["_mode"]
            rgb=[round(c*255) for c in colorsys.hsv_to_rgb(h/360,s,1)]
            data={mode+"_color":rgb+[0]*(len(mode)-3)}
        if b is not None:
            pct=round(number(b,0,1)*100)
            if not pct:
                return "turn_off",{},{"on":False}
            data["brightness_pct"]=pct
        return "turn_on",data,{"on":True,"hs":[h,s]}
    if action in ("kelvin","warmer","cooler") and "kelvinRange" in row:
        lo,hi=row["kelvinRange"]
        if action!="kelvin":
            value=max(lo,min(hi,row.get("kelvin",round((lo+hi)/2))+(500 if action=="cooler" else -500)))
        level=round(number(value,lo,hi))
        return "turn_on",{"color_temp_kelvin":level},{"on":True,"kelvin":level}
    if action in ("speed","position","volume","humidity") and action in row:
        val,relative=value
        if type(relative) is not bool:
            raise ValueError
        val=round(number(val,-100 if relative else 0,100))
        if relative:
            val=max(0,min(100,row[action]+val))
        if action=="position":
            if val in (0,100):
                return ("open_cover" if val else "close_cover"),{},{"position":val}
            if not row.get("continuous"):
                raise ValueError
            return "set_cover_position",{"position":val},{"position":val}
        if action=="speed":
            return "set_percentage",{"percentage":val},{"speed":val}
        if action=="volume":
            return "volume_set",{"volume_level":val/100},{"volume":val}
        return "set_humidity",{"humidity":number(val,*row["limits"])},{"humidity":val}
    if action=="mute" and "muted" in row and type(value) is bool:
        return "volume_mute",{"is_volume_muted":value},{"muted":value}
    if domain=="climate":
        if action=="mode" and value in row["modes"]:
            return "set_hvac_mode",{"hvac_mode":value},{"mode":value}
        if action in ("target","delta"):
            goal=number(value,-273,1000)
            if action=="delta":
                goal+=row["target"]
            number(goal,*row["bounds"])
            temp=goal*9/5+32 if row["_unit"] in ("°F","F") else goal
            return "set_temperature",{"temperature":round(temp,2)},{"target":goal}
    raise ValueError


def matches(row,expected):
    if not row["online"]:
        return False
    for key,want in expected.items():
        got=row.get(key)
        if got is None:
            return False
        if key=="position" and ((want==100 and row.get("_motion")=="opening") or
                                (want==0 and row.get("_motion")=="closing")):
            # Report the actual position during travel, never the requested final one.
            continue
        if key=="hs":
            if abs(got[1]-want[1])>.06 or want[1]>.06 and abs((got[0]-want[0]+180)%360-180)>5:
                return False
        elif key in ("brightness","volume","speed","target","kelvin","position"):
            tolerance={"kelvin":60,"target":.5,"speed":row.get("_step",1)/2+.5}.get(key,1)
            if abs(got-want)>tolerance:
                return False
        elif want!=got:
            return False
    return True
