# Copyright (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import base64
import io
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.internal_test_tools.tests.unit.plugins.modules.utils import (
    AnsibleExitJson,
    AnsibleFailJson,
    exit_json,
    fail_json,
    set_module_args,
)
from ansible_collections.pfsensible.core.plugins.module_utils import module_base
from ansible_collections.pfsensible.core.plugins.module_utils.pfsense import (
    PFSenseModule,
)
from ansible_collections.pfsensible.nut.plugins.modules import pfsense_ups_settings

CONFIG_PATH = "installedpackages/nut/config"
FIXTURE = Path(__file__).parent / "fixtures" / "pfsense_ups_settings.xml"

MODES = [
    ("disabled", {}),
    ("local_usb", {"usb_driver": "usbhid-ups"}),
    ("local_serial", {"serial_driver": "apcsmart", "serial_port": "/dev/cuaU12"}),
    ("local_generic", {"generic_type": 0, "serial_port": "/dev/cuau4"}),
    (
        "remote_nut",
        {
            "remote_addr": "ups.example.org",
            "remote_user": "monitor",
            "remote_pass": "test-secret",
            "remote_port": 65535,
        },
    ),
    ("remote_apcupsd", {"remote_addr": "192.0.2.4", "remote_port": 1}),
    (
        "remote_netxml",
        {
            "remote_addr": "netxml.example.org.",
            "remote_proto": "https",
            "remote_user": "user",
            "remote_pass": "netxml-secret",
        },
    ),
    ("remote_snmp", {"remote_addr": "192.0.2.5"}),
    ("dummy", {"dummy_port": "ups-test.dev"}),
]


class Appliance:
    """Run the module against XML while replacing the pfSense write and PHP calls."""

    def __init__(self, path, monkeypatch):
        self.path = path
        self.php_calls = []
        self.writes = 0
        path.write_bytes(FIXTURE.read_bytes())
        monkeypatch.setattr(module_base, "PFSenseModule", self.open_config)
        monkeypatch.setattr(AnsibleModule, "exit_json", exit_json)
        monkeypatch.setattr(AnsibleModule, "fail_json", fail_json)

    def open_config(self, module):
        helper = PFSenseModule.__new__(PFSenseModule)
        helper.module = module
        helper.tree = ET.parse(str(self.path))
        helper.root = helper.tree.getroot()
        helper.debug = io.StringIO()

        def write_config(descr):
            self.writes += 1
            helper.tree.write(str(self.path), encoding="utf-8")

        def phpshell(command):
            self.php_calls.append(command)
            return 0, "", ""

        helper.write_config = write_config
        helper.phpshell = phpshell
        return helper

    def run(self, **params):
        with (
            set_module_args(params),
            pytest.raises((AnsibleExitJson, AnsibleFailJson)) as result,
        ):
            pfsense_ups_settings.main()
        return result.value.args[0]

    def saved(self):
        return PFSenseModule.element_to_dict(ET.parse(str(self.path)).find(CONFIG_PATH))

    def seed(self, **fields):
        tree = ET.parse(str(self.path))
        nut = ET.SubElement(tree.find("installedpackages"), "nut")
        config = ET.SubElement(nut, "config")
        for field, value in fields.items():
            ET.SubElement(config, field).text = value
        tree.write(str(self.path), encoding="utf-8")


@pytest.fixture
def appliance(tmp_path, monkeypatch):
    return Appliance(tmp_path / "config.xml", monkeypatch)


@pytest.mark.parametrize(("mode", "settings"), MODES)
def test_configure_each_mode(appliance, mode, settings):
    params = dict(settings, type=mode)
    if mode != "disabled":
        params["name"] = "test_UPS-01"

    result = appliance.run(**params)
    assert result["changed"]
    assert appliance.saved() == {field: str(value) for field, value in params.items()}
    assert appliance.php_calls == [pfsense_ups_settings.UPS_UPDATE_PHP]
    assert "/usr/local/pkg/nut/nut.inc" in appliance.php_calls[0]
    assert "nut_sync_config();" in appliance.php_calls[0]
    assert appliance.run(**params)["changed"] is False
    assert appliance.writes == 1
    assert len(appliance.php_calls) == 1


@pytest.mark.parametrize(
    ("mode", "settings", "stored"),
    [
        ("remote_nut", dict(remote_user="monitor", remote_pass="secret"), "[2001:db8::5]"),
        ("remote_apcupsd", dict(remote_port=3551), "[2001:db8::5]"),
        ("remote_netxml", dict(remote_proto="https", remote_port=8443), "[2001:db8::5]"),
        ("remote_snmp", {}, "udp6:[2001:db8::5]"),
    ],
)
def test_remote_ipv6_endpoint(appliance, mode, settings, stored):
    params = dict(settings, type=mode, name="rack", remote_addr="2001:0DB8::5")
    before = appliance.path.read_bytes()
    check = appliance.run(**params, _ansible_check_mode=True)
    assert check["changed"]
    assert check["diff"]["after"]["remote_addr"] == stored
    assert appliance.path.read_bytes() == before
    assert not appliance.php_calls
    assert appliance.run(**params)["changed"]
    assert appliance.saved()["remote_addr"] == stored
    assert not appliance.run(**params)["changed"]
    assert not appliance.run(name="rack")["changed"]


