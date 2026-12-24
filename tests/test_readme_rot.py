import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from readme_rot.checks import Checker
from readme_rot.cli import main
from readme_rot.markdown import parse, slugify


class ProjectTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def problems(self, readme):
        return Checker(self.root).check(self.write("README.md", readme))

    def messages(self, readme):
        return [p.message for p in self.problems(readme)]

    def shell(self, *lines):
        return self.messages("```sh\n" + "\n".join(lines) + "\n```\n")


class Links(ProjectTest):
    def test_missing_file_is_reported_with_its_line_and_a_suggestion(self):
        self.write("docs/guide.md")
        [problem] = self.problems("Hi\n\nSee [the guide](docs/guid.md).")
        self.assertEqual((problem.line, problem.rule), (3, "missing-file"))
        self.assertEqual(problem.hint, 'Did you mean "guide.md"?')

    def test_letter_case_must_match(self):
        self.write("docs/Guide.md")
        self.assertEqual(self.messages("[a](docs/guide.md)"), ["docs/guide.md does not exist"])

    def test_good_links_pass(self):
        self.write("docs/my guide.md", "# Set up")
        self.write("logo(1).png")
        readme = (
            "[a](docs/my%20guide.md#set-up) [b](<docs/my guide.md>) ![c](logo(1).png \"Logo\")\n"
            "[d](https://example.com/x) [e](mailto:a@example.com) [f](/docs) [g](../../issues)\n"
            '<img src="logo(1).png">\n[h]: docs\n'
        )
        self.assertEqual(self.messages(readme), [])

    def test_html_and_reference_links_are_checked(self):
        self.assertEqual(len(self.messages('<img alt="x" src="a.png">\n\n[ref]: b.png\n')), 2)

    def test_links_inside_code_are_ignored(self):
        self.assertEqual(self.messages("`[a](nope.md)`\n\n```md\n[a](nope.md)\n```\n"), [])

    def test_headings(self):
        self.assertEqual(self.messages("# Set up!\n\n[a](#set-up)"), [])
        [problem] = self.problems("# Installation\n\n[a](#instalation)")
        self.assertEqual(problem.hint, 'Did you mean "installation"?')

    def test_repeated_and_underlined_headings_get_anchors(self):
        self.assertEqual(self.messages("Usage\n=====\n\n## Usage\n\n[a](#usage) [b](#usage-1)"), [])

    def test_ignore_comment(self):
        self.assertEqual(self.messages("[a](nope.md) <!-- readme-rot: ignore -->"), [])
        self.assertEqual(self.messages("<!-- readme-rot: ignore -->\n[a](nope.md)\n[b](no.md)"), ["no.md does not exist"])
        self.assertEqual(self.messages("<!-- readme-rot: ignore -->\n```sh\nnode nope.js\n```\n[b](no.md)"), ["no.md does not exist"])


class Commands(ProjectTest):
    def test_npm_scripts(self):
        self.write("package.json", json.dumps({"scripts": {"build": "x", "test": "x"}}))
        self.assertEqual(self.shell("npm run build && npm test", "yarn run build"), [])
        self.assertEqual(self.shell("$ npm run biuld"), ['package.json has no "biuld" script'])

    def test_make_targets(self):
        self.write("Makefile", "CC := gcc\nall build: x\n\techo hi\n")
        self.assertEqual(self.shell("make build"), [])
        self.assertEqual(self.shell("make CC=clang", "make -j4"), [])
        self.assertEqual(self.shell("make deploy"), ['The Makefile has no "deploy" target'])

    def test_scripts_and_requirements(self):
        self.write("run.py")
        self.assertEqual(self.shell("DEBUG=1 python run.py", "python -m http.server"), [])
        self.assertEqual(
            self.shell("python old.py; ./go.sh", "pip install -r requirements.txt"),
            ["./go.sh does not exist", "old.py does not exist", "requirements.txt does not exist"],
        )

    def test_continued_lines_are_joined(self):
        self.assertEqual(self.shell("python \\", "  old.py"), ["old.py does not exist"])

    def test_nothing_is_guessed_after_changing_folder(self):
        self.assertEqual(self.shell("cd app", "node server.js"), [])

    def test_other_languages_and_broken_quotes_are_left_alone(self):
        self.assertEqual(self.messages("```js\nnode nope.js\n```"), [])
        self.assertEqual(self.shell("echo 'oops"), [])


class Parsing(unittest.TestCase):
    def test_slugs_match_github(self):
        self.assertEqual(slugify("What's new in `v2.0`?"), "whats-new-in-v20")
        self.assertEqual(slugify("[Docs](x.md) & more"), "docs--more")

    def test_a_longer_fence_can_contain_a_shorter_one(self):
        self.assertEqual(parse("````md\n```sh\nnode a.js\n```\n````\n# After").anchors, {"after"})


class CommandLine(ProjectTest):
    def run_cli(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main([str(self.root), *args])
        return code, output.getvalue()

    def test_clean_project(self):
        self.write("README.md", "# Hi")
        self.write("node_modules/x/README.md", "[a](nope.md)")
        self.assertEqual(self.run_cli(), (0, "No rot found in 1 file.\n"))

    def test_problems_fail_the_run_in_every_format(self):
        self.write("README.md", "[a](100%.md)")
        code, text = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("README.md:1  100%.md does not exist", text)
        self.assertEqual(json.loads(self.run_cli("--format", "json")[1])[0]["line"], 1)
        self.assertIn("::error file=README.md,line=1,title=missing-file::100%25.md", self.run_cli("--format", "github")[1])


if __name__ == "__main__":
    unittest.main()
