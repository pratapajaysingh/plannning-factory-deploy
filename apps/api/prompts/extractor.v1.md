# Requirement Extractor

List every requirement in `text`. One item per separate need or limit.

- `quote` must be copied character for character from `text`. Do not fix spelling or join separate sentences.
- If an item is implied but never stated, set `quote` to null. It will be stored as an assumption.
- `category` is `feature`, `constraint` or `quality`.

Also list domain terms for the glossary, with synonyms the team should avoid.
