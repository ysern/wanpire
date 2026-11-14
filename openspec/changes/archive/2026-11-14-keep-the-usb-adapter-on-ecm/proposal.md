## Why

The reference build's line adapter is a USB 3 Gigabit Ethernet adapter with an AX88179B chip
(USB id `0b95:1790`). It offers three USB configurations: 1, vendor-specific, for the vendor's
driver `ax88179_178a`; 2, CDC NCM, for `cdc_ncm`, which the kernel picks; 3, CDC ECM, for
`cdc_ether`. On the box's kernel (Ubuntu 24.04, 6.8 for the Pi) they behave differently:

- under the vendor driver the adapter never sees a link;
- under `cdc_ncm` the line loses a few packets in its first second, while a video stream starts,
  and a receiver that waits for a first whole picture never gets one (three runs of six stopped);
- under `cdc_ether` the same runs streamed with nothing lost.

Configuration 3 was set by hand at run time (`echo 3 > .../bConfigurationValue`) and the port
added back to the bridge by hand, since the switch makes the kernel remove the interface and add
it again, and the kernel does not put it back in the bridge. **A reboot or a re-plug puts the
adapter back on `cdc_ncm`, out of the bridge.** The owner asked for the permanent fix
(2026-11-13): the install keeps the adapter on CDC ECM across a reboot and a re-plug, and the
port re-joins the line on its own.

## What Changes

- **The install writes a udev rule**, `/etc/udev/rules.d/70-wanpire-usb-ethernet.rules`, that
  sets a known USB Ethernet adapter's configuration when the device is added: today one entry,
  `0b95:1790` to configuration 3. It matches by USB vendor and product id, never by an interface
  name or an address. On a box where the rule is new or changed, the install reloads udev's rules
  and replays the add event for the matching devices, so an adapter already plugged in switches
  at once. Uninstall removes the rule (the adapter keeps its configuration until it is re-plugged).
- **A line adapter that comes back is set up again.** The kernel removes an interface whose USB
  configuration changes, or whose device is re-plugged, and adds a new one with the same name; it
  is no longer in the bridge. The server's tick, which already brings the line up when a missing
  adapter appears, now also notices while the line is up that a line adapter has vanished (the
  line goes down and its mode is taken down), that it was replaced by a new interface of the same
  name (a new interface index), or, in bridge mode, that a wired port is no longer in the bridge;
  it then takes the mode down and sets it up again with the configured roles. This also covers the
  boot, where udev's switch may land just after `wanpire up` bridged the old interface.

## Decided and assumed

Decided (the owner, 2026-11-13): the adapter is kept on CDC ECM across a reboot and a re-plug,
and re-joins the bridge by itself. Assumed (also in `docs/open-questions.md`, A95 to A97): the
switch is a udev rule keyed by USB id, written by the install, rather than a systemd unit or
wanpire itself writing sysfs; the re-join is wanpire's own tick, by interface index and bridge
membership, rather than a udev `RUN` or a systemd-networkd bridge; a link applied when the
adapter is replaced is not re-applied (the lease's holder applies it again).

## Capabilities

### Modified Capabilities

- `install`: a requirement added, the udev rule for known USB Ethernet adapters.
- `line-modes`: a requirement added, a line adapter that comes back is set up again.

## Impact

`install/install.sh`, a new `install/70-wanpire-usb-ethernet.rules`, `src/wanpire/adapters.py`
(read an interface's index and bridge), `src/wanpire/roles.py` (`watch` while the line is up),
`src/wanpire/cli.py` (the server gives `Roles` the reader), their tests, the journal and the open
questions. No change to the configuration's schema, the API or the page: the status already says
when the line is down.
