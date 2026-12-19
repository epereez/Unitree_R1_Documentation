# Contributing

Thanks for helping R1 owners find things faster.

## Setup

```bash
pip install -e ".[dev]"
pytest
```

Tests run offline against recorded responses. Please add a test with any change to the
collectors or the ranking.

## Refreshing the support-site page list

Unitree's page-list API (`robot-api.unitree.com`) refuses non-browser clients with HTTP 567.
The page text itself (`doc-cdn.unitree.com`) is served openly. So `r1docs` ships a list of the
R1 pages in [`src/r1docs/data/support_manifest.json`](src/r1docs/data/support_manifest.json)
and downloads each page's text from the CDN. If the API ever answers, `r1docs` uses it
directly and this list doesn't matter.

When Unitree adds pages, refresh the list from your own browser:

1. Open <https://support.unitree.com/home/en/R1_developer>.
2. Open the developer console (F12 → Console) and paste
   [`scripts/refresh_manifest.js`](scripts/refresh_manifest.js).
3. Replace `src/r1docs/data/support_manifest.json` with the downloaded file and open a pull request.

To cover another doc space, add it to `SPACES` in that script and to `config.py`.

## Ground rules for collectors

- Identify honestly (`User-Agent: r1docs/…`). Never pretend to be a browser.
- Be gentle: wait between requests, and only download what changed (ETag / If-Modified-Since).
- If a server refuses access (401/403/567), stop and keep the cached data. Don't work around it.

## Other good first contributions

- Synonyms for R1 jargon in `src/r1docs/synonyms.py`.
- More repositories in `GITHUB_REPOS` (`config.py`).
- Ranking improvements, with a test showing the query that got better.
