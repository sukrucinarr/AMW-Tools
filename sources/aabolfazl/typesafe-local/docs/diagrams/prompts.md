# Diagram generation prompts

This set was generated from scratch with the built-in image generation tool. No reference images, image editing, or CLI fallback were used for the final set.

All images intentionally omit the repository name. Preserve this rule when regenerating them: only the diagram title and page number belong in the header.

## System Architecture

Output: `01-system-architecture.png`

> OUTPUT BACKGROUND REQUIREMENT, HIGHEST PRIORITY: Render a complete fully opaque WHITE rectangular page covering every pixel of the entire image. This is a screenshot of a finished white documentation page. Every pixel outside the diagram boxes must be white, including the corners, margins, areas around letters and spaces between connectors. Alpha must be 255 for the entire canvas. NO transparent background, NO cutout, NO isolated object, NO background removal. The white page itself is a required visible part of the composition; preserve it. Do not output black or checkerboard background. This must display identically on dark and light surfaces.
> 
> Generate a BRAND-NEW compact technical block diagram. English text only. A cohesive five-image set with one fixed style.
> Do not include ANY project name, repository name, branding, logo, watermark, or signature anywhere. The header contains ONLY the diagram title on the left and small page number on the right.
> Landscape 16:9 canvas, 1672x941 pixels if possible. Solid fully OPAQUE white #FFFFFF canvas with a technical diagram printed on it. Generous readable text but very compact layout: outer margins about 32px, header about 76px high, diagram starts immediately below it and fills the frame. No oversized title, no subtitle, no footer banner, no decorative graphics, no large empty areas.
> Typeface: clean modern sans-serif; title bold around 46px, block titles bold 32px, block details around 25px. Dark slate #334155 text and thin arrows. Short English labels, thin 2px colored borders, rectangles with subtle 8px corners. Consistent sizes and alignment. All labels fully visible.
> EXACT FIXED PALETTE: input/data/cache blocks #EFF6FF with #93C5FD border; process/model blocks #F5F3FF with #C4B5FD border; output/result blocks #F0FDFA with #99D6C5 border; validation/calibration/diagnostic blocks #FFFBEB with #F4D58D border. Container borders #CBD5E1. No gradients, shadows, textures, or 3D. Never print color codes.
> Draw each arrow precisely with a single arrowhead at its destination, except explicitly bidirectional connections. No connector passes through a label or box. Keep separate paths visually distinct.
> The system runs a local model, reads next-token probabilities, and builds typed JSON in code without generating answer text. Document cache is reused only within one request. Questions are sequential; each suffix is removed after its answer. Calibration defaults to identity. Do not invent extra stages or numerical metrics.
> 
> Header "System Architecture", page "01 / 05". Compact graph with just SIX primary blocks and one small cache chip.
> Top main row four closely spaced blocks left to right, all aligned: blue "Client" / "Document + questions" -> lavender "FastAPI" / "/v1/systemone" -> lavender "Engine" / "Validate · score · map" -> mint "Typed JSON" / "Probabilities".
> Under the Engine block, closely grouped two support blocks: lavender "MLX model" / "Qwen3 by default" linked bidirectionally to Engine, and amber "Calibration" / "Optional · model-specific" one-way arrow to Engine. Under Engine or attached inside its lower edge a small blue chip "Per-request KV cache".
> All support connectors lead to Engine. No arrow implying Calibration runs after JSON output. Max two lines per block; no code filenames. Keep header modest and diagram tightly packed. Main flow is immediately readable left-to-right.
> Arrange the model, cache and calibration supporting blocks in one close row below the main flow, with bidirectional model-engine and cache-engine arrows and a one-way calibration-engine arrow. Keep all space used efficiently.
> 
> ONLY diagram title and page number in the header; absolutely no repository name. Entire image fully opaque on white.

## Request Flow

Output: `02-request-flow.png`

