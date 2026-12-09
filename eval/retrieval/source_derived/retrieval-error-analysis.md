# Source-Derived Retrieval Error Analysis

## Evaluation snapshot

- Queries: 19; retrieved candidates and completed annotations: 95 / 95. Strict annotation validation: passed (from the preserved scorer output).
- Macro P@5: **0.3895**.
- Macro nDCG@5: **0.8951**.
- Queries with no relevant candidate in the retrieved top five: **1** (`source-q007`).
- These metrics evaluate retrieval only; they do not measure the overall Idea Generator or its go/no-go predictions.
- This report derives query-level diagnostics from the existing validated annotations and preserved scorer output. It does not rerun validation or the aggregate scorer and does not modify the annotation CSV.

## Metric definitions

- **P@5 per query:** number of the five retrieved candidates labeled greater than 0, divided by 5. The aggregate is the macro-average across the 19 queries.
- **nDCG@5 per query:** DCG of the ranked labels divided by ideal DCG, where gain is `2^relevance_label - 1` (label 0 = 0, label 1 = 1, label 2 = 3) and rank discount is `log2(rank + 1)` using one-based ranks. Ideal DCG sorts that query's judged candidate labels in descending order. If ideal DCG is zero, nDCG@5 is zero. The aggregate is the macro-average across queries.
- The review contains only the retrieved top-five candidates, so these judgments do not establish exhaustive relevance ground truth or corpus-wide recall.

## Per-query metrics

| Query | P@5 | nDCG@5 | Labels by rank 1-5 |
|---|---:|---:|---|
| `source-q001` - I need a collection of Windows utilities for quick search, keyboard shortcuts, and productivity customization. | 0.6000 | 0.9241 | 2, 0, 0, 1, 1 |
| `source-q002` - Where can I find accessible, composable UI components with sensible defaults to build my own library? | 0.4000 | 0.9328 | 2, 0, 0, 0, 1 |
| `source-q003` - I want to visually build and deploy AI agents connected into reusable workflows. | 0.6000 | 0.9790 | 2, 2, 0, 0, 1 |
| `source-q004` - Find a concise practical reference for common command-line tasks and shell usage. | 0.4000 | 0.9197 | 1, 0, 1, 0, 0 |
| `source-q005` - I need a private, self-hosted place to collect and share useful prompts with my team. | 0.4000 | 0.9328 | 2, 0, 0, 0, 1 |
| `source-q006` - Which open-source libraries and frameworks can help me build an application in Go? | 0.2000 | 1.0000 | 2, 0, 0, 0, 0 |
| `source-q007` - How do I schedule containers reliably across a production cluster? | 0.0000 | 0.0000 | 0, 0, 0, 0, 0 |
| `source-q008` - What are people building for open-source volumetric video capture? | 0.2000 | 1.0000 | 2, 0, 0, 0, 0 |
| `source-q009` - How do open-weight language models compare with hosted models on current benchmarks? | 0.4000 | 1.0000 | 2, 1, 0, 0, 0 |
| `source-q010` - I want a faster alternative to zstd decompression without sacrificing compression ratio. | 0.2000 | 1.0000 | 2, 0, 0, 0, 0 |
| `source-q011` - What security risks arise when Android app integrity checks exclude alternative operating systems? | 0.2000 | 1.0000 | 2, 0, 0, 0, 0 |
| `source-q012` - Can an open-source machine learning framework support model development across common platforms? | 0.4000 | 1.0000 | 2, 2, 0, 0, 0 |
| `source-q013` - How can I inspect the design of AI coding agents and learn how their prompts are structured? | 0.6000 | 0.6183 | 0, 0, 1, 1, 1 |
| `source-q014` - Find an AI coding-agent toolkit with a unified model API, agent loop, and terminal interface. | 0.6000 | 0.9241 | 2, 0, 0, 1, 1 |
| `source-q015` - I need free browser tools to merge PDFs and convert images into PDF files. | 0.8000 | 0.9904 | 2, 1, 1, 0, 1 |
| `source-q016` - Can a WooCommerce support chat answer questions using the store's live inventory? | 0.4000 | 0.9448 | 2, 0, 0, 1, 0 |
| `source-q017` - I want children to practice letters and numbers with learning activities that work offline. | 0.4000 | 0.8772 | 2, 0, 0, 2, 0 |
| `source-q018` - Is there a tool that turns photos of an item into a ready-to-paste eBay listing? | 0.4000 | 0.9639 | 2, 0, 1, 0, 0 |
| `source-q019` - How can beginners learn Texas Hold'em through puzzles before playing other people? | 0.2000 | 1.0000 | 2, 0, 0, 0, 0 |

