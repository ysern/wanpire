"""wanpire's command line: apply, show, renew and clear a link on an adapter.

    wanpire adapters
    wanpire up                       (the mode in /etc/wanpire/wanpire.json)
    wanpire down
    wanpire serve                    (the REST API, the web page and the MCP, on the control address)
    wanpire account set admin        (the box's account; the password on stdin; over SSH on the box)
    wanpire account reset            (remove it: the next visit to the web page makes it again)
    wanpire account show
    wanpire factory-reset [--yes]    (back to the install state: the roles as installed, no account)
    wanpire mcp --url http://<pi-address>:8080   (the MCP over stdio on a host;
                                                  WANPIRE_USER, WANPIRE_PASSWORD)
    wanpire reset                    (clear every configured outbound adapter; the service's start)
    wanpire endpoints
    wanpire preview london:consumer-fibre los-angeles:mobile-4g
    wanpire apply --adapter eth1 london:consumer-fibre los-angeles:mobile-4g
    wanpire apply --adapter eth1 --down delay_ms=150,jitter_ms=5 --up delay_ms=150,loss_pct=1
    wanpire apply --adapter eth1 --file link.json --lifetime 600
    wanpire show  --adapter eth1
    wanpire renew --adapter eth1 --lifetime 120
    wanpire clear --adapter eth1
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import fields

from . import catalogue
from .account import DEFAULT_PATH as ACCOUNT_PATH
from .account import Account, InvalidAccount
from .adapters import list_adapters, read_link
from .config import DEFAULT_PATH, InvalidConfig, load_config
from .engine import DEFAULT_LIFETIME_S, CommandFailed, Engine, RefusedAdapter, run
from .factory import FACTORY_PATH, NoFactoryCopy
from .model import Direction, InvalidLink, Link
from .presets import InvalidPreset

_TEXT = {"distribution"}


def make_engine(netns: str | None = None, control=()) -> Engine:
    return Engine(netns=netns, control_adapters=control)


def control_address(adapter: str) -> str:
    """The control adapter's first IPv4 address."""
    for link in json.loads(run(["ip", "-j", "-4", "addr", "show", "dev", adapter]) or "[]"):
        for addr in link.get("addr_info", []):
            if addr.get("family") == "inet":
                return addr["local"]
    raise ValueError(f"the control adapter {adapter} has no IPv4 address to listen on")


def _load_for_the_line(path: str) -> tuple:
    """The configuration and the line adapters the box lacks now. A line adapter may be
    unplugged (a USB stick), so the file is loaded without the adapter check first; when none
    is missing it is loaded with it, so the Wi-Fi rules apply. A missing control adapter is
    refused as ever: the box would have nothing to listen on."""
    adapters = {x.name: x for x in list_adapters()}
    cfg = load_config(path, None)
    if cfg.control not in adapters:
        raise InvalidConfig(f"control adapter {cfg.control} does not exist; this box has: "
                            f"{', '.join(sorted(adapters))}")
    missing = cfg.missing(adapters)
    if not missing:
        cfg = load_config(path, adapters)
    return cfg, missing


def _up(a) -> int:
    """Set the configured mode up. With a line adapter not plugged in, the line waits: said
    on stderr, exit 0, so the service goes on to serve and brings the line up on its tick."""
    cfg, missing = _load_for_the_line(a.config)
    if missing:
        print(f"wanpire: the line waits for {cfg.missing_named(missing)}: not plugged in",
              file=sys.stderr)
        return 0
    make_modes().up(cfg)
    return 0


def _serve(a) -> int:
    import logging

    import uvicorn

    from .api import create_app
    from .broker import Broker
    if a.netns:  # a test bed: the adapters live in the namespace, the line is read only
        cfg, missing = load_config(a.config, None), ()
    else:
        cfg, missing = _load_for_the_line(a.config)
    from .roles import Roles
    # the roles may change while the server runs (PUT /api/v1/roles), so nothing below keeps
    # its own copy of the outbound adapter; in a test bed (--netns) they are read only.
    # `wanpire up` ran before this with the same check: the line is up unless something is
    # missing, and then the server's tick brings it up once the adapter is plugged in
    roles = Roles(cfg, list_adapters, modes=None if a.netns else make_modes(),
                  path=None if a.netns else a.config, missing=missing,
                  read_link=None if a.netns else read_link)
    # the line's own lines (up at last, or why not) in the service's log, beside uvicorn's
    ours = logging.getLogger("wanpire")
    if not ours.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("wanpire: %(message)s"))
        ours.addHandler(handler)
        ours.setLevel(logging.INFO)
        ours.propagate = False
    engine = make_engine(netns=a.netns, control=[cfg.control])
    broker = Broker(on_clear=lambda: engine.clear(roles.config.outbound[0]))
    account = Account(a.account_file)
    from . import factory
    app = create_app(engine=engine, broker=broker, config=cfg, account=account,
                     list_adapters=list_adapters, roles=roles,
                     reset=lambda: factory.reset(a.config, a.account_file))
    host = a.host or control_address(cfg.control)
    if not account.exists():
        print(f"wanpire: no account yet: open the web page, http://{host}:{a.port}/, to make "
              f"one, or run `sudo wanpire account set <user>` on the box", file=sys.stderr)
    uvicorn.run(app, host=host, port=a.port, workers=1)
    return 0


