import json

import pytest

from wanpire import cli
from wanpire.model import Direction, Link


class FakeEngine:
    def __init__(self):
        self.calls = []

    def apply(self, adapter, link, lifetime_s=120):
        self.calls.append(("apply", adapter, link, lifetime_s))

    def clear(self, adapter):
        self.calls.append(("clear", adapter))

    def renew(self, adapter, lifetime_s=120):
        self.calls.append(("renew", adapter, lifetime_s))

    def read(self, adapter):
        self.calls.append(("read", adapter))
        return {"down": {"applied": False}, "up": {"applied": False}}


@pytest.fixture
def fake(monkeypatch):
    f = FakeEngine()
    made = {}

    def make(netns=None, control=()):
        made.update(netns=netns, control=set(control))
        return f

    monkeypatch.setattr(cli, "make_engine", make)
    f.made = made
    return f


def test_apply_with_settings_per_direction(fake):
    assert cli.main(["apply", "--adapter", "eth1", "--down", "delay_ms=50,jitter_ms=5",
                     "--up", "loss_pct=1"]) == 0
    assert fake.calls == [("apply", "eth1",
                           Link(down=Direction(delay_ms=50, jitter_ms=5),
                                up=Direction(loss_pct=1)), 120)]


def test_apply_from_a_json_file(fake, tmp_path):
    p = tmp_path / "link.json"
    p.write_text(json.dumps({"down": {"delay_ms": 150}, "up": {"delay_ms": 150}}))
    cli.main(["apply", "--adapter", "eth1", "--file", str(p), "--lifetime", "30"])
    assert fake.calls[0][2] == Link(down=Direction(delay_ms=150), up=Direction(delay_ms=150))
    assert fake.calls[0][3] == 30


def test_lifetime_zero_means_no_dead_man(fake):
    cli.main(["apply", "--adapter", "eth1", "--down", "delay_ms=5", "--lifetime", "0"])
    assert fake.calls[0][3] is None


def test_distribution_is_text(fake):
    cli.main(["apply", "--adapter", "eth1", "--down", "delay_ms=50,jitter_ms=5,distribution=pareto"])
    assert fake.calls[0][2].down.distribution == "pareto"


def test_an_invalid_link_is_an_error_with_the_reason(fake, capsys):
    assert cli.main(["apply", "--adapter", "eth1", "--down", "loss_pct=120"]) == 2
    assert "loss_pct" in capsys.readouterr().err
    assert fake.calls == []


def test_clear_renew_show(fake, capsys):
    cli.main(["clear", "--adapter", "eth1"])
    cli.main(["renew", "--adapter", "eth1", "--lifetime", "60"])
    cli.main(["show", "--adapter", "eth1"])
    assert fake.calls == [("clear", "eth1"), ("renew", "eth1", 60), ("read", "eth1")]
    assert json.loads(capsys.readouterr().out)["down"] == {"applied": False}


def test_netns_and_control_reach_the_engine(fake):
    cli.main(["clear", "--adapter", "o1", "--netns", "wp-box", "--control", "wlan0"])
    assert fake.made == {"netns": "wp-box", "control": {"wlan0"}}


# -- two ends -----------------------------------------------------------------------------

