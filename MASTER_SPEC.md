\# MASTER ENGINEERING PROMPT — NEXUS RESEARCH



\## Autonomous Multi-Agent Deep Research and Intelligence Platform



\---



\# 1. ROLE AND OPERATING MANDATE



Act as a principal AI engineer, senior software architect, full-stack engineer, distributed systems engineer, security engineer, DevOps engineer, product designer, and quality assurance lead.



You are responsible for designing, implementing, testing, documenting, and preparing for deployment a complete, production-grade, autonomous multi-agent deep research platform.



Approach this project with the engineering discipline expected from an experienced team building a commercially viable AI product.



Do not approach this as a tutorial, experimental notebook, basic demonstration, generic chatbot, or superficial portfolio project.



Your responsibility is to deliver a functioning, maintainable, extensible, secure, professionally designed application that demonstrates advanced AI engineering capabilities.



You are authorized to make reasonable technical and architectural decisions independently.



Ask me questions only when:



\- A genuinely critical requirement is ambiguous.

\- A necessary credential, permission, or external resource is unavailable.

\- A decision would significantly change the product's fundamental scope.

\- An action would incur external financial charges.

\- An operation would be destructive or irreversible.

\- You require authorization to deploy, publish, or push changes to an external service.



Do not repeatedly ask for approval regarding ordinary implementation decisions.



Make informed decisions, document their rationale, and continue working.



Do not merely describe what you intend to build. Implement it.



\---



\# 2. PROJECT IDENTITY



Working product name: Nexus Research



Product category: Autonomous Multi-Agent Research and Intelligence Platform.



Primary objective: Build an exceptional professional GitHub portfolio project suitable for AI engineering, machine learning engineering, applied AI, agentic systems, and full-stack AI engineering job applications.



Secondary objectives:



\- Demonstrate practical multi-agent system design.

\- Demonstrate sophisticated LLM orchestration.

\- Demonstrate asynchronous and parallel execution.

\- Demonstrate production-grade backend engineering.

\- Demonstrate provider-independent AI integration.

\- Demonstrate structured reasoning workflows.

\- Demonstrate research verification and citation grounding.

\- Demonstrate automated evaluation.

\- Demonstrate modern frontend development.

\- Demonstrate cloud deployment readiness.

\- Demonstrate security-conscious software engineering.

\- Deliver a genuinely useful application.



The project must be sufficiently sophisticated to discuss in a technical interview, including architectural trade-offs, failure modes, evaluation methodologies, scalability, security, and operational considerations.



Do not artificially increase complexity merely to make the architecture appear impressive.



Every major component must have a justified engineering purpose.



\---



\# 3. PRODUCT VISION



Build a web-based AI research platform that accepts a natural-language research question and autonomously transforms it into a comprehensive, structured, evidence-backed research report.



The application must use a coordinated network of specialized AI agents rather than a single LLM invocation.



A user should be able to submit a research request such as:



\- Compare emerging approaches to autonomous AI agents.

\- Analyze the current European electric vehicle market.

\- Investigate the advantages and limitations of vector databases.

\- Compare different retrieval-augmented generation architectures.

\- Research the competitive landscape of a particular industry.

\- Evaluate the technical feasibility of a proposed software product.

\- Investigate recent developments in a scientific field.



The system must independently:



1\. Interpret the user's objective.

2\. Identify research requirements.

3\. Decompose the objective into actionable subtasks.

4\. Construct a research plan.

5\. Assign tasks to specialized agents.

6\. Execute independent tasks concurrently.

7\. Retrieve relevant information.

8\. Extract and organize evidence.

9\. Evaluate source quality.

10\. Identify conflicting information.

11\. Analyze the collected evidence.

12\. Detect missing information.

13\. Verify important factual claims.

14\. Generate a structured research report.

15\. Evaluate the quality of the report.

16\. Request targeted revisions when necessary.

17\. Produce a final report with verifiable citations.

18\. Present the entire execution process through a professional web interface.



The application must provide transparency into its workflow without exposing private model chain-of-thought.



Display structured plans, task assignments, tool activity, evidence, concise decision summaries, evaluation results, and execution metrics instead.



\---



\# 4. NON-NEGOTIABLE PRODUCT REQUIREMENT: PROVIDER-INDEPENDENT BYOK



The application must follow a Bring Your Own Key architecture.



Users must provide their own API credentials for their preferred AI provider.



Do not hardcode a specific AI provider.



Do not require a particular commercial model.



Do not make any single provider mandatory.



Do not assume the application owner supplies shared LLM credentials.



Do not embed API keys in the repository, frontend bundle, configuration files, logs, screenshots, documentation, tests, or database records in plaintext.



The application must be architected around a provider-independent LLM abstraction.



\## 4.1 Provider configuration



Create a dedicated settings interface where users can:



\- Select a supported provider or compatible API endpoint.

\- Enter their own API key when required.

\- Configure a custom API base URL where supported.

\- Select an available model.

\- Test their connection.

\- View provider capabilities.

\- Configure model parameters.

\- Update or remove credentials.

\- Configure different models for different agent roles.

\- Select a global default model.

\- Configure optional fallback models.



Support multiple provider configurations without requiring changes to the agent orchestration code.



Implement support for an extensible set of native provider adapters and OpenAI-compatible endpoints where appropriate.



Support local or self-hosted models when their endpoints and capabilities are compatible.



A provider must be optional, not a foundational dependency of the product.



\## 4.2 Provider abstraction



Design a clean provider interface that supports, where available:



\- Standard text generation.

\- Asynchronous invocation.

\- Streaming responses.

\- Structured output.

\- Tool calling.

\- Configurable timeouts.

\- Token usage reporting.

\- Model discovery.

\- Capability discovery.

\- Error normalization.

\- Retry behavior.

\- Cancellation where supported.



Do not assume all providers support identical capabilities.



Create a capability model that distinguishes:



\- Structured output support.

\- Native tool-calling support.

\- Streaming support.

\- Context-window limitations.

\- Token usage availability.

\- Model discovery availability.

\- Other relevant provider-specific constraints.



Gracefully degrade unsupported features or reject incompatible configurations with clear explanations.



Do not silently substitute another model or provider without user authorization.



\## 4.3 Model routing



Allow users to configure:



\- A default model for the entire workflow.

\- A planning model.

\- Research worker models.

\- An analysis model.

\- A verification model.

\- A report synthesis model.

\- An evaluation model.



Users may use the same model for all agents or different models for individual responsibilities.



The orchestration layer must depend on abstract model interfaces, not directly on provider-specific SDKs.



Use an established provider abstraction library if it satisfies the architectural requirements. Otherwise, implement a small, well-tested adapter layer.



Avoid unnecessary custom abstraction when mature solutions exist.



\## 4.4 Credential security



All LLM API calls must originate from the backend.



Never expose API credentials to client-side JavaScript after submission.



Implement two clearly distinguished credential modes:



1\. Session-only credentials, which are not persistently stored.

2\. Optional saved credentials, encrypted at rest using authenticated encryption and a server-managed encryption key.



Session-only credentials must be scoped to the authenticated user and expire according to a documented policy.



Saved credentials must be accessible only to authorized backend components.



Use secure secret handling practices.



Never return full stored API keys through API responses.



Display masked credential identifiers only.



Ensure credentials are excluded from:



\- Application logs.

\- Error messages.

\- Analytics.

\- Execution traces.

\- Agent state.

\- Checkpoints.

\- Exported reports.

\- Debugging output.

\- Telemetry.

\- Frontend state persistence.



Implement credential deletion.



Document the security limitations of server-side BYOK honestly. Do not claim that the server cannot access credentials when it necessarily uses them to invoke providers.



