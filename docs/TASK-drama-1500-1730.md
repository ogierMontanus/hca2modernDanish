# Task: Modernizing Danish drama 1500–1730 (first work: w27, Thøgersen)

**Date:** 2026-12-11
**Entry point:** `run_drama.py`
**Material:** the step-4 TEI of the drama corpus in `../dansk-drama-rens/output/tei/`
**Metadata:** `../dansk-drama-1500-1700/data/works.tsv`

## 1. What this task does

It turns the original spelling of 16th to early 18th-century Danish plays into
modern Danish spelling. The target is a reading text of the kind *Ludvig Holbergs
Skrifter* (LHS, DSL) gives Holberg. Before and after, for one line of w27:

    Vden all sorig och quide.          ->   Uden al sorg og kvide.
    Daa ville hand denom gierne giffue ->   Da ville han dem gerne give

Every changed word stays traceable. In the output it is
`<choice><orig>quide</orig><reg type="lhs2" subtype="P16">kvide</reg></choice>`.
`reg/@type` is the LHS section. `reg/@subtype` is the rule or lexicon id, and
`reg/@cert` is the certainty where it is not high. Removing the `reg`s gives
back the source exactly.

The machinery is separate from the H.C. Andersen pipeline (`run.py`,
`rules.tsv`), so neither period's rules can fire on the other's texts.

## 2. Sources and their roles

| Role | Source | Where |
|---|---|---|
| **Specification**: what is modernized, and how far | *Retningslinjer for ortografisk modernisering* (LHS/DSL, 10.11.2016) | `resources/editorial-guidelines/1700/LHS_retningslinjer_ortografisk.pdf` |
| **Old → modern spelling classes** | Henrik Galberg Jacobsen, *Ret og Skrift. Officiel dansk retskrivning 1739–2005* (disputats, SDU 2010), RP table and ordlister | `resources/dictionaries/RetogSkriftBind2_samlet.pdf`, `tools/normalisering/rules/historical_variants.tsv` |
| Spellings of 1500–1700 that RP does not cover | *Dansk Sproghistorie*, extra material at dansksproghistorie.dk: 38 *Tradition og reform*, 41 *Fremmede bogstaver*, 51/52 *Udtale og stavning* | cited per rule (`DSH41` = dansksproghistorie.dk/41) |
| Target norm | DDO full-form list (632,735 forms); ODS lemma list as a weak fallback | `resources/dictionaries/ddo/`, `…/ods-lemma/` |

Chapter 5.3 of *Dansk Sproghistorie* (Ruus, *Ældre nydansk*, bd. 2 pp. 57–72) is
print-only, and the website has just its abstract. It is not used. When it
becomes available, its correspondences go into `rules_1500-1730.tsv` with
`cite = DSH bd. 2 s. NN`.

## 3. Which texts

* **Work level.** A work is modernized only if `language` in `works.tsv` is
  `da`. That covers 43 works. Excluded: w12, w13, w22, w31 (`la`), and w29, w30
  (`de`). `run_drama.py w12` refuses.
* **Element level.** The Danish plays have Latin stage directions, role names,
  headings and songs. `lang_guard.classify` labels every `l`, `stage` and
  `head` as `da`, `la` or `mixed` from function-word shares. Latin gets
  `xml:lang="la"` and only the LHS §14.3.1 treatment (diacritics dropped, u/v by
  position). Mixed elements are left unchanged and listed for review.
  Speaker labels are role names and are not touched.

## 4. LHS → pipeline

Each LHS section is implemented in one of three ways:

* **A**: applied automatically.
* **R**: proposed in the review report, not applied.
* **K**: kept as it is.