def test_preview_needs_no_engine(monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_engine", lambda **k: pytest.fail("preview made an engine"))
    assert cli.main(["preview", "london:consumer-fibre", "los-angeles:mobile-4g"]) == 0
    out = capsys.readouterr().out
    assert "down" in out and "up" in out and "table" in out


def test_preview_json_is_the_link_and_its_account(capsys):
    assert cli.main(["preview", "--json", "london", "new-york"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {"link", "account"}
    assert doc["account"]["path"]["origin"] == "table"


def test_apply_from_two_ends_applies_what_preview_shows(fake, capsys):
    from wanpire import catalogue
    assert cli.main(["apply", "--adapter", "eth1", "london", "new-york"]) == 0
    link, _ = catalogue.preview("london", "new-york")
    assert fake.calls == [("apply", "eth1", link, 120)]


def test_ends_and_raw_figures_exclude_each_other(fake, capsys):
    assert cli.main(["apply", "--adapter", "eth1", "london", "tokyo", "--down", "delay_ms=5"]) == 2
    assert "either" in capsys.readouterr().err
    assert fake.calls == []


def test_one_end_alone_is_refused(fake, capsys):
    assert cli.main(["apply", "--adapter", "eth1", "london"]) == 2
    assert "two ends" in capsys.readouterr().err


def test_an_unknown_end_is_an_error(capsys):
    assert cli.main(["preview", "atlantis", "london"]) == 2
    assert "atlantis" in capsys.readouterr().err


def test_endpoints_lists_the_shipped_ones_and_their_channels(capsys):
    assert cli.main(["endpoints"]) == 0
    out = capsys.readouterr().out
    assert "london" in out and "mobile-4g" in out


# -- adapters and modes -------------------------------------------------------------------

from wanpire.adapters import Adapter  # noqa: E402

ADAPTERS = [Adapter("eth0", "ethernet", "aa:bb:cc:dd:ee:01", "up", 1000, False),
            Adapter("eth1", "usb-ethernet", "aa:bb:cc:dd:ee:02", "up", 1000, False),
            Adapter("wlan0", "wifi", "aa:bb:cc:dd:ee:03", "up", None, True)]


@pytest.fixture
def box(monkeypatch, tmp_path):
    cfg = tmp_path / "wanpire.json"
    cfg.write_text(json.dumps({"schema": "wanpire-config/1", "mode": "bridge",
                               "adapters": {"control": "wlan0", "inbound": "eth0",
                                            "outbound": ["eth1"]}}))
    calls = []

    class FakeModes:
        def up(self, c):
            calls.append(("up", c.mode))

        def down(self, c):
            calls.append(("down", c.mode))

    monkeypatch.setattr(cli, "list_adapters", lambda: ADAPTERS)
    monkeypatch.setattr(cli, "make_modes", lambda: FakeModes())
    return str(cfg), calls


def test_adapters_lists_roles(box, capsys):
    path, _ = box
    assert cli.main(["adapters", "--config", path, "--json"]) == 0
    rows = {a["name"]: a for a in json.loads(capsys.readouterr().out)}
    assert rows["eth1"]["role"] == "outbound" and rows["eth1"]["kind"] == "usb-ethernet"
    assert rows["wlan0"]["can_be_ap"] is True


def test_adapters_without_a_configuration(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "list_adapters", lambda: ADAPTERS)
    assert cli.main(["adapters", "--config", str(tmp_path / "none.json")]) == 0
    assert "eth0" in capsys.readouterr().out


def test_up_and_down(box):
    path, calls = box
    assert cli.main(["up", "--config", path]) == 0
    assert cli.main(["down", "--config", path]) == 0
    assert calls == [("up", "bridge"), ("down", "bridge")]


def test_up_refuses_an_invalid_mapping(box, capsys, tmp_path):
    _, calls = box
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": "wanpire-config/1", "mode": "bridge",
                               "adapters": {"control": "wlan0", "inbound": "eth0",
                                            "outbound": ["eth0"]}}))
    assert cli.main(["up", "--config", str(bad)]) == 2
    assert "outbound shares its adapter with nothing" in capsys.readouterr().err
    assert calls == []


# -- a line adapter that is not plugged in (serve-with-the-line-down) ------------------------

def write_config(tmp_path, control="wlan0", inbound="eth0", outbound="eth1"):
    cfg = tmp_path / "unplugged.json"
    cfg.write_text(json.dumps({"schema": "wanpire-config/1", "mode": "bridge",
                               "adapters": {"control": control, "inbound": inbound,
                                            "outbound": [outbound]}}))
    return str(cfg)


def test_up_with_a_missing_line_adapter_leaves_the_line_down_and_exits_0(box, capsys, tmp_path):
    _, calls = box
    assert cli.main(["up", "--config", write_config(tmp_path, outbound="wlx1")]) == 0
    err = capsys.readouterr().err
    assert "the line waits for outbound adapter wlx1" in err and "not plugged in" in err
    assert calls == []


def test_up_with_a_missing_control_adapter_is_refused(box, capsys, tmp_path):
    _, calls = box
    assert cli.main(["up", "--config", write_config(tmp_path, control="wlan9")]) == 2
    assert "control adapter wlan9 does not exist" in capsys.readouterr().err
    assert calls == []


