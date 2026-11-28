# innrha — innr WiFi bulbs for Home Assistant, without innr's cloud

Local-first bridge for **innr WiFi-only bulbs** (e.g. WRF 764-2 WiFi Filament
Vintage Edison). After a one-time cloud bootstrap the bulbs are driven
**directly over the LAN** — the cloud is not used for control.

## Why this exists

innr WiFi bulbs are neither Zigbee nor Matter nor Tuya. They run on
**Leedarson's Arnoo/AiDot platform**, where innr is a white-label tenant
(`appId 1260140618008576002`, app `com.innr.lcng`). Two transports exist:

| Path | Endpoint | Used for |
|---|---|---|
| Cloud REST | `https://prod-eu-api.arnoo.com/v17` | login, device list (carries the per-device secrets) |
| Cloud MQTT | `wss://eu-mqtt.arnoo.com:8443/mqtt` | remote control fallback |
| **LAN UDP** | broadcast `:6666` | device discovery (`devDiscoveryReq`) |
| **LAN TCP** | `<ip>:10000` | **control + state** (AES-ECB framed JSON) |

The local TCP protocol is the same one the AiDot/Linkind/Consciot bulbs use
(`python-aidot`, MIT). innr's own web app bundle contains the same
`devDiscoveryReq` / `setDevAttrReq` vocabulary, so innr WiFi bulbs speak it.

## Protocol cheat sheet

**TCP frame** (big-endian): `magic 0x1EED (2B) | msgType (2B) | bodyLen (4B) | body`
Body = AES-ECB/PKCS7 of a JSON envelope, key = first 16 bytes of the device's
`aesKey` from the cloud.

```
login    -> {"service":"device","method":"loginReq","seq":<9 chars>,"srcAddr":userId,"deviceId":id,"payload":{"userId","password","timestamp"}}
           <- {"ack":{"code":200},"payload":{"ascNumber":N}}
command  -> {"method":"setDevAttrReq","service":"device","seq":<9 chars>,"deviceId":id,"password":pw,"payload":{"userId","password","ascNumber":N,
             "attr":{"OnOff":0|1,"Dimming":0-100,"RGBW":int32,"CCT":kelvin}}}
state    <- {"method":"getDevAttrResp"|"setDevAttrNotif","payload":{"attr":{...}}}

- `payload.ascNumber` must be present; its value is not checked.
- `seq` must be 9 characters; longer values corrupt the reply.
- The bulb closes sockets idle for about 30 s. Send a `getDevAttrReq` every
  ~10 s while connected (`KEEPALIVE_INTERVAL`).
- The bulb sometimes drops a fresh login during rapid reconnects. `connect()`
  retries; the daemon keeps one long-lived session per bulb.
```

**Discovery**: AES-encrypt the request with the static key `T54uednca587`
(padded to 32 bytes) and send it **unicast** to each host in the local /24.
Broadcast gets no reply from these bulbs. The reply carries `devId`, `ip`,
`conMode` and `lanMode`. The cloud's `ipAddress` is the router, not the bulb.

```
{"protocolVer":"2.0.0","service":"device","method":"devDiscoveryReq",
 "srcAddr":"0.<userId>","payload":{"extends":{},"localCtrFlag":1,"timestamp":"..."}}
```

**Cloud login**: `POST /v17/users/loginWithEmailPassword`, password = MD5 hex,
headers `appId: 1260140618008576002`, `terminal: app`,
`X-Requested-With: com.innr.lcng`, UA ending in `Leedarson`.

## Install

```bash
pip install -e .
cp config.example.yaml ~/.config/innrha/config.yaml   # fill in innr creds
```

## Use

```bash
innrha dump-devices        # G1: cloud bootstrap, prints deviceId/IP/aesKey
innrha discover            # G2: find bulbs on the LAN via UDP:6666
innrha control <deviceId> on
innrha control <deviceId> brightness 40
innrha daemon              # G4: MQTT bridge for Home Assistant
```

## Home Assistant

The daemon publishes MQTT discovery configs, so the lights appear
automatically:

- state: `innr/<deviceId>/state` → `{"state":"on","brightness":60}`
- command: `innr/<deviceId>/set` → `ON` / `OFF` / `brightness 40` / JSON
- availability: `innr/<deviceId>/availability`
- discovery: `homeassistant/light/innr_<deviceId>/config`

Requires the MQTT integration in HA pointing at the same broker.

## Tests

```bash
python -m pytest tests/ -q
```

The device client is tested against an in-process fake bulb (real sockets, real
AES), so the wire format is covered without hardware.

## Licence / provenance

- Local protocol: `Aidot-Development-Team/python-AiDot` (MIT) — reimplemented
  here in `innrha/device.py` / `innrha/crypto.py`.
- innr cloud contract: derived from public protocol observation and the
  GPL-licensed `smarthomesven/homey-innr-bridge` (used as **reference only** —
  no code copied).
