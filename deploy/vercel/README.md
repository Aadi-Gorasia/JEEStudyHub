# Private Vercel study desk

The Vercel site serves a static, encrypted snapshot. The Mac publishes changes every 15 minutes using the signed-in Vercel CLI. The dashboard and PDFs can be opened while the Mac sleeps; new packets and changes require the publisher to run on the Mac. The web lookup searches the snapshot locally. The live Ollama agent, uploads and schedule edits remain on the Mac dashboard.

The access key and stable encryption salt are stored in the private JEEStudyHub application-support directory and must never be committed or uploaded in plaintext. The browser decrypts the snapshot using AES-GCM and PBKDF2-SHA256. Remembering the key stores a non-extractable browser key on that device. Lock removes it. Keep a private backup of the key. Rotate it by replacing the key file and forcing a publication.

Run `.venv/bin/python scripts/publish_vercel.py --force` to publish manually. Install the macOS timer with `PYTHONPATH=. .venv/bin/python scripts/install_vercel_publisher.py`. The publisher requires a signed-in Vercel CLI, Node and npx. Only encrypted data and public site assets are uploaded. The project name can be overridden with `JEEHUB_VERCEL_PROJECT`.
