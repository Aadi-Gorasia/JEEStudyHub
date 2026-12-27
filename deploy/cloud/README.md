# Linux cloud migration

This is a migration kit, not a running cloud deployment. Keep the Mac running until the VM is verified. A 2-OCPU, 12-GB ARM VM can run the hub and CPU models, but OCR and vision can take much longer than on the Mac. The Mac's MLX model and Python environments cannot be copied to Linux.

## Free VM

Oracle's Always Free A1 Flex currently allows 2 OCPUs and 12 GB total, with 200 GB total boot/block storage in the home region. Select an Always Free eligible Ubuntu ARM instance, with 2 OCPUs, 12 GB and a 50 GB boot volume. Capacity may be unavailable and idle instances may be reclaimed. Confirm the console shows the resources are free before creating them. Do not upgrade to paid services or enable paid resources. Signup and identity/card verification must be completed by the account owner if required.

Official limits: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

## Copy

1. Create the VM and configure SSH access. Restrict inbound SSH to your IP or use Tailscale SSH. Verify the host key with the VM console.
2. From the Mac project directory, run `.venv/bin/python scripts/cloud_copy.py ubuntu@SERVER`. This copies the hub and its study source folders and private Telegram session over SSH to a new directory. It does not remove anything or stop Mac jobs. The destination must not already exist. It can take a long time for 14 GB. Do not share the private directory or commit it to Git.
3. On Ubuntu install Python 3.12 with venv, rsync, Tesseract and system utilities. Install Ollama for Linux and Tailscale using their official instructions. Join the same tailnet as the iPad. On Linux run `sudo tailscale set --operator=YOUR_SSH_USER` so the worker can send files. Keep Ollama listening on loopback port 11434. Pull `qwen2.5:3b` and `qwen2.5vl:3b`. A Linux CPU model replaces the Mac-only MLX model.
4. From `~/jeehub-migration` run `sudo python3 app/scripts/cloud_install.py`. It installs units without starting them. Install optional OCR environments using `uv` and the project's `scripts/install_ocr.py` and `scripts/install_pix2text.py` with `JEEHUB_HOME` set to the cloud study hub path. These download models. Check platform wheel availability before enabling those workers.
5. Start only the dashboard first with `sudo systemctl enable --now jeehub-dashboard`. Configure private Tailscale Serve with `sudo tailscale serve --bg http://127.0.0.1:8765` to proxy `http://127.0.0.1:8765` using the official Tailscale instructions. Do not expose port 8765 or Ollama publicly.
6. Check the dashboard, the database paths and packet PDFs. On the Mac, stop the hub workers before enabling cloud workers. In particular, never run the copied Telegram session from two IPs at once. For a clean final snapshot, stop the Mac workers, copy the latest data and session to a fresh destination, then install from that destination. Alternatively sign in to a separate Telegram session on the VM. Keep a backup and avoid simultaneous collectors.
7. Enable the worker timers with `sudo systemctl enable --now jeehub-{collect,index,plan,review,transfer,notes,typeset,math-reader,vision-drafts,figure-trace,answer-refs}.timer` after verifying dependencies. Check `systemctl list-timers` and `journalctl -u 'jeehub-worker@plan' -n 100`. Verify an actual packet and Taildrop delivery before retiring the Mac jobs.

Cloud and Mac paths differ. The copy script relocates database paths and packet metadata, preserving the source PDFs. Copying a live database is consistent at the time of backup, but subsequent changes require a final copy. The existing Mac installation remains the fallback until cutover succeeds.
