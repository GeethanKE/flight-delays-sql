# Deployment (instructions only; nothing was created)

One small VM running Docker Compose is enough.

## Cost
[DigitalOcean's Droplet price list](https://www.digitalocean.com/pricing/droplets), checked
December 2026 through a web search:

| Plan | Price | Note |
|---|---:|---|
| 4 GiB, 2 vCPU, 80 GiB SSD | $24/month | Suggested. Training peaked at 1.8 GB, plus PostgreSQL |
| 8 GiB, 4 vCPU, 160 GiB SSD | $48/month | If you train while serving traffic |

Backups, snapshots, a domain and taxes are extra. Confirm prices before buying.
These sizes have not been tested on a real VM.

## Steps
1. Create an Ubuntu 24.04 VM with SSH keys. Allow inbound 22, 80 and 443 only.
2. Install Docker Engine and the Compose plugin from Docker's official instructions.
3. Clone the repository, then `echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)" > .env`.
4. Run the Quick start commands from the README. Use BTS by omitting `--mirror`.
5. Both ports bind to 127.0.0.1. To publish the API, put a reverse proxy with HTTPS and
   authentication in front of port 8000 (for example Caddy or nginx).
6. Schedule updates with cron, weekly:
   `cd /opt/flight-delays && docker compose run --rm job python -m flightdelay.update --retrain --refresh 2 && docker compose restart api`
7. Back up with `docker compose exec -T db pg_dump -U flights -Fc flights > flights.dump`.
   The database can also be rebuilt from BTS files.
8. Stop charges by destroying the VM and any snapshots. Powering it off is not enough.

The database password is applied only when the volume is first created.
