## 1. The rule in the install

- [x] 1.1 Failing tests in `tests/install/test_install.py`: a first install writes `etc/udev/rules.d/70-wanpire-usb-ethernet.rules` matching `0b95`/`1790`, setting configuration 3 only when it differs, naming no interface; a dry run says it would write it and replay the add event; uninstall removes it; a second install leaves it unchanged; then add `install/70-wanpire-usb-ethernet.rules` and the install and uninstall steps, and verify the tests pass (on Linux)

## 2. The line set up again

- [x] 2.1 Failing tests in `tests/unit/test_adapters.py`: `read_link` gives the index and the master's name from a fake sysfs, no master, and `None` for a missing interface; then implement and verify
- [x] 2.2 Failing tests in `tests/unit/test_roles.py`: with the line up, a new index sets the mode down and up once; a port out of the bridge in bridge mode does the same; an access point out of the bridge does not; a vanished adapter takes the mode down and the line down naming it, and its return sets it up; a refused set-up leaves the line down with the refusal; without `read_link` nothing changes; then implement in `Roles.watch` and verify
- [x] 2.3 Failing test in `tests/unit/test_cli.py` (or by reading): `serve` gives `Roles` the sysfs reader outside a test bed; then implement and verify `pytest tests/unit tests/ui` passes

## 3. On the box

- [x] 3.1 Deploy to the Pi and install; verify configuration 3, `cdc_ether`, the port in `wpbr0`, link up, `wanpire.service` active — **was blocked (O12):** the box left the network during the first install, 2026-11-13. On 2026-11-14 the install ran again from the branch's tip, detached on the box, in 16 seconds: the udev step's replay switched the adapter from 2 to 3 under `cdc_ether` at once, both ports in `wpbr0`, the unit active and the page answering. Link: no carrier on either port, nothing being plugged in at the far ends during the run; the link is the next run's to see
- [x] 3.2 De-authorise and re-authorise the adapter in sysfs (a re-plug); verify the same — re-authorising does not replay the device's add event, so the adapter stayed on 2 (`cdc_ncm`), and the tick set the line up again on the new interface; a re-plug in software was then made by disabling and enabling the hub port, which makes the device leave and come back: it came back on 3 under `cdc_ether`, bridged by the tick (A98)
- [x] 3.3 Reboot the Pi; verify the same, and that the page and the API answer — the kernel took 2 at four seconds, the rule switched it to 3 at ten, the tick bridged it; page 200, API 401 without an account (answering)
- [x] 3.4 Run the install tests on the box; record the assumptions in `docs/open-questions.md` and write the journal entry — 38 passed on the box, with the checkout's source on the path (the box's development environment holds an older wanpire); A98, A99
