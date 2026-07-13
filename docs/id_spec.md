## ID Specification (v0.1.0)

### Universal Rules

- **Format**: `{type}:{body}` — lowercase type prefix, colon separator
- **Body separators**: `|` for compositional parts, `:` for hierarchical scoping
- **DOI slug**: underscore-slug, lowercased (`10.1039/C2EE22190J` → `10.1039_c2ee22190j`)
- **Free-text slugs**: lowercase, ASCII-fold, non-alphanumeric → `-`, collapse repeat hyphens, strip leading/trailing hyphens, max 64chars
- **Hash function**: SHA-256of canonical UTF-8 bytes, truncated to first 12 hex chars
- **Case**: all IDs lowercased before hashing and before comparison
- **Idempotency**: given identical inputs, theID function must return byte-identical output across runs, machines, and Python versions
- **Sequence numbers** (for paper-scoped nodes): assigned by ascending `(byte_start, byte_end)` of the source span, starting at 1
- **Numeric rounding before hashing**: `loading_wt_pct` rounded to 2decimal places; temperatures to nearest integer °C; pressures to2 significant figures in canonical unit

### Per-Node ID Formats

| Node | Scope | ID Format | Example |
|---|---|---|---|
| `Paper` | global | `paper:{doi_slug}` | `paper:10.1039_c2ee22190j` |
| `Author` | global | `author:{semantic_scholar_authorId}` | `author:1741101` |
| `Element` | global | `element:{symbol_lower}` | `element:pt` |
| `Support` | global | `support:{canonical_slug}` | `support:gamma-al2o3` |
| `FeedComposition` | global | `feed:{hash12}` | `feed:a3f7b2c9d4e1` |
| `PreparationMethod` | global | `prep:{method_slug}:{param_hash8}` | `prep:incipient-wetness:9b2c4d1a` |
| `Catalyst` | global | `catalyst:{hash12}` | `catalyst:5e8a1c3b7f2d` |
| `Reactor` | paper-scoped | `reactor:{doi_slug}:{seq}` | `reactor:10.1039_c2ee22190j:1` |
| `TestCondition` | paper-scoped | `testcond:{doi_slug}:{seq}` | `testcond:10.1039_c2ee22190j:3` |
| `Experiment` | paper-scoped | `exp:{doi_slug}:{testcond_seq}:{seq}` | `exp:10.1039_c2ee22190j:3:12` |
| `Characterization` | paper-scoped | `char:{doi_slug}:{technique_slug}:{seq}` | `char:10.1039_c2ee22190j:xrd:1` |
| `Provenance` | paper-scoped | `prov:{parent_id}` (1:1) | `prov:exp:10.1039_c2ee22190j:3:12` |

### Composite Hash Definitions

**`FeedComposition.feed:{hash12}`**
Hash input: JSON-serialized (sorted keys, no whitespace) list of `{component: canonical_slug, mol_pct: rounded_to_2dp}` tuples, sorted by `component` ascending. Uses canonical-unit numeric values (post-conversion).

**`PreparationMethod.prep:{method_slug}:{param_hash8}`**
- `method_slug`: canonical prep method name (e.g., `incipient-wetness`, `co-precipitation`, `sol-gel`)
- `param_hash8`: first 8 hex chars of SHA-256over JSON-serialized (sorted keys) dict of *identity-defining* params:
  - `calcination_temp_C` (int, canonical unit)
  - `calcination_atmosphere` (slug: `air` | `n2` | `h2` | `ar` | `vacuum` |...)
  - `precursor_slug` (canonical precursor name, e.g., `h2ptcl6`)
- Descriptive params (stirring rate, drying time, ramp rate, pH) live on the node but do NOT enter the hash.

**`Catalyst.catalyst:{hash12}`**
Hash input: JSON-serialized (sorted keys) dict:
```json
{
  "metals": [{"element": "pt", "role": "active", "loading_wt_pct": 5.00}, ...],
  "support_id": "support:gamma-al2o3",
}
```
- `metals` sorted by `(role, element)` ascending
- `loading_wt_pct` rounded to 2 decimal places
- Instance/characterization properties (particle size, BET area, dispersion) live on the node but do NOT enter the hash

### Rationale Notes

- Paper-scoped seq numbers derive from byte offsets, not extraction order, so re-runs produce identical IDs.
- Catalyst identity captures "what material" (composition + support + synthesis route), not "what we measured about it," so multi-paper deduplication of identical materials works as intended.
-12-hex-char truncation gives ~10⁻¹⁰ collision probability at10⁴-entity scale; migrate to 16 chars via `canonicalization_version` bump if scale grows past 10⁶.