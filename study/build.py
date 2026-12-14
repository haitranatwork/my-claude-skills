"""Build the study skills for claude.ai.

Shared rules and scripts live in study/shared/<family>/: forum/ for the forum
skills and assignment/ for the assignment skills. This script copies the files
each skill needs from its own family's folder into that skill: rules (.md)
into references/, scripts (.py) into scripts/. It checks each SKILL.md against
claude.ai's upload rules and each script for syntax errors, and writes one zip
per skill to study/dist/. Never edit a copied file: the next build overwrites
it. Edit the file in study/shared/<family>/ and run the build again (see
study/docs/adr/0002 and 0003).

Usage:
    python study/build.py           copy the shared files, then write study/dist/<skill>.zip
    python study/build.py --check   change nothing; exit 1 if a copy is missing, out of date,
                                    or stale, a script does not compile, or a SKILL.md breaks
                                    the upload rules
"""

import argparse
import re
import sys
import zipfile
from pathlib import Path

STUDY = Path(__file__).resolve().parent
SHARED = STUDY / "shared"
DIST = STUDY / "dist"

# Each skill's family, and the shared files it gets, copied from
# study/shared/<family>/ into the skill: a rule (.md) into references/, a
# script (.py) into scripts/. A skill copies only from its own family's folder,
# so a change for one family never changes the other family's zips. Every
# reference file and script lives in a family folder, even one that a single
# skill uses, so every file in references/ and scripts/ is a copy.
SKILLS = {
    "forum-post-create": ("forum", [
        "resource-check.md", "rubric.md", "strong-post.md", "top-band-standard.md",
        "sources.md", "evidence-blocks.md", "personal-examples.md",
        "language.md", "voice-sample.md", "apa7.md", "evidence_screenshots.py",
        "evidence_helper.py", "screenshot-prompt-files.md", "screenshot-prompt-web.md",
    ]),
    "forum-post-review": ("forum", [
        "resource-check.md", "rubric.md", "strong-post.md", "top-band-standard.md",
        "language.md", "voice-sample.md", "apa7.md", "sources.md",
    ]),
    "forum-post-assessment": ("forum", [
        "resource-check.md", "rubric.md", "strong-post.md", "top-band-standard.md",
        "apa7.md", "sources.md", "language.md", "voice-sample.md",
    ]),
    "forum-post-reply": ("forum", [
        "resource-check.md", "sources.md", "evidence-blocks.md", "personal-examples.md",
        "language.md", "voice-sample.md", "apa7.md", "evidence_screenshots.py",
        "evidence_helper.py", "screenshot-prompt-files.md", "screenshot-prompt-web.md",
    ]),
    "assignment-create": ("assignment", [
        "resource-check.md", "rubric.md", "strong-assignment.md", "top-band-standard.md",
        "sources.md", "evidence-blocks.md", "personal-examples.md",
        "language.md", "voice-sample.md", "apa7.md", "evidence_screenshots.py",
        "evidence_helper.py", "screenshot-prompt-files.md", "screenshot-prompt-web.md",
    ]),
    "assignment-review": ("assignment", [
        "resource-check.md", "rubric.md", "strong-assignment.md", "top-band-standard.md",
        "language.md", "voice-sample.md", "apa7.md", "sources.md",
    ]),
}

# Where each kind of shared file goes in a skill, and the first line that marks it as a copy.
FOLDERS = {".md": "references", ".py": "scripts"}
COPY_MARKS = {".md": "<!-- Copied from study/shared/", ".py": "# Copied from study/shared/"}
HEADERS = {
    ".md": COPY_MARKS[".md"] + "{family}/{name} by study/build.py. Edit that file, then run the build again. -->\n\n",
    ".py": COPY_MARKS[".py"] + "{family}/{name} by study/build.py. Edit that file, then run the build again.\n\n",
}

# Upload rules from the claude.ai Help Center article "How to create custom Skills".
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAME_MAX = 64
DESCRIPTION_MAX = 200

SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
SKIP_DIRS = {"__pycache__"}


def read(path):
    # Universal newlines, so a CRLF checkout compares equal to an LF build.
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def is_copy(path):
    try:
        return read(path).startswith(tuple(COPY_MARKS.values()))
    except (OSError, UnicodeDecodeError):
        return False


def copy_path(skill, name):
    """Where a shared file is copied in a skill: references/ for a rule, scripts/ for a script."""
    return STUDY / skill / FOLDERS[Path(name).suffix] / name


