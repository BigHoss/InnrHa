# innrha add-on

Runs the innr WiFi bulb bridge inside Home Assistant. Bulbs are controlled
directly over the LAN; the innr cloud is used only to log in and read the
device secrets. Lights appear through MQTT discovery.

## Requirements

- The Mosquitto broker add-on, with the MQTT integration set up.
- Bulbs on the same LAN as Home Assistant (the add-on uses host networking).

## Configuration

| Option | Description |
|---|---|
| `innr_username` | innr account e-mail |
| `innr_password` | innr account password |
| `region` | `eu` or `us` |

MQTT host and credentials are taken from the Mosquitto add-on automatically.

## Notes

- The first start logs in to the innr cloud once and keeps the session in
  `/data`, so restarts do not send "new device logged in" e-mails.
- Bulb IPs are found by LAN discovery. Give the bulbs DHCP reservations on your
  router so the addresses stay stable.
