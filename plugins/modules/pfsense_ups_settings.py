#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Orion Poplawski <orion@nwra.com>
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: pfsense_ups_settings
short_description: Manage pfSense NUT UPS settings
version_added: "0.1.0"
description:
  - Manage the settings of the Network UPS Tools (NUT) package on pfSense.
  - Omitted options retain their saved values, including settings for inactive UPS types.
  - Change output redacts the remote password and snippets that commonly contain credentials.
requirements:
  - The pfSense NUT package must be installed.
options:
  type:
    description:
      - UPS connection type.
      - When no type is saved, monitoring is disabled until a type is set.
    choices: [disabled, local_usb, local_serial, local_generic, remote_nut, remote_apcupsd, remote_netxml, remote_snmp, dummy]
    type: str
  name:
    description:
      - UPS name. Use ASCII letters, digits, underscores, and hyphens.
      - Required for every enabled type. For O(type=remote_nut), use the name configured on the remote server.
    type: str
  email:
    description: Enable UPS event notifications using the pfSense notification settings.
    type: bool
  usb_driver:
    description: USB driver. Required for O(type=local_usb).
    choices: [usbhid-ups, apc_modbus, bcmxcp_usb, blazer_usb, nutdrv_atcl_usb, nutdrv_qx, richcomm_usb, riello_usb, tripplite_usb]
    type: str
  serial_driver:
    description: Serial driver. Required for O(type=local_serial).
    choices:
      - adelsystem_cbi
      - al175
      - apc_modbus
      - apcsmart
      - bcmxcp
      - belkin
      - belkinunv
      - bestfcom
      - bestfortress
      - bestuferrups
      - bestups
      - blazer_ser
      - etapro
      - everups
      - gamatronic
      - generic_modbus
      - huawei-ups2000
      - isbmex
      - ivtscd
      - liebert
      - liebert-esp2
      - masterguard
      - metasys
      - mge-shut
      - mge-utalk
      - microdowell
      - microsol-apc
      - nutdrv_siemens-sitop
      - nutdrv_qx
      - oneac
      - optiups
      - phoenixcontact_modbus
      - powercom
      - powerpanel
      - rhino
      - riello_ser
      - safenet
      - sms_ser
      - socomec_jbus
      - solis
      - tripplite
      - tripplitesu
      - upscode2
      - victronups
    type: str
  serial_port:
    description:
      - Serial device on the firewall, such as C(/dev/cuau0) or C(/dev/cuaU0).
      - Required for O(type=local_serial) and O(type=local_generic).
    type: str
  generic_type:
    description: Generic UPS cable type from 0 through 22. Required for O(type=local_generic).
    type: str
  remote_proto:
    description: Protocol for O(type=remote_netxml), where it is required.
    choices: [http, https]
    type: str
  remote_addr:
    description:
      - Remote IPv4 address, IPv6 address, or hostname. Required for all remote types.
      - IPv6 literals are stored in the format required by the selected driver.
    type: str
  remote_port:
    description:
      - Optional port number from 1 through 65535 for O(type=remote_nut), O(type=remote_apcupsd), and O(type=remote_netxml).
      - Pass an empty string to use the package's default port.
    type: str
  remote_user:
    description: Remote username. Required for O(type=remote_nut) and optional for O(type=remote_netxml).
    type: str
  remote_pass:
    description: Remote password. Required for O(type=remote_nut) and optional for O(type=remote_netxml).
    type: str
  dummy_port:
    description: Port value for the NUT dummy driver, such as a simulation file. Required for O(type=dummy).
    type: str
  extra_args:
    description:
      - Additional NUT driver directives, one per line. The package uses them in modes that run a driver.
      - Pass an empty string to clear the directives.
    type: str
  upsmon_conf:
    description:
      - Additional directives for C(upsmon.conf) in any enabled mode.
      - Pass an empty string to clear the directives.
    type: str
  ups_conf:
    description:
      - Additional global directives for C(ups.conf) in modes that run a driver.
      - Pass an empty string to clear the directives.
    type: str
  upsd_conf:
    description:
      - Additional directives for C(upsd.conf) in modes that run a driver.
      - Pass an empty string to clear the directives.
    type: str
  upsd_users:
    description:
      - Additional entries for C(upsd.users) in modes that run a driver.
      - Pass an empty string to clear the entries.
    type: str
attributes:
  check_mode:
    description: Predict changes without writing configuration or syncing NUT.
    support: full
  diff_mode:
    description: Show the saved and proposed settings with sensitive values redacted.
    support: full
author: Orion Poplawski (@opoplawski)
"""

EXAMPLES = r"""
- name: Monitor a local USB UPS
  pfsensible.nut.pfsense_ups_settings:
    type: local_usb
    name: firewall-ups
    email: true
    usb_driver: usbhid-ups
    upsmon_conf: |
      POLLFREQ 10
      POLLFREQALERT 5

- name: Monitor a UPS on a remote NUT server
  pfsensible.nut.pfsense_ups_settings:
    type: remote_nut
    name: rack-ups
    remote_addr: ups.example.net
    remote_user: upsmon
    remote_pass: "{{ vault_nut_password }}"

