# simplify-writing

A Claude Code skill that rewrites, authors, audits and lints technical English
with ASD-STE100 (Simplified Technical English, Issue 9) guidance.

It is a fork of Naman Bajpai's
[ste-writing](https://github.com/bajpainaman/ste-writing). The chapters,
references, cheatsheet, patterns, glossary and STE100 Vale styles come from
that project. This fork changes how the skill lints:

- The skill runs only two programs, `vale` and `harper-cli`. The upstream
  Python linter, Vale auto-installer, session and edit hooks, personal-profile
  installer, CI enabler and dictionary builder are gone.
- Four checks that existed only in the upstream Python linter become Vale
  rules in `vale/styles/SimplifyWriting/`: em dashes, AI lead-ins, AI-favored
  words and ambiguous "this." The AI word list drops "underscore," because it
  names a character in technical prose.
- Vale also loads the Google, Readability, Microsoft, proselint and ai-tells
  packages at pinned versions. Each profile `.ini` states which rules run and
  why the others are off.
- Harper runs as the native `harper-cli`, not as the Vale port.
  [harper/README.md](harper/README.md) has the comparison and the ignore list.

## Install

```bash
brew install vale harper
git clone https://github.com/aasimsani/simplify-writing.git ~/Documents/code/simplify-writing
ln -s ~/Documents/code/simplify-writing ~/.claude/skills/simplify-writing
cd ~/Documents/code/simplify-writing/vale && vale --no-global --config=description.ini sync
```

Start it with `/simplify-writing`, or ask Claude to "simplify this," "lint the
English in docs/" or "audit this prose."

The repository is also a Claude Code plugin marketplace with no hooks:

```text
/plugin marketplace add aasimsani/simplify-writing
/plugin install simplify-writing@aasimsani-plugins
```

## Run the linters directly

```bash
# General technical English. Swap in procedure.ini or safety.ini.
vale --no-global --config=vale/description.ini README.md docs/

# Grammar Vale cannot parse. harper-cli exits 1 when it finds lints.
harper-cli lint --no-color --format compact \
  --ignore "$(cat harper/ignore.txt)" README.md docs/
```

Vale lints Markdown, text, reStructuredText, AsciiDoc, HTML and the comments
and docstrings of Python files. `harper-cli` reads HTML as plain text, code
blocks included, so lint an extracted prose copy of an HTML page.

## Profiles

| Profile | Config | Sentence limit | Adds |
|---|---|---|---|
| Description | `vale/description.ini` | 25 words | Paragraph length |
| Procedure | `vale/procedure.ini` | 20 words | Imperatives, one instruction per step, notes without instructions |
| Safety | `vale/safety.ini` | 20 words | Risk level, command first, stated consequence |

All three profiles load the same packages with the same settings.

## Verify the setup

The fixtures in `vale/examples/` show each linter working:

```bash
cd vale
vale --no-global --config=description.ini examples/ai-prose.md
harper-cli lint --no-color --format compact --ignore "$(cat ../harper/ignore.txt)" examples/grammar.md
```

`ai-prose.md` triggers all four `SimplifyWriting` rules. `grammar.md` plants 12
grammar errors, and `harper-cli` catches 9 of them. It misses "the rules is," "me and the reviewer" and "there is three workers."

## Limits

These are style checks. A clean result does not certify STE compliance.
Meaning, part of speech, technical-term status and safety decisions still need
review. This fork leaves out the upstream full-book dictionary build, so the
`STE100Dictionary` rows in [vale/coverage.md](vale/coverage.md) fall back to
contextual review.

## License

MIT. See [LICENSE](LICENSE), which keeps the upstream copyright notice.