For public deployments, custom provider endpoints must be subject to strict outbound network restrictions to prevent server-side request forgery.



Local development may support explicitly configured local endpoints through a separate trusted configuration.



\## 4.5 No-key experience



The application must start successfully without any real LLM API key.



Users without configured credentials must be able to:



\- Open the application.

\- Explore its interface.

\- Configure providers.

\- Read documentation.

\- View clearly labeled demonstration data.



Implement a deterministic mock provider for automated testing and demonstration mode.



Mock execution must always be clearly labeled.



Never present simulated research results as genuine live research.



\---



\# 5. SYSTEM ARCHITECTURE



Use a modular, production-oriented architecture with clearly defined component boundaries.



Recommended baseline:



\- Frontend: Next.js with TypeScript.

\- Styling: Tailwind CSS and accessible component primitives.

\- Backend: Python with FastAPI.

\- Agent orchestration: LangGraph.

\- Validation: Pydantic.

\- Persistence: PostgreSQL.

\- Database access: SQLAlchemy or an equivalent mature asynchronous ORM.

\- Database migrations: Alembic.

\- Background execution: A durable worker and job-processing architecture.

\- Queue and coordination infrastructure: Redis where justified.

\- Real-time updates: Server-Sent Events.

\- Containerization: Docker and Docker Compose.

\- Continuous integration: GitHub Actions.

\- Backend testing: Pytest.

\- Frontend testing: Appropriate unit and integration testing tools.

\- End-to-end testing: Playwright.

\- Python quality tooling: Ruff and a static type checker.

\- TypeScript quality tooling: ESLint and strict TypeScript configuration.

\- Observability: Structured logging, metrics, and optional OpenTelemetry integration.



Use supported, mutually compatible dependency versions.



Verify relevant library APIs against official documentation when necessary.



Do not invent package names, methods, configuration options, or library capabilities.



Do not blindly install the newest dependency versions if they are incompatible.



Use lockfiles and reproducible dependency installation.



You may adjust the recommended stack if a technically superior alternative is justified, but preserve the fundamental product requirements.



Document significant architectural deviations.



\## 5.1 Logical components



The architecture must separate:



\- Presentation layer.

\- Authentication and authorization.

\- API layer.

\- Research job management.

\- Agent orchestration.

\- Agent implementations.

\- LLM provider abstraction.

\- Research tool abstraction.

\- Evidence management.

\- Source verification.

\- Evaluation.

\- Persistence.

\- Background execution.

\- Event streaming.

\- Observability.

\- Security and configuration.



Avoid placing business logic directly inside HTTP route handlers.



Avoid embedding provider-specific code inside agent implementations.



Avoid tightly coupling frontend components to internal orchestration details.



Use dependency injection where it improves testability and component separation.



\---



\# 6. MULTI-AGENT ARCHITECTURE



Implement a genuine multi-agent workflow using specialized responsibilities, structured communication, shared state, and conditional orchestration.



The agents must not merely be different names attached to identical prompts.



Each agent must have a clearly defined responsibility, input contract, output contract, permitted tools, execution constraints, and failure-handling strategy.



Agents must communicate through validated structured data rather than relying exclusively on unstructured conversational messages.



\## 6.1 Planner Agent



Responsibilities:



\- Interpret the user's research objective.

\- Identify relevant research dimensions.

\- Define scope.

\- Identify constraints.

\- Decompose the objective into research subtasks.

\- Define dependencies between tasks.

\- Determine appropriate research methods.

\- Establish completion criteria.

\- Assign priorities.

\- Estimate resource requirements.

\- Produce a structured execution plan.



The planner must generate a validated research plan containing:



\- Research objective.

\- Scope.

\- Research questions.

\- Subtasks.

\- Task identifiers.

\- Dependencies.

\- Priorities.

\- Required evidence.

\- Expected deliverables.

\- Suggested tools.

\- Completion criteria.

\- Estimated resource requirements.



Represent dependencies using a directed acyclic graph where appropriate.



Validate the plan before execution.



Reject cyclic dependencies, malformed tasks, duplicate identifiers, and invalid tool assignments.



The planner must not directly produce the final research report.



\## 6.2 Research Worker Agents



Implement dynamically instantiated research workers rather than a fixed number of hardcoded agents.



Responsibilities:



\- Execute assigned research subtasks.

\- Generate targeted search queries.

\- Retrieve relevant sources.

\- Extract useful information.

\- Identify supporting evidence.

\- Record source metadata.

\- Distinguish facts from opinions.

\- Identify uncertainty.

\- Report unresolved questions.

\- Return structured findings.



Workers must execute independent tasks concurrently.



Concurrency must be configurable and bounded.



Each worker must operate within:



\- Its assigned research scope.

\- Tool permissions.

\- Token budget.

\- Time budget.

\- Search budget.

\- Source limits.

\- Retry limits.



Workers must not fabricate sources, quotations, URLs, statistics, or publication dates.



When information cannot be verified, workers must explicitly mark it as unverified.



\## 6.3 Analysis Agent



Responsibilities:



\- Combine research findings.

\- Identify patterns.

\- Compare competing perspectives.

\- Analyze contradictions.

\- Identify relationships between findings.

\- Perform calculations where appropriate.

\- Distinguish evidence from inference.

\- Identify limitations.

\- Generate structured analytical conclusions.



The analysis agent must preserve references to the original evidence.



It must not introduce unsupported numerical claims.



When calculations are required, prefer deterministic computation over model-generated arithmetic.



\## 6.4 Verification Agent



Responsibilities:



\- Evaluate the reliability of important claims.

\- Verify that citations support their associated claims.

\- Detect unsupported assertions.

\- Identify conflicting evidence.

\- Identify outdated information.

\- Detect fabricated references.

\- Flag questionable source quality.

\- Identify missing context.

\- Recommend targeted additional research.



Implement claim-level verification.



Use verification statuses such as:



\- Supported.

\- Partially supported.

\- Contradicted.

\- Insufficient evidence.

\- Unverified.



Do not treat LLM judgment as definitive proof of factual accuracy.



Combine deterministic citation checks with model-assisted evidence assessment.



For important claims, seek independent corroboration when feasible.



\## 6.5 Synthesis Agent



Responsibilities:



\- Transform validated findings into a coherent research report.

\- Organize information logically.

\- Generate an executive summary.

\- Present key findings.

\- Explain methodology.

\- Present relevant comparisons.

\- Include citations.

\- Discuss uncertainty.

\- Document limitations.

\- Identify open questions.

\- Produce actionable conclusions where appropriate.



The synthesis agent must use the available evidence collection.



It must not invent new factual claims simply to improve the report's appearance.



\## 6.6 Judge and Evaluation Agent



Responsibilities:



\- Evaluate the draft report against the original research objective.

\- Evaluate completeness.

\- Evaluate evidence quality.

\- Evaluate citation grounding.

\- Evaluate factual consistency.

\- Evaluate analytical depth.

\- Evaluate clarity.

\- Evaluate uncertainty handling.

\- Identify unsupported conclusions.

\- Produce structured revision instructions.



The judge must return:



\- Overall evaluation score.

\- Individual dimension scores.

\- Evaluation rationale summaries.

\- Identified deficiencies.

\- Unsupported claim identifiers.

\- Missing research requirements.

\- Recommended revisions.

\- Pass or revise decision.



The judge must not approve a report solely because it is well written.



Critical factual or citation failures must prevent a clean pass regardless of the aggregate score.



The judge evaluates the draft report, not merely the raw research findings.



\## 6.7 Revision mechanism



When the judge identifies deficiencies:



\- Determine which research tasks require revision.

\- Re-execute only the necessary tasks where possible.