def _read_password(confirm: bool) -> str:
    """The password from standard input: asked twice at a terminal, else its first line."""
    if sys.stdin.isatty():
        import getpass
        first = getpass.getpass("Password: ")
        if confirm and getpass.getpass("Again: ") != first:
            raise InvalidAccount("the two passwords differ")
        return first
    # a BOM is what PowerShell puts before text piped into ssh; never part of a password
    return sys.stdin.readline().rstrip("\r\n").lstrip("﻿")


def _account(a) -> int:
    account = Account(a.file)
    if a.action == "set":
        account.set(a.user, _read_password(confirm=True))
        print(f"the account is {a.user}; a running server takes it at its next call")
    elif a.action == "reset":
        account.reset()
        print("no account: the next visit to the box's web page makes one")
    else:
        print(account.user or "no account: the next visit to the box's web page makes one")
    return 0


def _system(argv: list[str]) -> int:
    """A command run for its exit code (systemctl); the tests fake it."""
    import subprocess
    return subprocess.run(argv).returncode


def _factory_reset(a) -> int:
    """Back to the install state: the configuration from the factory copy, no account; then
    the unit restarted when one runs, else the line taken down and set up again here."""
    from . import factory
    if not a.yes:
        print("Reset the box to its install state? The account, the roles and Wi-Fi networks "
              "set since the install, any link and lease are lost. [yes/N] ", end="",
              file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() != "yes":
            print("wanpire: not reset; nothing changed", file=sys.stderr)
            return 1
    try:
        old = load_config(a.config, None)
    except InvalidConfig:
        old = None  # no configuration to take down
    cfg = factory.reset(a.config, a.account_file, a.factory)
    print(f"the configuration is the install's again: {cfg.mode} mode, control {cfg.control}, "
          f"inbound {cfg.inbound}, outbound {cfg.outbound[0]}; the account is removed, the "
          "next visit to the web page makes it")
    if _system(["systemctl", "is-active", "--quiet", "wanpire.service"]) == 0:
        if _system(["systemctl", "restart", "wanpire.service"]) != 0:
            raise ValueError("wanpire.service did not restart (see systemctl status "
                             "wanpire.service); the configuration and the account are reset")
        print("wanpire.service restarted: the line is set up again with the restored roles")
        return 0
    modes = make_modes()
    if old is not None:
        modes.down(old)
    cfg, missing = _load_for_the_line(a.config)
    if missing:
        print(f"the line waits for {cfg.missing_named(missing)}: not plugged in")
    else:
        modes.up(cfg)
        print("the line is set up again with the restored roles")
    return 0


def _reset(a) -> int:
    """Clear every configured outbound adapter, whatever is on it (at boot, and on stop)."""
    cfg = load_config(a.config, None)  # not checked against the adapters: they may be missing
    engine = make_engine(netns=a.netns, control=[cfg.control])
    for adapter in cfg.outbound:
        engine.clear(adapter)
    return 0


def _mcp(a) -> int:
    """The MCP over stdio on a host, calling the box's REST API at ``--url``."""
    import os
    password = ""
    if a.password_file:
        try:
            with open(os.path.expanduser(a.password_file), encoding="utf-8") as f:
                password = f.readline().rstrip("\r\n")
        except OSError:
            password = ""
    password = password or os.environ.get("WANPIRE_PASSWORD", "")
    user = os.environ.get("WANPIRE_USER", "").strip()
    if not user or not password:
        raise ValueError("the box's account is needed: its user name in WANPIRE_USER and its "
                         "password in WANPIRE_PASSWORD, or in a file named by --password-file")
    from .mcp_server import make_mcp, rest_client
    make_mcp(rest_client(a.url, user, password)).run("stdio")
    return 0


def make_modes():
    from .modes import Modes
    return Modes()


def _settings(text: str) -> dict:
    known = {f.name for f in fields(Direction)}
    out = {}
    for pair in filter(None, text.split(",")):
        key, _, value = pair.partition("=")
        key = key.strip()
        if key not in known:
            raise InvalidLink(f"unknown setting {key!r}; known: {', '.join(sorted(known))}")
        out[key] = value.strip() if key in _TEXT else float(value)
    return out


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wanpire", description="Make a line behave like a long link.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("endpoints", help="list the shipped endpoints and their channels")
    ad = sub.add_parser("adapters", help="list the network adapters and their roles")
    ad.add_argument("--config", default=DEFAULT_PATH)
    ad.add_argument("--json", action="store_true", help="print JSON")
    sv = sub.add_parser("serve", help="serve the REST API on the control adapter's address")
    sv.add_argument("--config", default=DEFAULT_PATH)
    sv.add_argument("--account-file", default=ACCOUNT_PATH)
    ac = sub.add_parser("account", help="the box's account: set it, reset it, or show its user")
    ac.add_argument("action", choices=("set", "reset", "show"))
    ac.add_argument("user", nargs="?", help="for set: the user name")
    ac.add_argument("--file", default=ACCOUNT_PATH)
    fr = sub.add_parser("factory-reset",
                        help="back to the install state: the roles as installed, no account")
    fr.add_argument("--yes", action="store_true", help="do not ask first")
    fr.add_argument("--config", default=DEFAULT_PATH)
    fr.add_argument("--account-file", default=ACCOUNT_PATH)
    fr.add_argument("--factory", default=FACTORY_PATH, help="the install's copy to restore")
    sv.add_argument("--host", help="listen here instead of the control adapter's address")
    sv.add_argument("--port", type=int, default=8080)
    sv.add_argument("--netns", help="the namespace the outbound adapter lives in (test beds)")
    rs = sub.add_parser("reset", help="clear every configured outbound adapter")
    rs.add_argument("--config", default=DEFAULT_PATH)
    rs.add_argument("--netns", help="the namespace the outbound adapter lives in (test beds)")
    mc = sub.add_parser("mcp", help="run the MCP over stdio here, calling the box's REST API")
    mc.add_argument("--url", required=True, help="the box, e.g. http://<pi-address>:8080")
    mc.add_argument("--password-file",
                    help="a file holding the account's password (else WANPIRE_PASSWORD); "
                         "the user name is in WANPIRE_USER")
    for name, text in (("up", "set up the configured mode (bridge or router)"),
                       ("down", "tear down whatever either mode set up")):
        m = sub.add_parser(name, help=text)
        m.add_argument("--config", default=DEFAULT_PATH)
    pv = sub.add_parser("preview", help="work out the link between two ends; changes nothing")
    pv.add_argument("near", help="the device under test's end: <endpoint>[:<channel>]")
    pv.add_argument("far", help="the other end: <endpoint>[:<channel>]")
    pv.add_argument("--json", action="store_true", help="print JSON")
    for name in ("apply", "show", "renew", "clear"):
        s = sub.add_parser(name)
        s.add_argument("--adapter", required=True, help="the outbound adapter")
        s.add_argument("--netns", help="the network namespace the adapter lives in")
        s.add_argument("--control", action="append", default=[],
                       help="an adapter that must never be impaired (repeatable)")
        if name in ("apply", "renew"):
            s.add_argument("--lifetime", type=float, default=DEFAULT_LIFETIME_S,
                           help="seconds until the link is cleared unless renewed (0: never)")
        if name == "apply":
            s.add_argument("--down", default="", help="settings towards the device, k=v,...")
            s.add_argument("--up", default="", help="settings away from the device, k=v,...")
            s.add_argument("--file", help="a JSON link: {\"down\": {...}, \"up\": {...}}")
            s.add_argument("ends", nargs="*", metavar="END",
                           help="two ends instead of figures: <near>[:<channel>] <far>[:<channel>]")
    return p


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    try:
        if a.command == "endpoints":
            _print_endpoints()
            return 0
        if a.command == "adapters":
            _print_adapters(a.config, a.json)
            return 0
        if a.command == "serve":
            return _serve(a)
        if a.command == "account":
            if a.action == "set" and not a.user:
                raise ValueError("`wanpire account set` needs the user name")
            return _account(a)
        if a.command == "mcp":
            return _mcp(a)
        if a.command == "reset":
            return _reset(a)
        if a.command == "factory-reset":
            return _factory_reset(a)
        if a.command == "up":
            return _up(a)
        if a.command == "down":
            adapters = {x.name: x for x in list_adapters()}
            make_modes().down(load_config(a.config, adapters))
            return 0
        if a.command == "preview":
            link, account = catalogue.preview(a.near, a.far)
            if a.json:
                print(json.dumps({"link": link.to_dict(), "account": account}, indent=2))
            else:
                print(_explain(link, account))
            return 0
        if a.command == "apply":
            link = _link_to_apply(a)
        engine = make_engine(netns=a.netns, control=a.control)
        if a.command == "apply":
            engine.apply(a.adapter, link, lifetime_s=a.lifetime or None)
        elif a.command == "renew":
            engine.renew(a.adapter, lifetime_s=a.lifetime)
        elif a.command == "clear":
            engine.clear(a.adapter)
        elif a.command == "show":
            print(json.dumps(engine.read(a.adapter), indent=2))
    except (InvalidLink, InvalidPreset, InvalidConfig, RefusedAdapter, NoFactoryCopy,
            ValueError) as e:
        print(f"wanpire: {e}", file=sys.stderr)
        return 2
    except CommandFailed as e:
        print(f"wanpire: {e}", file=sys.stderr)
        return 1
    return 0


def _link_to_apply(a) -> Link:
    if a.ends:
        if a.file or a.down or a.up:
            raise ValueError("give either two ends or figures (--down/--up/--file), not both")
        if len(a.ends) != 2:
            raise ValueError(f"a link has two ends, near and far; got {len(a.ends)}")
        link, _ = catalogue.preview(*a.ends)
        return link
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            return Link.from_dict(json.load(f))
    return Link(down=Direction(**_settings(a.down)), up=Direction(**_settings(a.up)))


def _print_adapters(config_path: str, as_json: bool) -> None:
    adapters = list_adapters()
    try:
        # not checked against the adapters: the roles are the file's, plugged in or not
        cfg = load_config(config_path, None)
        role = cfg.role
        missing = cfg.missing(x.name for x in adapters)
        if missing:
            print(f"wanpire: {cfg.missing_reason(missing)}", file=sys.stderr)
    except InvalidConfig as e:
        print(f"wanpire: no roles: {e}", file=sys.stderr)

        def role(_name):
            return None
    rows = [dict(x.to_dict(), role=role(x.name)) for x in adapters]
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    for r in rows:
        speed = f"{r['speed_mbit']} Mbit/s" if r["speed_mbit"] else "-"
        ap = "AP" if r["can_be_ap"] else ""
        print(f"{r['name']:<16} {r['kind']:<13} {r['mac']:<18} {r['state']:<8} {speed:<12} "
              f"{ap:<3} {r['role'] or ''}")


def _print_endpoints() -> None:
    for eid in catalogue.endpoint_ids():
        e = catalogue.endpoint(eid)
        print(f"{eid:<14} {e.name} ({e.country}, {e.region})")
        for cid, c in e.channels.items():
            mark = "*" if cid == e.default_channel else " "
            print(f"  {mark} {cid:<22} {c.description}")


def _figures(d: Direction) -> str:
    parts = [f"{d.delay_ms:g} ms"]
    if d.jitter_ms:
        parts.append(f"+/- {d.jitter_ms:g} ms")
    if d.loss_pct:
        parts.append(f"{d.loss_pct:g}% loss")
    if d.burst_loss_pct:
        parts.append(f"{d.burst_loss_pct:g}% loss in bursts of {d.burst_length:g}")
    parts.append(f"{d.rate_mbit:g} Mbit/s" if d.rate_mbit else "no rate limit")
    return ", ".join(parts)


def _explain(link: Link, account: dict) -> str:
    n, f, p = account["near"], account["far"], account["path"]
    lines = [
        f"near  {n['endpoint']}:{n['channel']} (the device under test)",
        f"far   {f['endpoint']}:{f['channel']}",
        f"path  {p['rtt_ms']:g} ms round trip, from the {p['origin']}: {p['detail']}",
        f"down  {_figures(link.down)}",
        f"up    {_figures(link.up)}",
    ]
    if p.get("attribution"):
        lines.append(f"      {p['attribution']}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
