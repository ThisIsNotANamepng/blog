"""Build the Gemini capsule: static gemtext generated from the site's sources.

    python gemini_build.py [OUT_DIR]        (default: gemini/)

Runs at image build time (see Dockerfile); Jetforce serves the output in its
own container (see deploy/update.sh). gemini_check.py builds, serves and
crawls it locally.

What it writes:

    index.gmi                   about + connect (from templates/index.html),
                                article and tag lists
    articles/<name>.gmi         every articles/*.md, as main.py lists them
    tag/<tag>.gmi               the articles carrying each tag
    pseudo_resume.gmi           pseudo_resume.py's entries, most important first

Pages that only exist as hand-written HTML (research, projects, now, keys, ...)
are not converted; links to them, and to /static files, point at the website.
"""

import os
import re
import shutil
import sys
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from md2gemini import md2gemini

import pseudo_resume
import tags

ARTICLES_DIR = "articles"
# The website, for everything the capsule doesn't carry.
SITE_URL = os.environ.get("SITE_URL", "https://hagen.rip").rstrip("/")


# --- Links -------------------------------------------------------------------

def article_path(name):
    return "/articles/" + quote(name) + ".gmi"


def tag_path(tag):
    return "/tag/" + quote(tag, safe="") + ".gmi"


def make_rewriter(article_names, all_tags, base):
    """Return a function mapping a website link to its place in the capsule.

    `base` is the website URL of the page the link appears on, so relative
    links resolve the way they do in a browser.
    """
    tag_by_lower = {t.lower(): t for t in all_tags}

    def rewrite(url):
        url = url.strip()
        parts = urlsplit(url)
        site = urlsplit(SITE_URL)
        own_site = parts.scheme in ("http", "https") and parts.netloc == site.netloc
        if (parts.scheme and not own_site) or url.startswith("#"):
            return url
        absolute = urlsplit(urljoin(base, url))
        if absolute.netloc != site.netloc:
            return urljoin(base, url)
        path = unquote(absolute.path)
        # Some articles link to /research/<article>; the website's route is
        # /articles/<article>, but the intent is clear.
        for prefix in ("/articles/", "/research/"):
            name = path[len(prefix):].rstrip("/")
            if path.startswith(prefix) and name in article_names:
                return article_path(name)
        for prefix in ("/tag/", "/tags/"):
            tag = path[len(prefix):].rstrip("/").lower()
            if path.startswith(prefix) and tag in tag_by_lower:
                return tag_path(tag_by_lower[tag])
        if path.rstrip("/") in ("/pseudo_resume", "/pseudo-resume"):
            return "/pseudo_resume.gmi"
        elif path in ("", "/"):
            return "/"
        return urljoin(base, url)
    return rewrite


# --- Articles ----------------------------------------------------------------

def load_articles():
    """Every published article, newest first, the way main.py orders them."""
    articles = []
    for filename in os.listdir(ARTICLES_DIR):
        if not filename.endswith(".md"):
            continue
        filepath = os.path.join(ARTICLES_DIR, filename)
        metadata, content_start = tags.parse_metadata(filepath)
        with open(filepath, "r") as f:
            body = "".join(f.readlines()[content_start:])
        articles.append({
            "name": filename[:-3],
            "date": metadata.get("date") or None,
            "tags": metadata["tags"],
            "body": body,
        })
    articles.sort(key=lambda a: (a["date"] or "", a["name"]), reverse=True)
    return articles


# An inline markdown link's target, which may contain spaces: the parser
# md2gemini uses (mistune 2) leaves [text](/a b) as literal text, while the
# website's Python-Markdown accepts it.
_LINK_TARGET = re.compile(r'(\]\()([^)\n]*?)((?:\s+"[^"]*")?\))')
_NESTED_ITEM = re.compile(r"^\s+([-*+]|\d+\.)\s")
_FENCE = re.compile(r"^\s*(```|~~~)")