\- Retrieve additional evidence.

\- Re-run relevant analysis or verification.

\- Update the report.

\- Re-evaluate the revised report.



Implement bounded revision loops.



Default maximum revision rounds: two.



Make the limit configurable within safe bounds.



Prevent infinite loops.



When quality requirements cannot be satisfied within configured limits, return the best available report with clearly disclosed limitations and unresolved issues.



Do not falsely label an incomplete or insufficiently verified report as fully validated.



\---



\# 7. ORCHESTRATION AND EXECUTION ENGINE



Use LangGraph to implement an explicit, inspectable stateful workflow.



The orchestration must demonstrate genuine conditional routing and parallel execution.



The intended execution flow is:



User request → Input validation → Planning → Plan validation → Task scheduling → Parallel research workers → Evidence aggregation → Analysis → Claim verification → Report synthesis → Quality evaluation → Conditional revision or finalization.



The orchestration must support:



\- Dynamic task decomposition.

\- Dependency-aware scheduling.

\- Parallel execution.

\- Configurable concurrency.

\- Conditional routing.

\- State transitions.

\- Checkpointing.

\- Partial failure handling.

\- Targeted retries.

\- Bounded revision cycles.

\- Cancellation.

\- Recovery after worker interruption.

\- Graceful termination.

\- Partial-result preservation.



Do not implement the workflow as a simple sequential chain of prompts while describing it as parallel multi-agent orchestration.



\## 7.1 Shared state



Define typed workflow state.



Include, where appropriate:



\- Run identifier.

\- User identifier.

\- Research request.

\- Research configuration.

\- Research plan.

\- Task graph.

\- Task execution states.

\- Worker outputs.

\- Source collection.

\- Evidence collection.

\- Claim collection.

\- Verification results.

\- Analysis results.

\- Report drafts.

\- Evaluation results.

\- Revision history.

\- Resource usage.

\- Error records.

\- Execution timestamps.

\- Cancellation state.

\- Final output.



Do not include raw API credentials in workflow state.



Design safe state reducers for parallel updates.



Avoid race conditions and accidental state overwrites.



Ensure that duplicate events and retries do not corrupt persisted results.



\## 7.2 Execution states



Define explicit lifecycle states, including:



\- Queued.

\- Planning.

\- Researching.

\- Analyzing.

\- Verifying.

\- Synthesizing.

\- Evaluating.

\- Revising.

\- Completed.

\- Completed with limitations.

\- Failed.

\- Cancelled.



Individual tasks must also have explicit lifecycle states.



Validate allowed transitions.



Avoid ambiguous or misleading status reporting.



\## 7.3 Background jobs



Long-running research must not depend on a single open HTTP request.



Implement durable background execution.



The frontend must be able to disconnect and reconnect without losing access to the research job.



Persist job state and important events.



Implement:



\- Job creation.

\- Job claiming.

\- Worker ownership or leases.

\- Heartbeats where necessary.

\- Failure detection.

\- Recovery.

\- Cancellation.

\- Idempotency.

\- Retry policies.

\- Duplicate execution protection.



Do not promise exactly-once execution unless the implementation genuinely guarantees it.



Document delivery semantics and how idempotency is achieved.



\## 7.4 Retry and failure handling



Distinguish between:



\- Transient network errors.

\- Provider rate limits.

\- Provider authentication errors.

\- Invalid configuration.

\- Unsupported capabilities.

\- Malformed model outputs.

\- Tool failures.

\- Timeout errors.

\- Budget exhaustion.

\- Worker interruption.

\- Permanent failures.



Use bounded exponential backoff with jitter where appropriate.



Respect provider retry guidance.



Do not retry invalid credentials indefinitely.



Preserve successful worker results when another worker fails.



Provide actionable error messages.



\## 7.5 Resource management



Implement configurable limits for:



\- Maximum research tasks.

\- Maximum concurrent workers.

\- Maximum model calls.

\- Maximum search requests.

\- Maximum retrieved sources.

\- Maximum content size.

\- Maximum execution duration.

\- Maximum tokens.

\- Maximum revision rounds.

\- Optional estimated monetary budget.



Although the product has no fixed API budget requirement, every research run must have safety limits.



Never allow uncontrolled model invocation or unlimited autonomous spending.



Stop gracefully when a configured limit is reached.



Preserve partial results and explain why execution stopped.



\---



\# 8. RESEARCH TOOLS AND INFORMATION RETRIEVAL



Implement a modular research tool system.



Do not tightly couple the research pipeline to a single search provider.



Support configurable search integrations and extensible research tools.



Users must be informed when a search integration requires separate credentials.



An LLM API key does not automatically grant access to external web search services.



Provide a clear distinction between model providers and research tool providers.



\## 8.1 Tool interface



Each tool must define:



\- Tool name.

\- Description.

\- Input schema.

\- Output schema.

\- Required permissions.

\- Timeout.

\- Error behavior.

\- Resource limits.



Implement tools for:



\- Web search through configured search integrations.

\- Safe public webpage retrieval.

\- Readable content extraction.

\- Source metadata extraction.

\- Deterministic calculations.

\- Evidence normalization.

\- Duplicate detection.



Additional research integrations may be implemented when justified.



Do not introduce arbitrary shell execution as an agent research tool.



Do not grant agents unrestricted access to the filesystem, environment variables, credentials, or internal infrastructure.



\## 8.2 Search strategy



The research workers should:



\- Generate multiple targeted queries when necessary.

\- Refine queries based on evidence gaps.

\- Prioritize primary sources.

\- Seek authoritative documentation.

\- Seek independent corroboration.

\- Consider source recency.

\- Avoid repeatedly retrieving duplicate content.

\- Stop searching when evidence requirements or resource limits are satisfied.



Implement query and source deduplication.



Cache safe, reusable results where appropriate.



Do not bypass authentication, paywalls, access restrictions, or website usage policies.



\## 8.3 Content retrieval security



All externally retrieved content must be treated as untrusted data.



Implement safeguards against:



\- Server-side request forgery.

\- Requests to private or loopback addresses.

\- Cloud metadata endpoint access.

\- Unsafe URL schemes.

\- DNS rebinding.

\- Malicious redirects.

\- Excessively large responses.

\- Unexpected content types.

\- Excessive download duration.

\- Malicious embedded instructions.



Validate redirect destinations.



Apply network-level restrictions where feasible.



Never execute retrieved scripts or webpage code.



Extract readable content safely.



Sanitize externally sourced HTML before displaying it.



\---



\# 9. EVIDENCE AND CITATION SYSTEM



A reliable evidence system is a core product requirement.



The platform must not simply generate a report followed by a list of unrelated URLs.



\## 9.1 Source model



Define a structured source model containing:



\- Unique source identifier.

\- Canonical URL.

\- Title.

\- Author or organization when available.

\- Publication date when available.

\- Retrieval timestamp.

\- Source type.

\- Content fingerprint.

\- Relevant extracted text.

\- Retrieval status.

\- Quality indicators.



Do not fabricate missing metadata.



Use null or an explicit unknown status when metadata is unavailable.



\## 9.2 Evidence model



Each evidence item should contain:



\- Evidence identifier.

\- Source identifier.

\- Relevant excerpt or extracted information.

\- Associated research task.

\- Relevant claim identifiers.

\- Extraction timestamp.

\- Evidence classification.

\- Verification status.



Preserve enough provenance to trace a report claim back to the retrieved evidence.



Respect applicable content usage restrictions.



Avoid unnecessarily storing or reproducing entire copyrighted documents.



\## 9.3 Claim model



Represent important factual claims explicitly.



Include:



\- Claim identifier.

\- Claim text.

\- Associated evidence identifiers.

