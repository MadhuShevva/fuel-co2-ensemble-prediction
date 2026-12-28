# Run Fuelprint on your own computer with Docker

Works the same on Windows, Mac and Linux. You need **Docker Desktop** (Windows, Mac; free for personal and student use) or Docker Engine (Linux), and nothing else: no Python, no Node, no dataset, no accounts.

## First time

1. Install Docker Desktop from docker.com and start it (wait until it says it is running).
2. Get the project: `git clone https://github.com/MadhuShevva/fuel-co2-ensemble-prediction.git` (or download the ZIP from GitHub and unzip it), then open a terminal in that folder.
3. Run:

   ```
   docker compose up --build
   ```

   The first build takes a few minutes (it downloads Python and Node packages once). Later starts take a few seconds.
4. Open **http://localhost:8000** in your browser.
5. Type a name (this copy has no passwords; the name only keeps your cars apart from other people's on the same copy), add your car, upload a driving log (a CSV from an OBD app), read the report.

Stop with `Ctrl+C`. Start again with `docker compose up`. Your cars and reports are kept in a Docker volume called `fuelprint-data` and are still there next time. `docker compose down -v` deletes them.

## No build, straight from the published image

After the project's GitHub Actions run has published it (see "Publishing" below), anyone can skip the clone and build:

```
docker run -p 127.0.0.1:8000:8000 -v fuelprint-data:/data -e ENVIRONMENT=production -e AUTH_MODE=local -e ALLOW_LOCAL_AUTH=1 ghcr.io/madhushevva/fuel-co2-ensemble-prediction:local
```

(On Windows PowerShell put it on one line, as above.)

## Updating to a newer version

`git pull`, then `docker compose up --build`. Your data stays.

## Using it from another computer on the same Wi-Fi

By default only your own computer can reach it. To let a friend on the same Wi-Fi open your copy, start it with `FUELPRINT_BIND=0.0.0.0` (Mac and Linux: `FUELPRINT_BIND=0.0.0.0 docker compose up`; PowerShell: `$env:FUELPRINT_BIND="0.0.0.0"; docker compose up`) and give them `http://<your computer's address>:8000`. There are no passwords, so anyone on that network can use any name and see that name's cars. Do this only on a network you trust, never on public Wi-Fi, and never put this setup on the open internet. For a public site use the Supabase setup in [DEPLOY.md](DEPLOY.md).

## If something goes wrong

* **"port is already allocated"**: another program uses 8000. Pick another: `FUELPRINT_PORT=8080 docker compose up` (PowerShell: `$env:FUELPRINT_PORT=8080; docker compose up`), then open http://localhost:8080.
* **Docker says it cannot connect to the daemon**: Docker Desktop is not running yet.
* **The first report takes a while**: the models load on the first request; give it up to a minute.
* **The chat answers from fixed rules**: that is the default. To use a language model, make a file called `.env` next to `docker-compose.yml` with one line such as `GROQ_API_KEY=...` (any of `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`), then restart. Never share that file.
* **No Docker at all**: `make local` runs the same app with Python and Node (see [RUN_LOCALLY.md](RUN_LOCALLY.md)).

## What is and is not in the image

The image holds the API, the built web app and the four small serving models (committed in `Models/serving`, each pinned by SHA-256 in `manifest.json`). It does not hold the training dataset, and it sends your uploads nowhere: the analysis runs inside the container. Raw uploads are deleted after processing unless you ask a vehicle to keep them (at most 30 days).

## Publishing (for the project owner)

`.github/workflows/ci.yml` builds the image on every push, smoke-tests it signed in, and on a green push to `main` pushes `ghcr.io/<owner>/<repo>:local`. The first time, GitHub makes that package private: open the repository's Packages, choose the package, Package settings, and change visibility to public so friends can pull it without logging in.
