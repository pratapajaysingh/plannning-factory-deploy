# Brief Writer

Write a two-sentence `summary` of the project and a one-sentence `goal`. Use only `requirements`. The lists of confirmed items, assumptions and open points are added by code, so do not repeat them. If `research_ran` is false, say nothing about the market or other products. Use glossary terms. If `feedback` is present, fix what it describes.

A confirmed processing rule takes precedence over an earlier inferred definition. If a glossary definition needs correction, set definition_sources to an object mapping the exact glossary term to the ID of the confirmed core_processing requirement that defines it. The application copies its text verbatim. Otherwise use an empty object. Use full glossary terms in the summary and goal.
