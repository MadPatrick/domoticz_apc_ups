#!/usr/bin/env python
# ORIGINAL AUTHOR Joerek van Gaalen
# Modified by MadPatrick
# Version 1.0.1 - Reuse registered custom icons

"""
<plugin key="APCUPS" name="APC UPS" author="Joerek van Gaalen" version="1.8.0" externallink="https://github.com/jgaalen/domoticz-apc-ups-plugin" wikilink="https://github.com/MadPatrick/domoticz_apc_ups" >
    <description>
        <h2>APC UPS</h2>
        <p><strong>Version:</strong> 1.8.0</p>
        <p>Monitors an APC UPS through apcupsd and exposes its status and measurements in Domoticz.</p>
        <h3>Features</h3>
        <ul>
            <li>UPS status, model, serial number, firmware and operating mode.</li>
            <li>Input, battery and transfer voltage measurements.</li>
            <li>Load, battery charge, remaining runtime and battery history.</li>
            <li>Transfer, self-test and runtime statistics.</li>
        </ul>
        <h3>Configuration</h3>
        <p>Enter the apcupsd host and port. The access path must point to the local <code>apcaccess</code> executable.</p>
    </description>
    <params>
        <param field="Address" label="IP Address" width="200px" required="true" default="127.0.0.1">
            <description>
                <h4 style="margin:4px 0 6px 0;">Connection</h4>
            </description>
        </param>
        <param field="Port" label="Port" width="40px" required="true" default="3551"/>
        <param field="ReadingInterval" label="Reading Interval (sec)" width="40px" required="true" default="10">
            <description>
                <h4 style="margin:14px 0 6px 0; border-top:1px solid #ccc; padding-top:8px;">Polling</h4>
            </description>
        </param>
        <param field="ApcAccessPath" label="APC Access Path" width="200px" required="true" default="/sbin/apcaccess" />
        <param field="EnableDebug" type="boolean" label="Debug" default="false">
            <description>
                <h4 style="margin:14px 0 6px 0; border-top:1px solid #ccc; padding-top:8px;">Logging</h4>
            </description>
        </param>
    </params>
</plugin>"""

import Domoticz
import subprocess
import os

def ReadMigratedParameter(field, legacy_field, default=""):
    """Read a named setting, falling back to its former ModeX field.

    Empty defaults on the new settings make existing Domoticz hardware
    configurations continue to work until they are saved with the new
    field names.
    """
    raw = Parameters.get(field, "")
    if raw is None or str(raw).strip() == "":
        raw = Parameters.get(legacy_field, "")
    if raw is None or str(raw).strip() == "":
        return default
    return raw

def ReadMigratedBooleanParameter(field, legacy_field, default=False, extra_truthy=()):
    raw = ReadMigratedParameter(field, legacy_field, "true" if default else "false")
    truthy = {"true", "1", "yes", "on"} | {v.lower() for v in extra_truthy}
    return str(raw).strip().lower() in truthy

def DebugLog(message):
    try:
        if ReadMigratedBooleanParameter("EnableDebug", "Mode3", False):
            Domoticz.Debug(message)
    except Exception:
        pass