def frontmatter_problems(skill):
    skill_md = STUDY / skill / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill}/SKILL.md is missing"]
    match = re.match(r"---\n(.*?)\n---\n", read(skill_md), re.DOTALL)
    if not match:
        return [f"{skill}/SKILL.md has no frontmatter block"]

    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()

    problems = []
    name = fields.get("name", "").strip("\"'")
    if name != skill:
        problems.append(f"{skill}: name '{name}' must match the folder name")
    if not NAME_PATTERN.match(name) or len(name) > NAME_MAX:
        problems.append(
            f"{skill}: name must be lowercase letters, digits, and single hyphens, "
            f"at most {NAME_MAX} characters"
        )

    raw = fields.get("description", "")
    quoted = len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'"
    description = raw[1:-1] if quoted else raw
    if not description:
        problems.append(f"{skill}: description is missing")
    if len(description) > DESCRIPTION_MAX:
        problems.append(
            f"{skill}: description is {len(description)} characters; "
            f"claude.ai allows {DESCRIPTION_MAX}"
        )
    if "<" in description or ">" in description:
        problems.append(f"{skill}: description must not contain < or >")
    if not quoted and (": " in description or " #" in description):
        problems.append(f"{skill}: put the description in quotes, because it contains ': ' or ' #'")
    return problems


def reference_problems(skill, family, names):
    """Every shared file or references/, scripts/, or assets/ path a skill's text names must ship inside that skill."""
    skill_dir = STUDY / skill
    shared = SHARED / family
    shared_names = {path.name for path in shared.iterdir() if path.suffix in FOLDERS}
    sources = [skill_dir / "SKILL.md"] + [shared / name for name in names if name.endswith(".md")]
    sources += sorted((skill_dir / "assets").glob("*.md"))
    problems = []
    for source in sources:
        if not source.is_file():
            continue
        for target in sorted(set(re.findall(r"`([\w./-]+\.(?:md|py))`", read(source)))):
            if target not in shared_names and not target.startswith(("references/", "scripts/", "assets/")):
                continue  # an example file name, such as an output file, not a pointer
            name = target.removeprefix("references/").removeprefix("scripts/")
            candidates = [skill_dir / target] + [skill_dir / folder / name for folder in FOLDERS.values()]
            # A file on the skill's list ships, even before the first build has copied it.
            shipped = name in names or any(c.is_file() for c in candidates)
            if not shipped:
                problems.append(f"{skill}: {source.name} points to {target}, which the skill does not ship")
    return problems


def script_problems(source, text):
    """A shared script must compile, or the skill would ship a script that cannot run."""
    try:
        compile(text, str(source), "exec")
    except SyntaxError as error:
        return [f"{source.relative_to(STUDY.parent).as_posix()} does not compile: line {error.lineno}: {error.msg}"]
    return []


def sync(check):
    """Bring every skill's copies in line with its family's folder in study/shared/. Return the problems found."""
    problems, compiled = [], set()
    for skill, (family, names) in SKILLS.items():
        problems += frontmatter_problems(skill)
        problems += reference_problems(skill, family, names)
        for name in names:
            source = SHARED / family / name
            if not source.is_file():
                problems.append(f"study/shared/{family}/{name} is missing")
                continue
            text = read(source)
            if source.suffix == ".py" and source not in compiled:
                compiled.add(source)
                problems += script_problems(source, text)
            target = copy_path(skill, name)
            shown = target.relative_to(STUDY).as_posix()
            expected = HEADERS[source.suffix].format(family=family, name=name) + text
            current = read(target) if target.is_file() else None
            if current == expected:
                continue
            if check:
                state = "missing" if current is None else "out of date"
                problems.append(f"{shown} is {state}")
            else:
                write(target, expected)
                print(f"copied   {shown}")
        # A copy of a shared file the skill no longer uses is stale.
        for folder in sorted(set(FOLDERS.values())):
            directory = STUDY / skill / folder
            if not directory.is_dir():
                continue
            for path in sorted(directory.iterdir()):
                if path.is_file() and path.name not in names and is_copy(path):
                    shown = path.relative_to(STUDY).as_posix()
                    if check:
                        problems.append(f"{shown} is a stale copy")
                    else:
                        path.unlink()
                        print(f"removed  {shown}")
    return problems


def package():
    """Write study/dist/<skill>.zip with the skill folder at the root of the zip."""
    DIST.mkdir(exist_ok=True)
    for skill in SKILLS:
        zip_path = DIST / f"{skill}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted((STUDY / skill).rglob("*")):
                skipped = path.name in SKIP_FILES or path.suffix == ".pyc" or SKIP_DIRS & set(path.parts)
                if path.is_file() and not skipped:
                    zf.write(path, path.relative_to(STUDY).as_posix())
        print(f"zipped   study/dist/{zip_path.name}")


def main():
    parser = argparse.ArgumentParser(description="Build the study skills for claude.ai.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="change nothing; exit 1 if a copy is missing, out of date, or stale, "
        "a script does not compile, or a SKILL.md breaks the upload rules",
    )
    args = parser.parse_args()

    problems = sync(args.check)
    if problems:
        for problem in problems:
            print(f"problem: {problem}", file=sys.stderr)
        return 1
    if args.check:
        print("All skills are up to date.")
        return 0
    package()
    return 0


if __name__ == "__main__":
    sys.exit(main())
