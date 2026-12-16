# Publishing

GitHub Pages serves index.html from main at the repository path. It cannot run Python. The public edition loads relative assets and only the reviewed public indicators, with no server credentials, operator controls or live calls. The Flask deployment continues to serve platform.html at its root. Its database, migrations and private endpoints are separate.

For a data refresh, use the configured development database after the documented imports, then run `python build_pages.py` in the project root. Review the generated index.html and static/public.json for scope, dates and publication rights. Do not include raw archives, credentials, user data, or confidential records. Run `python tests/pages.py` with Chromium and Playwright. Check the release at phone, tablet and desktop widths and verify both Flask suites per PRIORITY-1B.md. Merging the reviewed changes into main triggers Pages. Check the deployment SHA and Pages workflow result. To test the built artifact use PAGES_ROOT pointing at its extracted directory. To test the public URL set PAGES_URL to the project URL with a trailing slash.

If a later update fails, revert the release via a reviewed PR and confirm the Pages build. The pre-release dbc5fb3 root expects Flask and does not work on Pages. Avoid rolling back to that version as a static site. This change makes no production database modifications.