## Three weakest queries

Weaknesses are ranked by ascending nDCG@5, which reflects both graded relevance and position. The P@5 values are shown to separate low coverage of relevant results from ordering errors.

### 1. source-q007 - no relevant candidate in top five

**Query:** How do I schedule containers reliably across a production cluster?  
**P@5:** 0.0000; **nDCG@5:** 0.0000; **labels:** 0, 0, 0, 0, 0.

All five retrieved candidates were judged not relevant. Their evidence concerns aquarium calculators, a general Python list, a video-production agency, a private-key incident, and general browser-based AI tools; none of the captured candidate descriptions indicates container scheduling or production-cluster orchestration. This is an observed top-five retrieval failure: no relevant item appears among the reviewed results. Because only the top five were judged, this does **not** prove that the corpus contains no relevant item or that no relevant result exists deeper in the ranking.

### 2. source-q013 - relevant results only at ranks 3-5

**Query:** How can I inspect the design of AI coding agents and learn how their prompts are structured?  
**P@5:** 0.6000; **nDCG@5:** 0.6183; **labels:** 0, 0, 1, 1, 1.

The first two results are irrelevant: UtilityTrax Inspect describes finding website problems, while system-design-primer describes large-scale system design. The partial matches arrive only at ranks 3-5: Ares Agent is an open-source coding agent, awesome-design-md is a collection of brand design-system files, and Ontoly is a code graph for AI coding agents. The observed weakness is primarily ranking: all three judged-relevant results are below two irrelevant results, and none is rated fully relevant. The data does not establish whether stronger relevant candidates were omitted beyond rank 5.

### 3. source-q017 - relevant result at rank 4 plus three irrelevant results

**Query:** I want children to practice letters and numbers with learning activities that work offline.  
**P@5:** 0.4000; **nDCG@5:** 0.8772; **labels:** 2, 0, 0, 2, 0.

WonderKids Learn at rank 1 and Weebou at rank 4 are both directly relevant, and their evidence mentions offline activities or learning games for children. Ranks 2, 3, and 5 are unrelated Python/browser-tool/plastic-disk items. The main observed cost is low precision (three of five results are irrelevant) and the second relevant result being placed at rank 4; the first fully relevant result is correctly ranked first. Both judged relevant candidates are in the top five; this review cannot establish whether additional relevant candidates were missed outside those five.

## Candidate-level evidence

Each evidence excerpt below is copied from that candidate row's `evidence_quote` field. Labels are the approved human annotations; they are not inferred from scores.

### source-q001 - I need a collection of Windows utilities for quick search, keyboard shortcuts, and productivity customization.

P@5 = 0.6000; nDCG@5 = 0.9241.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | PowerToys (github) | Microsoft PowerToys is a collection of utilities that supercharge productivity and customization on Windows |
| 2 | 0 | Soundbind (producthunt) | Free soundboard for Mac with global keyboard shortcuts |
| 3 | 0 | Awesome-Hacking (github) | A collection of various awesome lists for hackers, pentesters and security researchers |
| 4 | 1 | SweetSwitch (producthunt) | One keyboard & mouse for two computers — Windows + Mac |
| 5 | 1 | Shotomatic for AI Agents (producthunt) | captures windows, turns pages, saves websites and exports Documents. |

