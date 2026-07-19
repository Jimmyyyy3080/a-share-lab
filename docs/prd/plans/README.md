# QQ Stock Bot Refactor Plans

This directory splits the QQ stock bot PRD into independently executable plans.

Source PRD: `docs/prd/qq_stock_bot_prd.md`
Enhanced B/C PRD: `docs/prd/qq_bot_bc_agent_prd.md`
Production Enhancement PRD: `docs/prd/qq_bot_production_enhancement_prd.md`
Live Ops and DeepSeek PRD: `docs/prd/qq_bot_live_ops_deepseek_prd.md`

## Execution Order

1. `01-data-trust-plan.md`
   - Build the data trust foundation first.
   - This plan gates all official QQ pushes.

2. `02-daily-research-assistant-plan.md`
   - Stabilize daily premarket, midday, close, and evening report pushes.
   - Depends on the data trust status from plan 01.

3. `03-qq-qa-assistant-plan.md`
   - Expand the existing rule-based QQ bot into a structured Q&A assistant.
   - Depends on stable artifacts and compliance output from plans 01 and 02.

4. `04-intraday-alert-plan.md`
   - Add intraday watch alerts only after data quality, push reliability, and message throttling are stable.
   - This is not part of the first delivery.

5. `05-subscription-compliance-plan.md`
   - Prepare subscription packaging, permissions, audit logs, and paid-tier boundaries.
   - This runs after self-use stability has been proven.

6. `06-tool-evidence-layer-plan.md`
   - Build the shared local-first tool registry and evidence-pack layer.
   - This is the foundation for B2 AI Q&A and C2 intraday alert V2.

7. `07-ai-qa-agent-plan.md`
   - Upgrade rule-based Q&A into a structured-query, tool-planning, evidence-grounded AI research assistant.
   - Depends on plan 06.

8. `08-intraday-alert-v2-plan.md`
   - Upgrade lightweight intraday alerts into realtime adapter-based watch-pool and sector/concept monitoring.
   - Depends on plan 06 and should run after B2 validates the tool/evidence layer.

9. `09-llm-compliance-eval-plan.md`
   - Add LLM guardrails and regression evaluations for B2/C2.
   - Depends on plans 06 and 07, and should be extended after plan 08.

10. `10-a-stock-data-realtime-adapter-plan.md`
   - Implement the real `a-stock-data` realtime quote/sector adapter.
   - This makes C2 realtime alerts depend on a normalized, testable source boundary.

11. `11-intraday-v2-runtime-health-plan.md`
   - Make Intraday V2 a formal runtime mode behind `QQ_BOT_INTRADAY_V2_ENABLED`.
   - Adds source health and recovery notifications while preserving old fallback.

12. `12-evidence-bound-llm-provider-plan.md`
   - Connect a real LLM provider while sending only evidence packs and enforcing guardrails.
   - Keeps deterministic fallback when LLM is disabled or unavailable.

13. `13-deployment-operations-plan.md`
   - Add deployment docs, environment examples, service manager templates, and health checks.
   - This prepares the bot for long-running self-use.

14. `14-qq-product-experience-plan.md`
   - Add QQ commands for permissions, data status, report status, report preference, and watch-pool explanations.
   - Improves product usability after the runtime foundation is stable.

15. `15-intraday-v2-live-plan.md`
   - Make Intraday V2 live mode observable and add today's alert summary.
   - Keeps old alert path as fallback.

16. `16-a-stock-data-live-validation-plan.md`
   - Enable `a-stock-data` as preferred realtime source and add read-only live validation.
   - Health checks must report realtime/stale status honestly.

17. `17-deployment-stability-plan.md`
   - Add dated audit logs, safe startup script, service manager examples, and daily health check scheduling.

18. `18-product-experience-v2-plan.md`
   - Add QQ commands for today's alert summary, last push status, watch-pool trend, and data-source health.

19. `19-deepseek-llm-provider-plan.md`
   - Add DeepSeek provider behind the existing evidence-bound LLM boundary.
   - The user supplies `DEEPSEEK_API_KEY` only in local/private env.

20. `20-local-group-startup-plan.md`
   - Configure group `1017570665` as `internal` and verify startup readiness.

## Non-Negotiable Boundaries

- The product is for research observation only.
- It does not constitute investment advice.
- It must not provide buy/sell instructions.
- It must not connect to brokerage accounts.
- It must not perform automated trading.
- It must not place real orders.
- It must not store real tokens, QQ credentials, or trading credentials in tracked files.
