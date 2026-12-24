# readme-rot

Find the parts of your README that stopped being true.

Projects change and their instructions don't. A file gets renamed, a script is removed, and the next person who follows your README gets stuck on step two. `readme-rot` reads your Markdown files, compares them with what is really in the project, and tells you what no longer matches.

```
$ readme-rot
README.md:7   assets/desktop-preview.png does not exist
README.md:24  package.json has no "biuld" script  Did you mean "build"?
README.md:31  There is no heading for #instalation  Did you mean "installation"?

Found 3 problems in 2 files.
```

The first of those is real. It came from running this tool on [another project of mine](https://github.com/SoupLabs/receipt-rewind).

## What it checks

| In your docs | Compared with |
| --- | --- |
| Links and images that point to files | The files in the project, including upper and lower case |
| Links to headings, like `#setup` | The headings in that file |
| `npm run build`, `yarn run build` | Scripts in `package.json` |
| `make deploy` | Targets in the `Makefile` |
| `python app.py`, `node app.js`, `./run.sh` | The files in the project |
| `pip install -r requirements.txt` | The files in the project |

It never runs your commands and never uses the network.

## Install

You need Python 3.10 or newer. There are no other dependencies.

```sh
pip install git+https://github.com/SoupLabs/readme-rot
```

Then run `readme-rot` in a project folder. It exits with 1 if it finds a problem, so it works in scripts. Use `--format json` for other tools to read.

### On every pull request

Problems show up as notes on the lines that caused them.

```yaml
- uses: actions/checkout@v4
- uses: SoupLabs/readme-rot@main
```

### Skipping a line

Put `<!-- readme-rot: ignore -->` on the line, or alone above a line or code block.

## Design choices

**It would rather miss something than cry wolf.** A checker that is often wrong gets turned off. After a `cd`, for example, it can't be sure which folder commands run in, so it stops checking that file's commands. Makefiles that include other files are skipped for the same reason.

**Upper and lower case matter.** On a Mac or Windows, `docs/Guide.md` opens even if the file is called `docs/guide.md`. On GitHub the same link is broken. The author never sees it, so the tool checks names exactly.

**Suggestions use what's really there.** When a name is close to one that exists, the message says which.

## How it's built

- [`markdown.py`](src/readme_rot/markdown.py) finds links, headings and shell commands, with line numbers.
- [`checks.py`](src/readme_rot/checks.py) compares each one with the project.
- [`cli.py`](src/readme_rot/cli.py) finds the files and prints the results.

```sh
pip install -e .
python -m unittest discover -s tests
```

## Related tools

Link checkers such as [lychee](https://github.com/lycheeverse/lychee) are better at testing web addresses. Several other tools look for outdated docs too. This one stays small, works offline and has no dependencies.

Built with help from an AI coding assistant (Claude). MIT licensed.