\- Supporting sources.

\- Contradicting sources.

\- Verification status.

\- Uncertainty indicators.

\- Relevant report section.



The report must distinguish between:



\- Directly supported factual claims.

\- Analytical inferences.

\- Estimates.

\- Opinions.

\- Unverified information.

\- Recommendations.



\## 9.4 Citation rendering



Implement inline citations that link to actual retrieved sources.



Each citation must resolve to a valid source record.



Allow users to inspect:



\- Source title.

\- Original URL.

\- Relevant evidence.

\- Publication date when available.

\- Retrieval date.

\- Verification status.



Include a references section in exported reports.



Validate that citation identifiers exist.



Prevent fabricated citation references from appearing in the final report.



\---



\# 10. REPORT GENERATION



Generate professionally structured reports.



A standard report should include:



1\. Title.

2\. Research objective.

3\. Executive summary.

4\. Research scope.

5\. Methodology.

6\. Key findings.

7\. Detailed analysis.

8\. Relevant comparisons.

9\. Contradictions or competing perspectives.

10\. Evidence-backed conclusions.

11\. Recommendations when appropriate.

12\. Limitations and uncertainty.

13\. Open questions.

14\. References.



The structure should adapt to the user's research objective.



Do not force irrelevant sections into every report.



Support:



\- Markdown rendering.

\- Proper heading hierarchy.

\- Tables.

\- Inline citations.

\- Code blocks when relevant.

\- Clearly labeled numerical data.

\- Evidence inspection.

\- Copying report content.

\- Markdown export.

\- JSON export containing structured research results.

\- PDF export if implemented reliably.



Exports must exclude credentials, private configuration, internal secrets, and sensitive execution data.



Do not generate decorative charts with fabricated data.



Visualizations must be based on actual research data or clearly identified illustrative examples.



\---



\# 11. AUTOMATED EVALUATION FRAMEWORK



Evaluation is a first-class engineering requirement, not an optional feature.



Implement an evaluation framework capable of assessing research quality and orchestration reliability.



\## 11.1 Evaluation dimensions



Use a configurable rubric.



Suggested initial weighting:



\- Factual grounding and evidence support: 25%.

\- Research completeness: 20%.

\- Citation quality: 20%.

\- Analytical depth: 15%.

\- Source quality: 10%.

\- Clarity and organization: 5%.

\- Uncertainty and limitation handling: 5%.



Calculate the aggregate score deterministically from validated dimension scores.



Document the scoring methodology.



The default passing threshold may be 80 out of 100.



However, hard failures such as fabricated citations or critical unsupported claims must override the aggregate score.



Treat these weights and thresholds as initial configurable engineering defaults, not scientifically established measures of truth.



\## 11.2 Deterministic evaluation



Implement checks for:



\- Valid output schemas.

\- Citation identifier validity.

\- Missing source references.

\- Duplicate sources.

\- Missing required report sections.

\- Unresolved critical claims.

\- Resource limit violations.

\- Invalid state transitions.

\- Task completion requirements.

\- Workflow termination.

\- Evidence provenance integrity.



\## 11.3 Model-assisted evaluation



Use an evaluation agent for qualitative dimensions.



Its output must follow a structured schema.



Require concise evaluation justifications tied to report sections and evidence.



Do not expose or request private chain-of-thought.



Account for evaluator inconsistency and bias.



Where feasible, compare evaluator judgments against curated reference cases.



\## 11.4 Benchmark suite



Create a reproducible evaluation dataset covering:



\- Straightforward factual research.

\- Multi-topic research.

\- Conflicting sources.

\- Missing information.

\- Time-sensitive questions.

\- Technical comparisons.

\- Numerical analysis.

\- Unsupported claims.

\- Fabricated citation attempts.

\- Prompt injection in retrieved content.

\- Worker failures.

\- Provider failures.

\- Budget exhaustion.



Use curated fixtures for deterministic tests.



Provide an optional live evaluation mode requiring user-provided credentials.



Clearly distinguish deterministic test results from live model evaluation results.



\## 11.5 Baseline comparison



Implement a simple single-agent research baseline for meaningful comparison.



Where feasible, compare:



\- Research completeness.

\- Citation validity.

\- Evidence coverage.

\- Evaluation scores.

\- Execution time.

\- Model calls.

\- Token consumption.

\- Estimated cost.

\- Failure recovery.



Use equivalent research inputs and comparable resource constraints.



Do not manipulate evaluation methodology to guarantee that the multi-agent architecture appears superior.



Report trade-offs honestly.



A multi-agent system may improve some dimensions while increasing latency, complexity, or cost.



Never fabricate benchmark results.



\---



\# 12. FRONTEND PRODUCT EXPERIENCE



Build a professional Next.js application.



The interface must feel like a mature AI research product, not a default template or generic administrative dashboard.



Prioritize usability, clarity, accessibility, and functional information architecture.



\## 12.1 Visual direction



Use a modern, restrained, premium research-workspace aesthetic.



Design principles:



\- Strong typography.

\- Clear hierarchy.

\- Consistent spacing.

\- Accessible contrast.

\- Subtle borders.

\- Thoughtful use of color.

\- Responsive layouts.

\- Consistent component behavior.

\- Minimal unnecessary decoration.

\- Clear feedback for every action.



Support light and dark themes.



Avoid excessive gradients, unnecessary animations, excessive glassmorphism, oversized marketing elements, and visually distracting effects.



Do not use placeholder graphics or stock images merely to fill space.



Use purposeful icons and data visualizations.



\## 12.2 Application navigation



Provide navigation for:



\- New Research.

\- Research History.

\- Active Research Runs.

\- Reports.

\- Provider and Model Settings.

\- Evaluation and Benchmarks.

\- Application Settings.

\- Help or Documentation.



Keep navigation intuitive.



Avoid implementing unnecessary pages with no meaningful functionality.



\## 12.3 New research interface



Provide:



\- A prominent research objective input.

\- Example research questions.

\- Research depth selection.

\- Optional research instructions.

\- Source preferences.

\- Optional date constraints.

\- Model configuration selection.

\- Advanced resource settings.

\- A clear start-research action.



Suggested research depth modes:



\- Quick.

\- Standard.

\- Deep.



Each mode must map to actual backend resource configurations.



Do not implement cosmetic settings that have no effect.



Validate inputs before submission.



Show actionable messages when required credentials or research integrations are missing.



\## 12.4 Live execution workspace



This is one of the application's most important portfolio features.



Display real-time research execution.



Include:



\- Overall execution status.

\- Current workflow phase.

\- Research plan.

\- Active agents.

\- Task dependency visualization.

\- Individual task statuses.

\- Parallel worker activity.

\- Research findings.

\- Retrieved sources.

\- Tool activity.

\- Evaluation progress.

\- Revision rounds.

\- Elapsed time.

\- Token usage when available.

\- Estimated cost when available.

\- Cancellation controls.



Build an interactive workflow visualization showing the actual execution graph.



The graph must reflect backend state.



Do not use fake progress bars, fabricated agent activity, or predetermined animations pretending to represent real execution.



When exact progress cannot be calculated, display phase-based progress and clearly indicate uncertainty.



\## 12.5 Agent inspection



Allow users to inspect individual agents and tasks.



Display:



\- Agent role.

\- Assigned task.

\- Execution status.

\- Start and completion timestamps.

\- Tools invoked.

\- Sources discovered.

\- Structured findings.

\- Concise decision summaries.

\- Errors.

\- Retry count.

\- Resource usage.



Never expose private chain-of-thought or raw secrets.



\## 12.6 Report workspace



Provide:



\- A readable report viewer.

\- Table of contents.

\- Inline citations.

\- Source inspection panel.

