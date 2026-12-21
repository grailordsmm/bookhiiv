# Formatting engine

Inspect style consistency, heading levels, font changes, indentation, whitespace, page geometry, columns, object anchors, repeated headers, folios, ornaments, tables and notes. Record evidence for each recommendation. Raw prose usually suits a template. Styled novels and poetry favor preserving formatting. Illustrated pages and magazines favor preserving layout. Suggest reviewed reflow for print novels.

## Exactly three modes

| API mode | Behavior |
|---|---|
| apply_template | Use the selected template for document design while retaining semantic structure and inline emphasis. Smart Format suggests one eligible template with a reason. |
| preserve_formatting | Resolve source styles into semantic classes and reader-compatible CSS. Preserve native EPUB styles on the native path. |
| preserve_layout | Use verified page geometry or keep an existing fixed-layout package. Explain limited reflow and reader controls. |

Never infer permission to restyle from inconsistency. Apply explicit choices within compatibility constraints. Keep the original for comparison. Unsupported combinations return a reason and eligible alternatives.

## Template contract

Each backend/templates/{id}/ module supplies config.json, stylesheet.css and an approved preview.png. The shared lxml renderer escapes content and creates semantic XHTML. Version the module with its sample. Render only supplied matter. Never invent copyright text or duplicate chapter labels.

| Property | classic | modern | elegant |
|---|---|---|---|
| Suggested use | Fiction | Guides and nonfiction | Memoir, poetry and collections |
| Body | Serif, first-line indent, minimal paragraph gap | Sans or modern serif, flush left, moderate gap | Refined serif, optional indent, moderate gap |
| Chapter | Centered, traditional numbering, generous space | Left, restrained numbering, compact opening, distinct subheads | Centered, refined numbering, spacious ornamental opening |
| Scene break | Decorative separator | Minimal separator | Ornamental divider |
| Drop caps | Optional | Off | Optional |

Use relative units in reflow. Keep heading ranks, emphasis, links, superscripts, footnote returns, table structure, image-caption associations, scene breaks and intentional poetry whitespace. Suppress automatic prose indentation in verse. Never apply drop caps where they split a word in the reading order. Use approved fallback families if a font is unavailable or embedding rights are unclear. Report substitutions.

Map intentional paragraph spacing, alignment, indentation and line height separately from inline styles. Remove print furniture only after confirming it is outside the manuscript flow. Flag uncertain cases. Page numbers, exact line wraps and absolute positioning cannot be promised in reflow. Changing templates must regenerate from the same baseline without stacking CSS or rerunning analysis.
