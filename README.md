# printer-keepalive

Keeps a network printer active so that it does not drop off Wi-Fi in standby. Written for a Canon TS5300, which can
stay offline after standby until its power is cut and has no setting to turn standby off.

`keepalive.py` asks the printer for its status over IPP (port 631) every `INTERVAL_SECONDS`. The request is read-only:
it never prints, feeds paper or uses ink. It needs Python 3 and no packages.

## What it reports

- The log records when the printer goes offline (3 unanswered requests in a row), when it comes back, how long it was
  away, and whether it came back with or without a power cycle. Once an hour it logs the answered and missed requests.
- The container is unhealthy while the printer has not answered for 2 minutes.

It cannot revive a printer that is already off the network. That still takes a power cycle.

## Deploy

Komodo runs `compose.yaml` as the stack `printer-keepalive` on CT 200. The stack is declared in
`HicirTech/homelab-stacks`, `komodo/stacks.toml`, and takes the printer's address from the Komodo variable
`PRINTER_HOST`. After a change to the variable press Deploy. After a change to `keepalive.py` press Deploy, then
Restart.

## Test

```sh
python -m unittest
```