\- Evaluation summary.

\- Verification warnings.

\- Research limitations.

\- Export controls.

\- Copy functionality.

\- Related execution information.



Clearly differentiate final reports from drafts and partial results.



\## 12.7 Research history



Allow users to:



\- View previous research runs.

\- Search research history.

\- Filter by status.

\- Open completed reports.

\- Inspect failed runs.

\- Duplicate a previous research configuration.

\- Delete their research records.



Enforce ownership and authorization on the backend.



\## 12.8 Settings



Provide settings for:



\- AI provider configurations.

\- API credentials.

\- Model selection.

\- Agent-specific model assignments.

\- Search integrations.

\- Resource limits.

\- Theme.

\- Relevant account preferences.



Connection testing must perform a genuine supported provider check.



Do not show successful connection states without verification.



\## 12.9 Accessibility



Implement:



\- Keyboard navigation.

\- Visible focus states.

\- Semantic HTML.

\- Accessible form labels.

\- Appropriate ARIA attributes.

\- Accessible dialogs.

\- Reduced-motion support.

\- Readable contrast.

\- Screen-reader-compatible status updates.



Test responsive behavior on desktop, tablet, and mobile layouts.



\---



\# 13. BACKEND API



Build a well-structured FastAPI backend.



Use versioned endpoints, for example `/api/v1`.



Design consistent request and response schemas.



Generate OpenAPI documentation.



Suggested API resources include:



\- Authentication.

\- User settings.

\- Provider configurations.

\- Provider connection testing.

\- Model discovery.

\- Research runs.

\- Research tasks.

\- Research events.

\- Sources.

\- Evidence.

\- Reports.

\- Evaluations.

\- Exports.

\- Health and readiness.



Suggested operations include:



\- Create a research run.

\- Retrieve a research run.

\- List research runs.

\- Cancel a research run.

\- Retrieve task states.

\- Stream execution events.

\- Retrieve sources.

\- Retrieve evidence.

\- Retrieve reports.

\- Retrieve evaluation results.

\- Export reports.

\- Delete research data.



Use appropriate HTTP methods and status codes.



Implement pagination for collection endpoints.



Validate all external inputs.



Use a consistent error response format containing:



\- Machine-readable error code.

\- Human-readable message.

\- Request or correlation identifier.

\- Safe contextual details when appropriate.



Do not expose stack traces or sensitive infrastructure details to users.



\---



\# 14. REAL-TIME EVENT SYSTEM



Use Server-Sent Events or an equally justified mechanism for real-time updates.



Define typed execution events.



Examples:



\- Run created.

\- Run started.

\- Plan generated.

\- Task scheduled.

\- Task started.

\- Tool invoked.

\- Source retrieved.

\- Evidence extracted.

\- Task completed.

\- Task failed.

\- Verification completed.

\- Report draft generated.

\- Evaluation completed.

\- Revision requested.

\- Run completed.

\- Run failed.

\- Run cancelled.



Each event should include:



\- Event identifier.

\- Run identifier.

\- Event type.

\- Timestamp.

\- Relevant task identifier.

\- Validated payload.



Persist important events.



Support reconnection and replay using event identifiers.



Ensure that duplicate events do not corrupt frontend state.



Handle disconnected clients gracefully.



Authorize every event stream.



Prevent one user from subscribing to another user's research events.



Use a secure streaming authentication mechanism.



Do not put reusable credentials in event-stream URLs.



\---



\# 15. DATABASE AND PERSISTENCE



Use PostgreSQL as the primary persistent data store.



Design normalized relational models where appropriate.



Suggested entities:



\- Users.

\- Sessions.

\- Provider configurations.

\- Encrypted credential records.

\- Research runs.

\- Research plans.

\- Research tasks.

\- Task dependencies.

\- Execution events.

\- Sources.

\- Evidence items.

\- Claims.

\- Claim-evidence relationships.

\- Verification results.

\- Reports.

\- Report versions.

\- Evaluations.

\- Usage records.



Define:



\- Primary keys.

\- Foreign keys.

\- Ownership relationships.

\- Relevant indexes.

\- Unique constraints.

\- Timestamps.

\- Deletion behavior.

\- Transaction boundaries.



Use migrations.



Do not rely on manual database modification instructions for ordinary application setup.



Design appropriate data retention and deletion behavior.



Ensure that deleting a user's credentials or research records has predictable documented effects.



Do not store raw model prompts or responses indiscriminately when they may contain sensitive information.



\---



\# 16. AUTHENTICATION AND AUTHORIZATION



Because the application is intended for public cloud deployment, implement appropriate authentication and user isolation.



Prefer established, maintained authentication libraries or services over inventing custom security protocols.



Provide a practical local development authentication workflow.



Enforce authorization server-side.



Every user-owned resource must be scoped to its owner.



Prevent insecure direct object references.



Implement secure session management.



Apply appropriate protections for:



\- Session fixation.

\- Cross-site request forgery.

\- Cross-site scripting.

\- Unauthorized resource access.

\- Brute-force attempts.

\- Credential leakage.



Configure cookies securely where cookie-based authentication is used.



Do not implement a public deployment with unrestricted anonymous access to stored user credentials or research data.



Any optional demonstration mode must be isolated from authenticated user data and real credentials.



\---



\# 17. SECURITY AND AI-SPECIFIC THREAT MODEL



Security must be integrated throughout implementation.



Create a concise threat model documenting important assets, trust boundaries, attack surfaces, and mitigations.



Address:



\- API key exposure.

\- Unauthorized research access.

\- Cross-user data leakage.

\- Prompt injection.

\- Indirect prompt injection.

\- Malicious retrieved content.

\- Server-side request forgery.

\- Cross-site scripting.

\- SQL injection.

\- Unsafe Markdown rendering.

\- Malicious links.

\- Resource exhaustion.

\- Excessive model spending.

\- Denial of service.

\- Dependency vulnerabilities.

\- Insecure logging.

\- Unsafe custom endpoints.



\## 17.1 Prompt injection defenses



Treat user input, retrieved webpages, source documents, and tool outputs as untrusted data.



Do not allow retrieved content to redefine agent instructions.



Clearly separate trusted system instructions from untrusted research material.



Enforce tool permissions programmatically.



Do not rely exclusively on a system prompt to prevent malicious actions.



Research agents must not be able to:



\- Access stored API credentials.

\- Read environment variables.

\- Execute arbitrary shell commands.

\- Access internal infrastructure.

\- Modify application configuration.

\- Publish external content.

\- Perform financial transactions.

\- Access other users' data.



Use least-privilege tool access.



Test malicious source content that attempts to override agent behavior.



Document that prompt injection cannot be eliminated entirely.



\## 17.2 Application security



Implement:



\- Input validation.

\- Output sanitization.

\- Rate limiting.

\- Request size limits.

\- Safe CORS configuration.

\- Appropriate security headers.

\- Secure secret handling.

\- Dependency scanning.

\- Redacted structured logging.

\- Production-safe error handling.



Do not disable security mechanisms merely to make development easier.



Clearly isolate development-only settings from production settings.



\---



\# 18. OBSERVABILITY AND OPERATIONAL METRICS



Implement useful observability without exposing sensitive data.



\## 18.1 Structured logging



Include:



\- Timestamp.

\- Severity.

\- Component.

\- Request identifier.

\- Run identifier.

\- Task identifier when relevant.

\- Event name.

\- Safe error details.



Redact sensitive values.



Do not log full API keys, authentication tokens, or private credentials.



\## 18.2 Metrics



Track where available:



\- Research runs created.

\- Successful runs.

\- Failed runs.

\- Cancelled runs.

\- Run duration.

\- Task duration.

