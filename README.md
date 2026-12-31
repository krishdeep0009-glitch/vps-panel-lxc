# NVM Panel

A web panel for managing LXC container VPS with **Incus** or **LXD**, built with Python and Flask.

## Features

**Users**
- Dashboard with live CPU, memory, disk and network usage
- Start, stop, restart, force stop and reinstall OS
- Web console (terminal in the browser)
- Snapshots and port forwarding
- Notifications, profile and password change
- Access only to their own VPS

**Admins**
- Create, resize, transfer, suspend, expire and delete VPS
- User management
- Multiple nodes with a live status page
- Turn account registration on or off
- Panel name, logo, accent color and animated background
- Announcements, maintenance mode and activity logs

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

- Ubuntu 24.04+ or Debian 13+
- A VM or physical server that can run containers
- 2 GB RAM and 20 GB disk minimum
- Root access

## Installation

### 1. Install packages
```bash
apt update
apt install -y git python3 python3-venv incus nftables curl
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

> **Change this password immediately.**

## Access without a public IP
```bash
curl -fsSL https://tailscale.com/install.sh | sh
systemctl enable --now tailscaled
tailscale up
tailscale serve --bg 5000
tailscale serve status
```

## Node Installation

A node is an extra server that runs VPS. You don't install the panel on it.

### 1. Connect both servers
If they can't reach each other directly, install Tailscale on **both** (first three commands above).

### 2. On the node
```bash
apt update && apt install -y incus nftables
systemctl enable --now incus.socket incus.service
systemctl enable incus-startup.service
incus admin init --minimal
incus config set core.https_address "$(tailscale ip -4):8443"
tailscale ip -4
incus config trust add nvm-panel
```
Without Tailscale, use the node's IP instead and allow port 8443 **only** from the panel server.

### 3. In the panel
Open **Nodes → Add node** and enter a name, the node's IP and the token.

The **Nodes** page shows online status, ping, CPU threads, RAM, disk and VPS count.

## Usage

| Task | Where |
|---|---|
| Create a user | User Management |
| Create a VPS | Admin Dashboard |
| Open a terminal | VPS → Console (`root` and the shown password) |
| Enable registration | Settings → Registration |
| Change branding | Settings → Branding |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `NVM_PORT` | `5000` | Panel port (also change `-b` in the service) |
| `NVM_LXC` | auto | Path to `incus` or `lxc` |
| `NVM_DATA` | `./data` | Database and keys |
| `NVM_HTTPS` | off | Set to `1` when served over HTTPS |

## Maintenance
```bash
systemctl restart nvm-panel
journalctl -u nvm-panel -f
cd /opt/nvm-panel && git pull && systemctl restart nvm-panel
tar czf /root/nvm-backup.tar.gz -C /opt/nvm-panel data
```
Keep backups private. They contain encryption keys, and they don't include VPS disks.

## Troubleshooting

| Problem | Fix |
|---|---|
| `No module named ...` | Use `./venv/bin/python` |
| `No root device could be found` | `incus profile device add default root disk path=/ pool=default` |
| `CHECKSUM` iptables error | Install `nftables`, restart Incus, initialize again |
| No internet inside VPS (Docker host) | See below |
| Node offline | On the node: `systemctl restart incus` |

Docker firewall fix (repeat after reboot):
```bash
iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```

## Project Structure
```
nvm-panel/
├── nvm.py
├── nodes.py
├── upgrade.py
├── requirements.txt
├── README.md
├── docs/screenshots/
└── templates/
```

## Security and Limitations
- The panel runs as root, so protect it with HTTPS or a private network.
- Containers share the host kernel. Keep servers updated.
- Use ZFS or Btrfs storage to enforce disk limits.
- Admin Dashboard host stats cover only the panel server. Use Nodes for the others.
- Test every feature before offering VPS to other people.