def prepare_markdown(body):
    """Make the website's markdown something md2gemini converts cleanly.

    Percent-encodes link targets with spaces, and flattens nested list items:
    gemtext lists have one level, and md2gemini mangles deeper ones.
    """
    out, in_fence = [], False
    for line in body.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            line = _LINK_TARGET.sub(
                lambda m: m.group(1) + quote(m.group(2).strip(), safe=":/?#[]@!$&'()*+,;=%~")
                + m.group(3),
                line,
            )
            if _NESTED_ITEM.match(line):
                line = line.lstrip()
        out.append(line)
    return "\n".join(out)


def rewrite_link_lines(gemtext, rewrite):
    """Point every link line at the capsule or the website.

    Done on md2gemini's output rather than through its link_func, which
    image links skip.
    """
    out, in_pre = [], False
    for line in gemtext.replace("\r\n", "\n").split("\n"):
        if line.startswith("```"):
            in_pre = not in_pre
        elif not in_pre and line.startswith("=>"):
            target, _, label = line[2:].strip().partition(" ")
            line = f"=> {rewrite(target)} {label}".rstrip()
        elif not in_pre and line.startswith("####"):
            # Gemtext has three heading levels.
            line = "###" + line.lstrip("#")
        out.append(line)
    return "\n".join(out)


def article_gemtext(article, rewrite):
    text = md2gemini(
        prepare_markdown(article["body"]),
        links="copy",
        plain=True,
        strip_html=True,
    )
    text = rewrite_link_lines(text, rewrite).strip()
    footer = ["", "---"]
    if article["date"]:
        footer.append(f"Last edited {article['date']}")
    footer += [f"=> {tag_path(t)} Tag: {t}" for t in article["tags"]]
    footer += [
        f"=> {SITE_URL}/articles/{quote(article['name'])} This article on the web",
        "=> / Home",
    ]
    return text + "\n" + "\n".join(footer) + "\n"


# --- HTML fragments (index.html sections, pseudo resume details) -------------

def html_to_gemtext(fragment, rewrite):
    """Paragraphs and lists of simple HTML, as gemtext lines.

    Links inside a paragraph follow it as link lines; a list item that is just
    a link becomes a link line itself.
    """
    soup = BeautifulSoup(fragment, "html.parser")
    lines = []

    def text_of(el):
        return " ".join(el.get_text().split())

    def links_of(el):
        return [f"=> {rewrite(a['href'])} {text_of(a) or a['href']}"
                for a in el.find_all("a", href=True)]

    blocks = soup.find_all(["p", "li"]) or [soup]
    for el in blocks:
        text = text_of(el)
        if el.name == "li":
            anchors = el.find_all("a", href=True)
            if len(anchors) == 1 and text_of(anchors[0]) == text:
                lines.append(f"=> {rewrite(anchors[0]['href'])} {text}")
            else:
                lines.append(f"* {text}")
                lines += links_of(el)
        elif text:
            if lines:
                lines.append("")
            lines.append(text)
            lines += links_of(el)
    return lines


# --- Pages -------------------------------------------------------------------

def index_gemtext(articles, all_tags, rewrite):
    with open("templates/index.html", "r") as f:
        soup = BeautifulSoup(f.read(), "html.parser")
    about = soup.find("section", id="about")
    connect = soup.find("section", id="connect")

    lines = ["# Jack Hagen", ""]
    if about:
        lines += html_to_gemtext(str(about), rewrite)
    lines += ["=> /pseudo_resume.gmi My pseudo resume", ""]

    lines.append("## Articles")
    for a in articles:
        if a["name"] in tags.HIDDEN_FROM_HOMEPAGE:
            continue
        date = f"{a['date']} " if a["date"] else ""
        lines.append(f"=> {article_path(a['name'])} {date}{a['name']}")
    lines.append("")

    lines.append("## Tags")
    lines += [f"=> {tag_path(t)} {t}" for t in sorted(all_tags, key=str.lower)]
    lines.append("")

    if connect:
        lines.append("## Connect")
        lines += html_to_gemtext(str(connect), rewrite)
        lines.append("")

    lines.append(f"=> {SITE_URL}/ The website")
    return "\n".join(lines) + "\n"


