# Method notes

The skill follows the analysis stages of StoryScope. It does not repeat the
paper's feature discovery, because it uses the released 304-feature taxonomy.

## Source

Jenna Russell, Rishanth Rajendhran, Chau Minh Pham, Mohit Iyyer, and John
Wieting. StoryScope paper, arXiv:2604.03136v6, 2026. Code and data:
<https://github.com/jenna-russell/storyscope> (MIT), commit `b82d935`.

## Paper pipeline and skill coverage

| Paper stage | What the paper does | What the skill does |
|---|---|---|
| Data | 10,272 prompts with one human story and five LLM stories per prompt | Uses the released features for 61,575 of those stories |
| Templates | GPT-5.1 fills a NarraBench JSON template per story | Same template prompt (`prompts/template_extraction.md`), filled by Claude |
| Comparison and discovery | GPT-5.1 compares sources and proposes features, and clustering keeps 304 | Uses the released `taxonomy.json` instead |
| Answering features | Gemini 3 Flash answers each dimension in its own call | Same prompt, one dimension at a time, answered by Claude |
| Encoding | One-hot or index codes, multi-hot for multi-select | The release encoder, copied in `scripts/storyscope_core.py` |
| Classification | XGBoost, binary and six-way | The released model weights |
| Roles | Bootstrap SHAP picks 30 core and 75 fingerprint features | Tables 16 and 17 in `data/core_features.json` |
| Space analysis | Z-scored space, centroids, LDA map, rarity with k = 25 | Same, on the 60,975 non-discovery stories |

## Values the skill checks against the paper

- The human and AI means of all 33 core-feature rows, recomputed from the
  released corpus, match Table 16 to two decimals.
- On the 600 discovery-pool stories, the released narrative model gives
  macro-F1 0.997. The released weights were probably trained on these
  stories, so this checks the encoding only.

## Additions and differences

- **Shape axis.** Per dimension, the skill projects the z-scored vector onto
  the line from the AI centroid to the human centroid. It reports the
  percentile of that projection among all corpus stories. The paper gives
  distances between centroids, not this projection.
- **Out-of-corpus note.** The skill compares the distance from the text to
  its nearest source centroid with the distance of each corpus story to its
  own centroid. When the text is farther than 99 percent of those stories,
  the report marks it as outside the corpus.
- **Fingerprint direction.** Table 17 does not give a direction for every
  feature. The skill takes it from the corpus: a match means the text value
  is nearer the source mean than the mean of the other five sources.
- **Reference split.** The paper computes rarity percentiles against
  train and validation stories. The release does not mark those splits, so
  the skill uses every story outside the 100-prompt discovery pool.
- **Feature set.** The released "narrative" models drop the 39 style
  features (265 features, 410 columns). The paper's strict variant also drops
  8 more style-dependent features (257). The skill uses the released models.
- **Non-fiction.** The taxonomy describes fiction. For other text, the
  prompts add a note: the people that the text follows are characters, its
  anecdotes are events, and its close is the resolution. This note is not in
  the paper.
- **Annotator.** The paper uses Gemini 3 Flash. Human annotators agreed
  with it at Cohen's kappa 0.84. Claude has no measured agreement on this taxonomy.

## Reading the numbers

- A P(human) near 0 or 1 from a text outside the corpus shows the side of the
  boundary. It is not a calibrated probability.
- Rarity near 100% for a non-fiction text mostly measures genre distance.
- The shape and the core-feature rows describe narrative choices. They stay
  useful when the classifiers do not apply.
