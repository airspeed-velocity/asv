# Licensed under a 3-clause BSD style license - see LICENSE.rst
import sys
from os.path import join

import pytest

from asv import config, machine, util

from . import tools


def test_machine(tmpdir):
    tmpdir = str(tmpdir)

    m = machine.Machine.load(
        interactive=False,
        machine="orangutan",
        os="BeOS",
        arch="MIPS",
        cpu="10 MHz",
        ram="640k",
        _path=join(tmpdir, 'asv-machine.json'),
    )

    m = machine.Machine.load(_path=join(tmpdir, 'asv-machine.json'), interactive=False)

    assert m.machine == 'orangutan'
    assert m.os == 'BeOS'
    assert m.arch == 'MIPS'
    assert m.cpu == '10 MHz'
    assert m.ram == '640k'


def test_machine_defaults(tmpdir):
    tmpdir = str(tmpdir)

    m = machine.Machine.load(
        interactive=True, use_defaults=True, _path=join(tmpdir, 'asv-machine.json')
    )

    assert m.__dict__ == m.get_defaults()


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"cpu": "CI CPU"},
        {"machine": "ci-runner"},
        {"os": "CI OS", "arch": "CI arch", "cpu": "CI CPU", "num_cpu": "2", "ram": "1GB"},
    ],
)
def test_machine_command_defaults(tmp_path, monkeypatch, overrides):
    path = str(tmp_path / "asv-machine.json")
    monkeypatch.setattr(machine.MachineCollection, "get_machine_file_path", lambda: path)
    defaults = machine.Machine.get_defaults()
    expected = {**defaults, **overrides}
    args = ["machine"]
    if not overrides:
        args.append("--yes")
    for name, value in expected.items():
        args.extend(["--" + name, value])

    tools.run_asv_with_conf(config.Config(), *args)

    assert machine.MachineCollection.load(expected["machine"], _path=path) == expected


def test_machine_overrides_preserve_saved_values(tmp_path):
    path = str(tmp_path / "asv-machine.json")
    saved = {
        "machine": "ci-runner",
        "os": "CI OS",
        "arch": "CI arch",
        "cpu": "CI CPU",
        "num_cpu": "2",
        "ram": "1GB",
    }
    machine.MachineCollection.save(saved["machine"], saved, _path=path)

    updated = machine.Machine.load(machine_name=saved["machine"], cpu="new CPU", _path=path)

    expected = {**saved, "cpu": "new CPU"}
    assert updated.__dict__ == expected
    assert machine.MachineCollection.load(saved["machine"], _path=path) == expected


def _record(name, **overrides):
    record = {
        "machine": name,
        "os": f"{name} OS",
        "arch": f"{name}-arch",
        "cpu": f"{name} cpu",
        "num_cpu": "4",
        "ram": "16GB",
        "note": f"keep {name}",
    }
    record.update(overrides)
    return record


def _save_records(path, records):
    for record in records:
        machine.MachineCollection.save(record["machine"], dict(record), _path=path)


def _use_machine_file(monkeypatch, path):
    monkeypatch.setattr(machine.MachineCollection, "get_machine_file_path", lambda: path)


def test_machine_command_partial_override_fills_new_record(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    _use_machine_file(monkeypatch, path)
    # Two stored machines, neither of them the host name, so the single-entry
    # fallback must not absorb this override.
    first = _record("other-box")
    second = _record("third-box")
    _save_records(path, [first, second])

    tools.run_asv_with_conf(config.Config(), "machine", "--cpu", "CI CPU")

    defaults = machine.Machine.get_defaults()
    expected = {**defaults, "cpu": "CI CPU"}
    assert machine.MachineCollection.load(expected["machine"], _path=path) == expected
    assert machine.MachineCollection.load("other-box", _path=path) == first
    assert machine.MachineCollection.load("third-box", _path=path) == second


def test_machine_command_new_name_keeps_loaded_values(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    _use_machine_file(monkeypatch, path)
    host_name = machine.Machine.get_unique_machine_name()
    host = _record(host_name)
    other = _record("other-box")
    _save_records(path, [host, other])

    tools.run_asv_with_conf(
        config.Config(), "machine", "--machine", "brand-new", "--cpu", "CI CPU"
    )

    expected = {**host, "machine": "brand-new", "cpu": "CI CPU"}
    assert machine.MachineCollection.load("brand-new", _path=path) == expected
    assert machine.MachineCollection.load(host_name, _path=path) == host
    assert machine.MachineCollection.load("other-box", _path=path) == other


def test_machine_command_does_not_overwrite_saved_fields(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    _use_machine_file(monkeypatch, path)
    host_name = machine.Machine.get_unique_machine_name()
    host = _record(host_name, num_cpu="32", ram="128GB")
    saved = _record("ci-runner", num_cpu="8", ram="64GB")
    other = _record("other-box")
    _save_records(path, [host, saved, other])

    tools.run_asv_with_conf(
        config.Config(),
        "machine",
        "--yes",
        "--machine",
        "ci-runner",
        "--cpu",
        "new CPU",
    )

    assert machine.MachineCollection.load("ci-runner", _path=path) == {**saved, "cpu": "new CPU"}
    assert machine.MachineCollection.load(host_name, _path=path) == host
    assert machine.MachineCollection.load("other-box", _path=path) == other


def test_machine_command_missing_name_does_not_reset_saved_fields(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    _use_machine_file(monkeypatch, path)
    saved = _record("ci-runner", num_cpu="8", ram="64GB")
    other = _record("other-box")
    _save_records(path, [saved, other])

    tools.run_asv_with_conf(
        config.Config(), "machine", "--machine", "ci-runner", "--cpu", "new CPU"
    )

    assert machine.MachineCollection.load("ci-runner", _path=path) == {**saved, "cpu": "new CPU"}
    assert machine.MachineCollection.load("other-box", _path=path) == other


def test_machine_yes_writes_defaults_and_keeps_other_entries(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    _use_machine_file(monkeypatch, path)
    saved = _record("ci-runner")
    other = _record("other-box")
    _save_records(path, [saved, other])

    tools.run_asv_with_conf(config.Config(), "machine", "--yes")

    defaults = machine.Machine.get_defaults()
    assert machine.MachineCollection.load(defaults["machine"], _path=path) == defaults
    assert machine.MachineCollection.load("ci-runner", _path=path) == saved
    assert machine.MachineCollection.load("other-box", _path=path) == other


def test_machine_without_yes_does_not_write_on_non_tty(tmp_path, monkeypatch):
    path = tmp_path / "asv-machine.json"
    _use_machine_file(monkeypatch, str(path))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(machine.log, "_colorama", False)

    with pytest.raises(util.UserError, match="asv machine --yes"):
        tools.run_asv_with_conf(config.Config(), "machine")

    assert not path.exists()


def test_interactive_load_still_prompts_when_record_missing(tmp_path, monkeypatch):
    path = str(tmp_path / "asv-machine.json")
    called = []

    def fake_generate(use_defaults=False):
        called.append(use_defaults)
        return {
            "machine": "prompted",
            "os": "OS",
            "arch": "arch",
            "cpu": "cpu",
            "num_cpu": "1",
            "ram": "1",
        }

    monkeypatch.setattr(machine.Machine, "generate_machine_file", staticmethod(fake_generate))

    loaded = machine.Machine.load(interactive=True, _path=path)

    assert called == [False]
    assert loaded.machine == "prompted"
    assert machine.MachineCollection.load("prompted", _path=path)["os"] == "OS"