### source-q002 - Where can I find accessible, composable UI components with sensible defaults to build my own library?

P@5 = 0.4000; nDCG@5 = 0.9328.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | ui (github) | Composable, accessible components with thoughtful defaults. |
| 2 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 3 | 0 | Nomusutā (producthunt) | Find bars in Japan where you can still smoke indoors |
| 4 | 0 | Cottage Goods Hawaiʻi (producthunt) | Free marketplace for Hawaiʻi home-made goods |
| 5 | 1 | Motionmart (producthunt) | Animated UI kits you can try live, in six frameworks |

### source-q003 - I want to visually build and deploy AI agents connected into reusable workflows.

P@5 = 0.6000; nDCG@5 = 0.9790.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | dify (github) | Build Agentic workflows, RAG pipelines, with rich AI model and tool support on one collaborative workspace. |
| 2 | 2 | langflow (github) | Langflow is a powerful tool for building and deploying AI-powered agents and workflows. |
| 3 | 0 | I quit big tech to build with AI (hackernews) | I’m a career mechanical/product-design engineer (23 years in hardware, first real software build) who left Big Tech in April to build a first-principles engineering |
| 4 | 0 | Nyas (producthunt) | Build with your LLM. |
| 5 | 1 | awesome-python (github) | The definitive list that answers "I want to do X in Python, which tool should I use?" |

### source-q004 - Find a concise practical reference for common command-line tasks and shell usage.

P@5 = 0.4000; nDCG@5 = 0.9197.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 1 | KeyJar (producthunt) | The CLI is free on macOS and Linux. |
| 2 | 0 | PixDone｜Satisfying To-Do List (producthunt) | Smash tasks with pixel effects |
| 3 | 1 | yt-dlp (github) | A feature-rich command-line audio/video downloader |
| 4 | 0 | PufferKit (producthunt) | Browser tools for images, PDFs, text, and developer data |
| 5 | 0 | iottack (producthunt) | Framework for testing common IoT protocols/implementations |

### source-q005 - I need a private, self-hosted place to collect and share useful prompts with my team.

P@5 = 0.4000; nDCG@5 = 0.9328.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | prompts.chat (github) | Share, discover, and collect prompts from the community. Free and open source — self-host for your organization with complete privacy. |
| 2 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 3 | 0 | Advent For My Friends (producthunt) | Free Advent calendar friends fill and open together |
| 4 | 0 | INVOBILLING (producthunt) | I'm a developer who got frustrated that every "free" invoice maker either: - Wants a subscription after 3 invoices - Forces you to create |
| 5 | 1 | ShareRush (producthunt) | Send anything. Instantly. Securely. |

### source-q006 - Which open-source libraries and frameworks can help me build an application in Go?

P@5 = 0.2000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | awesome-go (github) | A curated list of awesome Go frameworks, libraries and software |
| 2 | 0 | rustdesk (github) | An open-source remote desktop application designed for self-hosting, as an alternative to TeamViewer. |
| 3 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 4 | 0 | Make Me a Million-Bench: a benchmark where AIs build companies in the real world (hackernews) | Make Me a Million-Bench: a benchmark where AIs build companies in the real world |
| 5 | 0 | Motionmart (producthunt) | Animated UI kits you can try live, in six frameworks |

### source-q007 - How do I schedule containers reliably across a production cluster?

P@5 = 0.0000; nDCG@5 = 0.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 0 | Aqua Planet Aquarium Calculators (producthunt) | Free calculators for planted tanks and fishkeepers |
| 2 | 0 | awesome-python (github) | The definitive list that answers "I want to do X in Python, which tool should I use?" |
| 3 | 0 | Movee Merchant (producthunt) | Video Production & Adfilm Agency in Delhi NCR India |
| 4 | 0 | How I almost found the eMudhra d=4 Private Key (hackernews) | How I almost found the eMudhra d=4 Private Key |
| 5 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |

