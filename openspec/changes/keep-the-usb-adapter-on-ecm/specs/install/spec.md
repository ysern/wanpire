## ADDED Requirements

### Requirement: A known USB Ethernet adapter is kept on its working configuration

The install SHALL write `/etc/udev/rules.d/70-wanpire-usb-ethernet.rules`, a udev rule that, when
a USB device is added, sets its USB configuration for each adapter wanpire knows to work better on
another configuration than the kernel picks: today the AX88179B (`0b95:1790`) on configuration 3,
CDC ECM. The rule SHALL match by USB vendor and product id only, never by an interface name or an
address, and SHALL write the configuration only when it differs. When the rule is new or changed,
the install SHALL reload udev's rules and replay the add event for the matching devices, so an
adapter already plugged in is switched at once; under `--root` it SHALL only write the file.
Uninstall SHALL remove the rule.

#### Scenario: A first install writes the rule
- **GIVEN** a box with `wlan0`, `eth0` and `eth1`
- **WHEN** the script runs with the roles
- **THEN** the rule exists, matching `idVendor` `0b95` and `idProduct` `1790` and setting
  `bConfigurationValue` to `3` when it is not `3`, and names no interface

#### Scenario: The rule in a dry run
- **GIVEN** a box with no rule
- **WHEN** the script runs with `--dry-run`
- **THEN** it says it would write the rule and replay the add event, and writes nothing

#### Scenario: Uninstall removes the rule
- **GIVEN** an installed box
- **WHEN** `uninstall` runs
- **THEN** the rule is gone

#### Scenario: Re-plugged on the box
- **GIVEN** a box installed with the adapter on configuration 3
- **WHEN** the adapter is re-plugged, or the box rebooted
- **THEN** the adapter comes back on configuration 3, driven by `cdc_ether`
