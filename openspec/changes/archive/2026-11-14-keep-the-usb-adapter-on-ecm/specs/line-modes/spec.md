## ADDED Requirements

### Requirement: A line adapter that comes back is set up again

While the line is up, the server SHALL check the line's adapters every few seconds. When one has
vanished, the line SHALL be down, naming it, and the mode SHALL be taken down, so that it is set
up afresh when the adapter appears. When one has been replaced by a new interface of the same name
(the kernel's re-plug, or a change of the device's USB configuration), or, in bridge mode, a wired
port is no longer in the bridge, the server SHALL take the mode down and set it up again with the
configured roles, without a restart. A refused set-up SHALL leave the line down with the refusal,
tried again at the next tick. An adapter that is an access point is not checked for the bridge:
`hostapd` puts it there itself.

#### Scenario: The adapter is re-plugged between two ticks
- **GIVEN** bridge mode up with outbound `eth1`
- **WHEN** `eth1` is removed and added again by the kernel, with a new interface index
- **THEN** at the next tick the mode is taken down and set up again, and the status says the line is up

#### Scenario: A port has left the bridge
- **GIVEN** bridge mode up with inbound `eth0` and outbound `eth1`
- **WHEN** `eth1` is no longer a port of the bridge
- **THEN** at the next tick the mode is taken down and set up again

#### Scenario: The adapter is unplugged while the line is up
- **GIVEN** bridge mode up with outbound `eth1`
- **WHEN** `eth1` vanishes
- **THEN** at the next tick the mode is taken down and the status says the line is down, naming `eth1`; when it appears again the mode is set up
