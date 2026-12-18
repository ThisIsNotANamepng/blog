# CLAUDE.md

## Commits

- Do not add Claude as an author, co-author or contributor. No `Co-Authored-By: Claude ...` trailer, no "Generated with Claude Code" line, in commit messages or PR descriptions.

## Test with the Gemini capsule too

The site is served twice from one image: the Flask website (`main.py`, gunicorn on 5000) and a Gemini capsule (`gemini_build.py` generates static gemtext at image build time; `gemini_serve.py` serves it with Jetforce on 1965, see `deploy/update.sh`). The capsule is built from the same sources: `articles/*.md`, `tags.py`, `pseudo_resume.py` and the About/Connect sections of `templates/index.html`.

Any change to the site must also be tested against the Gemini setup, not just the website:

```sh
python3 -m venv /tmp/blog-venv && /tmp/blog-venv/bin/pip install -r requirments.txt
/tmp/blog-venv/bin/python gemini_check.py
```

`gemini_check.py` builds the capsule, serves it with `gemini_serve.py` over TLS using a throwaway certificate, crawls every link from the index, checks that every configured hostname is served, and fails if a page is missing, isn't gemtext, is unreachable, or still contains unconverted markdown or website-only links. Also read the generated `.gmi` for whatever you changed (`python gemini_build.py /tmp/gemini-out`) to check it reads well as gemtext.

On a machine with podman, `sh deploy/test-gemini.sh` builds the real image and checks the Gemini container serves the capsule (prints PASS or FAIL).
