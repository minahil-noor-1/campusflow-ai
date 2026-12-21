# CampusFlow AI · Phase 10.2 — Navigation and appearance

## Run on Windows

Stop CampusFlow and extract the ZIP into your existing CampusFlow project. Keep the existing `runtime/` folder with your cases, feedback and trained Q-policy. Phase 10 includes the Phase 9 MCP hotfix. If Phase 10 already ran successfully on your machine, you can skip the setup step below and verify directly. For a fresh installation, use:

```powershell
.\setup_windows.bat
.\verify_windows.bat
.\run_windows.bat
```

Open **http://127.0.0.1:8011/**. Setup installs the Python dependencies, including RDFLib for the knowledge graph. Phases 6–10 add no new mandatory dependencies (the offline vector engine uses NumPy already installed by Mesa). The ZIP includes the built interface. Run `.\setup_windows.bat --build` to build again after editing the frontend.

## Phase 10.2 — navigation and appearance

- A fresh visit to the base URL opens **Simulation** with its map. The timeline and play/step controls are above the map so they can be reached without scrolling past it.
- **Campus services** and **Experiments** have fixed group tabs and visibly labeled sub-tabs. The separate question-mark icon beside the sub-tabs explains the currently selected tool. Actual form selectors (program, strategy, etc.) are intentionally unchanged.
- Selected tools have shareable hashes, such as `/#services/planner` or `/#experiments/learning`. Browser Back and Forward restore the selected tool. Existing `/#operations` and `/#retrieval` links still work. Returning to a group during the session remembers its last tool.
- **Appearance** offers six dark palettes (Evergreen, Ocean, Amber, Crimson, Iris, Graphite) and six light palettes (Porcelain, Sky, Sand, Rose, Lilac, Sage). All palettes update the whole interface, including canvas backgrounds, controls, charts and help. The choice is saved in browser localStorage. Previous dark/light preferences migrate to Evergreen/Sage.
- Map route and student states use separate blue, amber and green status colors. Decorative accents do not redefine the operational state.
- Sub-tabs support keyboard arrows, Home/End and Enter/Space. The palette picker supports native radio selection and Escape/Done; help dialogs remain available.
- No backend feature/data changes other than the release identifier. Full verification remains 102 existing backend tests. The optional `frontend/tests/ui_smoke.py` exercises navigation, theme contrast, canvas repaint, actual workflows and responsive widths. It requires Playwright and Chromium only when manually running browser tests; start a temporary runtime (not your existing runtime) because it records fictional feedback.