def tag_gemtext(tag, articles):
    lines = [f"# Articles tagged {tag}", ""]
    for a in articles:
        if tag in a["tags"]:
            date = f"{a['date']} " if a["date"] else ""
            lines.append(f"=> {article_path(a['name'])} {date}{a['name']}")
    lines += ["", "=> / Home"]
    return "\n".join(lines) + "\n"


def pseudo_resume_gemtext(rewrite):
    data = pseudo_resume.page_data()
    cat_label = data["cat_label"]
    lines = [
        "# Pseudo Resume",
        "",
        "I don't like resumes. They're annoying and formal and don't have enough room for the "
        "things and nuances I think employers should know. This is everything that belongs on "
        "mine, most important first.",
        "",
        f"=> {article_path('Pseudo Resume')} The stream-of-consciousness version",
        f"=> {SITE_URL}/pseudo_resume The interactive timeline on the web",
        f"=> {SITE_URL}/resume The formal PDF resume",
    ]
    for e in data["fallback"]:
        cats = ", ".join(cat_label[c] for c in e["cats"])
        lines += ["", f"## {e['title']}", f"{e['period']} · {cats}"]
        lines += [f"* {r['title']}, {r['period']}" for r in e["roles"]]
        if e["summary"]:
            lines += ["", e["summary"]]
        for d in e["details"]:
            lines += [""] + html_to_gemtext(f"<p>{d}</p>", rewrite)
        if e["children"]:
            lines.append("")
            lines += html_to_gemtext(
                "<ul>" + "".join(f"<li>{c}</li>" for c in e["children"]) + "</ul>", rewrite)
        if e["links"]:
            lines.append("")
            lines += [f"=> {rewrite(l['url'])} {l['label']}" for l in e["links"]]
    lines += ["", "=> / Home"]
    return "\n".join(lines) + "\n"


# --- Build -------------------------------------------------------------------

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def unsafe_out_dir(target, repo):
    """True if wiping `target` could take the repo or part of it with it.

    The output directory is deleted before each build, so it must not be the
    repo, a directory above it, or any folder inside it other than gemini/.
    """
    target, repo = os.path.realpath(target), os.path.realpath(repo)
    if os.path.commonpath([target, repo]) == target:  # the repo or above it
        return True
    if os.path.commonpath([target, repo]) == repo:  # inside the repo
        return os.path.relpath(target, repo) != "gemini"
    return False


def build(out_dir):
    here = os.path.dirname(os.path.abspath(__file__))
    target = os.path.abspath(out_dir)
    if unsafe_out_dir(target, here):
        sys.exit(f"gemini_build: refusing to wipe {target}")
    articles = load_articles()
    names = {a["name"] for a in articles}
    all_tags = {t for a in articles for t in a["tags"]}

    # Rebuild from scratch so deleted articles don't linger.
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)

    home = make_rewriter(names, all_tags, SITE_URL + "/")
    write(os.path.join(out_dir, "index.gmi"), index_gemtext(articles, all_tags, home))
    for a in articles:
        rewrite = make_rewriter(names, all_tags, f"{SITE_URL}/articles/{quote(a['name'])}")
        write(os.path.join(out_dir, "articles", a["name"] + ".gmi"), article_gemtext(a, rewrite))
    for t in all_tags:
        write(os.path.join(out_dir, "tag", t + ".gmi"), tag_gemtext(t, articles))
    resume_rewrite = make_rewriter(names, all_tags, f"{SITE_URL}/pseudo_resume")
    write(os.path.join(out_dir, "pseudo_resume.gmi"), pseudo_resume_gemtext(resume_rewrite))

    print(f"gemini: wrote {len(articles)} articles, {len(all_tags)} tags to {out_dir}/")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "gemini")
