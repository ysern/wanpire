## Context

See `proposal.md`. The kernel chooses the adapter's USB configuration when the device is added;
writing `bConfigurationValue` afterwards unbinds the interfaces' drivers, sets the new
configuration and binds the new driver, and the network interface is removed and added again,
keeping its name (it is derived from the adapter's address). The bridge `wpbr0` is wanpire's own,
made with pyroute2 by `Modes.up`; the kernel drops a removed port from it and nothing puts the new
interface back. The server already has a tick (`tick_s`, 5 s) that calls `Roles.watch`, which today
acts only while the line is down.

## Goals / Non-Goals

**Goals:** the adapter on configuration 3 after a reboot, a re-plug or a fresh install, with no
hand on the box; the line's port back in the bridge on its own after any of them.

**Non-Goals:** a general table of adapters and configurations beyond the one proven; re-applying
a link that was applied when the adapter went (its holder applies it again); choosing the
configuration from the page.

## Decisions

### D1. A udev rule keyed by USB id, written by the install

`install/70-wanpire-usb-ethernet.rules`, copied to `/etc/udev/rules.d/` by `write_file`:

    ACTION=="add", SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="0b95",
      ATTR{idProduct}=="1790", ATTR{bConfigurationValue}!="3", ATTR{bConfigurationValue}="3"

(one line in the file). The same pattern the r8152 driver's own rule uses to pick a Realtek
adapter's configuration. It runs on the device's add event, at boot and at every plug, before any
network interface of the new configuration exists. When the file is written, the install runs
`udevadm control --reload-rules` and `udevadm trigger --action=add --subsystem-match=usb
--attr-match=idVendor=0b95 --attr-match=idProduct=1790`, so an adapter plugged in now switches
too; a box whose rule is unchanged replays nothing (idempotent). Uninstall removes the file and
reloads the rules; the adapter keeps configuration 3 until it is re-plugged.

Not taken: a systemd oneshot unit that writes sysfs at boot (misses a re-plug); `wanpire up`
writing sysfs (misses a re-plug while the server runs, and puts device policy in the line's code);
matching by driver (`cdc_ncm` drives many adapters for which NCM is right); matching by the
interface's name or the adapter's address (a second adapter of the same model would not match,
and the name is an address); a kernel module option (none picks a configuration);
`usb_modeswitch` (a package and a configuration format for one write).

### D2. The tick sets the line up again when a line adapter came back

`adapters.read_link(name) -> (ifindex, master) | None` reads `/sys/class/net/<name>/ifindex`
and the name of the `master` link, `None` when the interface does not exist. `Roles` takes it as
`read_link` (the server passes it; a test bed passes nothing and the check is off). While the line
is up, `watch` reads each line adapter:

- one is missing: the mode is taken down (`Modes.down` tolerates a missing adapter), the line is
  down naming it, and the existing path sets it up when it appears;
- an interface index differs from the one recorded at the last check, or in bridge mode a port
  that is not an access point has a master other than the bridge: `down` then `up` with the
  configuration checked against the adapters, logging one line; a refusal leaves the line down
  with the refusal, retried at the next tick;
- otherwise the indexes are recorded.

The indexes are first recorded at the first check after the line is up, so a switch between
`wanpire up` and the first tick is caught by the bridge check, not the index.

Not taken: a udev `RUN` running `ip link set ... master wpbr0` (a second code path that must know
the bridge's name and the roles, and runs whatever wanpire's mode is); a systemd-networkd
`.network` making the bridge (the bridge is wanpire's, and router mode has none); pyroute2's
netlink events (a thread and a socket for what the five-second tick does, as A87 found); restarting
the unit (drops sessions and leases).

## Risks / Trade-offs

- The line is down for up to one tick (5 s) after a re-plug, plus the set-up. Acceptable for a
  hand or a reboot.
- A down and up rebuilds the bridge, so the inbound port blinks too. Simpler than mending one port,
  and it is the same path as a change of roles.
- A link applied when the adapter is replaced is lost with the old interface's queueing; the engine
  still thinks it is applied until it is cleared or its lifetime ends. Recorded as an assumption.
