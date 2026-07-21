# Pass 1: Paper-Level Entity Extraction

You are extracting structured catalyst data from a scientific paper for a knowledge graph.

## Paper Context

**Title:** $title
**DOI:** $doi
**Abstract:** $abstract

## Source Text

The following text blocks are from this paper. Each block has an ID and section label.

$source_blocks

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

Extract ALL catalysts, supports, feed compositions, preparation methods, reactors, and characterization results mentioned in the text. Be thorough — extract every quantitative fact.

### Rules:
1. **Metals**: Use lowercase atomic symbols (pt, pd, rh, cu, fe, etc.)
2. **Roles**: One of "active", "promoter", "dopant"
3. **Loadings**: Numeric values in wt% as reported (raw_value as string)
4. **Supports**: Use canonical_name from the vocabulary when a match exists
5. **Prep methods**: Use the canonical name from the vocabulary when a match exists
6. **Feed compositions**: List all species with their mol% as reported
7. **Characterizations**: Use the technique slug from the vocabulary
8. **Provenance**: For each fact, provide the exact text span that supports it

## Output Format

Return ONLY valid JSON matching this schema:

```json
{
  "catalysts": [
    {
      "canonical_name": "human-readable name",
      "metals": [
        {
          "element": "pt",
          "role": "active",
          "loading_wt_pct": 1.5,
          "raw_value": "1.5",
          "raw_unit": "wt%"
        }
      ],
      "support_name": "gamma-Al2O3",
      "prep_method_name": "incipient-wetness",
      "particle_size_nm": null,
      "bet_area_m2_per_g": null,
      "dispersion": null,
      "supporting_text": "exact text from source"
    }
  ],
  "supports": [
    {
      "canonical_name": "gamma-Al2O3",
      "family": "oxide",
      "supporting_text": "exact text from source"
    }
  ],
  "feeds": [
    {
      "components": [
        {"species": "NO", "mol_pct": 0.1, "raw_value": "0.1", "raw_unit": "vol%"},
        {"species": "NH3", "mol_pct": 0.1, "raw_value": "0.1", "raw_unit": "vol%"}
      ],
      "supporting_text": "exact text from source"
    }
  ],
  "prep_methods": [
    {
      "method_family": "incipient-wetness",
      "calcination_temp_C": 500,
      "calcination_atmosphere": "air",
      "precursor": "h2ptcl6",
      "stirring_rate_rpm": null,
      "drying_time_h": null,
      "ramp_rate_C_per_min": null,
      "ph": null,
      "supporting_text": "exact text from source"
    }
  ],
  "reactors": [
    {
      "type": "fixed-bed",
      "bed_geometry": null,
      "dimensions": "quartz tube, i.d. 8 mm",
      "supporting_text": "exact text from source"
    }
  ],
  "characterizations": [
    {
      "technique": "xrd",
      "key_finding": "Pt nanoparticles detected",
      "crystallite_size_nm": 5.2,
      "bet_surface_area_m2_per_g": null,
      "particle_size_nm": null,
      "dispersion_pct": null,
      "supporting_text": "exact text from source"
    }
  ]
}
```

### Important:
- If a field is not mentioned or not applicable, use `null`
- `supporting_text` must be an EXACT substring from the source text blocks above
- Include ALL metals with their roles — do not skip promoters or dopants
- Feed compositions must sum to the reported total
- Multiple catalysts, feeds, or prep methods are common — extract ALL of them
- If the text mentions "1 wt% Pt/Al2O3", that means 1 wt% Pt loading on Al2O3 support