# Device definities
# Used: 1 = zichtbaar in Domoticz, 0 = verborgen
values = {
    'STATUS':    {'dname': 'Status',                    'dunit':  1, 'dtype': 243, 'dsubtype': 19, 'Used': 1},
    'LINEV':     {'dname': 'Line Voltage',              'dunit':  2, 'dtype': 243, 'dsubtype':  8, 'Used': 1},
    'LOADPCT':   {'dname': 'Load Percentage',           'dunit':  3, 'dtype': 243, 'dsubtype':  6, 'options': {'Custom': '1;%'},       'Used': 1},
    'BCHARGE':   {'dname': 'Battery Charge',            'dunit':  4, 'dtype': 243, 'dsubtype':  6, 'options': {'Custom': '1;%'},       'Used': 1},
    'MODEL':     {'dname': 'Model',                     'dunit':  5, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'SERIALNO':  {'dname': 'Serial Number',             'dunit':  6, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'BATTV':     {'dname': 'Battery Voltage',           'dunit':  7, 'dtype': 243, 'dsubtype':  8, 'Used': 0},
    'NOMBATTV':  {'dname': 'Nominal Battery Voltage',   'dunit':  8, 'dtype': 243, 'dsubtype':  8, 'Used': 0},
    'BATTDATE':  {'dname': 'Battery Date',              'dunit':  9, 'dtype': 243, 'dsubtype': 19, 'Used': 1},
    'SELFTEST':  {'dname': 'Last Self Test',            'dunit': 10, 'dtype': 243, 'dsubtype': 19, 'Used': 1},
    'LASTXFER':  {'dname': 'Last Transfer Reason',      'dunit': 11, 'dtype': 243, 'dsubtype': 19, 'Used': 1},
    'NOMPOWER':  {'dname': 'Nominal UPS Power',         'dunit': 12, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;W'},    'Used': 1},
    'TIMELEFT':  {'dname': 'Time Left on Battery',      'dunit': 13, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;MIN'}, 'Used': 1},
    'NUMXFERS':  {'dname': 'Number of Transfers',       'dunit': 14, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;times'},   'Used': 1},
    'TONBATT':   {'dname': 'Time on Battery',           'dunit': 15, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;MIN'}, 'Used': 1},
    'CUMONBATT': {'dname': 'Cumulative Time on Battery','dunit': 16, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;MIN'}, 'Used': 1},
    'UPSNAME':   {'dname': 'UPS Name',                  'dunit': 17, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'CABLE':     {'dname': 'Cable Type',                'dunit': 18, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'FIRMWARE':  {'dname': 'Firmware',                  'dunit': 19, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'UPSMODE':   {'dname': 'UPS Mode',                  'dunit': 20, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'STARTTIME': {'dname': 'UPS Start Time',            'dunit': 21, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'MINTIMEL':  {'dname': 'Minimum Battery Time',      'dunit': 22, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;MIN'}, 'Used': 0},
    'MAXTIME':   {'dname': 'Maximum Battery Time',      'dunit': 23, 'dtype': 243, 'dsubtype': 31, 'options': {'Custom': '1;MIN'}, 'Used': 0},
    'SENSE':     {'dname': 'Voltage Sense',             'dunit': 24, 'dtype': 243, 'dsubtype': 19, 'Used': 0},
    'LOTRANS':   {'dname': 'Low Transfer Voltage',      'dunit': 25, 'dtype': 243, 'dsubtype':  8, 'Used': 1},
    'HITRANS':   {'dname': 'High Transfer Voltage',     'dunit': 26, 'dtype': 243, 'dsubtype':  8, 'Used': 1},
    'NOMINV':    {'dname': 'Nominal Input Voltage',     'dunit': 27, 'dtype': 243, 'dsubtype':  8, 'Used': 0},
}

def UpdateDevice(Unit, nValue, sValue, BatteryLevel=None):
    if Unit in Devices:
        dev = Devices[Unit]
        if (dev.nValue != nValue) or (dev.sValue != str(sValue)) or \
           (BatteryLevel is not None and dev.BatteryLevel != BatteryLevel):
            kwargs = {"nValue": nValue, "sValue": str(sValue)}
            if BatteryLevel is not None:
                kwargs["BatteryLevel"] = int(BatteryLevel)
            dev.Update(**kwargs)
            DebugLog(f"Device {dev.Name} (Unit {Unit}) updated.")

def SetStatusError(message):
    try:
        UpdateDevice(values['STATUS']['dunit'], 0, message)
    except Exception as err:
        Domoticz.Error(f"Failed to update status device: {err}")

class DeviceIcons:
    def __init__(self):
        self.imageID = 0

    def load(self):
        # The zip file on disk keeps its historical short name, but the
        # icon's Base (in icons.txt, used as the Images dict key) must start
        # with this plugin's key ("APCUPS") - Domoticz only loads a plugin's
        # pre-existing custom icons into Images at startup when
        # Base LIKE '<PluginKey>%'. The short "UPS" Base used before didn't
        # satisfy that, so Images never contained it on restart and it was
        # silently recreated (and re-logged as "created") every single time
        # instead of found.
        _ZIP_FILE = "UPS"
        _IMAGE = "APCUPS"
        existing_image = next(
            (image for name, image in Images.items()
             if str(name).casefold() == _IMAGE.casefold()),
            None,
        )
        if existing_image is not None:
            self.imageID = existing_image.ID
            Domoticz.Log(f"Icons found in database (ImageID={self.imageID}).")
            return

        try:
            Domoticz.Image(_ZIP_FILE + ".zip").Create()
        except Exception as e:
            Domoticz.Error(f"Failed to load icon pack '{_ZIP_FILE}.zip': {e}")
            return
        created_image = next(
            (image for name, image in Images.items()
             if str(name).casefold() == _IMAGE.casefold()),
            None,
        )
        if created_image is not None:
            self.imageID = created_image.ID
            Domoticz.Log("Icons created and loaded.")
        else:
            Domoticz.Log(f"Unable to load icon pack '{_ZIP_FILE}.zip', continuing without custom icon")

    def create_device(self, val):
        Domoticz.Device(
            Name=val['dname'],
            Unit=val['dunit'],
            Type=val['dtype'],
            Subtype=val['dsubtype'],
            Used=val.get('Used', 0),
            Options=val.get('options', {}),
            Image=self.imageID
        ).Create()

    def apply(self):
        if not self.imageID:
            return
        for device in Devices.values():
            if device.Image != self.imageID:
                device.Update(nValue=device.nValue, sValue=device.sValue, Image=self.imageID)

_icons = DeviceIcons()

def onStart():
    Domoticz.Log(f"APC UPS Plugin started - version {Parameters['Version']}")
    try:
        Domoticz.Debugging(1 if ReadMigratedBooleanParameter("EnableDebug", "Mode3", False) else 0)
    except Exception:
        pass

    _icons.load()

    for key, val in values.items():
        if val['dunit'] not in Devices:
            try:
                _icons.create_device(val)
            except Exception as e:
                Domoticz.Error(f"Failed to create device {val['dname']}: {e}")

    _icons.apply()

    try:
        interval = int(ReadMigratedParameter("ReadingInterval", "Mode1", "10"))
        if interval < 1:
            Domoticz.Error("ReadingInterval below 1s, using 1s")
            interval = 1
        Domoticz.Heartbeat(interval)
    except (ValueError, TypeError):
        Domoticz.Error("ReadingInterval is invalid, using default 10s")
        Domoticz.Heartbeat(10)

def ParseBatteryLevel(raw_charge):
    if raw_charge is None:
        return None
    try:
        clean_charge = ''.join(c for c in str(raw_charge) if c.isdigit() or c == '.')
        if clean_charge == "":
            return None
        return max(0, min(100, int(float(clean_charge))))
    except (ValueError, TypeError):
        return None

def onHeartbeat():
    path = str(ReadMigratedParameter("ApcAccessPath", "Mode2", "")).strip()
    if not path:
        Domoticz.Error("APC Access Path is empty. Please check plugin settings!")
        SetStatusError("apcaccess path missing")
        return
    if not os.path.exists(path):
        Domoticz.Error(f"'{path}' not found. Please check 'APC Access Path' in settings!")
        SetStatusError("apcaccess not found")
        return
    if not os.access(path, os.X_OK):
        Domoticz.Error(f"'{path}' is not executable. Please check permissions!")
        SetStatusError("apcaccess not executable")
        return

    try:
        res = subprocess.check_output(
            [path, '-u', '-h', f"{Parameters['Address']}:{Parameters['Port']}"],
            encoding='utf-8',
            errors='replace',
            timeout=5,
            stderr=subprocess.STDOUT
        )

        parsed_data = {}
        for line in res.strip().splitlines():
            key, sep, val = line.partition(':')
            if not sep:
                continue
            parsed_data[key.strip()] = val.strip()

        batt_level = ParseBatteryLevel(parsed_data.get('BCHARGE'))

        for key, config in values.items():
            if key not in parsed_data:
                continue

            raw_val = parsed_data[key]
            if raw_val.upper() in ('N/A', 'NONE', ''):
                continue

            if config['dsubtype'] != 19:
                clean_val = raw_val.split()[0]
                if key in ('TONBATT', 'CUMONBATT', 'MAXTIME'):
                    try:
                        clean_val = str(round(float(clean_val) / 60, 2))
                    except (ValueError, TypeError):
                        pass
            else:
                clean_val = raw_val

            UpdateDevice(config['dunit'], 0, clean_val, BatteryLevel=batt_level)

    except subprocess.TimeoutExpired:
        SetStatusError("Connection timeout")
        Domoticz.Error("Connection Timeout: UPS via apcaccess unreachable")
    except subprocess.CalledProcessError as e:
        SetStatusError("apcaccess error")
        Domoticz.Error(f"apcaccess returned error (exit {e.returncode}): {e.output}")
    except Exception as err:
        SetStatusError("Plugin error")
        Domoticz.Error(f"Unexpected error in onHeartbeat: {err}")

def onStop():
    Domoticz.Log("APC UPS Plugin stopped.")
