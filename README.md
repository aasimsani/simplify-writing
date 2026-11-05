# simplify-writing

The simplify-writing skill for Claude Code rewrites, writes, audits, and lints
technical English. It follows ASD-STE100, the Simplified Technical English (STE)
standard, Issue 9.

## Install

```bash
brew install vale harper
git clone https://github.com/aasimsani/simplify-writing.git ~/Documents/code/simplify-writing
ln -s ~/Documents/code/simplify-writing ~/.claude/skills/simplify-writing
cd ~/Documents/code/simplify-writing/vale && vale --no-global --config=description.ini sync
```

Start the skill with `/simplify-writing`. You can also ask Claude to "simplify
this," "lint the English in docs/," or "audit this prose."

The repository is also a Claude Code plugin marketplace with no hooks:

```text
/plugin marketplace add aasimsani/simplify-writing
/plugin install simplify-writing@aasimsani-plugins
```

## What the fork changes

The skill is a fork of Naman Bajpai's
[ste-writing](https://github.com/bajpainaman/ste-writing). The chapters,
references, cheatsheet, patterns, glossary, and STE100 Vale styles come from
that project. The fork changes how the skill lints:

- The skill runs only two programs, `vale` and `harper-cli`. The fork removes
  the upstream Python linter, Vale installer, session and edit hooks,
  personal-profile installer, CI enabler, and dictionary builder.
- Four checks that only the upstream Python linter had become Vale rules in
  `vale/styles/SimplifyWriting/`. They flag em dashes, AI lead-ins, AI-favored
  words, and an ambiguous "this." The AI word list leaves out "underscore,"
  because technical prose uses that word as the name of a character.
- Vale also loads the Google, Readability, Microsoft, proselint, and ai-tells
  packages at pinned versions. Each profile `.ini` file lists the rules
  that run and says why the others are off.
- Harper runs as the native `harper-cli` program, not as the Vale port of
  Harper. [harper/README.md](harper/README.md) compares the two and lists the
  ignored rules.

## Example: assistant prose to technical writing

Two fixtures hold this example: `vale/examples/slop.md` and
`vale/examples/slop-rewritten.md`. Every number below comes from a run of the
linters on those files.

**Before.** Here is a typical assistant reply about a code change:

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

**What the linters flag.** With the description profile, Vale reports 31
findings. The table quotes the flagged text, so Vale skips it when it lints
this README.

<!-- vale off -->
| Source | What it catches |
|---|---|
| `SimplifyWriting` | 4 lead-ins and closers: "It's important to note," "in order to," "It's worth mentioning," and "Let me know if" |
| `SimplifyWriting` | 7 model-favored words: crucial, ecosystem, robust, comprehensive, seamlessly, leveraging, and game-changing |
| `SimplifyWriting` | The em dash and the ambiguous "This is" |
| ai-tells | "Great question" |
| STE100 | 2 contractions, the passive "be inspected," the review words "avoid," "should," and "further," and a 7-sentence paragraph |
| Google | 2 exclamation marks, "me" twice, "our," "will," the parenthetical, and "in order to" |
| Readability | Flesch–Kincaid grade 10.5 against a target below 8, and reading ease 45.5 against a target of more than 70 |
<!-- vale on -->

`harper-cli` finds nothing, because the paragraph has no grammar errors. Every
problem in it is a style problem.

**After.** The rewrite keeps every fact. It keeps the 5 retries, the
2-to-32-second backoff and its reason, the dead-letter queue, and the
monitoring advice.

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

Two findings stay on purpose:

- The word "should" stays, because the original gives advice. If the rewrite
  said "Monitor," it would turn the advice into a requirement.
- Reading ease stays just under 70, because "exponential backoff" and
  "dead-letter queue" are the correct terms.

The rewrite also removes text that no linter flags. The words "intelligently,"
"gracefully," "essentially," and "furthermore" add nothing. The claim that "no
event is ever lost" goes too, because the text supports only a weaker claim,
that failed events move to a queue.

## Run the linters directly

```bash
# General technical English. Swap in procedure.ini or safety.ini.
vale --no-global --config=vale/description.ini README.md docs/

# Grammar Vale cannot parse. harper-cli exits 1 when it finds lints.
harper-cli lint --no-color --format compact \
  --ignore "$(cat harper/ignore.txt)" README.md docs/
```

Vale lints Markdown, text, reStructuredText, AsciiDoc, and HTML files. It also
lints the comments and docstrings of Python files. `harper-cli` reads HTML as
plain text and includes code blocks, so for an HTML page, lint a copy of its
prose.

## Profiles

| Profile | Config | Sentence limit | Adds |
|---|---|---|---|
| Description | `vale/description.ini` | 25 words | Paragraph length |
| Procedure | `vale/procedure.ini` | 20 words | Imperatives, one instruction per step, notes without instructions |
| Safety | `vale/safety.ini` | 20 words | Risk level, command first, stated consequence |

All three profiles load the same packages with the same settings.

## Verify the setup

Run the fixtures in `vale/examples/` to see each linter work:

```bash
cd vale
vale --no-global --config=description.ini examples/ai-prose.md
harper-cli lint --no-color --format compact --ignore "$(cat ../harper/ignore.txt)" examples/grammar.md
```

`ai-prose.md` triggers all four `SimplifyWriting` rules. `grammar.md` has 12
planted grammar errors, and `harper-cli` catches 9 of them. It misses three:

<!-- vale off -->
- "the rules is"
- "me and the reviewer"
- "there is three workers"
<!-- vale on -->

## Limits

These checks cover style. A clean result does not certify STE compliance. A
person still needs to review meaning, part of speech, technical-term status,
and safety decisions. This fork leaves out the upstream full-book dictionary
build, so the `STE100Dictionary` rows in [vale/coverage.md](vale/coverage.md)
fall back to contextual review.

## Writing shape

The plugin also ships a second skill, `writing-shape`, in
[skills/writing-shape](skills/writing-shape/SKILL.md). It draws the narrative
shape of a story, essay, or post with the StoryScope method from Russell et
al. (arXiv:2604.03136). Claude answers the paper's 304 narrative questions,
one dimension at a time. The skill scores the answers with the paper's
released classifiers and its 61,000-story corpus. Then it writes an HTML
report with these parts:

- a shape profile across nine narrative dimensions
- the paper's map of human and AI stories, with the text on it
- the 30 core features that separate human from AI fiction
- rarity, attribution, and per-dimension classifier evidence
- the plot skeleton

Set it up once:

```bash
python3 -m pip install -r skills/writing-shape/requirements.txt
python3 skills/writing-shape/scripts/shape.py fetch
```

Then ask Claude for "the shape of this post" or "a writing-shape report for
these stories." [references/method.md](skills/writing-shape/references/method.md)
lists what comes from the paper and what the skill adds.
[examples/inattentional-blindness](skills/writing-shape/examples/inattentional-blindness)
holds a full worked run.

## License

The skill uses the MIT License. [LICENSE](LICENSE) keeps the upstream copyright
notice. The StoryScope taxonomy, prompts, and encoder in `skills/writing-shape`
are MIT-licensed by Jenna Russell. See
[skills/writing-shape/data/STORYSCOPE_LICENSE](skills/writing-shape/data/STORYSCOPE_LICENSE).
