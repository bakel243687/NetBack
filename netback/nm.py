"""NetworkManager operations on the system bus. GI is optional for observation."""
import ipaddress
import sys

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
DEVICE = NM + ".Device"


class NetworkManager:
    def __init__(self, device):
        from gi.repository import Gio, GLib
        self.gio = Gio
        self.variant = GLib.Variant
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.device = device
        self.dns_version = None
        self.path = self.call(ROOT, NM, "GetDeviceByIpIface", "(s)", (device,)).unpack()[0]

    def call(self, path, interface, method, signature, args):
        timeout_ms = 25000 if method == "CheckpointCreate" else 4000
        return self.bus.call_sync(NM, path, interface, method, self.variant(signature, args),
                                  None, self.gio.DBusCallFlags.NONE, timeout_ms, None)

    def activated(self):
        reply = self.call(self.path, "org.freedesktop.DBus.Properties", "Get",
                          "(ss)", (DEVICE, "State"))
        return reply.unpack()[0] == 100  # NM_DEVICE_STATE_ACTIVATED

    def snapshot(self):
        reply = self.call(self.path, DEVICE, "GetAppliedConnection", "(u)", (0,))
        settings = {}
        # Keep each property's GVariant type, including nested and empty arrays.
        groups = reply.get_child_value(0)
        for i in range(groups.n_children()):
            entry = groups.get_child_value(i)
            fields = entry.get_child_value(1)
            props = {}
            for j in range(fields.n_children()):
                item = fields.get_child_value(j)
                props[item.get_child_value(0).unpack()] = item.get_child_value(1).get_variant()
            settings[entry.get_child_value(0).unpack()] = props
        return settings, reply.get_child_value(1).unpack()

    def checkpoint(self):
        def prop(path, interface, name):
            return self.call(path, "org.freedesktop.DBus.Properties", "Get", "(ss)",
                             (interface, name)).unpack()[0]

        for existing in prop(ROOT, NM, "Checkpoints"):
            if self.path in prop(existing, NM + ".Checkpoint", "Devices"):
                raise RuntimeError(f"{self.device} is covered by {existing}. Check for an ongoing repair. Wait for that checkpoint "
                                   "to finish before retrying. No repair was applied.")
        try:
            return self.call(ROOT, NM, "CheckpointCreate", "(aouu)", ([self.path], 90, 0)).unpack()[0]
        except Exception as exc:
            raise RuntimeError(f"CheckpointCreate was not confirmed ({exc}). No repair was applied. "
                               "A checkpoint may still exist (requested lifetime 90 seconds). Wait for it to clear before retrying.") from exc

    def apply(self, settings, version, servers):
        settings = {group: dict(props) for group, props in settings.items()}
        ip4 = settings["ipv4"]
        if "dns-data" in ip4:
            ip4.pop("dns", None)
            ip4["dns-data"] = self.variant("as", servers)
        else:
            values = [int.from_bytes(ipaddress.IPv4Address(s).packed, sys.byteorder) for s in servers]
            ip4["dns"] = self.variant("au", values)
        ip4["ignore-auto-dns"] = self.variant("b", True)
        self.call(self.path, DEVICE, "Reapply", "(a{sa{sv}}tu)", (settings, version, 0))
        # Record the actual version before a QA adapter can raise or exit.
        applied, serial = self.snapshot()
        if serial and serial != version and applied["connection"]["uuid"] == settings["connection"]["uuid"]:
            self.dns_version = serial

    def restore_dns(self, original, servers):
        """Undo our own DNS change on the active link without cycling the profile."""
        if not self.dns_version or not self.activated():
            return False
        current, version = self.snapshot()
        if version != self.dns_version:
            return False
        ipv4 = current["ipv4"]
        if "dns-data" in ipv4:
            active = ipv4["dns-data"].unpack()
        else:
            active = [str(ipaddress.IPv4Address(n.to_bytes(4, sys.byteorder)))
                      for n in ipv4["dns"].unpack()]
        if active != servers or not ipv4["ignore-auto-dns"].unpack():
            return False
        # Reject changes to routes, profile identity or any other unrelated field.
        restored = dict(current)
        restored["ipv4"] = dict(ipv4)
        for field in ("dns", "dns-data", "ignore-auto-dns"):
            restored["ipv4"].pop(field, None)
            if field in original["ipv4"]:
                restored["ipv4"][field] = original["ipv4"][field]
        if restored != original:
            return False
        self.call(self.path, DEVICE, "Reapply", "(a{sa{sv}}tu)", (restored, version, 0))
        self.dns_version = None
        return True

    def reactivate(self, profile):
        settings = self.call(ROOT + "/Settings", NM + ".Settings", "GetConnectionByUuid",
                             "(s)", (profile,)).unpack()[0]
        self.call(ROOT, NM, "ActivateConnection", "(ooo)", (settings, self.path, "/"))

    def commit(self, checkpoint):
        self.call(ROOT, NM, "CheckpointDestroy", "(o)", (checkpoint,))

    def rollback(self, checkpoint):
        result, = self.call(ROOT, NM, "CheckpointRollback", "(o)", (checkpoint,)).unpack()
        return result.get(self.path) == 0