### source-q008 - What are people building for open-source volumetric video capture?

P@5 = 0.2000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | Open Source Volumetric Capture (hackernews) | Open Source Volumetric Capture |
| 2 | 0 | ToolWalnut (producthunt) | Free PDF, photo and video tools that never upload files |
| 3 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 4 | 0 | Hindsight Wall (producthunt) | What people older than you wish they knew at your age |
| 5 | 0 | Revision Cart (producthunt) | Quote video revisions and get client sign-off in one link |

### source-q009 - How do open-weight language models compare with hosted models on current benchmarks?

P@5 = 0.4000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | How far behind are open-weight models? (hackernews) | How far behind are open-weight models? |
| 2 | 1 | Minimax M4 Benchmarks on Artificial Analysis (hackernews) | Minimax M4 Benchmarks on Artificial Analysis |
| 3 | 0 | Otari by Mozilla AI (producthunt) | Every model and tool your agents need |
| 4 | 0 | Best Humanizer (producthunt) | Compare AI humanizers and free usage limits |
| 5 | 0 | Tokatlas (producthunt) | Unified AI API & pay-as-you-go image/video creative studio |

### source-q010 - I want a faster alternative to zstd decompression without sacrificing compression ratio.

P@5 = 0.2000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | Show HN: misa77 – Up to 3x faster decompression than zstd, with better ratios (hackernews) | Show HN: misa77 – Up to 3x faster decompression than zstd, with better ratios |
| 2 | 0 | awesome-python (github) | The definitive list that answers "I want to do X in Python, which tool should I use?" |
| 3 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 4 | 0 | Show HN: Weavon, 99.93% Pandoc in 9.3 MB of Rust, 15-50x faster, PDF without TeX (hackernews) | Hi HN, I built Weavon, a drop-in Pandoc 3.13 replacement written in safe Rust. |
| 5 | 0 | ShaderSea (producthunt) | Create motion visuals in your browser |

### source-q011 - What security risks arise when Android app integrity checks exclude alternative operating systems?

P@5 = 0.2000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | Google Play Integrity locks out alternative operating systems (hackernews) | Google Play Integrity locks out alternative operating systems |
| 2 | 0 | Vexqon AI (producthunt) | Security testing through API and SDK integrations |
| 3 | 0 | Certadomain (producthunt) | Free domain security checks: DMARC, SPF, phishing & more |
| 4 | 0 | What broke when I enabled PQC for Git and SSH (hackernews) | What broke when I enabled PQC for Git and SSH |
| 5 | 0 | BUBU Brain (producthunt) | Your personal AI ledger. |

### source-q012 - Can an open-source machine learning framework support model development across common platforms?

P@5 = 0.4000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | tensorflow (github) | An Open Source Machine Learning Framework for Everyone |
| 2 | 2 | transformers (github) | 🤗 Transformers: the model-definition framework for state-of-the-art machine learning models in text, vision, audio, and multimodal models, for both inference and training. |
| 3 | 0 | superpowers (github) | An agentic skills framework & software development methodology that works. |
| 4 | 0 | iottack (producthunt) | Framework for testing common IoT protocols/implementations |
| 5 | 0 | Financial Learning Platform (producthunt) | Financial Learning Platform |

### source-q013 - How can I inspect the design of AI coding agents and learn how their prompts are structured?

P@5 = 0.6000; nDCG@5 = 0.6183.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 0 | UtilityTrax Inspect (producthunt) | Find the website problems AI overlooks. |
| 2 | 0 | system-design-primer (github) | Learn how to design large-scale systems. |
| 3 | 1 | Ares Agent (producthunt) | Open-source coding agent with resumable terminal missions |
| 4 | 1 | awesome-design-md (github) | A collection of DESIGN.md files analysis by popular brand design systems. |
| 5 | 1 | Ontoly (producthunt) | A deterministic code graph for AI coding agents |