def test_migrate_saved_ipv6_endpoint(appliance):
    appliance.seed(type="remote_nut", name="rack", remote_addr="2001:db8::5", remote_user="monitor", remote_pass="secret")
    assert appliance.run(name="rack")["changed"]
    assert appliance.saved()["remote_addr"] == "[2001:db8::5]"
    assert not appliance.run(name="rack")["changed"]


@pytest.mark.parametrize(
    ("mode", "fields"),
    [
        ("local_usb", ("usb_driver",)),
        ("local_serial", ("serial_driver", "serial_port")),
        ("local_generic", ("generic_type", "serial_port")),
        ("remote_nut", ("remote_addr", "remote_user", "remote_pass")),
        ("remote_apcupsd", ("remote_addr",)),
        ("remote_netxml", ("remote_proto", "remote_addr")),
        ("remote_snmp", ("remote_addr",)),
        ("dummy", ("dummy_port",)),
    ],
)
def test_require_mode_specific_settings(appliance, mode, fields):
    result = appliance.run(type=mode)
    assert result["failed"]
    assert all(field in result["msg"] for field in fields + ("name",))
    assert appliance.writes == 0
    assert not appliance.php_calls


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"type": "network"}, "value of type must be one of"),
        ({"name": "two words"}, "name must use only"),
        ({"name": "ups\n"}, "name must be a single line"),
        ({"usb_driver": "apcsmart"}, "value of usb_driver must be one of"),
        ({"serial_driver": "usbhid-ups"}, "value of serial_driver must be one of"),
        ({"serial_port": "/dev/cuaU0.init"}, "serial_port must be"),
        ({"generic_type": -1}, "generic_type must be"),
        ({"generic_type": 23}, "generic_type must be"),
        ({"generic_type": "1.5"}, "generic_type must be"),
        ({"remote_proto": "ftp"}, "value of remote_proto must be one of"),
        ({"remote_addr": "ups.example.org:3493"}, "remote_addr must be"),
        ({"remote_addr": "https://ups.example.org"}, "remote_addr must be"),
        ({"remote_addr": "999.192.0.1"}, "remote_addr must be"),
        ({"remote_addr": "-ups.example.org"}, "remote_addr must be"),
        ({"remote_addr": "ups..example.org"}, "remote_addr must be"),
        ({"remote_port": 0}, "remote_port must be"),
        ({"remote_port": 65536}, "remote_port must be"),
        ({"remote_port": "3493.0"}, "remote_port must be"),
        ({"remote_user": "user\nadmin"}, "remote_user must be a single line"),
        ({"remote_pass": "bad\nsecret"}, "remote_pass must be a single line"),
        ({"dummy_port": "test\nextra"}, "dummy_port must be a single line"),
    ],
)
def test_invalid_input(appliance, kwargs, message):
    result = appliance.run(**kwargs)
    assert result["failed"]
    assert message in result["msg"]
    assert "bad\nsecret" not in repr(result)
    assert appliance.writes == 0
    assert not appliance.php_calls


@pytest.mark.parametrize(
    ("field", "value"),
    [("name", ""), ("remote_addr", ""), ("remote_user", "  "), ("remote_pass", "")],
)
def test_reject_clearing_required_settings(appliance, field, value):
    appliance.seed(
        type="remote_nut",
        name="rack",
        remote_addr="nut",
        remote_user="monitor",
        remote_pass="saved-secret",
    )
    result = appliance.run(**{field: value})
    assert result["failed"]
    assert field in result["msg"]
    assert not appliance.writes


def test_partial_update_disable_and_restore(appliance):
    appliance.seed(
        type="local_generic",
        name="rack",
        generic_type="22",
        serial_port="/dev/cuau7",
        future_field="keep",
    )
    assert appliance.run(email=True)["changed"]
    assert appliance.saved()["email"] == "yes"
    result = appliance.run(email=False)
    assert result["changed"]
    assert "email" not in appliance.saved()
    assert result["diff"]["before"]["email"] == "yes"
    assert "email" not in result["diff"]["after"]
    assert appliance.run(email=False)["changed"] is False
    assert appliance.run(type="disabled")["changed"]
    assert appliance.run(type="local_generic")["changed"]
    assert appliance.saved() == {
        "type": "local_generic",
        "name": "rack",
        "generic_type": "22",
        "serial_port": "/dev/cuau7",
        "future_field": "keep",
    }