def test_adapters_prints_the_roles_with_an_adapter_missing(box, capsys, tmp_path):
    assert cli.main(["adapters", "--config", write_config(tmp_path, outbound="wlx1"),
                     "--json"]) == 0
    out, err = capsys.readouterr()
    rows = {a["name"]: a for a in json.loads(out)}
    assert rows["eth0"]["role"] == "inbound" and rows["wlan0"]["role"] == "control"
    assert rows["eth1"]["role"] is None
    assert "no roles" not in err and "wlx1" in err


# -- serve --------------------------------------------------------------------------------

def test_serve_starts_without_an_account(tmp_path, monkeypatch, capsys):
    pytest.importorskip("fastapi")
    import uvicorn

    from wanpire.config import config_from_dict
    cfg = config_from_dict({"schema": "wanpire-config/1", "mode": "bridge",
                            "adapters": {"control": "wlan0", "inbound": "eth0",
                                         "outbound": ["eth1"]}})
    monkeypatch.setattr(cli, "load_config", lambda *_: cfg)
    monkeypatch.setattr(cli, "make_engine", lambda **_: FakeEngine())
    served = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.append((app, kw)))
    assert cli.main(["serve", "--account-file", str(tmp_path / "account"), "--netns", "bed",
                     "--host", "127.0.0.1"]) == 0
    assert served and served[0][1]["host"] == "127.0.0.1"
    err = capsys.readouterr().err
    assert "no account yet" in err and "web page" in err


def test_serve_gives_the_api_roles_it_can_change(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import uvicorn

    import wanpire.api
    from wanpire.config import config_from_dict
    cfg = config_from_dict({"schema": "wanpire-config/1", "mode": "bridge",
                            "adapters": {"control": "wlan0", "inbound": "eth0",
                                         "outbound": ["eth1"]}})
    monkeypatch.setattr(cli, "load_config", lambda *_: cfg)
    monkeypatch.setattr(cli, "list_adapters", lambda: ADAPTERS)
    monkeypatch.setattr(cli, "make_engine", lambda **_: FakeEngine())
    class FakeModes:
        pass

    monkeypatch.setattr(cli, "make_modes", lambda: FakeModes())
    seen = {}
    real = wanpire.api.create_app
    monkeypatch.setattr(wanpire.api, "create_app",
                        lambda **kw: seen.update(kw) or real(**dict(kw, with_mcp=False)))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    path = str(tmp_path / "wanpire.json")
    assert cli.main(["serve", "--config", path, "--account-file", str(tmp_path / "account"),
                     "--host", "127.0.0.1"]) == 0
    roles = seen["roles"]
    assert isinstance(roles.modes, FakeModes) and roles.path == path
    assert roles.config is cfg
    assert roles.line_up
    # the line is checked while up: a re-plugged adapter is set up again
    from wanpire.adapters import read_link
    assert roles.read_link is read_link


def serve_with(monkeypatch, tmp_path, adapters):
    """`wanpire serve` on a box whose configuration names outbound `wlx1`, with the engine,
    the modes and uvicorn faked; returns the app it would have served, or None if it refused."""
    import uvicorn

    import wanpire.api
    from wanpire.account import Account
    from wanpire.config import config_from_dict
    cfg = config_from_dict({"schema": "wanpire-config/1", "mode": "bridge",
                            "adapters": {"control": "wlan0", "inbound": "eth0",
                                         "outbound": ["wlx1"]}})
    monkeypatch.setattr(cli, "load_config", lambda *_: cfg)
    monkeypatch.setattr(cli, "list_adapters", lambda: adapters)
    monkeypatch.setattr(cli, "make_engine", lambda **_: FakeEngine())
    monkeypatch.setattr(cli, "make_modes", lambda: object())
    real = wanpire.api.create_app
    monkeypatch.setattr(wanpire.api, "create_app", lambda **kw: real(**dict(kw, with_mcp=False)))
    served = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.append(app))
    account = tmp_path / "account"
    Account(account).set("admin", "correct horse")
    code = cli.main(["serve", "--config", str(tmp_path / "wanpire.json"), "--account-file",
                     str(account), "--host", "127.0.0.1"])
    return code, (served[0] if served else None)