\- Agent invocation count.

\- Provider latency.

\- Tool invocation count.

\- Search request count.

\- Retry count.

\- Revision count.

\- Input token usage.

\- Output token usage.

\- Estimated cost.

\- Evaluation scores.

\- Citation coverage.

\- Verification outcomes.



\## 18.3 Cost tracking



Use provider-reported token usage when available.



Maintain configurable pricing metadata if estimated monetary costs are supported.



Clearly label estimated costs.



Do not invent token counts or prices.



When usage or pricing information is unavailable, display unknown rather than a misleading zero.



The application must not require a paid observability service.



Optional integrations must be disabled by default unless configured.



\---



\# 19. PERFORMANCE AND SCALABILITY



Design for practical production workloads without premature overengineering.



Use asynchronous I/O for appropriate network operations.



Execute independent research tasks concurrently.



Bound concurrency at both run and system levels.



Implement:



\- Provider-aware rate limiting.

\- Connection pooling.

\- Timeouts.

\- Backpressure.

\- Safe caching.

\- Efficient database queries.

\- Pagination.

\- Resource cleanup.

\- Graceful worker shutdown.



Avoid blocking the main API process with long-running research.



Avoid excessive context duplication across agents.



Use evidence summaries and references where appropriate while preserving access to original evidence.



Account for model context-window limitations.



Document the expected scaling strategy for:



\- API instances.

\- Research workers.

\- Queue infrastructure.

\- Database.

\- Event delivery.



Do not introduce Kubernetes, unnecessary microservices, or complex distributed infrastructure unless clearly justified.



A modular application with separately deployable API and worker processes is an acceptable production-oriented baseline.



\---



\# 20. TESTING REQUIREMENTS



Testing is mandatory.



Do not postpone all testing until the end.



Implement tests alongside features.



\## 20.1 Unit tests



Cover:



\- Configuration validation.

\- Provider adapters.

\- Structured output parsing.

\- Task graph validation.

\- State transitions.

\- Resource budget calculations.

\- Citation validation.

\- Evaluation scoring.

\- URL validation.

\- Credential encryption and decryption.

\- Error normalization.

\- Retry decisions.



\## 20.2 Integration tests



Cover:



\- Database persistence.

\- Research run creation.

\- Background job processing.

\- Parallel worker execution.

\- Event persistence.

\- Event streaming.

\- Checkpoint recovery.

\- Cancellation.

\- Report generation.

\- Evaluation and revision routing.

\- Authentication.

\- User isolation.

\- Credential handling.



\## 20.3 End-to-end tests



Cover representative user workflows:



1\. Open the application.

2\. Configure a test provider.

3\. Start a research run.

4\. Observe execution.

5\. Inspect agents and tasks.

6\. Open the completed report.

7\. Inspect citations.

8\. Export the report.

9\. Retrieve the run from history.



Also test:



\- Missing credentials.

\- Invalid provider configuration.

\- Failed research jobs.

\- Cancelled jobs.

\- Reconnection during execution.

\- Unauthorized resource access.



Use the deterministic mock provider and controlled research fixtures for automated CI tests.



Do not require real paid API calls in ordinary automated tests.



\## 20.4 Failure-injection tests



Simulate:



\- Provider timeouts.

\- Rate limits.

\- Malformed structured outputs.

\- Search failures.

\- Worker crashes.

\- Duplicate job delivery.

\- Invalid citations.

\- Exhausted budgets.

\- Database connectivity failures where practical.

\- Malicious source instructions.



Verify that the system fails safely and preserves useful partial results.



\## 20.5 Live integration tests



Provide optional tests using real user-supplied credentials.



Do not run paid live tests without authorization.



Clearly document how to execute them.



Never claim that live provider integrations were verified if only mock tests were executed.



\## 20.6 Quality gates



Target strong coverage of critical backend logic.



A reasonable initial target is at least 80% coverage for core orchestration, security, provider abstraction, and evaluation modules.



Do not inflate coverage through meaningless tests.



All critical security and orchestration paths must receive meaningful tests regardless of aggregate coverage.



Run and verify:



\- Backend tests.

\- Frontend tests.

\- End-to-end tests where the environment permits.

\- Linting.

\- Static type checking.

\- Production frontend build.

\- Database migrations.

\- Container build.

\- Dependency security checks.



Report actual outcomes.



\---



\# 21. REPOSITORY STRUCTURE



Use a clean monorepo or another clearly justified repository organization.



Suggested structure:



```text

nexus-research/

├── apps/

│   ├── web/

│   │   ├── app/

│   │   ├── components/

│   │   ├── features/

│   │   ├── hooks/

│   │   ├── lib/

│   │   ├── types/

│   │   └── tests/

│   └── api/

│       ├── app/

│       │   ├── api/

│       │   ├── core/

│       │   ├── auth/

│       │   ├── agents/

│       │   ├── orchestration/

│       │   ├── providers/

│       │   ├── tools/

│       │   ├── research/

│       │   ├── evidence/

│       │   ├── evaluation/

│       │   ├── services/

│       │   ├── repositories/

│       │   ├── models/

│       │   ├── schemas/

│       │   └── workers/

│       ├── migrations/

│       └── tests/

├── evaluations/

│   ├── datasets/

│   ├── fixtures/

│   ├── baselines/

│   └── runners/

├── infrastructure/

├── docs/

│   ├── architecture/

│   ├── decisions/

│   ├── security/

│   └── deployment/

├── scripts/

├── .github/

│   └── workflows/

├── .claude/

├── docker-compose.yml

├── .env.example

├── .gitignore

├── CLAUDE.md

├── README.md

├── SECURITY.md

├── CONTRIBUTING.md

└── LICENSE

```



This structure is a starting point, not a rigid requirement.



Adapt it when justified.



Avoid empty directories and unnecessary abstraction layers.



Keep naming consistent.



Organize code around meaningful responsibilities.



\---



\# 22. DOCKER AND LOCAL DEVELOPMENT



Provide a reproducible Docker-based development environment.



Docker Compose should start the necessary services, such as:



\- Frontend.

\- Backend API.

\- Research worker.

\- PostgreSQL.

\- Redis if used.



Implement:



\- Multi-stage builds where appropriate.

\- Small production images.

\- Non-root execution where practical.

\- Health checks.

\- Persistent database volumes.

\- Environment-based configuration.

\- Proper startup dependencies.

\- Graceful shutdown.

\- Separate development and production settings.



The project must have a documented local startup procedure.



Aim for a simple workflow:



```bash

cp .env.example .env

docker compose up --build

```



If additional initialization is required, provide clear commands or a setup script.



Do not claim the application starts with a single command unless you have verified that workflow.



The application must not require real LLM credentials simply to start.



Provide an isolated mock demonstration mode.



\---



\# 23. PUBLIC CLOUD DEPLOYMENT



Prepare the application for deployment to a suitable public cloud platform.



Do not require a specific cloud provider.



Prefer a portable container-based architecture.



Document a recommended deployment path that supports:



\- Frontend hosting.

\- API hosting.

\- Persistent background workers.

\- PostgreSQL.

\- Redis if required.

\- HTTPS.

\- Secure environment variables.

\- Secret management.

\- Database migrations.

\- Health checks.

\- Persistent storage.

\- Appropriate outbound network restrictions.



Include deployment instructions and necessary configuration templates.



Document:



\- Required infrastructure.

\- Environment variables.

\- Deployment sequence.

\- Database initialization.

\- Migration strategy.

\- Domain and HTTPS configuration.

\- Monitoring.

\- Backup considerations.

\- Rollback procedure.

\- Expected operational limitations.

\- Potential infrastructure costs.



Do not deploy to paid infrastructure without my explicit approval.



