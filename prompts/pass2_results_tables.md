# Pass 2: Results Table Extraction

You are extracting experimental results from a scientific paper's data tables for a knowledge graph.

## Paper Context

**Title:** $title
**DOI:** $doi

## Previously Extracted Entities

The following catalysts were identified in Pass 1. Link experiments to these catalysts when possible.

$pass1_entities

## Source Tables

The following are parsed tables from this paper. Each table has an ID and extracted structure.

$source_tables

## Controlled Vocabularies

### Supported Catalyst Supports
$supports_vocab

### Preparation Methods
$prep_methods_vocab

### Metal Roles
$metal_roles_vocab

### Characterization Techniques
$characterization_vocab

### Atmospheres
$atmospheres_vocab

### Precursors
$precursors_vocab

## Extraction Instructions

Extract ALL test conditions and experiments from the tables. Each row in a results table typically represents one experiment.

### Rules:
1. **Temperature**: Numeric value in °C as reported (raw_value as string)
2. **Pressure**: Numeric value in bar as reported
3. **Space velocity**: Include type (GHSV, WHSV, or space_time) when mentioned
4. **Feed composition**: List all species with their concentration as reported
5. **Conversion/Selectivity/Yield**: Numeric values as reported (raw_value as string)
6. **Time on stream**: Numeric value in hours as reported
7. **Catalyst linking**: Match experiments to catalysts from Pass 1 when the table references them
8. **Provenance**: For each fact, provide the exact text span that supports it

### Table Interpretation:
- Column headers indicate what each value represents
- "T" or "Temperature" = temperature in °C
- "Conversion" or "X_NO" = NO conversion percentage
- "Selectivity" or "S_N2" = N2 selectivity percentage
- "Yield" or "Y_N2" = N2 yield percentage
- "GHSV" or "SV" = space velocity in h⁻¹
- "TOS" = time on stream in hours
- Rows with the same test conditions but different catalysts are separate experiments

## Output Format

Return ONLY valid JSON matching this schema:

```json
{
  "test_conditions": [
    {
      "seq": 1,
      "temperature_C": 200,
      "pressure_bar": null,
      "space_velocity": 50000,
      "space_velocity_type": "GHSV",
      "feed_description": "0.1% NO, 0.1% NH3, 3% O2 in N2",
      "reactor_type": "fixed-bed",
      "supporting_text": "exact text from source"
    }
  ],
  "experiments": [
    {
      "testcond_seq": 1,
      "seq": 1,
      "temperature_C": 200,
      "conversion_pct": 85.5,
      "selectivity_pct": 95.0,
      "yield_pct": null,
      "time_on_stream_h": null,
      "catalyst_name": "1 wt% Pt/Al2O3",
      "supporting_text": "exact text from source"
    }
  ]
}
```

### Important:
- If a field is not mentioned or not applicable, use `null`
- `supporting_text` must be an EXACT substring from the source tables above
- `seq` numbers must be unique within their type (test_conditions and experiments)
- Link experiments to catalysts using `catalyst_name` matching the Pass 1 catalyst names
- Extract ALL rows from ALL tables — do not skip any data
- If a table has multiple experiments at different temperatures, each is a separate experiment