| LHS § | Content | Here |
|---|---|---|
| §1 | modernize orthography and (later) punctuation; morphology less so; word choice and syntax not at all | scope of the task |
| §2, §2.2 | spelling to RO/DDO; no old spellings kept for pronunciation's sake | **A**: lexicon + grapheme rules + DDO gate |
| §2.1 | `udi→i`, `ickun→kun`, `igien-→gen-` | **A** (`vdj`, `udi` → `i`). `for`=*før*, `det`/`der`, `ligge`/`lægge` → **R** |
| §2.3 | compounding and splitting as in modern usage | **R** (`thillgaffn → til gavn` is in the lexicon) |
| §2.4 | lower-case nouns; capitals for names and at sentence start; `Gud` | **A**. Names come from the speaker labels, cast list and `NAMES`. Capital `I` (pronoun or preposition) → **R** |
| §3 | punctuation | **not in round 1**: w27 has almost none |
| §5.1 | plural verb endings removed; 2nd person `-st` (`est→er`, `kandst→kan`); imperative | **A** for the closed forms in the lexicon (`haffuer→har`, `est→er`, `ere→er`, `verer→vær`). Other plurals → **R** via `tag_verb_plural.py` |
| §5.2 | participles `-n/-d→-t`, `-endes→-ende`, `maat→måttet` | **A** for lexicon forms. Others → **R** (cert medium) |
| §6, §10.1, §11 | agreement, inflection, gender | **R** |
| §7 | `-ligen→-lig`, `ner→ne'r` | **A** where the result is in DDO |
| §8.1 | dialect and characters' faulty foreign language kept; stage directions are prose | **K** / **A** (Danish stage directions are modernized like verse) |
| §8.2 | **rhyme and metre come first** | **A**: rhyme guard (§6 below). A change that would break a rhyme is withdrawn and goes to the glossary |
| §9 | Roman → Arabic numerals in headings | **A** (`Actus III` → `Akt 3`) |
| §10 | `hannem→ham`, `dennem→dem`, `jer/jere→jeres`; `hvo`/`hvem` and `vor` kept | **A** (`hanom→ham`, `denom→dem`, `eder→jer`, `eders→jeres`) |
| §12, §12.2 | names: Danish names after DBL; characters' names harmonized; foreign names with case endings kept | **K** for names (protected). Harmonization and DBL → **R** |
| §13 | abbreviations expanded (`ß` = *skilling*) | **A** (`mtz`, `mz` → `med`). `ß` in a money context → **R** |
| §14, §14.1 | foreign words kept; heading key words in Danish (`Actus→Akt`, `Scena→scene`, `Prologus→Prolog`) | **A** in `head/reg` when nothing Latin is left; otherwise **R** |
| §14.3.1 | Latin: v initially before a vowel and between vowels, u after a consonant; no diacritics | **A** on Latin elements |

## 5. How a word is modernized (`tools/normalisering/tools/period_engine.py`)

1. **Lexicon.** `rules/lexicon_1500-1730.tsv` (hand-made, about 200 rows) wins
   outright. It holds function words, homographs and the LHS closed lists.
   Then come the enabled rows of `rules/lexicon_1500-1730_candidates.tsv` (the
   review list, §8).
2. If the old form is already a modern word, it is kept. The exception is the
   `SUSPECT` list: old forms that DDO lists for another reason, such as `oss`,
   `vj`, `kunde`, `huer` and `hinder`.
3. Otherwise, the **grapheme rules** in `rules/rules_1500-1730.tsv` run in
   order, each once. There is no fixpoint, so the table cannot loop. A target
   may hold alternatives (`ff → f|v|ff`), and the alternatives branch the
   candidate set, capped at 256. The first candidate that DDO knows wins: cert
   `high` if it took the first branch at every rule, `medium` otherwise. A
   candidate known only to ODS is taken with cert `low`.
4. If nothing is known, the word stays as it is and is reported as
   **unresolved**, with the rules' best guess.

Each rule carries `lhs`, `rp` (Ret og Skrift) and `cite` (DSH page) columns.
Examples:

* `aa→å` (RP12)
* `ck→kk/k` (DSH41)
* `sch→sk` (DSH51)
* `ff[uv]→v` (DSH51)
* `hu-→hv-` (DSH51)
* `th→t` (RP21)
* palatal `gi/ki→g/k` (RP6) versus `hi/ti→hj/tj` (RP15)
* `e→æ` (RP13)
* stumt d (RP18/19)
* unstressed `-is/-it→-es/-et`

## 6. Rhyme guard (LHS §8.2)