### source-q014 - Find an AI coding-agent toolkit with a unified model API, agent loop, and terminal interface.

P@5 = 0.6000; nDCG@5 = 0.9241.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | pi (github) | AI agent toolkit: unified LLM API, agent loop, TUI, coding agent CLI |
| 2 | 0 | Tokatlas (producthunt) | Unified AI API & pay-as-you-go image/video creative studio |
| 3 | 0 | ComfyUI (github) | The most powerful and modular diffusion model GUI, api and backend with a graph/nodes interface. |
| 4 | 1 | Otari by Mozilla AI (producthunt) | Every model and tool your agents need |
| 5 | 1 | DashMo (producthunt) | A calm new tab for developers: terminal, AI chat, notes |

### source-q015 - I need free browser tools to merge PDFs and convert images into PDF files.

P@5 = 0.8000; nDCG@5 = 0.9904.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | PDF Quick Tools (producthunt) | Merge PDFs and convert images to PDF, free in your browser |
| 2 | 1 | PufferKit (producthunt) | Browser tools for images, PDFs, text, and developer data |
| 3 | 1 | Nibly (producthunt) | Free PDF Editor Online. |
| 4 | 0 | AI Toolbox (producthunt) | Free browser tools for writing, images & PDFs, no sign-up |
| 5 | 1 | OpusPDF (producthunt) | Merge, convert, OCR & Sign PDFs — 34 tools in one place |

### source-q016 - Can a WooCommerce support chat answer questions using the store's live inventory?

P@5 = 0.4000; nDCG@5 = 0.9448.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | FlowPilot AI (producthunt) | AI chat for WooCommerce that answers from your live stock |
| 2 | 0 | EAA Kit (producthunt) | Make your WooCommerce store EAA accessibility compliant |
| 3 | 0 | HintVM (producthunt) | AI interview assistant with live answers |
| 4 | 1 | QbitDM: Live Chat for WordPress (producthunt) | QbitDM: Next Generation WordPress Live Chat |
| 5 | 0 | Honshin Couple (producthunt) | 3 daily questions for couples to answer and compare |

### source-q017 - I want children to practice letters and numbers with learning activities that work offline.

P@5 = 0.4000; nDCG@5 = 0.8772.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | WonderKids Learn (producthunt) | Offline picture, number and letter activities for children |
| 2 | 0 | awesome-python (github) | The definitive list that answers "I want to do X in Python, which tool should I use?" |
| 3 | 0 | Show HN: AI tools that run in browser via WebGPU with no uploads (hackernews) | I work at sea on merchant ships and I have been faced with the problem with slow internet on ships, and in that moment |
| 4 | 2 | Weebou (producthunt) | Ad-free & offline learning games for kids ages 2–6+ |
| 5 | 0 | Show HN: Plastic disk force chain simulator (hackernews) | I watched a video from Steve Mould about how stresses in plastic disk can be visualized with a polarizer filter and decided to work |

### source-q018 - Is there a tool that turns photos of an item into a ready-to-paste eBay listing?

P@5 = 0.4000; nDCG@5 = 0.9639.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | ListrPro (producthunt) | Snap photos of an item, get your eBay listing |
| 2 | 0 | RieltBot (producthunt) | Forward a property from WhatsApp, get a ready listing |
| 3 | 1 | KGR Calculator Tool (producthunt) | Free Keyword Golden Ratio Tool for SEO |
| 4 | 0 | MemeReel (producthunt) | Turn your photo into an AI meme video |
| 5 | 0 | Orbit Guard (producthunt) | A one-thumb rhythm survival game for iPhone |

### source-q019 - How can beginners learn Texas Hold'em through puzzles before playing other people?

