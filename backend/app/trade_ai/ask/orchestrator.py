"""ASK 6-role orchestrator executing Auto and 7 tool modes with strict provenance and budgets."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx

from app.security.ask_guards import AskBudgetExceededError, AskBudgetPolicy, AskBudgetTracker

from ..matching import MatchingEngine
from ..schemas import MatchCandidate, MatchRequest
from ..taxonomy import NonAgriculturalGoodsError
from .ollama_client import DeterministicASKPlanner, OllamaChatClient
from .providers import (
    DatasetRunner,
    FetchProvider,
    MonitorEvaluator,
    RegistryProvider,
    SearchProvider,
)
from .schemas import (
    ASKEvent,
    ASKMode,
    ASKRunRequest,
    ASKRunResult,
    ASKRuntimeRole,
    BuyerActivityStatus,
    CompanyVerificationState,
    ContactObservation,
    DiscoveredCompanyProfile,
    FetchRequest,
    FieldEvidence,
    LeadScoreBreakdown,
    NullFieldReason,
    SearchRequest,
)

EMAIL_EXTRACT_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_EXTRACT_RE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?){2,4}\d{3,5}")


def _extract_contacts_from_text(text: str, source_url: str) -> list[ContactObservation]:
    """Extract only actually published contact strings from fetched text; never guess emails."""
    contacts: list[ContactObservation] = []
    seen: set[str] = set()
    for match in EMAIL_EXTRACT_RE.findall(text or ""):
        email = match.strip().lower()
        if email.endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")) or email in seen:
            continue
        seen.add(email)
        label = "sales" if "sales" in email or "export" in email else ("purchase" if "buy" in email or "procure" in email else "general")
        contacts.append(
            ContactObservation(
                contact_type="email",
                normalized_value=email,
                label=label,
                syntax_valid=True,
                mx_checked=None,
                is_published_official=True,
                source_url=source_url,
            )
        )
        if len(contacts) >= 5:
            break

    for match in PHONE_EXTRACT_RE.findall(text or ""):
        digits = re.sub(r"[^\d+]", "", match)
        if len(re.sub(r"\D", "", digits)) < 8 or digits in seen:
            continue
        seen.add(digits)
        contacts.append(
            ContactObservation(
                contact_type="phone",
                normalized_value=digits,
                label="general",
                syntax_valid=True,
                mx_checked=None,
                is_published_official=True,
                source_url=source_url,
                notes="Listed on public page; not independently confirmed.",
            )
        )
        if len(contacts) >= 8:
            break
    return contacts


def compute_lead_score(profile: DiscoveredCompanyProfile) -> LeadScoreBreakdown:
    """Transparent 5-component lead scoring separating identity, relevance, contacts, activity, freshness."""
    has_reg_verified = any(r.status == "verified" for r in profile.registry_checks)
    has_reg_id = any([profile.iec, profile.gstin, profile.apeda_rcmc, profile.fssai_license, profile.cin_llpin, profile.international_registry_id])
    identity_score = 0.9 if has_reg_verified else (0.6 if has_reg_id else 0.35)

    product_score = 0.9 if profile.hs_codes else (0.7 if profile.categories else 0.4)
    has_email = any(c.contact_type == "email" for c in profile.contacts)
    has_phone = any(c.contact_type == "phone" for c in profile.contacts)
    contact_score = 0.9 if (has_email and has_phone) else (0.7 if (has_email or has_phone) else 0.2)

    if profile.buyer_activity_status == BuyerActivityStatus.ACTIVE:
        activity_score = 0.95
    elif profile.buyer_activity_status == BuyerActivityStatus.POTENTIAL:
        activity_score = 0.55
    else:
        activity_score = 0.3

    freshness_score = 0.85 if profile.evidences else 0.4
    overall = round(
        0.25 * identity_score
        + 0.25 * product_score
        + 0.20 * contact_score
        + 0.15 * activity_score
        + 0.15 * freshness_score,
        4,
    )
    explanation = (
        f"identity={identity_score:.2f}, product={product_score:.2f}, "
        f"contacts={contact_score:.2f}, activity={activity_score:.2f} ({profile.buyer_activity_status.value}), "
        f"freshness={freshness_score:.2f}"
    )
    return LeadScoreBreakdown(
        identity_score=identity_score,
        product_relevance_score=product_score,
        contact_availability_score=contact_score,
        activity_score=activity_score,
        freshness_score=freshness_score,
        overall_score=overall,
        explanation=explanation,
    )


class ASKOrchestrator:
    """Coordinates the 6 runtime ASK research roles across Auto and 7 tool modes."""

    def __init__(
        self,
        *,
        ollama_client: OllamaChatClient | None = None,
        search_provider: SearchProvider | None = None,
        fetch_provider: FetchProvider | None = None,
        registry_provider: RegistryProvider | None = None,
        monitor_evaluator: MonitorEvaluator | None = None,
        matching_engine: MatchingEngine | None = None,
        marketplace_candidate_provider: Callable[[], list[MatchCandidate]] | None = None,
    ) -> None:
        self.ollama = ollama_client or OllamaChatClient()
        self.search_provider = search_provider or SearchProvider()
        self.fetch_provider = fetch_provider or FetchProvider()
        self.registry_provider = registry_provider or RegistryProvider()
        self.monitor_evaluator = monitor_evaluator or MonitorEvaluator(self.fetch_provider)
        self.matching_engine = matching_engine or MatchingEngine()
        self.marketplace_candidate_provider = marketplace_candidate_provider or list

    def run(
        self,
        request: ASKRunRequest,
        *,
        event_sink: Callable[[ASKEvent], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ASKRunResult:
        events: list[ASKEvent] = []
        seq = 0

        def emit(
            event_type: str,
            role: ASKRuntimeRole | None,
            payload: dict[str, Any],
        ) -> None:
            nonlocal seq
            seq += 1
            ev = ASKEvent(seq=seq, event_type=event_type, role=role, payload=payload)
            events.append(ev)
            if event_sink is not None:
                event_sink(ev)

        policy = AskBudgetPolicy.for_depth(request.depth.value)
        tracker = AskBudgetTracker(
            AskBudgetPolicy(
                max_steps=policy.max_steps,
                max_urls=min(policy.max_urls, request.budget.max_fetch_urls),
                max_records=min(policy.max_records, request.budget.max_records),
                max_llm_tokens=min(policy.max_llm_tokens, request.budget.max_llm_tokens),
                max_browser_minutes=policy.max_browser_minutes,
            )
        )

        # Role 1: Orchestrator / Planner
        try:
            plan = DeterministicASKPlanner.parse_goal(
                request.goal,
                requested_mode=request.mode,
                depth=request.depth,
                explicit_country=request.country,
                explicit_origin=request.origin_country,
                explicit_commodity=request.commodity,
                explicit_hs_code=request.hs_code,
                urls=request.urls,
                has_schema=bool(request.output_schema),
            )
        except NonAgriculturalGoodsError as exc:
            emit("failed", ASKRuntimeRole.ORCHESTRATOR, {"error": str(exc)})
            return ASKRunResult(
                goal=request.goal,
                mode_requested=request.mode,
                mode_executed=request.mode,
                status="failed",
                answer_markdown=f"Request rejected by agriculture-only scope policy: {exc}",
                limitations=[str(exc)],
                usage_summary=tracker.summary(),
                events=events,
            )

        selected_mode: ASKMode = plan["selected_mode"]
        plan_steps = [
            f"1. Parsed goal ({plan['language']}): role={plan['role_target']}, commodity={plan['commodity'] or 'general agri'}, HS={plan['hs_code'] or 'unassigned'}, target_country={plan['target_country'] or 'global'}",
            f"2. Selected mode '{selected_mode.value}' with tools: {', '.join(plan['tools_planned'])}",
            "3. Collect evidence-backed records only (zero synthetic leads; strict SSRF & privacy rules)",
        ]
        emit("plan", ASKRuntimeRole.ORCHESTRATOR, {"plan": plan_steps, "parsed": {k: (v.value if isinstance(v, ASKMode) else v) for k, v in plan.items()}})

        provider_used = "deterministic"
        degraded = False
        limitations: list[str] = []
        search_results = []
        fetch_results = []
        discovered: list[DiscoveredCompanyProfile] = []
        all_evidences: list[FieldEvidence] = []

        # Optional local Ollama tool-planning check on deep/agent runs (never mandatory;
        # quick/standard auto runs use instant deterministic planning and reserve Ollama
        # for final evidence-grounded answer synthesis to stay fast on CPU hosts).
        # Do not run a local LLM on the default Auto/quick path just because Ollama
        # happens to be installed. CPU inference can exceed the synchronous API
        # budget; an explicit model selection or deep/agent run opts in to it.
        wants_local_model = (
            # A selected model is explicit even when it matches the configured
            # default. The UI sends the default model when the user chooses it,
            # and comparing it away silently disabled the local synthesis path.
            bool(request.ollama_model)
            or request.mode == ASKMode.AGENT
            or request.depth.value == "deep"
        )
        resolved_model = self.ollama.resolve_model(request.ollama_model) if wants_local_model else None
        if (
            resolved_model
            and request.policy_mode in ("local_only", "auto_local_first")
            and (request.mode == ASKMode.AGENT or request.depth.value == "deep")
        ):
            try:
                tracker.charge_step(1)
                llm_res = self.ollama.chat_with_tools(
                    messages=[
                        {"role": "system", "content": "You are ASK by Aman Shandilya, an agriculture-only B2B trade intelligence assistant. Choose relevant tools only."},
                        {"role": "user", "content": request.goal},
                    ],
                    tools=[
                        {
                            "type": "function",
                            "function": {
                                "name": "ask_search",
                                "description": "Search official agricultural trade portals and public directories.",
                                "parameters": {
                                    "type": "object",
                                    "properties": {"query": {"type": "string"}, "country": {"type": "string"}},
                                    "required": ["query"],
                                },
                            },
                        }
                    ],
                    model=resolved_model,
                    max_tokens=160,
                )
                provider_used = f"ollama:{llm_res['model']}"
                tokens = int(llm_res.get("eval_count", 0)) + int(llm_res.get("prompt_eval_count", 0))
                if tokens > 0:
                    tracker.charge_tokens(tokens)
            except (AskBudgetExceededError, httpx.HTTPError, TimeoutError, RuntimeError, ValueError, OSError) as exc:
                degraded = True
                limitations.append(f"Local Ollama tool-call unavailable ({type(exc).__name__}); deterministic planner executed.")
        elif resolved_model and request.policy_mode in ("local_only", "auto_local_first"):
            provider_used = f"ollama:{resolved_model}"
        else:
            degraded = True
            limitations.append("Running in zero-key deterministic mode (no external API keys required).")

        def _is_cancelled() -> bool:
            return bool(cancel_check and cancel_check())

        status = "completed"
        try:
            if _is_cancelled():
                raise InterruptedError("Cancelled by user")

            # Role 2 & 3: Search / Marketplace Buyer & Supplier Intelligence
            if selected_mode in (ASKMode.SEARCH, ASKMode.RESEARCH, ASKMode.AGENT, ASKMode.DATASETS):
                tracker.charge_step(1)
                emit("tool_start", ASKRuntimeRole.BUYER_INTELLIGENCE, {"tool": "ask_search", "query": request.goal})
                s_resp = self.search_provider.search(
                    SearchRequest(
                        query=f"{plan['commodity'] or request.goal} {plan['hs_code'] or ''}".strip(),
                        allowed_domains=request.include_sites,
                        blocked_domains=request.exclude_sites,
                        country=plan["target_country"] or request.country,
                        limit=min(15, request.budget.max_records),
                    )
                )
                search_results = s_resp.results
                if s_resp.upstream_errors:
                    limitations.extend(s_resp.upstream_errors)
                emit(
                    "tool_result",
                    ASKRuntimeRole.BUYER_INTELLIGENCE,
                    {"tool": "ask_search", "provider": s_resp.provider_used, "count": len(search_results)},
                )

            if _is_cancelled():
                raise InterruptedError("Cancelled by user")

            # Gather verified/registered marketplace entities (never fabricated)
            candidates = self.marketplace_candidate_provider()
            if candidates and selected_mode in (ASKMode.RESEARCH, ASKMode.AGENT, ASKMode.DATASETS):
                role_filter = plan["role_target"]
                filtered = [
                    c for c in candidates if role_filter == "both" or c.role == role_filter
                ]
                if filtered:
                    match_req = MatchRequest(
                        query_text=plan["commodity"] or request.commodity,
                        category=plan["category_slug"] or request.category_slug,
                        hs_code=plan["hs_code"] or request.hs_code,
                        origin_country=plan["origin_country"] or request.origin_country,
                        destination_country=plan["target_country"] or request.country,
                        limit=min(request.budget.max_records, 25),
                    )
                    try:
                        matched = self.matching_engine.match(match_req, filtered)
                        for m in matched:
                            tracker.charge_records(1)
                            ev = FieldEvidence(
                                field_name="legal_name",
                                field_value=m.company_name,
                                source_url="agroverse://marketplace/companies",
                                source_type="marketplace_registry",
                                provider_name="agroverse_db",
                                verification_status="verified" if "verified" in m.verification_tier.value else "evidence_supported",
                                confidence_reason="; ".join(m.reasons[:3]),
                            )
                            comp = DiscoveredCompanyProfile(
                                legal_name=m.company_name,
                                country_code=m.origin_country,
                                company_type=role_filter if role_filter != "both" else "supplier",
                                buyer_activity_status=BuyerActivityStatus.POTENTIAL,
                                categories=[m.category],
                                hs_codes=[m.hs_code],
                                origin_countries=[m.origin_country],
                                moq_summary=f"{m.moq} {m.unit}",
                                verification_state=(
                                    CompanyVerificationState.REGISTRY_VERIFIED
                                    if "verified" in m.verification_tier.value
                                    else CompanyVerificationState.EVIDENCE_SUPPORTED
                                ),
                                evidences=[ev],
                                null_reasons={
                                    "primary_email": NullFieldReason.RESTRICTED_MANUAL,
                                    "documented_rfq": NullFieldReason.NOT_FOUND,
                                },
                            )
                            discovered.append(comp)
                            all_evidences.append(ev)
                    except NonAgriculturalGoodsError as exc:
                        limitations.append(str(exc))

            # Role 4: Browser / Extraction (Fetch permitted URLs)
            if request.urls and selected_mode in (ASKMode.FETCH, ASKMode.RESEARCH, ASKMode.AGENT, ASKMode.DATASETS):
                if _is_cancelled():
                    raise InterruptedError("Cancelled by user")
                urls_to_fetch = request.urls[: request.budget.max_fetch_urls]
                tracker.charge_step(1)
                tracker.charge_urls(len(urls_to_fetch))
                emit("tool_start", ASKRuntimeRole.BROWSER_EXTRACTION, {"tool": "ask_fetch", "urls": urls_to_fetch})
                f_resp = self.fetch_provider.fetch_batch(
                    FetchRequest(urls=urls_to_fetch, format="markdown", extract_links=True, extract_metadata=True)
                )
                fetch_results = f_resp.results
                for fr in fetch_results:
                    if not fr.ok:
                        limitations.append(f"Fetch failed for {fr.url}: {fr.error}")
                        continue
                    contacts = _extract_contacts_from_text(fr.content, fr.final_url or fr.url)
                    title = str(fr.metadata.get("title") or fr.final_url or fr.url)[:160]
                    ev = FieldEvidence(
                        field_name="website",
                        field_value=fr.final_url or fr.url,
                        source_url=fr.final_url or fr.url,
                        source_type="public_web",
                        provider_name="ask_fetch",
                        excerpt=fr.content[:280],
                        confidence_reason="Fetched directly from public URL with SSRF & injection guards.",
                    )
                    all_evidences.append(ev)
                    if contacts or title:
                        tracker.charge_records(1)
                        comp = DiscoveredCompanyProfile(
                            legal_name=title,
                            website=fr.final_url or fr.url,
                            country_code=plan["target_country"],
                            company_type="buyer" if plan["role_target"] == "buyer" else "supplier",
                            buyer_activity_status=BuyerActivityStatus.UNKNOWN,
                            hs_codes=[plan["hs_code"]] if plan["hs_code"] else [],
                            categories=[plan["category_slug"]] if plan["category_slug"] else [],
                            contacts=contacts,
                            evidences=[ev],
                            verification_state=CompanyVerificationState.EVIDENCE_SUPPORTED,
                            null_reasons={
                                **({} if contacts else {"primary_email": NullFieldReason.NOT_FOUND}),
                                "documented_rfq": NullFieldReason.NOT_FOUND,
                            },
                        )
                        discovered.append(comp)
                emit("tool_result", ASKRuntimeRole.BROWSER_EXTRACTION, {"tool": "ask_fetch", "fetched": len(fetch_results)})

            # Role 5: Verification (Registry check & lead scoring)
            if discovered:
                tracker.charge_step(1)
                emit("tool_start", ASKRuntimeRole.VERIFICATION, {"tool": "registry_check", "count": len(discovered)})
                for comp in discovered:
                    cc = (comp.country_code or plan["target_country"] or "IN").upper()
                    reg_type = "IEC" if cc == "IN" else ("UK_COMPANIES_HOUSE" if cc == "GB" else ("EU_VIES" if cc in ("NL", "DE", "FR") else "OTHER"))
                    reg_res = self.registry_provider.check_registry(
                        registry_type=reg_type,
                        country_code=cc,
                        company_name=comp.legal_name,
                    )
                    comp.registry_checks.append(reg_res)
                    if reg_res.status == "restricted_manual":
                        comp.null_reasons["registry_id"] = NullFieldReason.RESTRICTED_MANUAL
                    comp.lead_score = compute_lead_score(comp)
                emit("evidence", ASKRuntimeRole.VERIFICATION, {"verified_companies": len(discovered)})

            if plan["only_verified"]:
                discovered = [
                    c for c in discovered if c.verification_state in (CompanyVerificationState.REGISTRY_VERIFIED, CompanyVerificationState.EVIDENCE_SUPPORTED)
                ]

            # Role 6: Dataset build & optional outreach draft preview (NEVER auto-sent)
            dataset_res = None
            if selected_mode == ASKMode.DATASETS or request.output_schema:
                dataset_res = DatasetRunner.build_dataset(
                    dataset_name=f"ASK Dataset: {plan['commodity'] or 'Agriculture'}",
                    schema_fields=request.output_schema,
                    companies=discovered,
                    max_rows=request.budget.max_records,
                )

            outreach_preview = None
            if plan["wants_email_draft"] and discovered:
                top = discovered[0]
                outreach_preview = {
                    "recipient_company": top.legal_name,
                    "hs_code": (top.hs_codes[0] if top.hs_codes else plan["hs_code"]) or "100630",
                    "status": "draft_preview_only",
                    "manual_approval_required": True,
                    "subject": f"AGROVERSE AI Inquiry: {plan['commodity'] or 'Agricultural Produce'}",
                    "note": "Create via /api/v1/trade-ai/outreach-drafts and approve explicitly before any external send.",
                }

            answer_lines = [
                f"### ASK Research Summary ({selected_mode.value})",
                f"- **Commodity / HS:** {plan['commodity'] or 'Agricultural Trade'} (`HS {plan['hs_code'] or 'N/A'}`)",
                f"- **Runtime Engine:** `{provider_used}`",
                f"- **Sources Queried:** {len(search_results)} search items, {len(fetch_results)} fetched URLs",
                f"- **Evidence-Backed Companies Found:** {len(discovered)} (missing fields kept null with reasons; zero synthetic records)",
            ]
            if limitations:
                answer_lines.append(f"- **Coverage & Limitations:** {'; '.join(limitations)}")

            synthesized_prose = ""
            if (
                resolved_model
                and request.policy_mode in ("local_only", "auto_local_first")
                and status == "completed"
                and selected_mode in (ASKMode.AUTO, ASKMode.AGENT, ASKMode.RESEARCH, ASKMode.DATASETS)
            ):
                try:
                    evidence_bullets: list[str] = [
                        f"Commodity={plan['commodity'] or 'Agriculture'}, HS={plan['hs_code'] or 'N/A'}, TargetCountry={plan['target_country'] or 'Global'}",
                        "Search Sources:",
                    ]
                    for sr in search_results[:4]:
                        evidence_bullets.append(f"- {sr.title} ({sr.url}): {sr.snippet[:140]}")
                    if fetch_results:
                        evidence_bullets.append("Fetched Excerpts:")
                        for fr in fetch_results[:2]:
                            evidence_bullets.append(f"- {fr.url}: {(fr.content_markdown or '')[:450]}")
                    if discovered:
                        evidence_bullets.append("Discovered Companies:")
                        for comp in discovered[:4]:
                            evidence_bullets.append(
                                f"- {comp.legal_name} ({comp.country_code}, {comp.role}, status={comp.verification_state.value}, hs={','.join(comp.hs_codes)})"
                            )
                    tracker.charge_step(1)
                    synthesized_prose, synth_model, synth_tokens = self.ollama.synthesize_answer(
                        goal=request.goal,
                        evidence_context="\n".join(evidence_bullets),
                        model=resolved_model,
                        max_tokens=180,
                    )
                    provider_used = f"ollama:{synth_model}"
                    if synth_tokens > 0:
                        tracker.charge_tokens(synth_tokens)
                except (AskBudgetExceededError, httpx.HTTPError, TimeoutError, RuntimeError, ValueError, OSError) as exc:
                    limitations.append(f"Ollama answer synthesis skipped ({type(exc).__name__}); showing structured summary.")

            full_answer_markdown = (
                f"{synthesized_prose}\n\n---\n" + "\n".join(answer_lines)
                if synthesized_prose
                else "\n".join(answer_lines)
            )

            emit("completed", ASKRuntimeRole.MATCHING_REPORTING_OUTREACH, {"companies": len(discovered), "status": status})
            return ASKRunResult(
                goal=request.goal,
                mode_requested=request.mode,
                mode_executed=selected_mode,
                language_detected=plan["language"],
                status=status,
                provider_used=provider_used,
                degraded=degraded,
                plan_steps=plan_steps,
                answer_markdown=full_answer_markdown,
                search_results=search_results,
                fetch_results=fetch_results,
                discovered_companies=discovered,
                evidences=all_evidences,
                dataset_result=dataset_res,
                outreach_draft_preview=outreach_preview,
                limitations=limitations,
                usage_summary=tracker.summary(),
                events=events,
            )

        except InterruptedError:
            emit("cancelled", ASKRuntimeRole.ORCHESTRATOR, {"reason": "User cancelled job"})
            return ASKRunResult(
                goal=request.goal,
                mode_requested=request.mode,
                mode_executed=selected_mode,
                language_detected=plan["language"],
                status="cancelled",
                provider_used=provider_used,
                degraded=degraded,
                plan_steps=plan_steps,
                answer_markdown="ASK job cancelled; partial evidence preserved.",
                search_results=search_results,
                fetch_results=fetch_results,
                discovered_companies=discovered,
                evidences=all_evidences,
                limitations=limitations + ["Job cancelled prior to completion."],
                usage_summary=tracker.summary(),
                events=events,
            )
        except AskBudgetExceededError as exc:
            emit("budget", ASKRuntimeRole.ORCHESTRATOR, {"metric": exc.metric, "used": exc.used, "cap": exc.cap})
            return ASKRunResult(
                goal=request.goal,
                mode_requested=request.mode,
                mode_executed=selected_mode,
                language_detected=plan["language"],
                status="partial",
                provider_used=provider_used,
                degraded=degraded,
                plan_steps=plan_steps,
                answer_markdown=f"ASK job stopped safely at configured budget cap ({exc}). Partial results returned.",
                search_results=search_results,
                fetch_results=fetch_results,
                discovered_companies=discovered,
                evidences=all_evidences,
                limitations=limitations + [str(exc)],
                usage_summary=tracker.summary(),
                events=events,
            )
