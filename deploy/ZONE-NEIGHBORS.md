# Neighboring zones

Locations → Edit location supports neighboring zones in preferred relief order.
Use exact zone names and this format:

    Zone 1 > Zone 2, Zone 3 | Zone 2 > Zone 1

This means Zone 1 prefers relief from Zone 2, then Zone 3. Relationships are directional; specify both directions when appropriate. Self-links, duplicates, and unknown zones are rejected. Empty text clears the preferences.

Location CSVs accept the same text in a `Neighboring Zones` column. Repeat identical metadata on multiple rows, or supply it on one row per location. Imports preview without saving and never overwrite differing existing location metadata; edit that location first.

Each saved/imported zone receives a persistent UUID (`zone_ids`), alongside the existing location ID. Editing neighboring preferences preserves zone IDs. Renaming zones is not an identity-preserving operation yet; do not rename a zone to represent a different physical area. Existing zones receive IDs on their next location save. No map or coordinates are collected in this release.

The three standard shifts now use these preferences for automatic staggered breaks and bounded nearby relief. See [AUTOMATIC-BREAKS.md](AUTOMATIC-BREAKS.md) for exact limits, qualifications and shortage handling. No physical distance, map, or notifications are included.
