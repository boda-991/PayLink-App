# Deployment Comparison

This page compares how PayLink is deployed today (local stack on a team laptop) with two cloud options: a virtual machine and a managed container service. Cost figures are rough estimates for a small project and should be checked against the provider's pricing page before any real decision.

## Our current setup (local deployment)

On every push the pipeline builds, lints, tests and reports coverage on GitHub's runners. On `main`, a self-hosted runner on a team laptop runs `scripts/deploy.sh`. The script saves the running image as `paylink-app:previous`, starts the new version with `docker compose` (app, PostgreSQL, Redis), and waits up to 60 seconds for the app health check. If the app is not healthy, `scripts/rollback.sh` restores the previous image.

## The three options

| | Local (team laptop) | Virtual machine (e.g. AWS EC2, DigitalOcean droplet) | Managed container service (e.g. Google Cloud Run, AWS ECS Fargate) |
|---|---|---|---|
| **How it works** | Compose on a laptop with a self-hosted runner | Same compose file on a rented Linux server, deployed over SSH | Push the app image; the provider runs and scales containers. Database is a separate managed service |
| **Cost** | About zero extra (hardware and electricity already paid) | Roughly 5 to 20 USD per month for a small server, running 24/7 | Roughly 0 to 50 USD per month; pay for use, but the managed database is often the largest cost |
| **Scaling** | None. One machine, one instance | Manual. Resize the server or add more servers and a load balancer by hand | Automatic. Instances are added when traffic grows and removed when it drops |
| **Availability** | Only while the laptop is on, awake and connected | Good, but a single server is a single point of failure | Best of the three. Provider restarts failed containers and spreads them across zones |
| **Operational effort** | Low to start, but the team maintains the runner and Docker Desktop | Highest. We patch the OS, secure SSH, renew certificates, manage backups | Lowest. No servers to patch; we manage the image and configuration |
| **Setup effort** | Already done | Medium (server, firewall, Docker, runner or SSH deploy) | Medium to high (registry, service config, managed database, secrets) |

## Risks

**Local:** the laptop is a single point of failure for both the app and the pipeline. If it sleeps, restarts or loses the network, deployments queue and the app is down. The self-hosted runner executes pipeline code on a personal machine, so it must only run trusted code from `main`. There is no real backup of the database volume and no public address.

**Virtual machine:** security is our job (open ports, updates, SSH keys). Without backups a disk failure loses the data. Costs are predictable but we pay for idle time. Rollback still depends on our own scripts.

**Managed containers:** less control over the environment and some lock-in to the provider's tooling. Costs can grow unexpectedly with traffic, and cold starts can add latency on scale-to-zero services. Misconfigured secrets or permissions are the main security risk.

## Recommendation

For this course project, the local deployment is the right choice: it costs nothing, it demonstrates the full pipeline (build, test, deploy, health check, rollback), and it is easy to reproduce. For a real payment product the managed container service is the better fit, because payments need high availability, automatic recovery, managed database backups and proper secret handling, and those are expensive to build ourselves on a laptop or a single VM. The virtual machine sits in the middle: cheaper and more controllable than managed containers, but it leaves operations and security work with the team.

The migration path is short because the app already runs in containers: the same image and health check endpoint can be reused on any of the three options.
