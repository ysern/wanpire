## 1. The rule in the install

- [x] 1.1 Failing tests in `tests/install/test_install.py`: a first install writes `etc/udev/rules.d/70-wanpire-usb-ethernet.rules` matching `0b95`/`1790`, setting configuration 3 only when it differs, naming no interface; a dry run says it would write it and replay the add event; uninstall removes it; a second install leaves it unchanged; then add `install/70-wanpire-usb-ethernet.rules` and the install and uninstall steps, and verify the tests pass (on Linux)

## 2. The line set up again

- [x] 2.1 Failing tests in `tests/unit/test_adapters.py`: `read_link` gives the index and the master's name from a fake sysfs, no master, and `None` for a missing interface; then implement and verify
- [x] 2.2 Failing tests in `tests/unit/test_roles.py`: with the line up, a new index sets the mode down and up once; a port out of the bridge in bridge mode does the same; an access point out of the bridge does not; a vanished adapter takes the mode down and the line down naming it, and its return sets it up; a refused set-up leaves the line down with the refusal; without `read_link` nothing changes; then implement in `Roles.watch` and verify
- [x] 2.3 Failing test in `tests/unit/test_cli.py` (or by reading): `serve` gives `Roles` the sysfs reader outside a test bed; then implement and verify `pytest tests/unit tests/ui` passes

## 3. On the box

- [ ] 3.1 Deploy to the Pi and install; verify configuration 3, `cdc_ether`, the port in `wpbr0`, link up, `wanpire.service` active — **blocked (O12):** the box left the network during the first install, 2026-11-13; it needs the owner's power cycle
- [ ] 3.2 De-authorise and re-authorise the adapter in sysfs (a re-plug); verify the same
- [ ] 3.3 Reboot the Pi; verify the same, and that the page and the API answer
- [ ] 3.4 Run the install tests on the box; record the assumptions in `docs/open-questions.md` and write the journal entry