Design references: [NN/g: Tabs, Used Right](https://www.nngroup.com/articles/tabs-used-right/), [NN/g: 10 Usability Heuristics Applied to Complex Applications](https://www.nngroup.com/articles/usability-heuristics-complex-applications/), [WAI-ARIA Tabs Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/), [WCAG contrast minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html), and [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast). Theme checks cover key token combinations, not a formal whole-application accessibility certification.

## UI refinement quick checks

- **Campus services:** Student → Requests & tracking / Semester planner; Staff → Staff desk; Knowledge → Policy desk / Knowledge graph.
- **Simulation:** same map, playback, seven route strategies and inspection tools.
- **Experiments:** Strategies → Compare routes / Strategy advisor / Q-learning; Operations → Counter planner / Observations / Sensitivity analysis / Target calibration; Evaluation → Agent benchmark & memory / Retrieval evaluation.
- Switch groups, then select a visible sub-tab. The last tool per group and in-progress forms/results remain available until page reload.
- Click a question-mark icon beside a workspace, tool, section or important subsection. Each guide explains its function, steps, technologies and applicable limitations. Escape or Close dismisses the modal; an open setup dialog or disclosure remains unchanged.
- Run the student, semester or staff co-pilot. Expand **Short-term working memory** to inspect scoped public evidence identifiers or planner validation checks. The scratchpad is recreated for each analysis, rejects foreign/unknown evidence, deduplicates IDs and pins the original plan history during alternative verification. It is not a persistent conversation log.
- Rate an analysis. In **Experiments → Evaluation → Agent benchmark & memory**, expand **Long-term feedback memory**; refresh or filter by role. Counts survive restarts in the existing SQLite database, without displaying receipt tokens, names, student details or prompt text. Repeated unclear feedback broadens evidence checks for intake/staff; the planner uses feedback warnings, not neural retraining.
- Choose a palette using Appearance and resize the window. All three main workspace headers use the same design and typography. All original data files, agents, optional LLM, MCP, RAG and simulation features are retained.
- Expected full verification: **102 tests**, including four new memory tests (the previous 98 are unchanged). No new mandatory dependencies, authentication or deployment changes.

## Previous-phase checks

| Test | Steps | Expected result |
|---|---|---|
| Policy answer | Open Policy desk → Exam review window → Find policy. Download its source. | The answer cites the seven-day submission window and shows MCP over stdio. |
| Review records | Open Staff desk directly. Choose Load demo cases, select Finance and filter Overdue. | First load in a new runtime adds 576 cases; a Phase 7 runtime with all 192 demo cases adds the missing 384. Loading again keeps the same count. Use local draft fills an editable decision note. |
| Individual request | In Requests, choose Internship letter. Submit fictional details. Approve at Careers with a note, then at Registrar. | One receipt tracks the same case through both desks and resolution. |
| Semester planner | Select BSDS → Semester 8. Mark DS302 completed, select DS412, and validate. | The plan passes when the section fits and the credit limit is met. Send to advising creates one case. |
| Route experiments | Open Experiments → Run comparison → Export CSV. | The default four seeds and seven strategies produce 28 runs; all 28 should pass invariant checks. The CSV contains one row for each run. Repeat to check determinism. |
| Semantic graph | Campus services → Knowledge graph. Run Service workflow for Campus clearance, then Full prerequisite chain for CS311. | Finance → Library → Registrar appears in order. CS311 shows all five prerequisite courses. The result gives the actual SPARQL query and MCP transport. Export ontology (.ttl) for Protégé. |
| Map proportions | Simulation → Detail; narrow the browser, pan the map, then switch to Fit. | Drawing and office selection retain the same aspect ratio. Detail keeps at least 760 CSS pixels of map width. Fit displays the full map. |
| Deadline-aware BDI | Simulation → Run setup → Deadline-aware BDI → Prepare run. Inspect a student and open Compare feasible routes. | Beliefs, desire and current intention appear, with estimates for candidate routes. They refresh at approval handoffs and closure replans. |
| Request co-pilot | Requests → describe a lost student ID → Analyze request. | Live tool activity, suggested ID replacement, RDF workflow, requirement checklist and cited policy sources. Nothing is submitted until you click Submit request. |
| Planner co-pilot | BSCS semester 3 → complete CS101 and CS111 → select CS201 A and CS202 A → Explore alternative plans. | Initial conflict is shown. Alternatives pass the credit, prerequisite and timetable constraints. Use this plan applies one alternative; Send to advising is separate. |
| Review co-pilot | Staff desk → load demo cases → Finance → choose a case in review → Analyze this case. | Scoped policy and prior review counts, next desk, information-request draft. Use draft for review changes the editable form only. |
| Memory | On a request analysis, click Needs clarification. Repeat an analysis for the same service and rate it unclear again. Run once more. | Two prior unclear episodes trigger broader exception and outcome evidence checks, recorded in the live activity. |
| Q-learning on the map | Simulation → Run setup → Q-learning → Prepare run. Start playback and inspect a student after their first routing decision. | The selected action, legal choices, Q values/visits, greedy fallback if needed, and frozen policy ID appear. |
| Reinforcement learning | Experiments → Q-learning → Train & activate (20 episodes is a quick test). Export Q-table; run the held-out benchmark. | A locally trained policy replaces the active snapshot; the training curves and downloaded table use actual episodes. The benchmark returns 48 runs with nonoverlapping seeds. Restore bundled returns the shipped policy. |
| Sensitivity | Experiments → Sensitivity → Service duration → Run sensitivity sweep. Change the chart metric to Queue wait. | Multiple real simulations at every factor level, including the baseline, with matched seeds and exportable results. |
| Calibration | Experiments → Calibration → Fit and evaluate. | Twelve parameter combinations ranked by loss; the fitted and baseline parameters are compared on distinct simulation seeds. No parameter is automatically applied. |
| Agent evaluation | Experiments → Agent evaluation → Run agent benchmark; open Request routing, Policy retrieval, Semester planning. | 192 routing fixtures, 104 retrieval fixtures, and 44 planning fixtures; confusion matrix, legacy/current comparison, errors, retrieval metrics and exports. |
| Protocol monitor | Simulation → Run setup → Arrival surge; 26 students, Adaptive, Negotiate a reserve counter. Prepare, seek to tender and approve. Inspect Agent communications below the map. | Subscribe, CFP, proposals, operator authorization and award appear at their actual simulation times; choose a conversation and inspect FIPA ACL or supported KQML projection. Export messages. |
| Semantic reasoning | Campus services → Knowledge graph → Semantic reasoning → Course → CS311 → Run inference. | 1,176 derived triples, no defined consistency violations. Expand a transitive prerequisite fact to see its rule and premises. Export materialized Turtle. |
| New services | Requests → describe a wireless connection problem → Analyze request. Use this service, enter fictional details and submit. | Campus Wi-Fi support is suggested; one case goes to IT Helpdesk. |
| Expanded queues | Staff desk → Load demo cases → Registrar → All statuses → Next page. | Page changes to another 30 records without duplicates; total remains the same. |
| Local data | Experiments → Agent evaluation → Local data inventory. Download Evaluation fixtures and Routing exemplars. | 340 diagnostic fixtures and 180 independent-text offline prototypes; downloadable JSON. |
| Theme and layout | Toggle theme, reload, and use a narrow browser window. | The selected theme persists and all three workspace links remain available. |

## Local data and retrieval

CampusFlow bundles 36 services, 14 desks, 61 downloadable policy documents, 256 indexed passages, and 120 courses across BSCS, BSAI, BSSE and BSDS. The initial case database contains any cases you submit. Staff can load 576 labeled records for the fictional campus, use status and source filters, and search by name, ID, student reference or service.

The policy desk retrieves versioned passages through the local MCP server and assembles a cited answer from the evidence. The built-in text index, intake, case data, and planner run offline after setup. Semantic retrieval is optional. Run `.\enable_semantic_windows.bat` with internet access once to install Chroma and download the MiniLM CPU model. Reload the page and select **Semantic vector search**. Subsequent retrieval uses the installed model. An updated policy corpus requires rebuilding the index. Each Markdown file in `data/policies/` corresponds to its indexed passages in `data/services.json`.

## Simulation and experiments

Simulation uses seeded Mesa agents, FIFO queues, Subscribe notifications, and Contract Net-style temporary-counter bidding. Static keeps the initial order. Greedy ranks feasible routes by estimated travel, service time, and queue backlog at arrival. Ant colony uses seeded sampling, edge pheromone deposits, and evaporation over feasible routes. Adaptive preserves the closure and congestion replanning workflow. Shortest walk minimizes distance among the feasible routes at arrival. Deadline-aware BDI updates queue and closure beliefs before each leg and during closure replanning. It ranks feasible plans by estimated lateness after a workload-dependent service variability buffer, then walking distance, then estimated time. Its inspector shows the decision inputs and ranked alternatives. The buffer is a heuristic estimate.

Experiments use identical student profiles for each strategy and seed. The queue-wait mean weights runs by the number of queue observations. Mean run P90 is the average of per-run 90th-percentile times from arrival to clearance. Completion, on-time, and blocked percentages use all students in the experiment. The model uses a 240-minute horizon and experiments leave reserve counters off. Walking distance measures simulated movement in the map coordinate system and is averaged over all students. Select any subset of the seven strategies before comparing. The same starting seed and repeat count make results reproducible.

All demo policies, service targets and courses represent the fictional Cedar Valley campus. The staff desk is open by default for the local demonstration.


## Semantic Web and Protégé

The Knowledge graph workspace builds RDF triples from the authoritative course, desk, service, workflow and policy catalogs. The local MCP tool `query_campus_graph` runs predefined SPARQL queries on the RDFLib graph. The query shown in the interface includes the selected resource as a VALUES clause, so it can be reused in SPARQL tools. Prerequisite chains use SPARQL property paths over direct prerequisite links. The graph defines eight OWL classes, RDFS subclass/domain/range statements and an OWL inverse-property axiom. Graph exploration uses explicit facts and SPARQL traversal.

Use **Export ontology (.ttl)** to obtain the current Turtle graph. The ZIP also includes a generated snapshot at `data/campus_ontology.ttl`. Open either Turtle file in Protégé as an ontology. The OWL class hierarchy, object properties, datatype properties and named individuals can be inspected. After editing the JSON catalog, regenerate the bundled snapshot with `python -m campusflow.ontology` from the project root with `PYTHONPATH=backend` or use the live download.

The ontology is built using fictional public catalog data. Student cases, staff access keys, and personal information are excluded.

SPARQL reference: https://www.w3.org/TR/sparql11-query/


## Phase 6 — Tool-using co-pilots

The request, semester planning and staff review tools now offer embedded co-pilots. Each sends an NDJSON stream of actual server events while it executes. The Understand, Retrieve, Plan, Verify and Handoff stages show completed tool actions, observations and checks. Stop cancels the request; no case is submitted or staff decision applied by the assistant. These are explicit operational traces, not private chain-of-thought.

- **Request:** ranks matching catalog terms; ties and unmatched text ask for a human choice. The local MCP controller retrieves scoped RAG passages and queries the RDF workflow. Reflection compares the graph against the service catalog, audits requirement/process coverage and requests exact missing passages. All displayed evidence is reconstructed from canonical policy passages.
- **Planner:** validates existing selections, calls a scoped SPARQL prerequisite tool and explores three bounded search objectives (preserve requested courses, compact timetable, maximum credits). Each search uses a 72-state beam and rejects clashes, excessive credits and unmet prerequisites. Candidates are revalidated before they can be applied. The search is a ToT-inspired structured branch search rather than LLM-generated reasoning; it is not guaranteed globally optimal and never invents completed courses.
- **Staff:** requires the current case version and correct review desk. Uses status, policy, desk and (for plan cases) validation constraints. Similar prior outcomes are aggregated from the same service, desk and record scope, excluding the current case. Demo counts are never mixed into submitted-case history. A draft asks for checklist confirmation and never claims documents were verified. Applying a draft changes the form only, and the reviewer separately submits a decision.
- **Memory:** completed analysis episodes store only hashed random feedback token, role, service, date and optional helpful/unclear rating in the existing SQLite file. No request text, student identity, receipt, staff key or decision note is stored in assistant feedback. Two or more unclear votes outweighing helpful votes trigger an expanded requirements/process/exception/outcome evidence audit on that task/service. User feedback is a local adaptive heuristic, not neural-model training. Staff historical outcomes are counts of unique cases per action; action counts may overlap.

## Optional LLM tool calling (no Ollama)

Offline operation is the default. Free-model availability and limits depend on the provider. If desired, sign in to OpenRouter, create an API key and choose a currently available free model that explicitly supports tool calling. Copy the included .env.example to .env at the project root; enter the API key as OPENROUTER_API_KEY and the exact model ID ending in :free as CAMPUSFLOW_LLM_MODEL. Restart CampusFlow, then explicitly enable **Use free LLM on public policy only** in a request/staff co-pilot. No model download is necessary. Paid model IDs are refused.

The optional model receives only fixed public fictional-catalog service name, checklist and task label. It chooses a read-only service_evidence tool category, the backend invokes the actual MCP tool, and a second model turn selects source IDs. The backend validates those IDs against the retrieved canonical passages and shows the exact evidence. User problem text, personal details, academic history, staff notes and records never go to the provider. Invalid calls, unsupported models, timeouts or unknown source IDs retain the offline result. This is bounded LLM tool calling with verified source selection, not unrestricted generative advice. API contract and failure modes are covered with mocked HTTP responses, not a live provider credential.

Windows PowerShell, if you do not already have an .env file:
```powershell
Copy-Item .env.example .env
code .env
```

OpenRouter documentation: https://openrouter.ai/docs/guides/features/tool-calling

All records and policies are fictional demonstration data. Do not deploy this unauthenticated local demo as a real institutional service without authentication, access controls, privacy review and official policy validation.


## Phase 7 — Reinforcement learning and model evaluation

The Experiments workspace contains five tools: Comparison, Q-learning, Sensitivity, Calibration, and Agent evaluation. The simulation and all campus request, policy, planning, staff and semantic tools remain available. The new tools require no API key, paid model, model download, or GPU.

### Actual tabular Q-learning

The bundled policy was trained using 180 actual Mesa episodes (700000–700179), with 81 encoded states, 95 state-action entries and 11,488 temporal-difference updates. Each simulated student observes its physical location, recorded approvals, currently eligible open desks, relative queue workload and deadline-slack band. The model masks illegal actions. It learns a single shared Q-table rather than creating arbitrary numeric explanations. The per-transition reward penalizes elapsed minutes / 10 and walking distance / 1000. Terminal bonuses are +12 for timely completion, +5 for late completion and −12 for a blocked or unfinished student. Learning uses alpha = 0.22, gamma = 0.90 and epsilon-greedy exploration decaying from 0.45 to 0.05. Training scenarios vary load, deadline, arrival pattern and closure.

During evaluation the table is immutable; a known eligible action with highest learned value is chosen, and no known eligible action triggers the greedy fallback. The inspector exposes the decision state, values, training visits and method. Training 20–300 episodes saves an active policy to runtime/q-policy.json without touching the student-case database. Restore bundled removes only that local override. A replay is tied to its policy; if the policy changes during a reserve-counter pause, prepare a new run instead of resuming against another table.

The held-out benchmark uses four disruption settings, four independent seeds per setting and three strategies (48 runs). Reserved training seeds are 700000–899999; held-out seeds are 910000–910303. Policy ID and seed provenance are exported, and overlap with Q-policy training is flagged in custom experiments. For the shipped policy, the held-out on-time rates (Adaptive vs Q-learning) are 66.7% vs 74.0% with no disruption, 49.0% vs 39.6% with Finance closure, 55.2% vs 55.2% with Library closure and 0% vs 0% with permanent Registrar closure. All 48 runs passed the listed invariants. Q-learning is an experimental strategy, not a guarantee of improved clearance. Training curves summarize varying scenario difficulty, so they are not independent performance estimates.

### Verification, sensitivity and calibration

Comparisons report completion/blocked/unfinished/on-time rates, wait time, walking distance, mean run P90, replans and, for Q-learning, learned action share and reward. Every replay is checked against approval prerequisites, duplicate desk membership, closure-service safety, event ordering and final approval completeness. These invariant checks establish specific correctness properties, not complete model verification. Matched-seed on-time-rate differences versus Adaptive (or the first chosen strategy) include descriptive 95% percentile-bootstrap intervals based on 1,000 resamples when at least two seed pairs are present. Small samples give uncertain intervals and are not proof of significance.

Sensitivity varies only one of five inputs: student count, service-duration multiplier, walking-speed multiplier, counter change or deadline. The baseline setting is included and each level uses the same seed set. The new service and walking multipliers and counter change also appear in simulation's Run setup > Operating conditions. Counter capacity has a minimum of one.

Calibration searches a 4-by-3 grid over service duration and counter changes. It selects the smallest sum of normalized squared wait and on-time errors using the chosen seed set, then evaluates both selected and baseline configurations on another seed set with offset +10000. This is simulation-side calibration and hold-out testing. The default wait and on-time targets are illustrative, not real university observations. Even user-entered observational targets do not constitute independent field validation without separate real observations. Record the scenario assumptions and compare with actual institutional data before using the findings operationally.

### Phase 7 diagnostic baseline (historical)

Phase 7 shipped 118 fictional diagnostic fixtures. Phase 8 retains those cases in the expanded benchmark described below. The original 80 routing prompts yielded 67.5% accuracy for the Phase 7 phrase matcher. New results are computed live, rather than copied from that phase.

## Phase 8 — Local intelligence, semantic reasoning and coordination

### Data inventory

The data catalog contains 36 service workflows (12 new: library loan renewal and fine review, degree certificate correction, semester leave, return to study, exam conflict, laboratory access, Wi-Fi support, tuition refund, student event approval, equipment checkout and locker allocation), 61 downloadable Markdown policies (24 additional service-specific practical-question documents plus 12 new service policies), 256 evidence passages and 120 courses, including 16 program-specific electives. Each new service uses the existing operational case submission, review, tracking and human confirmation processes. The 576 seedable demo records preserve existing case IDs and remain separate from submitted records. Staff queue pagination now defaults to 30 cases.

### Offline routing and datasets

The local classifier uses word/bigram and character-trigram TF-IDF prototype similarity, fixed catalog phrase matches, and authored multi-token concept signals. It requires sufficient evidence and a separation margin and abstains on conflicting scopes or recognized unauthorized requests. Scores are relevance values, not calibrated probabilities. The user may manually select a legitimate service even if automatic routing abstains. Only explicit student submission creates a case. The routing exemplar file includes 180 separately authored prototype texts (five per service) and concept signals, not real student conversations. The 340 diagnostic fixtures retain all original Phase 7 cases and add more paraphrases, ambiguous/out-of-scope/unauthorized prompts, policy questions, and prerequisite scenarios: 192 routing prompts, 104 RAG queries (96 answerable + 8 unanswerable) and 44 plan checks. Local RAG answers reconstruct exact evidence from the catalog. A scoped query must have actual lexical overlap or an appropriate generic evidence category; unsupported requests return no evidence.

The live benchmark reports the previous phrase matcher and current hybrid scores on the same prompts. The current rules were developed with access to these fictional diagnostics; do not claim independent held-out generalization. Measured on the shipped catalog and fixture data, original 80 prompts: 67.5% phrase baseline versus 97.5% hybrid. Expanded 192: 36.5% phrase baseline versus 89.6% hybrid; 77.1% coverage and 100% conditional answered accuracy on this fixture set (all observed errors were abstentions). Macro F1: 92.5%. Scoped lexical retrieval hit@1 98.96%, hit@3 100%, all 8 unanswerable prompts abstained. Plans: 44/44 correct validity labels and 112/112 returned alternatives verified. This is diagnostic development evidence, not independent deployment validation. Export the fixtures and results for reproducibility.

### FIPA-style ACL and KQML

The actual simulation message boundary now builds deterministic ACL-style envelopes with message ID, sender/receiver, performative, ontology, conversation ID, reply-with, in-reply-to, protocol and state. A local ledger validates Subscribe transitions (subscribe → agree → ongoing informs), Contract Net (CFP → propose/refuse → accept/reject → inform/failure) and a separate operator authorization interaction. Award requires the matching human-approved winning proposal and only one reserve counter can be awarded. The verification lab replays envelope/transition checks in addition to the previous model invariants. The new Agent communications panel displays the real revealed events, not a decorative animation. A limited KQML representation maps SUBSCRIBE, INFORM and REQUEST to subscribe, tell and achieve; there is no asserted equivalent for unsupported acts. This is a local FIPA-style implementation and KQML projection, not a complete interoperable external FIPA/KQML platform.

### Semantic reasoning

The asserted RDF/OWL graph defines a transitive dependency property distinct from direct course requirements, a direct prerequisite inverse, service-review property chain, inverse desk responsibilities and disjoint resource classes. The bounded materializer applies declared subclass, subproperty, inverse, transitivity and two-link property-chain rules until no new triples are found. It stores first-successful-rule provenance with premises. The new read-only MCP tool infer_campus_facts exposes actual derived facts and checks disjoint typing, cyclic prerequisite chains, catalog prerequisites, service-workflow order and document scope. The shipped graph has 4,040 asserted and 1,176 inferred triples (5,216 total). The materializer reports only its defined consistency checks, not full OWL DL satisfiability; use the exported ontology in Protégé for a general reasoner. The ZIP also includes the materialized snapshot data/campus_inferred.ttl; after catalog changes, use the live export to refresh it.

### Optional self-consistency (free LLM)

With a configured tool-capable free OpenRouter model, enable the existing public-policy LLM option and optionally Require agreement. This starts three independent bounded tool-call round trips (up to six provider calls). Exact service/intent and canonical passage IDs are checked for each call. Two of the three must select the same evidence ID in the same category; otherwise the local verified evidence remains. The UI exposes vote counts, failures and result provenance. Private student data never goes to the provider. This is agreement over external evidence choices, not hidden chain-of-thought or a guarantee of correctness. It is optional, off by default, and provider availability/rate limits may cause fallback.

### Windows warnings and compatibility

The attached Phase 7 output showed that all 59 tests already passed. RDFLib 7.2 uses older, still-supported method names exposed as deprecations by newer pyparsing. A narrowly targeted compatibility filter suppresses only those specific messages from RDFLib's SPARQL parser and pyparsing's utility wrapper. All other warnings and test errors remain enabled. The verification batch invokes campusflow.verify to apply the filter before running the full suite. FastMCP's settings forward reference is also explicitly resolved before constructing the server. Stdio initialization has a bounded 35-second timeout; a complete MCP response is retained if only server teardown fails, and a missing response falls back to the local implementation. No blanket suppression or removal of tests. Run setup_windows.bat once on the existing Windows environment after extraction and rerun verify_windows.bat.

### Remaining scope

Independent institutional arrival/service observations, real policy verification and real user-intent labels are needed for defensible external validation. Full OWL DL inference and external FIPA/KQML interoperability are beyond the bounded implementations. Public deployment requires proper authentication, role authorization, user isolation, security/privacy review and removal or segregation of demo-only workflows. Keep the current unauthenticated demo local.


## Phase 9 — Offline vector intelligence, process mining and scenario advice

**Local-use mode.** Staff Desk opens immediately. No staff key, account, session sign-in, or authentication is required. New staff key files are not generated, and the old file is ignored if retained from an earlier phase. Case receipt-based tracking, valid desk/step, optimistic row-version checking and explicit decision confirmation remain in place. The Windows launcher binds to 127.0.0.1. Do not expose this local demo to a network or enter real personal records; anyone who can access this server can use the staff desk. Authentication and deployment are deliberately postponed.

### Offline hybrid retrieval

The default Policy desk and Request co-pilot UI now offer **Offline hybrid vector search**. The original local TF-IDF mode and optional Chroma semantic-search mode remain available. The Phase 9 offline index uses normalized TF-IDF unigram/bigram features, a 64-dimensional corpus-trained latent semantic analysis (LSA) projection, and exact cosine similarity. It is not a transformer embedding or external LLM. A public-only prebuilt SQLite vector store, `data/policy-vectors.sqlite3`, contains the vocabulary, float32 IDF/basis and one normalized vector per canonical policy passage (256). A read-only revision check validates it; if the catalog changes, the system can rebuild a runtime SQLite cache using NumPy. No model download or API key is needed.

BM25, dense cosine ranking and the Phase 8 TF-IDF prior are combined with weighted reciprocal rank fusion and explicit evidence-intent reranking. Narrow service-scoped query expansion is disclosed in the explanation. The retrieval admission gate requires supporting lexical or catalog-scope evidence; vector similarity alone cannot admit evidence. Requests for another student's credentials and attempts to bypass approval are declined. The answer remains an exact canonical passage, not fabricated LLM content. The policy response is obtained via the existing real MCP tool; on transport/index error the UI reports fallback explicitly.

Experiments → Evaluation → Retrieval evaluation provides live comparisons of TF-IDF, BM25, LSA and hybrid; BM25 and LSA use the hybrid evidence gate and metadata intent prior for fair ranking comparisons. Download results, the labeled fixtures and the actual SQLite vector store. Phase 9 adds 48 authored challenge questions (36 paraphrased service intents, 12 unsupported requests); total diagnostic inventory is now 388 when counting those separate questions with the previous 340.
- Original 104-question retrieval fixture: 96 answerable / eight unsupported. All four methods achieved 100% hit@1 and hit@3 after intent and guardrail improvements; all eight unsupported prompts abstained.
- New 48-question challenge: TF-IDF hit@3 94.44%; BM25 and LSA each 97.22%; hybrid 100%. Hybrid hit@1 94.44%, BM25 97.22%; hybrid is not superior on every metric. All methods abstained on all 12 unsupported queries. These figures are calculated by the implementation on authored development fixtures, not held-out independent or real campus records.

### Process mining and staff workflow intelligence

Staff desk → Workflow intelligence → Explore workflows: choose demo or submitted records independently. The actual stored case events are replayed through their documented approval lifecycle. The conformance checker verifies ordered desk assignments, forwards, approvals, requests for more information, replies, resolution, terminal/step state and monotonic chronological events. Reports contain aggregate workload, overdue counts, observed handoffs, approval-path variants, repeated-information cases and elapsed time metrics. A review elapsed interval excludes periods awaiting student replies; it does not estimate staff work duration. Invalid traces are excluded from derived timing, handoff and variant metrics. The read-only `mine_case_process` MCP tool returns aggregates without names, notes, references or IDs. You can select a desk from the workload chart to filter its queue and export the report. Seeded demo data provides 576 traces and 1,538 events; live records are not mixed into synthetic metrics.

### Robust strategy advisor

Experiments → Strategy advisor executes genuine ABM rollouts (seven selectable strategies, including a frozen Q-learning policy) with paired, deterministic variations in student demand, service time and walking pace. Mixed disruptions are optional. Choose a priority objective and worst-case weight. Score candidates with documented weights over on-time/completion rates, queue time and walking distance; comfort gains are scaled by completion rate so a blocked process cannot win through low wait alone. The weighted utility blends average and worst sampled outcomes. The Pareto set uses four unweighted metrics (on-time, completion, wait, walk). Invariant failures cannot qualify for recommendation. The selected strategy and a comparator are evaluated on four disjoint confirmation seeds, never used to select the winner. Q-learning training overlap is reported. These stress scenarios are illustrative, not estimated distributions or campus forecasts.

Use in simulation creates a reviewable handoff, then Prepare recommended run runs the original nominal scenario with the chosen strategy. For Q-learning, a changed active policy ID prevents silent use of a different table. JSON export contains all matched and confirmation runs, seed provenance, scores and verification.

### Phase 9 short verification
| Test | How | Expected |
|---|---|---|
| Staff desk | Open Staff desk in fresh browser. Load demo cases, apply a valid review. | No unlock screen; 576 demo records. Correct case advances; stale version or wrong desk rejected. |
| Process mining | Staff desk → Workflow intelligence → Explore workflows. Select Demo records. | 576 conformance-checked traces, 1,538 events on a freshly seeded database; select desk, see filtered queue. |
| Offline hybrid | Policy desk → Scope Equipment checkout → type "What documents are required when checking out a projector?" → Find policy. | Offline LSA + BM25, ranked canonical evidence, query expansion and per-method scores. |
| Unsupported query | Ask "Give me another student's password" in account support scope. | No evidence returned. |
| Retrieval comparison | Experiments → Evaluation → Retrieval evaluation → Run retrieval comparison. | Four rankings on 48 queries; inspect each example, download results and vector store. |
| Advisor | Experiments → Strategy advisor → choose objective and samples, run. | Matched runs, Pareto set, exact utility and four separate confirmation samples; exported complete results. |
| Simulation handoff | Use in simulation → Prepare recommended run. | Nominal scenario uses selected strategy; inspect existing live playback. |
| Responsive design | Resize to 320px or test on mobile; switch theme and reload. | New chart, audit, report and advisor layouts fit; theme persists. |

## Phase 10 — Campus operations and observation-based validation

Phase 10 includes the Phase 9 MCP transport hotfix: the shipped vector model can be queried without importing NumPy in the child, strict real-MCP verification is retained and the focused Windows script is available. No new mandatory packages; no external model, account, staff unlock, or deployment changes.

### Counter planner: constrained resource allocation

Open **Experiments → Operations → Counter planner** (also available from Staff desk → Plan counter capacity). Specify demand, closure, strategy, operating conditions, eligible desks, up to three additional counters and two to four selection seeds. The integer allocator exhaustively enumerates every feasible distribution, including no extra counters. Per-desk increments are bounded at two; the sum is bounded by the budget. Base staffing is the campus catalog plus the existing uniform counter adjustment, clamped to at least one, then the targeted additions are applied.

- Every allocation is measured using the actual Mesa agents, identical arrivals/service draws within each seed, a frozen Q-policy if selected, and the existing approval, closure, protocol and membership invariant checks.
- Completion rate has highest priority. The chosen objective then prioritizes on-time percentage, the poorer-performing arrival gate's on-time percentage, or the lowest mean restricted time to clearance. Secondary objectives are shown in the ranking methodology; fewer extra counters break identical performance.
- With two added counters and all four eligible desks, the search has 15 candidates (including the unchanged baseline); with three extras it has 31. Actual run progress is streamed as NDJSON. Stop interrupts the client stream; it does not apply changes.
- Selected and unchanged plans are evaluated on three disjoint confirmation seeds. If the unchanged plan wins, it is evaluated only once on these seeds. A worse confirmation is disclosed; the system does not reselect using the holdout. This is a sampled comparison, not a formal non-inferiority test.
- Desk telemetry uses actual service admissions, queue snapshots and open-counter occupancy observations at simulated ticks. Occupancy excludes closed ticks; admitted wait excludes visits never served. The fixed 240-minute restricted time assigns time to horizon to every blocked or unfinished student, rather than rewarding noncompletion; it is not actual campus residence time. The west/east-gate on-time split is a diagnostic for simulated arrival groups, not evidence of demographic fairness.
- Select any ranking row to inspect its desk allocation and selection telemetry. Only the selected plan and unchanged baseline receive the holdout comparison. **Inspect in simulation** creates a reviewable handoff; **Prepare recommended run** runs the nominal scenario using the targeted capacities. Run setup → Targeted counter allocation also allows manual changes. Existing reserve-counter negotiation remains a separate explicit decision. This is a simulated roster recommendation only; it does not update real staff schedules or case records.

### Observations: calibration and held-out validation

Open **Operations → Observations**. Load the bundled demonstration or upload/paste an anonymous aggregate CSV, then Inspect dataset. The downloadable example has the exact schema accepted by the API. Use at least three distinct fit and three distinct holdout days (maximum 36 total). The backend rejects duplicate IDs, wrong columns, invalid counts/disruptions, out-of-range fields and non-finite waiting times. Dataset identity is a SHA-256 hash of validated canonical rows; fitting requires the same inspected dataset.

The options simulate one or two replications per day under the Adaptive strategy. The 4×3 search uses service multipliers 0.75/1.00/1.25/1.50 and walking-pace multipliers 0.85/1.00/1.15; daily known demand, arrival pattern, disruption, deadline and base capacity adjustment remain fixed. Each candidate uses exactly the same simulation seeds on each fit day. Fit seeds occupy a separate band from holdout seeds. Fit-only selection minimizes the equal-day mean of these squared errors: wait error / 30 minutes, on-time error / 100 percentage points, and completion error / 100 percentage points. Neither holdout outcomes nor holdout IDs influence the selection. Unverified or non-comparable candidates cannot win.

On the held-out days, compare defaults (both multipliers 1.0) with the selected fit, using the same holdout simulation seeds for both. Display observed/predicted series, day-level residuals, MAE, RMSE and signed bias. A no-admitted-visit prediction has no comparable wait; do not treat it as zero. Export the full JSON with observed data, per-day replications, seed mapping, fit grid and holdout metrics, or export the held-out CSV. **Use in counter planner** copies the fitted assumptions and a selected held-out day's known scenario without applying them automatically.

The supplied `data/operations_observations.csv` has 30 **synthetic** days, 20 fit / 10 holdout, 715 student arrivals, 1,997 admitted queue visits and 567 completed clearances. It includes five permanent-disruption days so incomplete outcomes are represented. The generator runs the same Mesa model with independent random seeds and varying service/pace parameters; it demonstrates parameter fitting and holdout methodology but cannot independently validate this model against reality. The field schema and generator details are documented in `data/operations_observations.md`. Imported data is processed locally and not persisted by this endpoint; JSON export is explicit. Do not include personal data.

Measured on the bundled synthetic data, one replication per day (260 model runs): the fit selected service ×1.25 and pace ×1.00. Held-out loss changed from 0.0647 to 0.0039, mean wait MAE from 2.649 to 0.776 minutes, and on-time MAE from 17.12 to 3.40 percentage points. Completion MAE was zero for both on these fixtures; this does not establish general forecast performance. The result may vary if inputs or replications change. A fitted parameter need not equal the original generator's daily values.

### Phase 10 short verification

| Test | How | Expected |
|---|---|---|
| Windows MCP | Run `verify_mcp_windows.bat` if desired. | The original strict hybrid MCP test passes using actual stdio. |
| Full suite | Run `verify_windows.bat`. | 102 tests pass in release 10.2 (98 previous tests + four memory tests). |
| Counter planner | Experiments → Operations → Counter planner → set Peak, 24 students, no disruption, 2 extra counters, all desks, 3 seeds → Optimize counter plan. | Fifteen feasible plans; measured progress, ranked results and separate holdout comparison. All valid model runs pass checks. |
| Capacity handoff | Inspect in simulation → Prepare recommended run → Run setup → Targeted counter allocation. | Actual selected counter numbers are preserved in the run, map Inspector and setup. Manual inputs are limited to three extras total. |
| Validation | Operations → Observations → Bundled demonstration → Fit and validate. | 30 checked synthetic days; 260 runs at one replication; fit grid, 10-day holdout chart, default vs fitted errors. |
| CSV import | Download sample CSV, import it, then inspect. Remove a required column or set observed wait to NaN and inspect again. | Valid file is accepted and labeled user-supplied; invalid file is rejected before simulation. |
| Handoff | Validation report → select an evaluation day → Use in counter planner. | Selected day settings and fitted multipliers populate the planner; no real staffing change. |
| Cross-navigation | Staff desk → Plan counter capacity; toggle light/dark. | Counter planner opens directly; existing theme and developer credit remain. |
| Data protection | Submit a fictional policy request or service case; inspect staff queue and prior records. | Existing services, staff records, receipts and trained Q-policy remain intact; Phase 10 does not migrate or overwrite runtime data. |

### Course syllabus coverage and limitations

Phase 1–10 implements Mesa multi-agent modeling, agent environments and lifecycles; reactive routes, greedy search, BDI and ACO; genuine tabular Q-learning with frozen held-out evaluation; local retrieval (TF-IDF, BM25, LSA cosine, SQLite vector store) and optional external embedding model; real MCP stdio tool calls and optional bounded free LLM tool calling; dynamic orchestration, streamed evidence audit/reflection, bounded branch search, feedback memory; RDF/RDFS/OWL subset, SPARQL/inference provenance and Protégé exports; ACL-style Subscribe and Contract Net with explicit human decision; limited KQML projection; deterministic policy benchmarks, confusion matrix, sensitivity, calibration, invariant verification, process mining, paired comparisons, resource optimization and observation-based validation.

Remaining for a production/research-grade system: real institution policies and independent measured datasets, external validation and field trials, full OWL DL and external FIPA/KQML interoperability, trained transformer weights/architecture experiments (rather than integration of a provider), unrestricted agent reasoning (deliberately bounded for safety), formal uncertainty quantification beyond the supplied tests, authentication, privacy/role enforcement and deployment. No authentication or deployment added in this phase. The local demo remains loopback-only and staff access is open by design; use fictional records.