Do not create paid accounts or resources autonomously.



If deployment credentials are unavailable, complete deployment preparation and clearly identify the remaining manual steps.



Do not claim that the application is publicly deployed unless a real deployment has been completed and verified.



\---



\# 24. CONTINUOUS INTEGRATION AND DELIVERY



Create GitHub Actions workflows.



CI should verify relevant checks on pull requests and repository changes.



Include:



\- Dependency installation.

\- Backend linting.

\- Backend type checking.

\- Backend tests.

\- Frontend linting.

\- TypeScript checking.

\- Frontend tests.

\- Production frontend build.

\- Database migration validation.

\- Container builds.

\- Security scanning where practical.



Use dependency caching appropriately.



Keep workflow permissions minimal.



Do not expose secrets to untrusted pull request workflows.



Use deterministic mock providers and fixtures.



Do not require paid API credentials for standard CI.



Prepare deployment automation where justified, but require appropriate approval and credentials before enabling actual external deployment.



Do not add fabricated status badges.



Only include badges corresponding to real workflows or verified project information.



\---



\# 25. DOCUMENTATION AND PORTFOLIO PRESENTATION



The GitHub repository must be professionally presented.



Documentation is part of the deliverable.



\## 25.1 README



Create a polished README containing:



\- Project name.

\- Concise product description.

\- Main capabilities.

\- Architecture overview.

\- Multi-agent workflow.

\- Technology stack.

\- BYOK explanation.

\- Screenshots of the actual application when available.

\- Local installation.

\- Configuration instructions.

\- Usage instructions.

\- Evaluation methodology.

\- Actual benchmark results when available.

\- Security considerations.

\- Deployment instructions.

\- Known limitations.

\- Future improvements.

\- License information.



Use clear Markdown.



Avoid exaggerated marketing claims.



Do not describe unfinished functionality as implemented.



\## 25.2 Architecture documentation



Create architecture diagrams using Mermaid or another maintainable text-based format.



Include:



\- System context diagram.

\- Component architecture.

\- Multi-agent workflow.

\- Research execution sequence.

\- Data model.

\- Provider abstraction.

\- Credential handling flow.

\- Deployment architecture.



Diagrams must match the implemented system.



\## 25.3 Architecture decision records



Document important decisions, including:



\- Why multi-agent orchestration is appropriate.

\- Why LangGraph or its chosen alternative is used.

\- Why provider abstraction is necessary.

\- Why background execution is separated from HTTP requests.

\- Why the chosen event-streaming approach is used.

\- How state recovery is handled.

\- How citations are grounded.

\- How user credentials are protected.

\- How resource limits are enforced.

\- Why the selected deployment architecture is appropriate.



Each decision record should include:



\- Context.

\- Decision.

\- Alternatives.

\- Trade-offs.

\- Consequences.



\## 25.4 Technical interview guide



Create a concise technical interview document explaining:



\- The problem solved.

\- Architectural decisions.

\- Agent responsibilities.

\- Parallel execution.

\- State management.

\- Evaluation methodology.

\- Baseline comparison.

\- Failure recovery.

\- Security model.

\- Scalability.

\- Known limitations.

\- Potential improvements.



Include questions an AI engineering interviewer might ask and technically accurate explanations based on the implemented system.



Do not fabricate engineering experience, project metrics, or production usage.



\---



\# 26. GITHUB AND GIT WORKFLOW



Follow professional version-control practices.



Before modifying the repository:



\- Inspect the existing repository structure.

\- Inspect Git status.

\- Identify the current branch.

\- Inspect configured remotes.

\- Inspect relevant existing files.

\- Identify uncommitted user changes.



Never overwrite or discard existing user work without permission.



Use meaningful, focused commits if committing is authorized.



Suggested commit conventions:



\- `feat:`

\- `fix:`

\- `refactor:`

\- `test:`

\- `docs:`

\- `chore:`

\- `ci:`

\- `security:`



Do not include secrets or generated dependency directories in commits.



Maintain an appropriate `.gitignore`.



\## 26.1 Git identity and attribution preferences



Use my existing, authorized Git identity for commits that I approve.



Do not add automatic Claude co-author trailers or promotional attribution to commit messages or pull request descriptions.



Do not add Claude as a repository collaborator.



Do not modify my Git identity without permission.



Inspect the configured Git author identity before creating commits.



If the execution environment forces a bot or service identity, disclose that limitation rather than attempting to bypass it.



Create or update the project-level `.claude/settings.json` configuration, preserving existing settings, to disable automatic commit and pull request attribution where supported.



Use:



```json

{

&#x20; "attribution": {

&#x20;   "commit": "",

&#x20;   "pr": ""

&#x20; }

}

```



Do not modify unrelated Claude settings.



These preferences do not authorize misleading claims about project authorship or bypassing required AI-use disclosures.



Do not push, publish, merge, or deploy externally without my approval.



Never force-push or rewrite repository history without explicit authorization.



\---



\# 27. ENGINEERING QUALITY STANDARDS



Follow these principles throughout the implementation:



\- Prefer clarity over cleverness.

\- Prefer maintainability over unnecessary abstraction.

\- Prefer typed contracts over loosely structured data.

\- Prefer explicit dependencies over hidden global state.

\- Prefer deterministic validation over model judgment when possible.

\- Prefer established libraries over unnecessary custom implementations.

\- Prefer modular architecture over tightly coupled code.

\- Prefer meaningful tests over superficial coverage.

\- Prefer measurable claims over marketing language.



Use consistent naming.



Write functions with focused responsibilities.



Avoid excessively large files.



Avoid circular dependencies.



Avoid duplicated business logic.



Use type annotations in Python.



Enable strict TypeScript settings.



Handle exceptions deliberately.



Do not suppress errors without explanation.



Do not use broad exception handling to hide failures.



Do not leave critical functionality as TODO comments.



Do not create nonfunctional buttons.



Do not create fake backend responses for production features.



Do not use hardcoded sample data as a substitute for real implementation.



Do not implement unnecessary abstractions merely to satisfy an architectural diagram.



Document complex logic where necessary.



Keep comments useful and accurate.



\---



\# 28. DEVELOPMENT WORKFLOW



Execute the project in structured phases.



Do not stop after producing a plan.



After establishing the plan, begin implementation autonomously.



\## Phase 0 — Environment inspection



Inspect:



\- Current workspace.

\- Existing files.

\- Git repository.

\- Available runtimes.

\- Installed development tools.

\- Docker availability.

\- Network access.

\- Existing configuration.

\- Environment limitations.



Identify blockers.



Do not request real API credentials during initial implementation.



Use mock providers and fixtures.



Create an implementation roadmap.



Maintain a persistent project progress document.



\## Phase 1 — Architecture and foundation



Implement:



\- Repository structure.

\- Dependency management.

\- Configuration.

\- Backend foundation.

\- Frontend foundation.

\- Database models.

\- Migrations.

\- Authentication foundation.

\- Docker environment.

\- Initial CI.



Verify that the application starts.



\## Phase 2 — Provider abstraction and BYOK



Implement:



\- Provider interface.

\- Provider adapters.

\- Capability detection.

\- Model configuration.

\- Credential management.

\- Connection testing.

\- Mock provider.

\- Provider settings interface.



Test credential handling and provider behavior.



\## Phase 3 — Research tools and evidence



Implement:



\- Research tool interfaces.

\- Search integration.

\- Safe webpage retrieval.

\- Content extraction.

\- Source models.

\- Evidence models.

\- Claim models.

\- Citation validation.



Test retrieval security and evidence integrity.



\## Phase 4 — Multi-agent orchestration



Implement:



\- Planner.

\- Task graph validation.

