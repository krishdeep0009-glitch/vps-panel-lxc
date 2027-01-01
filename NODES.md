# Adding a Node

Connect an extra server (node) to the panel through Cloudflare Tunnel.
No public IPv4/IPv6 is needed on the node.

```
Panel server                        Node
panel -> 127.0.0.1:18443 -> Cloudflare -> cloudflared -> 127.0.0.1:8443 (Incus)
```

## 1. Requirements

- Ubuntu 24.04 with root access
- A domain added to Cloudflare
- A KVM VPS, dedicated server or physical PC (recommended)

Check the node first:

```bash
systemd-detect-virt
```

`kvm`, `none`, `oracle` and `microsoft` are good. For container-based hosts
(`docker`, `lxc`, `openvz`, `dockvm`), read section 8.

## 2. Install Incus (on the node)

```bash
apt update
apt install -y incus nftables
systemctl enable --now incus.socket incus.service
systemctl enable incus-startup.service
incus admin init --minimal
incus config set core.https_address 127.0.0.1:8443
incus network set incusbr0 ipv6.address=none
```

Verify that `root` and `eth0` are listed:

```bash
incus profile device list default
```

If Docker is installed on the node, allow VPS traffic
(these rules must be re-added after a reboot):

```bash
iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```

Test:

```bash
incus launch images:ubuntu/24.04 test1
sleep 20
incus exec test1 -- apt-get update
incus delete test1 --force
```

## 3. Create the node tunnel

1. Cloudflare Zero Trust -> Networks -> Tunnels -> Create a tunnel.
2. Use a **new tunnel for each node**. Never reuse the panel tunnel token.
3. Run the install commands shown by Cloudflare on the node.
4. Add a published application:
   - Hostname: `node2.example.com`
   - Service URL: `tcp://localhost:8443`

## 4. Connect from the panel server

Replace the hostname with yours.

```bash
cat > /etc/systemd/system/cf-node2.service <<'EOF'
[Unit]
Description=Cloudflare connector for node2
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/cloudflared access tcp --hostname node2.example.com --url 127.0.0.1:18443
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now cf-node2
sleep 5
curl -k https://127.0.0.1:18443
```

A JSON reply with `"status":"Success"` means the tunnel works.

For each extra node, use a new service name and port (`18444`, `18445`).

## 5. Add the node in the panel

On the node:

```bash
incus config trust add nvm-panel
```

In the panel, open **Nodes** and enter:

| Field | Value |
|---|---|
| Name | `node2` |
| Host IP | `127.0.0.1:18443` |
| Token | the token from the node |

Tokens give full control of the node. Never share or commit them.

## 6. Create a test VPS

Create a small VPS in the panel, select the new node, then test
Console, Stop, Start and Restart.

## 7. Backups

Node data lives on the node's disk. If the disk is lost, only a backup
can restore it. Snapshots stay on the node and are not backups.

On the node:

```bash
incus config trust add backup
```

On the panel server:

```bash
read -s -p "Token: " T; echo
incus remote add bk https://127.0.0.1:18443 --token "$T" --accept-certificate; unset T
incus export bk:VPSNAME /root/VPSNAME.tar.gz
```

Restore to a replacement node (after adding it as `bk` again):

```bash
incus import bk: /root/VPSNAME.tar.gz
incus start bk:VPSNAME
```

## 8. Container-based nodes (limited support)

Some of these hosts only run **privileged** containers. A root user in a
privileged VPS may take over the node. Use this only for trusted users.

On the node:

```bash
incus profile set default security.privileged true
incus profile set default security.nesting true
```

The panel currently creates VPS as unprivileged, so after creating each VPS run:

```bash
incus config set VPSNAME security.privileged=true
incus start VPSNAME
```

To make `free` show the VPS memory limit:

```bash
mkdir -p /etc/systemd/system/lxcfs.service.d
printf '[Unit]\nConditionVirtualization=\n' > /etc/systemd/system/lxcfs.service.d/override.conf
systemctl daemon-reload
systemctl enable --now lxcfs
systemctl restart incus
```

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `connection refused` on 18443 | `journalctl -u cf-node2 -n 20` on the panel server |
| Node offline after reboot | `systemctl restart incus cloudflared` on the node |
| `forkstart ... exit status 1` | `incus info --show-log VPSNAME` on the node |
| `Failed to mount "proc"` | See section 8 |
| VPS has no internet | Check the rules in section 2 |

## 10. Remove a node

1. Back up and delete its VPS.
2. Delete the node on the **Nodes** page.
3. Panel server: `systemctl disable --now cf-node2`
4. Node: `cloudflared service uninstall`
5. Delete the tunnel and DNS record in Cloudflare.
