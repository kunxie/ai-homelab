"""Run the Tailscale sharing role on a simulated Mac."""
import json
import unittest

from simulated_mac import ANSIBLE, SimulatedMac

TARGET = "http://127.0.0.1:3000"


def site(target=TARGET):
    return {"Handlers": {"/": {"Proxy": target}}}


class TailscaleShare(SimulatedMac):
    def share(self, port=443, enabled=True, **options):
        playbook = self.home / "share.yml"
        playbook.write_text(json.dumps([{"hosts": "macmini", "gather_facts": False, "tasks": [
            {"include_role": {"name": str(ANSIBLE / "roles/tailscale_share")}}]}]))
        return self.apply(playbook=str(playbook), share_name="Grafana", share_target=TARGET,
                          share_port=port, share_enabled=enabled, **options)

    def shares(self):
        return json.loads((self.home / "shares.json").read_text())

    def test_service_is_shared_once_and_can_be_unshared(self):
        self.share()
        self.assertEqual(self.shares()["Web"], {"mini.example.ts.net:443": site()})
        self.assertIn("changed=0 ", self.share())
        self.share(enabled=False)
        self.assertEqual(self.shares()["Web"], {})
        self.assertEqual(self.tailscale_actions(), ["share 443", "unshare 443"])

    def test_new_port_replaces_the_old_one_and_leaves_other_services_alone(self):
        other = {"mini.example.ts.net:5000": site("http://127.0.0.1:1")}
        (self.home / "shares.json").write_text(json.dumps({"TCP": {"5000": {"HTTPS": True}}, "Web": other}))
        self.share(443)
        self.share(8443)
        self.assertEqual(self.shares()["Web"], other | {"mini.example.ts.net:8443": site()})
        self.assertEqual(self.tailscale_actions(), ["share 443", "share 8443", "unshare 443"])

    def assert_share_is_left_alone(self, **share):
        share = {"TCP": {"443": {"HTTPS": True}}} | share
        (self.home / "shares.json").write_text(json.dumps(share))
        self.assertIn("already used by another service or is public", self.share(expect_success=False))
        self.assertEqual(self.shares(), share)
        self.assertEqual(self.tailscale_actions(), [])

    def test_another_shared_proxy_is_not_replaced(self):
        self.assert_share_is_left_alone(Web={"mini.example.ts.net:443": site("http://127.0.0.1:1")})

    def test_extra_paths_on_the_same_port_are_not_replaced(self):
        handlers = site()["Handlers"] | {"/files": {"Path": "/tmp"}}
        self.assert_share_is_left_alone(Web={"mini.example.ts.net:443": {"Handlers": handlers}})

    def test_shared_files_are_not_replaced(self):
        self.assert_share_is_left_alone(Web={"mini.example.ts.net:443": {"Handlers": {"/": {"Path": "/tmp"}}}})

    def test_shared_tcp_port_is_not_replaced(self):
        self.assert_share_is_left_alone(TCP={"443": {"TCPForward": "127.0.0.1:1"}})

    def test_public_share_is_rejected(self):
        self.assert_share_is_left_alone(Web={"mini.example.ts.net:443": site()},
                                        AllowFunnel={"mini.example.ts.net:443": True})

    def test_missing_tailscale_keeps_the_service_local(self):
        self.assertIn("available only on this machine", self.share(tailscale_share_cli="/nonexistent"))


if __name__ == "__main__":
    unittest.main()