def test_validate_saved_settings_when_mode_changes(appliance):
    appliance.seed(
        type="disabled",
        name="rack",
        serial_port="/dev/cuau5",
        serial_driver="not-a-driver",
    )
    assert "serial_driver" in appliance.run(type="local_serial")["msg"]
    assert appliance.writes == 0
    assert appliance.run(type="local_serial", serial_driver="apcsmart")["changed"]


def test_clear_optional_remote_port(appliance):
    appliance.seed(type="remote_apcupsd", name="rack", remote_addr="ups", remote_port="4000")
    assert appliance.run(remote_port="")["changed"]
    assert appliance.saved()["remote_port"] == ""
    assert appliance.run(remote_port="")["changed"] is False


def test_snippets_use_pfSense_encoding_and_hide_secrets(appliance):
    snippets = {
        "extra_args": "community=private-community\r\n  snmp_version=v2c",
        "upsmon_conf": "MONITOR rack@server 1 user monitor-secret secondary",
        "ups_conf": " pollinterval = 5\r\n# café\r\n",
        "upsd_conf": "LISTEN 192.0.2.1",
        "upsd_users": "[monitor]\npassword=users-secret",
    }
    result = appliance.run(type="remote_snmp", name="rack", remote_addr="ups", **snippets)
    assert result["changed"]
    saved = appliance.saved()
    for field, value in snippets.items():
        expected = value.replace("\r\n", "\n").strip()
        encoded = base64.b64encode(expected.encode("utf-8")).decode("ascii")
        assert saved[field] == encoded
        if field in ("extra_args", "upsmon_conf", "upsd_users"):
            assert result["diff"]["after"][field] == "VALUE_SPECIFIED_IN_NO_LOG_PARAMETER"
            assert encoded not in repr(result)
            assert value not in repr(result)
        else:
            assert result["diff"]["after"][field] == expected

    assert appliance.run(**snippets)["changed"] is False
    cleared = {field: "" for field in snippets}
    assert appliance.run(**cleared)["changed"]
    assert all(appliance.saved()[field] == "" for field in snippets)
    assert appliance.run(**cleared)["changed"] is False


def test_saved_password_is_redacted_on_unrelated_update(appliance):
    appliance.seed(
        type="remote_nut",
        name="rack",
        remote_addr="ups",
        remote_user="monitor",
        remote_pass="saved-secret",
    )
    result = appliance.run(email=True)
    assert result["changed"]
    assert "saved-secret" not in repr(result)
    assert appliance.saved()["remote_pass"] == "saved-secret"
    result = appliance.run(remote_pass="replacement-secret")
    assert result["changed"]
    assert "replacement-secret" not in repr(result)
    assert "saved-secret" not in repr(result)
    assert appliance.saved()["remote_pass"] == "replacement-secret"


def test_legacy_package_settings_are_preserved_and_secrets_redacted(appliance):
    appliance.seed(monitor="remote", remotepass="legacy-password", snmpcommunity="legacy-community")
    result = appliance.run(type="disabled")
    assert result["changed"]
    assert appliance.saved()["monitor"] == "remote"
    assert appliance.saved()["remotepass"] == "legacy-password"
    assert "legacy-password" not in repr(result)
    assert "legacy-community" not in repr(result)


def test_malformed_saved_snippet_does_not_break_diff(appliance):
    appliance.seed(type="disabled", ups_conf="not base64!")
    result = appliance.run(ups_conf="pollinterval = 5")
    assert result["changed"]
    assert result["diff"]["before"]["ups_conf"] == "<invalid encoded NUT configuration>"
    assert result["diff"]["after"]["ups_conf"] == "pollinterval = 5"


def test_check_mode(appliance):
    original = appliance.path.read_bytes()
    result = appliance.run(type="local_usb", name="rack", usb_driver="usbhid-ups", _ansible_check_mode=True)
    assert result["changed"]
    assert result["diff"]["after"]["usb_driver"] == "usbhid-ups"
    assert appliance.path.read_bytes() == original
    assert appliance.writes == 0
    assert not appliance.php_calls
    assert appliance.run(type="local_usb", _ansible_check_mode=True)["failed"]


def test_no_options(appliance):
    assert appliance.run()["changed"] is False
    assert appliance.writes == 0
    assert not appliance.php_calls


def test_package_must_be_installed(appliance):
    appliance.path.write_text("<pfsense><installedpackages /></pfsense>", encoding="utf-8")
    result = appliance.run(type="disabled")
    assert result["failed"]
    assert "Unable to find package nut" in result["msg"]
    assert appliance.writes == 0
    assert not appliance.php_calls