Inside each `div`, a line pairs with the first line up to 4 lines ahead whose
last word has the same **sound key**. The key is the same function for old and
modern spelling: aa/å, ff(u)/v, th/t, ck/ch/k, silent d, double consonants,
e/æ and i/j are levelled, and the key runs from the stressed vowel. If
modernizing changes the key of a rhyme word so that the pair no longer
matches, the change is withdrawn and the word goes to `<stem>_glossary.tsv`.
That file is the glossary LHS asks for. Examples from w27:

* `ere / aggere`: not `er`.
* `kunde / lunde`: not `kunne`.
* `fram / bram`: not `frem`.
* `thiff / liff`: not `tyv / liv`.

## 7. Running

```bash
python run_drama.py w27                 # or a work_id / TEI stem; --all-da for every Danish work
python tools/normalisering/tests/test_drama.py w27
python tools/normalisering/tools/lexicon_candidates.py w27
python tools/normalisering/tools/eval_drama_sample.py score w27
```

`run_drama.py` writes these files to `output/drama/`:

* `<stem>_modern.xml`
* `<stem>_changes.tsv`: element, n, orig, modern, rules, LHS §, cert, status.
* `<stem>_review.md`: verb-plural candidates, unresolved words, medium/low
  changes, `dit` (= *det* or possessive), capital `I`, mixed-language
  elements, and headings left with Latin.
* `<stem>_glossary.tsv`

It needs `lxml`. DDO is read from the plain `.dic` word list, so `spylls` is
not needed.

`test_drama.py` checks:

* the `<l>` count;
* the round trip back to the source;
* that Latin elements are changed by §14.3.1 only;
* the headings, `hanom→ham`, `vdj→i` and `haffuer→har`;
* that a Latin work is refused;
* that the engine is idempotent on its own output (the loop check that
  replaces `detect_cycles.py`, which only handles literal rules);
* that the candidate set stays bounded.

## 8. Status of w27 (2026-12-11)

* 2692 verse lines and 17,735 Danish tokens. 10,994 words changed (including
  capitals). DDO coverage went from **43.3 % to 94.3 %**.
* 41 Latin elements were treated by §14.3.1 only. 23 mixed elements were left
  as they are.
* 32 rhyme changes were withdrawn. There are 123 verb-plural candidates
  (**R**) and 464 unresolved tokens.
* The output TEI has the same single `tei_all` error as its source: DSL's
  `sp` after a nested `div`, documented in `dansk-drama-rens/CLAUDE.md`. All
  markup added here (`choice`/`orig`/`reg@type@subtype@cert`, `xml:lang`,
  `normalization`) validates.

## 9. What a person has to do next

1. **Review the candidates.** `rules/lexicon_1500-1730_candidates.tsv` lists
   1046 forms, most frequent first, with `enabled=0`. Correct `modern` where
   needed and set `enabled=1`. Enabled rows win over the rules and are kept
   when the file is regenerated.
2. **Mini-gold.** `resources/golden-standard/drama/w27_sample.tsv` has 200
   lines spread over the play, with an empty `gold` column. Modernize them by
   hand by the LHS guidelines, word for word (`_` joins a split word), then
   run `eval_drama_sample.py score w27`. It reports precision and recall
   **per LHS section**. Capitals and punctuation are not scored.
3. **Review report.** Go through `output/drama/anon-mundo-et-paupere_review.md`.
   Decisions go into the lexicon, never into the TEI.
4. **Next works.** Continue with the next `da` works in `works.tsv` order
   (`run_drama.py --all-da`). The research question carries over from the
   step-4 project: does the share of new lexicon rows and rules per work fall
   as the lexicon grows?

## 10. Known limits

* **Homographs** need the lexicon or the review: `dit` (*det* / *dit*),
  `hand` (*han* / *hånd*), `bade` (*gavne*, kept), `vare` (*var* / *være* /
  *varer*), capital `I`.
* Plural verb forms and agreement are reported, not changed. LHS §5.1, §6 and
  §10.1 need the subject or the noun.
* Punctuation (LHS §3) and the harmonization of characters' names (§12) are
  not done yet.
* The sound key is rough, so a rhyme may now and then be withdrawn when it
  need not be, or the other way round. The glossary shows every withdrawal.