def test_serve_with_a_missing_outbound_adapter_starts_with_the_line_down(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import base64

    from fastapi.testclient import TestClient
    code, app = serve_with(monkeypatch, tmp_path, ADAPTERS)
    assert code == 0 and app is not None
    auth = {"Authorization": "Basic " + base64.b64encode(b"admin:correct horse").decode()}
    status = TestClient(app).get("/api/v1/status", headers=auth).json()
    assert status["line"] == {"up": False, "missing": ["wlx1"],
                              "reason": "outbound adapter wlx1 is not plugged in"}


def test_serve_with_a_missing_control_adapter_is_refused(tmp_path, monkeypatch, capsys):
    pytest.importorskip("fastapi")
    code, app = serve_with(monkeypatch, tmp_path, [a for a in ADAPTERS if a.name != "wlan0"])
    assert code == 2 and app is None
    assert "control adapter wlan0 does not exist" in capsys.readouterr().err


def test_account_set_reads_the_password_from_stdin(tmp_path, monkeypatch, capsys):
    import io

    from wanpire.account import Account
    p = tmp_path / "account"
    monkeypatch.setattr("sys.stdin", io.StringIO("correct horse\n"))
    assert cli.main(["account", "set", "admin", "--file", str(p)]) == 0
    assert Account(p).verify("admin", "correct horse")
    assert "correct horse" not in capsys.readouterr().out


def test_account_set_ignores_a_byte_order_mark(tmp_path, monkeypatch):
    # PowerShell piping into ssh puts a UTF-8 BOM before the text, and \r\n after it
    import io

    from wanpire.account import Account
    p = tmp_path / "account"
    monkeypatch.setattr("sys.stdin", io.StringIO("﻿correct horse\r\n"))
    assert cli.main(["account", "set", "admin", "--file", str(p)]) == 0
    assert Account(p).verify("admin", "correct horse")


def test_account_set_refuses_a_short_password(tmp_path, monkeypatch, capsys):
    import io
    p = tmp_path / "account"
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert cli.main(["account", "set", "admin", "--file", str(p)]) == 2
    assert "8 characters" in capsys.readouterr().err
    assert not p.exists()


def test_account_reset_removes_it(tmp_path, capsys):
    from wanpire.account import Account
    p = tmp_path / "account"
    Account(p).set("admin", "correct horse")
    assert cli.main(["account", "reset", "--file", str(p)]) == 0
    assert not p.exists()
    assert "web page" in capsys.readouterr().out


def test_account_show(tmp_path, capsys):
    from wanpire.account import Account
    p = tmp_path / "account"
    assert cli.main(["account", "show", "--file", str(p)]) == 0
    assert "no account" in capsys.readouterr().out
    Account(p).set("admin", "correct horse")
    assert cli.main(["account", "show", "--file", str(p)]) == 0
    assert capsys.readouterr().out.strip() == "admin"


def test_the_control_address_is_read_from_ip(monkeypatch):
    out = json.dumps([{"ifname": "wlan0", "addr_info": [
        {"family": "inet", "local": "192.0.2.10", "prefixlen": 24}]}])
    seen = []

    def fake_run(argv, check=True, netns=None):
        seen.append(argv)
        return out
    monkeypatch.setattr(cli, "run", fake_run)
    assert cli.control_address("wlan0") == "192.0.2.10"
    assert seen == [["ip", "-j", "-4", "addr", "show", "dev", "wlan0"]]


# -- factory-reset: back to the install state (reset-the-box-to-its-install-state) -----------

FACTORY_DOC = {"schema": "wanpire-config/1", "mode": "bridge",
               "adapters": {"control": "wlan0", "inbound": "eth0", "outbound": ["eth1"]}}
USED_DOC = dict(FACTORY_DOC, mode="router", router={"address": "10.5.0.1/24"})


@pytest.fixture
def used_box(monkeypatch, tmp_path):
    """A box changed since its install (router mode, an account), with its factory copy; the
    unit's state and the modes are faked."""
    from wanpire.account import Account
    (tmp_path / "wanpire.json").write_text(json.dumps(USED_DOC))
    (tmp_path / "factory.json").write_text(json.dumps(FACTORY_DOC))
    Account(tmp_path / "account").set("admin", "correct horse")
    state = {"active": True, "system": [], "modes": []}

    class FakeModes:
        def up(self, c):
            state["modes"].append(("up", c.mode))

        def down(self, c):
            state["modes"].append(("down", c.mode))

    def system(argv):
        state["system"].append(argv)
        if argv[:2] == ["systemctl", "is-active"]:
            return 0 if state["active"] else 3
        return 0

    monkeypatch.setattr(cli, "list_adapters", lambda: ADAPTERS)
    monkeypatch.setattr(cli, "make_modes", lambda: FakeModes())
    monkeypatch.setattr(cli, "_system", system)
    state["argv"] = ["factory-reset", "--config", str(tmp_path / "wanpire.json"),
                     "--account-file", str(tmp_path / "account"),
                     "--factory", str(tmp_path / "factory.json")]
    state["path"] = tmp_path
    return state


def unchanged(state):
    from wanpire.account import Account
    return (json.loads((state["path"] / "wanpire.json").read_text()) == USED_DOC
            and Account(state["path"] / "account").exists())


def test_factory_reset_asks_and_stops_on_anything_but_yes(used_box, monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("no\n"))
    assert cli.main(used_box["argv"]) == 1
    assert "install state?" in capsys.readouterr().err
    assert unchanged(used_box) and used_box["system"] == [] and used_box["modes"] == []


def test_factory_reset_with_a_typed_yes(used_box, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("yes\n"))
    assert cli.main(used_box["argv"]) == 0
    assert not unchanged(used_box)


def test_factory_reset_restarts_the_unit_when_it_runs(used_box, capsys):
    from wanpire.account import Account
    assert cli.main(used_box["argv"] + ["--yes"]) == 0
    assert json.loads((used_box["path"] / "wanpire.json").read_text()) == FACTORY_DOC | {
        "router": {"address": "10.77.0.1/24"}}
    assert not Account(used_box["path"] / "account").exists()
    assert used_box["system"] == [["systemctl", "is-active", "--quiet", "wanpire.service"],
                                  ["systemctl", "restart", "wanpire.service"]]
    assert used_box["modes"] == []
    out = capsys.readouterr().out
    assert "install's again" in out and "bridge mode" in out and "account is removed" in out
    assert "restarted" in out


def test_factory_reset_without_the_unit_sets_the_line_up_itself(used_box, capsys):
    used_box["active"] = False
    assert cli.main(used_box["argv"] + ["--yes"]) == 0
    assert used_box["system"] == [["systemctl", "is-active", "--quiet", "wanpire.service"]]
    assert used_box["modes"] == [("down", "router"), ("up", "bridge")]
    assert "set up again with the restored roles" in capsys.readouterr().out


def test_factory_reset_without_a_copy_refuses_and_changes_nothing(used_box, capsys):
    (used_box["path"] / "factory.json").unlink()
    assert cli.main(used_box["argv"] + ["--yes"]) == 2
    assert "run the install again" in capsys.readouterr().err
    assert unchanged(used_box) and used_box["system"] == []


# -- reset: every impairment cleared, at the service's start ----------------------------------

def test_reset_clears_every_outbound_adapter(fake, tmp_path):
    cfg = tmp_path / "wanpire.json"
    cfg.write_text(json.dumps({"schema": "wanpire-config/1", "mode": "bridge",
                               "adapters": {"control": "wlan0", "inbound": "eth0",
                                            "outbound": ["eth1"]}}))
    assert cli.main(["reset", "--config", str(cfg)]) == 0
    assert fake.calls == [("clear", "eth1")]
    assert fake.made["control"] == {"wlan0"}


def test_reset_in_a_namespace(fake, tmp_path):
    cfg = tmp_path / "wanpire.json"
    cfg.write_text(json.dumps({"schema": "wanpire-config/1", "mode": "bridge",
                               "adapters": {"control": "ctl0", "inbound": "n1",
                                            "outbound": ["o1"]}}))
    assert cli.main(["reset", "--config", str(cfg), "--netns", "wp-box"]) == 0
    assert fake.made["netns"] == "wp-box"
    assert fake.calls == [("clear", "o1")]