- name: Disable UPS monitoring
  pfsensible.nut.pfsense_ups_settings:
    type: disabled
"""

RETURN = r"""
commands:
  description: Commands describing the configuration changes.
  returned: always
  type: list
  elements: str
  sample: ["update ups_settings ups_setting set email=True"]
"""

import base64
import ipaddress
import re

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pfsensible.core.plugins.module_utils.module_config_base import (
    PFSenseModuleConfigBase,
)

MODE_FIELDS = {
    "disabled": (),
    "local_usb": ("usb_driver",),
    "local_serial": ("serial_driver", "serial_port"),
    "local_generic": ("generic_type", "serial_port"),
    "remote_nut": ("remote_addr", "remote_user", "remote_pass"),
    "remote_apcupsd": ("remote_addr",),
    "remote_netxml": ("remote_proto", "remote_addr"),
    "remote_snmp": ("remote_addr",),
    "dummy": ("dummy_port",),
}

UPS_SETTING_ARGUMENT_SPEC = dict(
    type=dict(type="str", choices=list(MODE_FIELDS)),
    name=dict(type="str"),
    email=dict(type="bool"),
    usb_driver=dict(
        type="str",
        choices=[
            "usbhid-ups",
            "apc_modbus",
            "bcmxcp_usb",
            "blazer_usb",
            "nutdrv_atcl_usb",
            "nutdrv_qx",
            "richcomm_usb",
            "riello_usb",
            "tripplite_usb",
        ],
    ),
    serial_driver=dict(
        type="str",
        choices=[
            "adelsystem_cbi",
            "al175",
            "apc_modbus",
            "apcsmart",
            "bcmxcp",
            "belkin",
            "belkinunv",
            "bestfcom",
            "bestfortress",
            "bestuferrups",
            "bestups",
            "blazer_ser",
            "etapro",
            "everups",
            "gamatronic",
            "generic_modbus",
            "huawei-ups2000",
            "isbmex",
            "ivtscd",
            "liebert",
            "liebert-esp2",
            "masterguard",
            "metasys",
            "mge-shut",
            "mge-utalk",
            "microdowell",
            "microsol-apc",
            "nutdrv_siemens-sitop",
            "nutdrv_qx",
            "oneac",
            "optiups",
            "phoenixcontact_modbus",
            "powercom",
            "powerpanel",
            "rhino",
            "riello_ser",
            "safenet",
            "sms_ser",
            "socomec_jbus",
            "solis",
            "tripplite",
            "tripplitesu",
            "upscode2",
            "victronups",
        ],
    ),
    serial_port=dict(type="str"),
    generic_type=dict(type="str"),
    remote_proto=dict(type="str", choices=["http", "https"]),
    remote_addr=dict(type="str"),
    remote_port=dict(type="str"),
    remote_user=dict(type="str"),
    remote_pass=dict(type="str", no_log=True),
    dummy_port=dict(type="str"),
    extra_args=dict(type="str", no_log=True),
    upsmon_conf=dict(type="str", no_log=True),
    ups_conf=dict(type="str"),
    upsd_conf=dict(type="str"),
    upsd_users=dict(type="str", no_log=True),
)

UPS_UPDATE_PHP = r"""
require_once('/usr/local/pkg/nut/nut.inc');
nut_sync_config();
"""

CONFIG_SNIPPETS = ("extra_args", "upsmon_conf", "ups_conf", "upsd_conf", "upsd_users")
SENSITIVE_FIELDS = tuple(field for field, spec in UPS_SETTING_ARGUMENT_SPEC.items() if spec.get("no_log"))
REDACTED = "VALUE_SPECIFIED_IN_NO_LOG_PARAMETER"
OPTIONAL_REMOTE_FIELDS = {
    "remote_nut": ("remote_port",),
    "remote_apcupsd": ("remote_port",),
    "remote_netxml": ("remote_port", "remote_user", "remote_pass"),
}


def encode_snippet(_module, field, params, obj):
    """Normalize the text as pfSense does before saving its text areas."""
    text = params[field].replace("\r\n", "\n").strip(" \t\n\r\v\0")
    obj[field] = base64.b64encode(text.encode("utf-8")).decode("ascii")


def valid_remote_address(value):
    """Accept IP literals and pfSense-style unqualified or fully qualified hostnames."""
    try:
        ipaddress.ip_address(value)
        return "%" not in value
    except ValueError:
        host = value[:-1] if value.endswith(".") else value
        labels = host.split(".")
        if len(labels) == 1 and host != value:
            return False
        if len(labels) > 1 and all(re.fullmatch(r"[0-9]+", label) for label in labels):
            return False
        return len(host) <= 253 and all(re.fullmatch(r"[a-zA-Z0-9_](?:[a-zA-Z0-9_-]{0,61}[a-zA-Z0-9_])?", label) for label in labels)


def remote_ipv6_literal(value):
    """Read a bare literal or one already formatted for a NUT driver."""
    address = value[5:] if value.startswith("udp6:[") else value
    address = address[1:-1] if address.startswith("[") and address.endswith("]") else address
    try:
        if "%" not in address:
            return ipaddress.IPv6Address(address)
    except ValueError:
        pass
    return None


def decimal_in_range(value, minimum, maximum):
    if not re.fullmatch(r"[0-9]+", value):
        return False
    significant_digits = value.lstrip("0") or "0"
    return len(significant_digits) <= len(str(maximum)) and minimum <= int(significant_digits) <= maximum


class PFSenseUPSSettingModule(PFSenseModuleConfigBase):
    """Manage the NUT package's UPS settings."""

    @staticmethod
    def get_argument_spec():
        return UPS_SETTING_ARGUMENT_SPEC

    def __init__(self, module, pfsense=None):
        super(PFSenseUPSSettingModule, self).__init__(
            module,
            pfsense,
            package="nut",
            root="nut",
            node="config",
            create_root=True,
            arg_route={field: dict(parse=encode_snippet) for field in CONFIG_SNIPPETS},
            bool_values={"email": (None, "yes")},
            update_php=UPS_UPDATE_PHP,
        )
        self.name = "pfsense_ups_settings"

    def _params_to_obj(self):
        obj = super(PFSenseUPSSettingModule, self)._params_to_obj()
        mode = obj.get("type", "disabled")
        if not isinstance(mode, str) or mode not in MODE_FIELDS:
            self.module.fail_json(msg="Set type to a supported UPS type to replace the saved type")

        required_fields = MODE_FIELDS[mode]
        if mode != "disabled":
            required_fields += ("name",)
        missing = []
        for field in required_fields:
            value = obj.get(field)
            # PHP treats the string "0" as empty when checking these fields.
            php_empty = field in ("name", "dummy_port", "remote_user", "remote_pass") and value == "0"
            if not isinstance(value, str) or not value.strip() or php_empty:
                missing.append(field)
        if missing:
            self.module.fail_json(msg="type={0} requires {1}".format(mode, ", ".join(missing)))

        active_fields = required_fields + OPTIONAL_REMOTE_FIELDS.get(mode, ())
        for field in self.argument_spec:
            if field in ("type", "email") or field in CONFIG_SNIPPETS:
                continue
            if field in active_fields or self.params.get(field) is not None:
                self._validate_setting(field, obj.get(field, ""))
        if "remote_addr" in active_fields:
            address = remote_ipv6_literal(obj["remote_addr"])
            if address is not None:
                # The package uses remote_addr verbatim when constructing driver endpoints.
                prefix = "udp6:" if mode == "remote_snmp" else ""
                obj["remote_addr"] = f"{prefix}[{address}]"
        return obj

    def _validate_setting(self, field, value):
        if value == "":
            return
        if not isinstance(value, str) or re.search(r"[\x00-\x1f\x7f]", value):
            self.module.fail_json(msg="{0} must be a single line without control characters".format(field))
        choices = self.argument_spec[field].get("choices")
        if choices and value not in choices:
            self.module.fail_json(msg="{0} must be one of: {1}".format(field, ", ".join(choices)))
        if field == "name" and (value == "0" or not re.fullmatch(r"[a-zA-Z0-9_-]+", value)):
            self.module.fail_json(msg="name must use only letters, digits, underscores, and hyphens and cannot be 0")
        if field == "serial_port" and not re.fullmatch(r"/dev/cua[uU][0-9]+", value):
            self.module.fail_json(msg="serial_port must be a pfSense serial device such as /dev/cuau0 or /dev/cuaU0")
        if field == "generic_type" and not decimal_in_range(value, 0, 22):
            self.module.fail_json(msg="generic_type must be an integer from 0 through 22")
        if field == "remote_addr" and remote_ipv6_literal(value) is None and not valid_remote_address(value):
            self.module.fail_json(msg="remote_addr must be a valid IP address or hostname")
        if field == "remote_port" and not decimal_in_range(value, 1, 65535):
            self.module.fail_json(msg="remote_port must be a port number from 1 through 65535")

    def format_cli_field(self, after, field, *args, **kwargs):
        if field in SENSITIVE_FIELDS and field in after:
            after = dict(after, **{field: REDACTED})
        return super(PFSenseUPSSettingModule, self).format_cli_field(after, field, *args, **kwargs)

    def _run_post(self):
        for side, values in self.diff.items():
            display = values.copy()
            for field in SENSITIVE_FIELDS + ("remotepass", "snmpcommunity"):
                if field in display:
                    display[field] = REDACTED
            for field in ("ups_conf", "upsd_conf"):
                if field in display:
                    try:
                        display[field] = base64.b64decode(display[field], validate=True).decode("utf-8")
                    except (TypeError, ValueError):
                        display[field] = "<invalid encoded NUT configuration>"
            self.diff[side] = display

    @staticmethod
    def _get_obj_name():
        return "ups_setting"


def main():
    module = AnsibleModule(argument_spec=UPS_SETTING_ARGUMENT_SPEC, supports_check_mode=True)
    pfmodule = PFSenseUPSSettingModule(module)
    pfmodule.run(module.params)
    pfmodule.commit_changes()


if __name__ == "__main__":
    main()