> OUTPUT BACKGROUND REQUIREMENT, HIGHEST PRIORITY: Render a complete fully opaque WHITE rectangular page covering every pixel of the entire image. This is a screenshot of a finished white documentation page. Every pixel outside the diagram boxes must be white, including the corners, margins, areas around letters and spaces between connectors. Alpha must be 255 for the entire canvas. NO transparent background, NO cutout, NO isolated object, NO background removal. The white page itself is a required visible part of the composition; preserve it. Do not output black or checkerboard background. This must display identically on dark and light surfaces.
> 
> Generate a BRAND-NEW compact technical block diagram. English text only. A cohesive five-image set with one fixed style.
> Do not include ANY project name, repository name, branding, logo, watermark, or signature anywhere. The header contains ONLY the diagram title on the left and small page number on the right.
> Landscape 16:9 canvas, 1672x941 pixels if possible. Solid fully OPAQUE white #FFFFFF canvas with a technical diagram printed on it. Generous readable text but very compact layout: outer margins about 32px, header about 76px high, diagram starts immediately below it and fills the frame. No oversized title, no subtitle, no footer banner, no decorative graphics, no large empty areas.
> Typeface: clean modern sans-serif; title bold around 46px, block titles bold 32px, block details around 25px. Dark slate #334155 text and thin arrows. Short English labels, thin 2px colored borders, rectangles with subtle 8px corners. Consistent sizes and alignment. All labels fully visible.
> EXACT FIXED PALETTE: input/data/cache blocks #EFF6FF with #93C5FD border; process/model blocks #F5F3FF with #C4B5FD border; output/result blocks #F0FDFA with #99D6C5 border; validation/calibration/diagnostic blocks #FFFBEB with #F4D58D border. Container borders #CBD5E1. No gradients, shadows, textures, or 3D. Never print color codes.
> Draw each arrow precisely with a single arrowhead at its destination, except explicitly bidirectional connections. No connector passes through a label or box. Keep separate paths visually distinct.
> The system runs a local model, reads next-token probabilities, and builds typed JSON in code without generating answer text. Document cache is reused only within one request. Questions are sequential; each suffix is removed after its answer. Calibration defaults to identity. Do not invent extra stages or numerical metrics.
> 
> Header "Request Flow", page "02 / 05". Very compact two-row snake flow plus final result.
> Top row three blocks blue "Request" / "State + questions" -> amber "Validate + tokenize" / "Check budgets" -> lavender "Encode once" / "Document cache".
> A downward arrow from Encode once connects to rightmost block of second row. Second row is enclosed in a thin white container titled "EACH QUESTION · SEQUENTIAL", direction RIGHT TO LEFT with clear arrows: lavender "Append suffix" -> lavender "Read logits" / "Final position" -> amber "Map answer" / "Calibrate + normalize" -> lavender "Rewind cache" / "Verify reset". Make right-to-left progression explicit through arrows, not an implied left-to-right reading. A short loop connector below the four blocks goes from Rewind cache back to Append suffix, labeled "Next question". From Rewind cache, a clearly distinct downward exit labeled "All done" leads to a mint wide "Return JSON" / "Collected answers + usage".
> Under Validate + tokenize a tiny note "Before GPU". No title subtitle/footer. No separate collection branch: map answer also stores its result, so label its first line "Map + store answer" if space. Carefully draw every connector and loop in the correct direction. No excessively long return arrow taking blank space.
> CRITICAL: the 'Next question' loop starts at Rewind cache with a PLAIN line, then ends at Append suffix with its ONLY arrowhead. Never put an arrowhead at the Rewind endpoint. Rewind has a second independent outgoing arrow to Return JSON labeled All done.
> 
> Use the concise quoted labels in the content specification; do not invent extra descriptions or sublabels. The entire header contains ONLY title and page number; absolutely no repository name. Entire image fully opaque on white.

## Encode Once, Ask Many

Output: `03-encode-once-ask-many.png`