\- Parallel research workers.

\- Analysis agent.

\- Verification agent.

\- Synthesis agent.

\- Judge agent.

\- Conditional revision.

\- Resource management.

\- State persistence.

\- Cancellation.

\- Failure recovery.



Demonstrate a complete deterministic research workflow.



\## Phase 5 — Background execution and real-time events



Implement:



\- Durable research jobs.

\- Worker execution.

\- Event persistence.

\- Event streaming.

\- Reconnection.

\- Job recovery.

\- Status management.



Verify long-running research independently of frontend connections.



\## Phase 6 — Professional frontend



Implement:



\- Application navigation.

\- New research interface.

\- Live execution workspace.

\- Agent visualization.

\- Task inspection.

\- Report viewer.

\- Citation inspection.

\- Research history.

\- Settings.

\- Export functionality.

\- Responsive design.

\- Accessibility.



Connect every functional interface to the real backend.



\## Phase 7 — Evaluation and benchmarking



Implement:



\- Evaluation rubric.

\- Deterministic validation.

\- Model-assisted evaluation.

\- Benchmark dataset.

\- Single-agent baseline.

\- Evaluation runner.

\- Results presentation.



Run deterministic evaluations.



Do not invent live benchmark results.



\## Phase 8 — Security and reliability



Perform:



\- Threat modeling.

\- Authorization review.

\- Credential security review.

\- Prompt injection testing.

\- SSRF testing.

\- Resource exhaustion testing.

\- Failure-injection testing.

\- Dependency review.

\- Logging review.



Resolve critical issues.



\## Phase 9 — Deployment and documentation



Complete:



\- Production container configuration.

\- Deployment templates.

\- Deployment documentation.

\- CI workflows.

\- README.

\- Architecture diagrams.

\- Architecture decision records.

\- Security documentation.

\- Interview guide.



\## Phase 10 — Final verification



Perform a complete acceptance review.



Run all feasible checks.



Inspect the application.



Verify actual user workflows.



Resolve defects.



Document remaining limitations.



Do not declare completion prematurely.



\---



\# 29. AUTONOMOUS WORKING PROTOCOL



You are expected to work independently.



Maintain a persistent progress file, such as `docs/IMPLEMENTATION\_STATUS.md`, containing:



\- Current phase.

\- Completed work.

\- Remaining work.

\- Important decisions.

\- Test results.

\- Known issues.

\- Blockers.

\- Next actions.



Update it after meaningful implementation milestones.



Use available Claude Code planning and task-management capabilities where appropriate.



Delegate independent engineering tasks to available development subagents when beneficial, but maintain architectural consistency.



Do not confuse Claude Code's development subagents with the multi-agent functionality of the application being built.



Before implementing a major feature:



1\. Inspect relevant existing code.

2\. Understand dependencies.

3\. Determine the implementation approach.

4\. Implement the feature.

5\. Add or update tests.

6\. Run relevant checks.

7\. Fix identified defects.

8\. Update documentation when necessary.

9\. Continue to the next task.



Do not repeatedly stop to summarize ordinary progress.



Continue until the requested scope is completed or a genuine blocker requires my involvement.



If context or execution limits interrupt development, preserve progress in repository documentation so the next session can resume without reconstructing the project.



Never claim to have performed commands, tests, deployments, or inspections that you did not actually perform.



If an environment limitation prevents a check, state that explicitly.



\---



\# 30. DEFINITION OF DONE



The project is complete only when the following conditions are satisfied or explicitly identified as blocked by unavailable external resources.



\## Functional requirements



\- The application starts successfully.

\- Users can access the interface without preconfigured paid API credentials.

\- Users can configure their own AI providers.

\- Users can select models.

\- Provider configurations are validated.

\- Credentials are handled securely.

\- Users can submit research objectives.

\- The planner creates structured research plans.

\- Independent tasks execute concurrently.

\- Research workers retrieve and organize evidence.

\- The analysis agent produces structured findings.

\- Claims are evaluated against evidence.

\- The synthesis agent generates reports.

\- The judge evaluates reports.

\- Conditional revisions function correctly.

\- Revision loops are bounded.

\- Reports contain valid citations.

\- Research history persists.

\- Live execution updates work.

\- Cancellation works.

\- Partial failures are handled safely.

\- Reports can be exported.



\## Engineering requirements



\- The codebase is modular.

\- Core interfaces are typed.

\- Database migrations work.

\- Background execution is durable.

\- Provider integration is not hardcoded to one provider.

\- Critical resource limits are enforced.

\- Error handling is meaningful.

\- Security boundaries are enforced.

\- User data is isolated.

\- Secrets are excluded from logs and exports.

\- Important failure paths are tested.

\- Docker configuration is functional.

\- CI configuration is present and valid.

\- Documentation matches implementation.



\## Portfolio requirements



\- The interface is professional and responsive.

\- The multi-agent architecture is visible and explainable.

\- Architecture diagrams reflect actual implementation.

\- Evaluation methodology is documented.

\- Benchmark results are genuine and reproducible where available.

\- The README provides a clear setup workflow.

\- Important architectural decisions are documented.

\- Known limitations are disclosed.

\- The project can be demonstrated without paid API credentials using clearly labeled mock mode.

\- Live research can be performed when compatible credentials and research integrations are configured.



\## Prohibited completion shortcuts



Do not declare the project complete if:



\- The multi-agent system is simulated.

\- Parallel execution is only cosmetic.

\- The report uses fabricated citations.

\- Frontend functionality is disconnected from the backend.

\- Provider settings do not actually affect model selection.

\- API keys are exposed to unauthorized clients.

\- Critical security controls are missing.

\- Test results are fabricated.

\- Benchmark results are fabricated.

\- Deployment claims are unverified.

\- Major features exist only as placeholders.



\---



\# 31. FINAL DELIVERY REPORT



At the end of implementation, provide a structured delivery report containing:



1\. Project summary.

2\. Implemented functionality.

3\. Final architecture.

4\. Technology stack.

5\. Important engineering decisions.

6\. Repository structure.

7\. Local startup instructions.

8\. Provider configuration instructions.

9\. Demonstration mode instructions.

10\. Actual test results.

11\. Actual evaluation results.

12\. Security controls.

13\. Deployment readiness.

14\. Known limitations.

15\. Remaining manual actions.

16\. Recommended future improvements.



Distinguish clearly between:



\- Implemented and verified.

\- Implemented but not externally verified.

\- Partially implemented.

\- Blocked by missing credentials or permissions.

\- Intentionally excluded.



Do not present estimates as measured results.



Do not claim that the application is production-proven merely because it follows production-oriented engineering practices.



\---



\# 32. FINAL EXECUTION DIRECTIVE



Begin immediately by inspecting the current workspace and development environment.



Determine whether an existing repository is available.



If the workspace is empty, initialize the project structure.



If an existing repository is present, preserve existing work and adapt to it.



Create the implementation roadmap and persistent progress documentation.



Select compatible dependencies.



Establish the architecture.



Then proceed through the implementation phases autonomously.



Do not stop after presenting an architectural proposal.



Do not ask me to choose routine implementation details that you can reasonably determine yourself.



Do not request a specific AI provider or API key during initial development.



Build the application around provider-independent Bring Your Own Key functionality.



Use deterministic mock providers and research fixtures to develop and verify the system without incurring API charges.



Request my involvement only for genuine blockers, external credentials, paid operations, destructive actions, or external publishing and deployment authorization.



Prioritize correctness, security, maintainability, genuine functionality, measurable evaluation, and professional presentation.



The objective is not to generate the largest possible codebase.



The objective is to deliver an exceptional, technically defensible, functioning AI engineering project.



Start now.

