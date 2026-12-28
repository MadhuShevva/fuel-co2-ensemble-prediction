# Fuelprint: start here

Fuelprint reads a car's driving log and shows its fuel use and CO₂, with plain-language reasons. This folder is the whole project. You only need **Docker**.

## 1. Run it (works on Windows, Mac and Linux)

1. Install **Docker Desktop** (docker.com, free for students) and start it. Wait until it says it is running.
2. Open a terminal **in this folder** (Windows: open the folder, click the address bar, type `cmd`, press Enter).
3. Run:

```
docker compose up --build
```

4. The first time takes a few minutes. When it settles, open **http://localhost:8000**.
5. Type any name, add your car, upload a driving log (CSV). Press `Ctrl+C` in the terminal to stop.

Start again later with `docker compose up` (a few seconds). Your cars and reports are kept between runs.

## 2. Make changes

Edit the files, then rebuild:

```
docker compose up --build
```

Where things are:

| To change | Edit |
|---|---|
| What the screens look like | `frontend/src/pages/` and `frontend/src/theme.css` (colours, spacing) |
| The list of cars in the add-vehicle form | `frontend/src/data/cars.ts` |
| Wording in the report and chat | `src/fuelco2/` (`diagnose.py`, `chat.py`) |
| The API | `backend/fuelco2_api/app.py` |

A rebuild after a small change takes about a minute. For instant refresh while you work, install Python 3.12 and Node 22 and run `make local` instead, then open http://localhost:5173 (see `docs/RUN_LOCALLY.md`).

## 3. Handy commands

| Do this | Command |
|---|---|
| Run in the background | `docker compose up --build -d` |
| See what it prints | `docker compose logs -f` |
| Stop it | `docker compose down` |
| Stop it and delete your cars and reports | `docker compose down -v` |
| Use another port (if 8000 is busy) | Mac/Linux: `FUELPRINT_PORT=8080 docker compose up` · Windows PowerShell: `$env:FUELPRINT_PORT=8080; docker compose up` |
| Show it to someone on the same Wi-Fi | Mac/Linux: `FUELPRINT_BIND=0.0.0.0 docker compose up` · PowerShell: `$env:FUELPRINT_BIND="0.0.0.0"; docker compose up`, then give them `http://<your computer's address>:8000` |

There are no passwords in this setup, so anyone on that Wi-Fi can use any name. Only do that on a network you trust.

## 4. Share your changes (optional)

The project lives at https://github.com/MadhuShevva/fuel-co2-ensemble-prediction . If you cloned it with git:

```
git checkout -b my-change
git add -A
git commit -m "what I changed"
git push origin my-change
```

then open a pull request on GitHub. If you only have the ZIP, send the changed files to Madhu.

## 5. If something goes wrong

* "Cannot connect to the Docker daemon": Docker Desktop is not running yet.
* "port is already allocated": use another port (table above).
* A blank page or an old screen after a change: hard refresh the browser (`Ctrl+Shift+R`) after the rebuild finished.
* The first report is slow: the models load on first use, wait up to a minute.
* The chat gives fixed answers: that is normal. To use a language model, make a file called `.env` next to `docker-compose.yml` containing one line such as `GROQ_API_KEY=your-key`, then restart. Never share that file.

More detail: `docs/RUN_WITH_DOCKER.md`. The research behind it: `README.md` and `docs/`.