> OUTPUT BACKGROUND REQUIREMENT, HIGHEST PRIORITY: Render a complete fully opaque WHITE rectangular page covering every pixel of the entire image. This is a screenshot of a finished white documentation page. Every pixel outside the diagram boxes must be white, including the corners, margins, areas around letters and spaces between connectors. Alpha must be 255 for the entire canvas. NO transparent background, NO cutout, NO isolated object, NO background removal. The white page itself is a required visible part of the composition; preserve it. Do not output black or checkerboard background. This must display identically on dark and light surfaces.
> 
> Generate a BRAND-NEW compact technical block diagram. English text only. A cohesive five-image set with one fixed style.
> Do not include ANY project name, repository name, branding, logo, watermark, or signature anywhere. The header contains ONLY the diagram title on the left and small page number on the right.
> Landscape 16:9 canvas, 1672x941 pixels if possible. Solid fully OPAQUE white #FFFFFF canvas with a technical diagram printed on it. Generous readable text but very compact layout: outer margins about 32px, header about 76px high, diagram starts immediately below it and fills the frame. No oversized title, no subtitle, no footer banner, no decorative graphics, no large empty areas.
> Typeface: clean modern sans-serif; title bold around 46px, block titles bold 32px, block details around 25px. Dark slate #334155 text and thin arrows. Short English labels, thin 2px colored borders, rectangles with subtle 8px corners. Consistent sizes and alignment. All labels fully visible.
> EXACT FIXED PALETTE: input/data/cache blocks #EFF6FF with #93C5FD border; process/model blocks #F5F3FF with #C4B5FD border; output/result blocks #F0FDFA with #99D6C5 border; validation/calibration/diagnostic blocks #FFFBEB with #F4D58D border. Container borders #CBD5E1. No gradients, shadows, textures, or 3D. Never print color codes.
> Draw each arrow precisely with a single arrowhead at its destination, except explicitly bidirectional connections. No connector passes through a label or box. Keep separate paths visually distinct.
> The system runs a local model, reads next-token probabilities, and builds typed JSON in code without generating answer text. Document cache is reused only within one request. Questions are sequential; each suffix is removed after its answer. Calibration defaults to identity. Do not invent extra stages or numerical metrics.
> 
> Header "Encode Once, Ask Many", page "03 / 05". Compact diagram centered on three stacked cache rows, close vertical spacing.
> Above rows a short line of blocks: blue "Document" -> lavender "Encode once" -> blue "Shared prefix cache".
> Under it, 3 rows, each an actual sequential cache step:
> Row 1 "[blue: Document cache][lavender: Q1]" -> mint "Answer 1" -> lavender "Rewind".
> Row 2 "[blue: Document cache][lavender: Q2]" -> mint "Answer 2" -> lavender "Rewind".
> Row 3 "[blue: Document cache][lavender: Q3]" -> mint "Answer 3" -> lavender "Rewind".
> Blue and lavender segments touch as one segmented cache strip, showing the same prefix plus only the current question. A connector from each Rewind wraps down to the start of the next row, labelled briefly "Next". Important: sequential chain, NOT parallel fan-out, and do not draw three independent document-encoding steps.
> At bottom, two small adjacent badges: blue "Work: P + Q × S", amber "Each question is isolated". A single small legend "P: prefix tokens · Q: questions · S: suffix tokens". No longer explanations, no footer.
> 
> Use the concise quoted labels in the content specification; do not invent extra descriptions or sublabels. The entire header contains ONLY title and page number; absolutely no repository name. Entire image fully opaque on white.

## Logits to Typed Answers

Output: `04-logits-to-typed-answers.png`

> OUTPUT BACKGROUND REQUIREMENT, HIGHEST PRIORITY: Render a complete fully opaque WHITE rectangular page covering every pixel of the entire image. This is a screenshot of a finished white documentation page. Every pixel outside the diagram boxes must be white, including the corners, margins, areas around letters and spaces between connectors. Alpha must be 255 for the entire canvas. NO transparent background, NO cutout, NO isolated object, NO background removal. The white page itself is a required visible part of the composition; preserve it. Do not output black or checkerboard background. This must display identically on dark and light surfaces.
> 
> Generate a BRAND-NEW compact technical block diagram. English text only. A cohesive five-image set with one fixed style.
> Do not include ANY project name, repository name, branding, logo, watermark, or signature anywhere. The header contains ONLY the diagram title on the left and small page number on the right.
> Landscape 16:9 canvas, 1672x941 pixels if possible. Solid fully OPAQUE white #FFFFFF canvas with a technical diagram printed on it. Generous readable text but very compact layout: outer margins about 32px, header about 76px high, diagram starts immediately below it and fills the frame. No oversized title, no subtitle, no footer banner, no decorative graphics, no large empty areas.
> Typeface: clean modern sans-serif; title bold around 46px, block titles bold 32px, block details around 25px. Dark slate #334155 text and thin arrows. Short English labels, thin 2px colored borders, rectangles with subtle 8px corners. Consistent sizes and alignment. All labels fully visible.
> EXACT FIXED PALETTE: input/data/cache blocks #EFF6FF with #93C5FD border; process/model blocks #F5F3FF with #C4B5FD border; output/result blocks #F0FDFA with #99D6C5 border; validation/calibration/diagnostic blocks #FFFBEB with #F4D58D border. Container borders #CBD5E1. No gradients, shadows, textures, or 3D. Never print color codes.
> Draw each arrow precisely with a single arrowhead at its destination, except explicitly bidirectional connections. No connector passes through a label or box. Keep separate paths visually distinct.
> The system runs a local model, reads next-token probabilities, and builds typed JSON in code without generating answer text. Document cache is reused only within one request. Questions are sequential; each suffix is removed after its answer. Calibration defaults to identity. Do not invent extra stages or numerical metrics.
> 
> Header "Logits to Typed Answers", page "04 / 05". Compact diagram with a four-block pipeline over three output cards.
> Top row four close blocks: lavender "Final logits" -> lavender "Softmax" / "Vocabulary" -> blue "Group tokens" / "Sum answer mass" -> amber "Calibrate" / "+ normalize".
> Small amber callout directly under Group tokens with a single downward line: "raw_mass = total allowed mass". This diagnostic branch is taken BEFORE calibration.
> From final Calibrate block, a neat shared connector leads to three equally-sized mint cards directly underneath. Card 1: "noul", "yes / no", "P(yes)". Card 2: "choice", "A / B / C → options", "Top option + probabilities". Card 3: "score", "0 / 1 / 2 → levels", "Weighted score + probabilities". The three output cards are alternative question types, not successive processing steps, so NO arrows from one card to another.
> One small bottom sentence "Single-token answers · No text generation". Restrict all card copy to these short labels, avoid excessive unused space.
> CRITICAL: raw_mass is a terminal diagnostic side branch with one incoming arrow from Group tokens and ZERO outgoing connectors. The output distribution connector comes ONLY from Calibrate and leads to the three output cards. Leave white space between the raw_mass box and the output distribution connector.
> 
> Use the concise quoted labels in the content specification; do not invent extra descriptions or sublabels. The entire header contains ONLY title and page number; absolutely no repository name. Entire image fully opaque on white.