P@5 = 0.2000; nDCG@5 = 1.0000.

| Rank | Label | Source name | Evidence quote from annotation |
|---:|---:|---|---|
| 1 | 2 | Vibe Poker (producthunt) | Learn Texas Hold'em with puzzles, then play real people |
| 2 | 0 | Thawid (producthunt) | Catch people playing your exact song at the exact same time |
| 3 | 0 | Vein And Vascular Institute (producthunt) | Discover Better Vascular Health with Expert Vein Care |
| 4 | 0 | Right Electrical Contractor (producthunt) | How to Choose the Right Electrical Contractor |
| 5 | 0 | Aqua Planet Aquarium Calculators (producthunt) | Free calculators for planted tanks and fishkeepers |

## Patterns and interpretation

1. **Broad irrelevant results recur across unrelated queries.** The same Hacker News candidate, "Show HN: AI tools that run in browser via WebGPU with no uploads," appears in seven query result sets and is labeled 0 in each. The `awesome-python` card recurs across four sets; it is labeled 0 for the container-scheduling, compression, and children's-learning queries, and 1 for the Python-tool-list candidate in q003. These are concrete examples of repeated candidates with broad/general descriptions entering unrelated top fives. The annotations establish the mismatch, but do not by themselves identify which score component caused it.
2. **High nDCG can coexist with low P@5.** Queries q006, q008, q010, q011, and q019 each have labels `[2, 0, 0, 0, 0]`: P@5 is 0.2000 while nDCG@5 is 1.0000. In each reviewed top five, the sole relevant result is at rank 1, which is also the ideal ordering for those judged labels. This reflects good ordering of the one known relevant result, not strong overall top-five precision or corpus-wide retrieval completeness.
3. **Some misses are about specificity.** For q004, KeyJar and yt-dlp are partial matches because their evidence identifies command-line tools, but neither excerpt establishes a concise general reference for common shell tasks. In q013, general website inspection and system-design results overlap parts of the wording but miss the requested AI-agent/prompt focus. These examples suggest query-intent distinctions may need stronger ranking signals; that is a hypothesis from result content, not a proven implementation cause.
4. **Annotation and dataset limits matter.** Strict validation confirms all 95 rows have complete annotations and valid structure; it does not certify that judgments are semantically infallible. The queries are a fixed source-derived set rather than a sample of observed user searches. Since only retrieved top-five candidates were judged, the evaluation can describe top-five precision and graded ranking for this set, but cannot tell whether additional relevant candidates were missed outside the reviewed list or estimate exhaustive recall.

## Recommended improvements for a future, separate evaluation

- For q007, inspect corpus coverage for container orchestration and scheduling (for example, Kubernetes scheduler and cluster workload terms) and inspect the existing keyword, embedding, and rerank score components for the observed false positives. If relevant cards exist but rank poorly, investigate query-term handling and reranking; if they are absent from the corpus, improve corpus coverage. Do not edit this frozen candidate set.
- For q013, evaluate reranking against the full intent: AI coding-agent design, agent architecture, and prompt structure. Consider query decomposition or a reranker trained/evaluated on examples that distinguish these concepts from generic website inspection and general system design.
- Investigate repeated broad results such as the WebGPU-tools and awesome-python cards across unrelated queries. Use future relevance judgments to test whether candidate-specific score calibration, stronger semantic reranking, or an evidence/intent threshold reduces these false positives without harming genuinely broad queries.
- Keep P@5 and nDCG@5 together in reports: P@5 exposes irrelevant candidates in the top five, while nDCG@5 emphasizes placement of graded relevant candidates. For future recall claims, create a separate evaluation with judged candidates beyond the retrieved top five or an independently established exhaustive relevant set.

The recommendations are hypotheses for future experiments, not conclusions established by this 19-query evaluation. Preserve the frozen CSV and use a separate dataset/run to test any retrieval changes.
