# Development

This page covers working on Yamtrack from source.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [tailwindcss CLI](https://tailwindcss.com/docs/installation/tailwind-cli) (install with `npm install -g tailwindcss @tailwindcss/cli`)
- Docker
- Redis
- [GNU gettext](https://www.gnu.org/software/gettext/) (`sudo apt install gettext` on Debian/Ubuntu, `brew install gettext` on macOS, `winget install mlocati.GetText` on Windows, which installs the [gettext-iconv-windows](https://mlocati.github.io/articles/gettext-iconv-windows.html) binaries recommended by Django)

## General setup

### Clone the repository

```bash
git clone https://github.com/FuzzyGrim/Yamtrack.git
cd Yamtrack
```

### Start Redis

If you do not already have Redis running locally, start it with Docker:

```bash
docker run -d --name redis -p 6379:6379 --restart unless-stopped redis:8-alpine
```

### Install dependencies

uv manages the Python environment and dependencies:

```bash
uv sync
uv run pre-commit install
```

Installing the development dependencies includes pre-commit. After `uv run pre-commit install`, the hooks run automatically before each commit. You can also run the full hook set manually:

```bash
uv run pre-commit run --all-files
```

### Configure environment values

Create a `.env` file in the repository root:

```bash
TMDB_API=API_KEY
MAL_API=API_KEY
IGDB_ID=IGDB_ID
IGDB_SECRET=IGDB_SECRET
STEAM_API_KEY=STEAM_API_SECRET
BGG_API_TOKEN=BGG_API_TOKEN
SECRET=SECRET
DEBUG=True
```

See [Environment Variables](env-variables.md) for the full list of supported settings.

### Prepare the database

```bash
cd src
uv run manage.py migrate
```

### Compile translations

The compiled translation catalogs (`.mo` files) are not committed, so build them from the `.po` files:

```bash
cd src
uv run manage.py compilemessages
```

Run it again after pulling changes to the translations or editing them yourself.
See [Localization](localization.md) for the translation workflow.

### Run the app

The repository ships a `Procfile` that defines the web server, the Celery
worker, and the Tailwind watcher. Run all three at once with
[honcho](https://github.com/nickstenning/honcho):

```bash
uvx honcho -e /dev/null start
```

The `-e /dev/null` flag stops honcho from loading the `.env` file into the
process environment; Yamtrack reads `.env` itself, so honcho should leave it
alone.

Alternatively, run each process in its own terminal.

Run the Django development server:

```bash
cd src
uv run manage.py runserver
```

Run the Celery worker with the scheduler in another terminal:

```bash
cd src
uv run celery -A config worker --beat --scheduler django --loglevel DEBUG
```

Run Tailwind in another terminal:

```bash
cd src
tailwindcss -i ./static/css/input.css -o ./static/css/main.css --watch
```

Open the development server at:

```text
http://localhost:8000
```

## API

Generate the OpenAPI schema with the following command:

```bash
cd src
uv run manage.py generate_openapi --validate
```

The schema is generated at every commit by the pre-commit hook, so it should always be up to date. The API tests fail if `openapi.yaml` doesn't match the generated schema.

The generated file doesn't depend on the local settings: it always lists the local development server, and it doesn't include the `/api/v1/schema/` endpoint.

The API is disabled by default: set `API_ENABLED=True` in your `.env` to use it locally. The tests enable it in `config/test_settings.py`.

When schema serving is enabled (default: `DEBUG=True`, or by setting `SPECTACULAR_ENABLE_SERVE=True`), docs are available at:

- `http://localhost:8000/api/v1/schema/`
- `http://localhost:8000/api/v1/docs/`

## Localization (i18n)

See [Localization](localization.md).

## Documentation

Install the docs dependency group, then serve the docs from the current checkout:

```bash
uv sync --group docs
uv run zensical serve
```

## Testing

Install Playwright browsers before running integration tests:

```bash
uv run playwright install
```

Some tests check the translated text, so compile the translations first (see [Compile translations](#compile-translations)). Without them, those tests fail because the "translated" text is still English, with messages such as `'No media was imported.' == 'No media was imported.'`.

Run the Django test suite from the `src` directory:

```bash
cd src
uv run manage.py test --parallel
```

To run tests for a specific app or test module, pass the test label after `test`:

```bash
cd src
uv run manage.py test app.tests --parallel
```

### Provider responses

Tests never contact the metadata providers. `src/config/mock_http.py` answers every request with a stored response from `src/app/tests/mock_data/http/`, and a request without one fails with `UnmockedRequestError`.

When a new test needs provider data, either patch the provider call in the test, or add a file at the path given in the error with this content:

```json
{
  "request": {"method": "GET", "url": "https://...", "body": null},
  "status": 200,
  "body": {}
}
```

Leave credentials and tokens out of these files, and cut long lists down to what the test needs.

A few live tests in `src/app/tests/live/` check that the real providers still return the data Yamtrack needs. They run once a day in GitHub Actions, and are skipped unless you ask for them:

```bash
cd src
LIVE_PROVIDER_TESTS=True uv run manage.py test app.tests.live
```