## Calibration & Reliability

Output: `05-calibration-and-reliability.png`

> OUTPUT BACKGROUND REQUIREMENT, HIGHEST PRIORITY: Render a complete fully opaque WHITE rectangular page covering every pixel of the entire image. This is a screenshot of a finished white documentation page. Every pixel outside the diagram boxes must be white, including the corners, margins, areas around letters and spaces between connectors. Alpha must be 255 for the entire canvas. NO transparent background, NO cutout, NO isolated object, NO background removal. The white page itself is a required visible part of the composition; preserve it. Do not output black or checkerboard background. This must display identically on dark and light surfaces.
> 
> Generate a BRAND-NEW compact technical block diagram. English text only. A cohesive five-image set with one fixed style.
> Do not include ANY project name, repository name, branding, logo, watermark, or signature anywhere. The header contains ONLY the diagram title on the left and small page number on the right.
> Landscape 16:9 canvas, 1672x941 pixels if possible. Solid fully OPAQUE white #FFFFFF canvas with a technical diagram printed on it. Generous readable text but very compact layout: outer margins about 32px, header about 76px high, diagram starts immediately below it and fills the frame. No oversized title, no subtitle, no footer banner, no decorative graphics, no large empty areas.
> Typeface: clean modern sans-serif; title bold around 46px, block titles bold 32px, block details around 25px. Dark slate #334155 text and thin arrows. Short English labels, thin 2px colored borders, rectangles with subtle 8px corners. Consistent sizes and alignment. All labels fully visible.
> EXACT FIXED PALETTE: input/data/cache blocks #EFF6FF with #93C5FD border; process/model blocks #F5F3FF with #C4B5FD border; output/result blocks #F0FDFA with #99D6C5 border; validation/calibration/diagnostic blocks #FFFBEB with #F4D58D border. Container borders #CBD5E1. No gradients, shadows, textures, or 3D. Never print color codes.
> Draw each arrow precisely with a single arrowhead at its destination, except explicitly bidirectional connections. No connector passes through a label or box. Keep separate paths visually distinct.
> The system runs a local model, reads next-token probabilities, and builds typed JSON in code without generating answer text. Document cache is reused only within one request. Questions are sequential; each suffix is removed after its answer. Calibration defaults to identity. Do not invent extra stages or numerical metrics.
> 
> Header "Calibration & Reliability", page "05 / 05". Compact diagram with two closely packed horizontal lanes and one small note.
> Upper lane label "OFFLINE". Blue "Labeled examples" -> lavender "Raw yes/no gaps" -> lavender "Fit correction" / "Training split" -> amber "calibration.json" / "Parameters + model ID". From Fit correction a downward branch to amber "Held-out check" / "AUC · ECE · Brier"; a second thin branch from Raw yes/no gaps to Held-out check provides held-out data. Do not imply that saved parameters pass a quality gate: file is from fitted correction.
> Lower lane label "RUNTIME". Blue "Answer log masses" -> amber "Correct + normalize" / "Identity correction by default" -> mint "Probabilities". Arrow from calibration.json to Correct + normalize labelled "Match model".
> Below both lanes a concise amber note, distinct from calibration: "raw_mass checks answer-format coverage" then in smaller text "High coverage does not guarantee a correct answer." This diagnostic is not an output of calibration. No invented data or numerical claims. Only yes/no correction is fitted automatically. Keep it readable and compact; not a tall slide.
> 
> Use the concise quoted labels in the content specification; do not invent extra descriptions or sublabels. The entire header contains ONLY title and page number; absolutely no repository name. Entire image fully opaque on white.
