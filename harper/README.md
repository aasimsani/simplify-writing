# Harper

The skill runs Harper through the native `harper-cli` binary, not the Vale port
of Harper. On `vale/examples/grammar.md`, `harper-cli` finds 9 of the 12 planted
errors and the Vale port finds 3. Every error the port finds, `harper-cli` also
finds, so loading both only duplicates findings.

`ignore.txt` lists the Harper rules the skill switches off. Each one either
repeats a Vale rule or fights technical vocabulary:

- `SpellCheck` flags product names and identifiers.
- `LongSentences`, `UseTitleCase` and `OxfordComma` repeat the STE length rule,
  Google's sentence-case headings and Google's Oxford comma rule.
- `OrthographicConsistency`, `SplitWords` and `DisjointPrefixes` flag
  legitimate technical compounds.
- The `Expand*` rules listed ask for "configuration" over "config," "argument"
  over "arg," "standard input" over "stdin" and similar. Technical prose uses
  those short forms on purpose. The `Expand*` rules for prose shortcuts such as
  "govt," "thru" and "w/" stay on.

`harper-cli config` prints every rule name with its description.
