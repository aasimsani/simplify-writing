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

## Example: assistant prose to technical writing

The fixtures `vale/examples/slop.md` and `vale/examples/slop-rewritten.md` hold
this example, so every number below comes from running the linters on them.

**Before.** A typical assistant reply about a change:

<!-- vale off -->
> Great question! It's important to note that webhook delivery is a crucial part
> of our ecosystem. I've implemented a robust, comprehensive retry mechanism that
> seamlessly handles transient failures — ensuring that no event is ever lost.
> Essentially, when a delivery fails, the system will intelligently retry up to 5
> times, leveraging exponential backoff (from 2 seconds up to 32 seconds) in order
> to avoid overwhelming the receiver. This is a game-changing improvement.
> Furthermore, events that exhaust all retries are gracefully moved to a
> dead-letter queue, where they can be inspected later. It's worth mentioning
> that you should monitor the queue depth going forward. Let me know if you'd
> like me to make any further changes!
<!-- vale on -->

**What the linters flag.** Vale reports 31 findings with the description
profile:

| Source | What it catches |
|---|---|
| `SimplifyWriting` | 4 lead-ins and closers: "It's important to note," "in order to," "It's worth mentioning," "Let me know if" |
| `SimplifyWriting` | 7 model-favored words: crucial, ecosystem, robust, comprehensive, seamlessly, leveraging, game-changing |
| `SimplifyWriting` | The em dash and the ambiguous "This is" |
| ai-tells | "Great question" |
| STE100 | 2 contractions, the passive "be inspected," the review words "avoid," "should" and "further," and a 7-sentence paragraph |
| Google | 2 exclamation marks, "me" twice, "our," "will," the parenthetical and "in order to" |
| Readability | Flesch–Kincaid grade 10.5 against a target below 8, and reading ease 45.5 against a target above 70 |

`harper-cli` finds nothing, because the paragraph is grammatical. Its problems
are style, not grammar.

**After.** The rewrite keeps every fact. It keeps the 5 retries, the 2-to-32-second
backoff and its reason, the dead-letter queue and the monitoring advice.

> Webhook delivery retries a failed request up to 5 times. The retries use
> exponential backoff from 2 seconds to 32 seconds, so they do not overwhelm the
> receiver. An event that fails all 5 retries moves to a dead-letter queue, where
> you can inspect it later. You should monitor the depth of that queue.

| Measure | Before | After |
|---|---|---|
| Vale findings | 31 | 2 |
| Words | 115 | 54 |
| Flesch–Kincaid grade | 10.5 | below 8 |
| Flesch reading ease | 45.5 | 68.3 |

The two findings left are deliberate:

- "should" stays, because the original gives advice. Changing it to "Monitor"
  would turn the advice into a requirement.
- Reading ease stays just under 70, because "exponential backoff" and
  "dead-letter queue" are the correct terms.

The rewrite also removes things no linter flags. "Intelligently," "gracefully,"
"essentially" and "furthermore" add nothing. "No event is ever lost" goes
because the text only supports a weaker claim: the failed events move to a queue.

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
