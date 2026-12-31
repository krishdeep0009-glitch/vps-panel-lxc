# NVM Panel

A web panel for managing LXC container VPS with **Incus** or **LXD**, built with Python and Flask, with **Cloudflare Tunnel** support.

## Contents
- [Features](#features)
- [Screenshots](#screenshots)
- [Requirements](#requirements)
- [Installation](#installation)
- [Cloudflare Tunnel](#cloudflare-tunnel)
- [Adding a Node](#adding-a-node)
- [Usage](#usage)
- [Configuration](#configuration)
- [Maintenance](#maintenance)
- [Troubleshooting](#troubleshooting)
- [Security and Limitations](#security-and-limitations)

## Features

**For users**
- Dashboard with live CPU, memory, disk and network usage
- Start, stop, restart, force stop and reinstall OS
- Web console in the browser
- Snapshots, port forwarding and console password reset
- Notifications and profile management
- Access only to their own VPS

**For admins**
- Create, resize, transfer, suspend, extend and delete VPS
- Automatic suspension of expired VPS
- User management
- Multi-node support with live node status
- Registration on/off switch
- Panel name, logo, accent color and animated background
- Announcements, broadcasts, maintenance mode and activity logs

## Screenshots

| Login | Dashboard |
|---|---|
| ![Login](docs/screenshots/login.png) | ![Dashboard](docs/screenshots/dashboard.png) |

| Admin Dashboard | Nodes |
|---|---|
| ![Admin](docs/screenshots/admin.png) | ![Nodes](docs/screenshots/nodes.png) |

| VPS Management | Console |
|---|---|
| ![VPS](docs/screenshots/vps.png) | ![Console](docs/screenshots/console.png) |

## Requirements

- Ubuntu 24.04+ or Debian 13+ (amd64)
- A VM or physical server that can run containers
- At least 2 GB RAM and 20 GB disk
- Root access
- For permanent public access: a domain on Cloudflare

## Installation

### 1. Install packages
```bash
apt update
apt install -y git python3 python3-venv incus nftables curl wget
systemctl enable --now incus.socket incus.service
systemctl enable incus-startup.service
incus admin init --minimal
```

### 2. Test containers
```bash
incus launch images:alpine/3.21 test1
sleep 10
incus list
incus exec test1 -- ping -c 3 1.1.1.1
incus delete test1 --force
```

### 3. Install the panel
```bash
git clone https://github.com/YOUR_USERNAME/nvm-panel.git /opt/nvm-panel
cd /opt/nvm-panel
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/python upgrade.py
```

### 4. Run 24/7
```bash
cat > /etc/systemd/system/nvm-panel.service <<'EOF'
[Unit]
Description=NVM Panel
After=network-online.target incus.service
Wants=network-online.target

[Service]
WorkingDirectory=/opt/nvm-panel
Environment=HOME=/root
Environment=NVM_LXC=/usr/bin/incus
Environment=NVM_PORT=5000
ExecStart=/opt/nvm-panel/venv/bin/gunicorn -w 1 --threads 100 -b 127.0.0.1:5000 nvm:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now nvm-panel
systemctl status nvm-panel --no-pager
```

### 5. First login
On your PC:
```bash
ssh -L 5000:127.0.0.1:5000 root@YOUR_SERVER_IP
```
Open http://localhost:5000 and log in with `admin` / `admin123`.

> **Change this password before making the panel public.**

## Cloudflare Tunnel

### Install cloudflared
```bash
wget https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
apt install -y ./cloudflared-linux-amd64.deb
```

### Quick test (no domain)
```bash
cloudflared tunnel --url http://localhost:5000
```
The address is temporary and changes on every restart.

### Permanent address
1. In Cloudflare **Zero Trust**, open **Networks → Tunnels → Create a tunnel** and choose **Cloudflared**.
2. Run the `cloudflared service install ...` command it shows on the panel server.
3. Add the public hostname `panel.yourdomain.com` with service `HTTP`, URL `localhost:5000`.

### Secure the panel behind the tunnel
```bash
cd /opt/nvm-panel
grep -q ProxyFix nvm.py || sed -i '/^sock = Sock(app)/a from werkzeug.middleware.proxy_fix import ProxyFix\napp.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)' nvm.py
sed -i '/^\[Service\]/a Environment=NVM_HTTPS=1' /etc/systemd/system/nvm-panel.service
systemctl daemon-reload && systemctl restart nvm-panel
```
After this, log in through the `https://` address. Login over plain `http://localhost` will no longer work.

## Adding a Node

A node is an extra server that runs VPS. The panel is not installed on it.

### 1. On the node
```bash
apt update && apt install -y incus nftables wget
systemctl enable --now incus.socket incus.service
systemctl enable incus-startup.service
incus admin init --minimal
incus config set core.https_address 127.0.0.1:8443
incus info | grep certificate_fingerprint
incus config trust add nvm-panel
```
Save the fingerprint and token. Keep the token private.

### 2. Create the node tunnel
Install cloudflared on the node, create a **second tunnel**, and run its install command there. Add the hostname `node2.yourdomain.com` with service `TCP`, URL `localhost:8443`.

### 3. On the panel server
```bash
cat > /etc/systemd/system/cf-node2.service <<'EOF'
[Unit]
Description=Cloudflare link to node2
After=network-online.target

[Service]
ExecStart=/usr/bin/cloudflared access tcp --hostname node2.yourdomain.com --url 127.0.0.1:18443
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now cf-node2
incus remote add node2 https://127.0.0.1:18443 --token PASTE_TOKEN
```
If asked to confirm a fingerprint, check that it matches the node's.

### 4. Register it in the panel
For Cloudflare nodes, use this instead of the **Add node** form:
```bash
cd /opt/nvm-panel
./venv/bin/python -c "import sqlite3; c=sqlite3.connect('data/nvm.db'); c.execute(\"INSERT INTO nodes VALUES('node2','node2.yourdomain.com',datetime('now'))\"); c.commit()"
```
Open **Nodes** to see live status. For each extra node, use a new name, hostname, service file and local port.

## Usage

| Task | Where |
|---|---|
| Create a user | User Management |
| Create a VPS | Admin Dashboard (choose node, OS and size) |
| Open a terminal | VPS → Console (`root` and the shown password) |
| Check nodes | Administration → Nodes |
| Enable registration | Settings → Registration |
| Change branding | Settings → Branding |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `NVM_PORT` | `5000` | Panel port (also change `-b` and the tunnel URL) |
| `NVM_LXC` | auto | Path to `incus` or `lxc` |
| `NVM_DATA` | `./data` | Database and keys |
| `NVM_HTTPS` | off | Set to `1` for HTTPS access |

## Maintenance
```bash
systemctl restart nvm-panel          # restart
journalctl -u nvm-panel -f           # panel logs
journalctl -u cloudflared -f         # tunnel logs
tar czf /root/nvm-backup.tar.gz -C /opt/nvm-panel data
```
Backups contain encryption keys, so keep them private. They don't include VPS disks.

## Troubleshooting

| Problem | Fix |
|---|---|
| `No module named ...` | Use `./venv/bin/python` |
| `No root device could be found` | `incus profile device add default root disk path=/ pool=default` |
| `CHECKSUM` iptables error | Install `nftables`, restart Incus, initialize again |
| Tunnel shows 502 | Check `systemctl status nvm-panel` |
| Node offline | Check `systemctl status cf-node2` and `incus list node2:` |
| No internet in VPS (Docker host) | Run the commands below (repeat after reboot) |

```bash
iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```

## Security and Limitations
- The panel runs as root. Use a strong admin password.
- Containers share the host kernel, so keep servers updated.
- Use ZFS or Btrfs storage to enforce disk limits.
- VPS port forwards are **not publicly reachable** through these tunnel settings.
- Admin Dashboard host stats cover only the panel server.
- Test every feature before offering VPS to others.
