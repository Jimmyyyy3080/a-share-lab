# QQ Bot Deployment Guide

## Purpose

This guide describes how to run the a-share-lab QQ research bot for private self-use or a small research group. The bot provides research observation, data organization, daily reports, Q&A, and controlled alerts. It does not provide investment advice, brokerage access, automated trading, or order placement.

## Prerequisites

- Python environment matching the project.
- Local project checkout.
- NapCat or compatible QQ protocol bridge, or a QQ official Bot app.
- Generated local artifacts under `outputs/`.
- Private entitlement config based on `config/qq_bot_entitlements.example.json`.
- Private environment file based on `config/qq_bot.env.example`.

Install runtime dependencies required by the deployment target, such as `apscheduler`, `httpx`, and `websockets`. The code has debug fallbacks for tests, but a production daemon should install the real packages.

## Private Environment

Create a private env file outside tracked files, for example:

```bash
cp config/qq_bot.env.example config/qq_bot.env
```

Then edit `config/qq_bot.env` with local values. Never commit tokens, cookies, app secrets, payment credentials, or brokerage credentials.

Important variables:

- `NAPCAT_HTTP_URL`: NapCat HTTP endpoint.
- `NAPCAT_WS_URL`: NapCat WebSocket endpoint.
- `QQ_BOT_ENTITLEMENTS_PATH`: local tier config path.
- `QQ_BOT_AUDIT_LOG_PATH`: local audit JSONL path.
- `QQ_BOT_AI_QA_ENABLED`: enables structured Q&A path.
- `QQ_BOT_LLM_ENABLED`: enables LLM provider after provider setup.
- `QQ_BOT_LLM_PROVIDER`: use `deepseek` to enable DeepSeek after a local API key is supplied.
- `QQ_BOT_LLM_TIMEOUT_SECONDS=20`: allows the evidence-bound DeepSeek response enough time before deterministic fallback.
- `DEEPSEEK_API_KEY`: put this only in the private local env file or shell environment.
- `DEEPSEEK_BASE_URL`: defaults to `https://api.deepseek.com`.
- `QQ_BOT_REALTIME_SOURCE`: `local`, `existing`, or `a-stock-data`.
- `QQ_BOT_INTRADAY_V2_ENABLED`: enables V2 intraday watcher registration.
- `QQ_BOT_AUDIT_LOG_DIR`: default dated audit-log directory.
- `QQ_BOT_RUNTIME_STATE_DIR`: local runtime status directory for alert summaries.

For QQ official Bot mode:

- `QQ_PROTOCOL=official`
- `QQ_BOT_APP_ID`: official Bot AppID.
- `QQ_BOT_APP_SECRET`: official Bot AppSecret. If it was exposed in screenshots or chat, reset it in the QQ developer console first.
- `QQ_BOT_IS_SANDBOX`: `true` for sandbox, `false` for production.
- `QQ_BOT_TARGET_GROUPS`: local self-use group aliases, for example `1017570665`.
- `QQ_BOT_OFFICIAL_GROUP_OPENIDS_PATH`: private mapping file for official `group_openid` values.

## Entitlements

Use fake example IDs as a template:

```bash
cp config/qq_bot_entitlements.example.json config/qq_bot_entitlements.json
```

Set groups/users to `free_trial`, `basic`, `advanced`, or `internal`. Keep the real entitlement file local only.

For your current self-use group, the local file should include:

```json
{
  "groups": {
    "1017570665": "internal"
  },
  "users": {}
}
```

## Debug Run

Use debug mode first. Debug mode registers services and prints messages without sending real HTTP messages:

```bash
python - <<'PY'
from qq_bot.bot import main
runtime = main(target_groups=[1017570665], debug=True, run_forever=False)
runtime.stop_services()
PY
```

Or use the safe starter:

```bash
python scripts/start_qq_bot.py --group 1017570665 --debug --once
```

## Production Run

### NapCat Mode

After NapCat is reachable and the private env is loaded, run the NapCat bot with `debug=False`:

```bash
python -m qq_bot.bot
```

For the configured local group, prefer:

```bash
python scripts/start_qq_bot.py --group 1017570665
```

Keep the process under launchd, systemd, tmux, or another local supervisor.

### QQ Official Bot Mode

Install the official SDK once:

```bash
python -m pip install qq-botpy
```

Set `QQ_PROTOCOL=official`, AppID, AppSecret, sandbox mode, and `QQ_BOT_TARGET_GROUPS` in `config/qq_bot.env`.

Start the official Bot:

```bash
python scripts/start_qq_official_bot.py
```

On Tencent Cloud, keep the real credentials outside the repository in
`/etc/qq-official-bot.env` with root-only permissions, then install the official
Bot systemd unit after replacing its absolute Python/project paths:

```bash
sudo chown root:root /etc/qq-official-bot.env
sudo chmod 600 /etc/qq-official-bot.env
sudo cp deploy/systemd/a-share-lab-qq-bot.service.example /etc/systemd/system/qq-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now qq-bot.service
sudo systemctl status qq-bot.service --no-pager
sudo journalctl -u qq-bot.service -n 100 --no-pager
```

The production unit must run `python -u -m qq_bot.official_bot`; do not point it
at the NapCat entry point. Do not run a second manual official-Bot process while
the systemd service is active. After `qq-bot.service` is verified active, disable
any legacy `qq-official-bot.service` unit so only one official gateway session
remains connected.

The first time it runs, @mention the bot in the target QQ group and send `帮助` or `我的权限`.
The bot records the official `group_openid` to:

```text
config/qq_bot_official_group_openids.json
```

For a single configured local group such as `QQ_BOT_TARGET_GROUPS=1017570665`, the first observed `group_openid` is mapped automatically to local group `1017570665`. Daily scheduled pushes then use the official Bot API instead of NapCat. Keep this mapping file private and local.

## Health Check

For a local process whose private environment is stored in `config/qq_bot.env`, run:

```bash
python scripts/qq_bot_health_check.py --env-file config/qq_bot.env --text
```

On Tencent Cloud, do not run the script directly from an unconfigured SSH shell.
The production environment is root-owned and loaded by systemd, so use the
installed health service and read its sanitized journal output:

```bash
sudo systemctl start a-share-lab-qq-bot-health.service
sudo journalctl -u a-share-lab-qq-bot-health.service -n 50 --no-pager
```

Running the script directly without the environment file can report false
`build=unknown`, V2-off, LLM-disabled, or realtime-disabled findings even while
the production Bot is configured correctly.

Check realtime source separately:

```bash
python scripts/qq_bot_realtime_check.py --code 300390
```

For JSON output:

```bash
python scripts/qq_bot_health_check.py > logs/qq_bot_health.json
```

Recommended daily checks:

- bot modules import;
- scheduled push jobs register;
- market watcher job registers;
- data trust status;
- latest daily report availability;
- entitlement config readability;
- audit log writability;
- realtime adapter status.

Audit logs rotate by date by default under `qq_bot/data/audit/`. Runtime alert summaries are stored under `qq_bot/data/runtime/`.

## Hybrid Market Data and Post-Close Sync

The official Bot uses Tencent quotes for rich realtime fields and mootdx for K-lines, order-book depth, and gap filling. The GitHub `a-stock-data` project is a self-contained Skill recipe rather than a PyPI SDK; the required vendor clients are maintained and tested inside `qq_bot/market_data_clients.py`.

Install the cloud runtime dependency:

```bash
/home/ubuntu/venv/qq_bot/bin/python -m pip install "mootdx>=0.11"
```

Seed the initial full-market cache from the Mac with resumable rsync and SHA-256 verification:

```bash
bash scripts/deploy_market_data_to_tencent.sh /path/to/ssh-key.pem ubuntu@your-server-host /home/ubuntu/a-share-lab
```

The helper transfers to an `.incoming` path and only replaces the formal cache after the hashes match. It does not delete other cloud data.

Manual dry run and controlled target-date run:

```bash
cd /home/ubuntu/a-share-lab
/home/ubuntu/venv/qq_bot/bin/python scripts/sync_market_eod.py --target-date 2026-06-26 --dry-run
/home/ubuntu/venv/qq_bot/bin/python scripts/sync_market_eod.py --target-date 2026-06-26
```

Install the systemd units after checking their paths:

```bash
sudo cp deploy/systemd/a-share-lab-market-sync.service.example /etc/systemd/system/a-share-lab-market-sync.service
sudo cp deploy/systemd/a-share-lab-market-sync.timer.example /etc/systemd/system/a-share-lab-market-sync.timer
sudo cp deploy/systemd/a-share-lab-market-sync-recheck.timer.example /etc/systemd/system/a-share-lab-market-sync-recheck.timer
sudo systemctl daemon-reload
sudo systemctl enable --now a-share-lab-market-sync.timer a-share-lab-market-sync-recheck.timer
systemctl list-timers 'a-share-lab-market-sync*'
```

Install the trust-gated 16:20 research loop after the 16:10 recheck:

```bash
sudo cp deploy/systemd/a-share-lab-daily-research-loop.service.example /etc/systemd/system/a-share-lab-daily-research-loop.service
sudo cp deploy/systemd/a-share-lab-daily-research-loop.timer.example /etc/systemd/system/a-share-lab-daily-research-loop.timer
sudo systemctl daemon-reload
sudo systemctl enable --now a-share-lab-daily-research-loop.timer
systemctl list-timers 'a-share-lab-*'
```

The daily sequence is now 15:20 sync, 16:10 gap recheck, and 16:20 selection/signals/report/trust/outbox. A failed step writes `outputs/daily_research_loop_status.json` and enqueues one sanitized fault summary. A successful run is delivered through the official Bot outbox and deduplicated by target date and group.

Manual resume and logs:

```bash
sudo systemctl start a-share-lab-daily-research-loop.service
sudo journalctl -u a-share-lab-daily-research-loop.service -n 200 --no-pager
python scripts/run_daily_research_loop.py --target-date 2026-06-26 --dry-run-delivery --force
```

Operational checks:

```bash
sudo systemctl start a-share-lab-market-sync.service
sudo systemctl status a-share-lab-market-sync.service --no-pager
sudo journalctl -u a-share-lab-market-sync.service -n 200 --no-pager
sudo systemctl start a-share-lab-qq-bot-health.service
sudo journalctl -u a-share-lab-qq-bot-health.service -n 50 --no-pager
```

The status manifest is `outputs/market_sync_status.json`. A cache file, metadata file, or report artifact that is missing or date-inconsistent cannot be marked `fresh`; formal report pushes remain blocked until the strict trust gate passes.

The canonical automatic calendar is `exchange_calendars/XSHG`. Use `config/trading_calendar_overrides.example.json` only as the schema for an operational override file. Calendar load failure blocks automatic tasks rather than falling back to weekday assumptions.

Rollback uses the pre-deployment backup or a previously verified cache. Stop the timers before replacing data, then restart them after validation:

```bash
sudo systemctl stop a-share-lab-market-sync.timer a-share-lab-market-sync-recheck.timer
sudo systemctl start a-share-lab-market-sync.timer a-share-lab-market-sync-recheck.timer
```

## Service Managers

Example templates:

- `deploy/launchd/com.a-share-lab.qq-bot.plist.example`
- `deploy/launchd/com.a-share-lab.qq-bot-health.plist.example`
- `deploy/systemd/a-share-lab-qq-bot.service.example`
- `deploy/systemd/a-share-lab-qq-bot-health.service.example`
- `deploy/systemd/a-share-lab-qq-bot-health.timer.example`

The Tencent Cloud Bot and health-check examples read private variables through
`/etc/qq-official-bot.env`; the health check writes only sanitized status to
journald:

```bash
sudo cp deploy/systemd/a-share-lab-qq-bot-health.service.example /etc/systemd/system/a-share-lab-qq-bot-health.service
sudo cp deploy/systemd/a-share-lab-qq-bot-health.timer.example /etc/systemd/system/a-share-lab-qq-bot-health.timer
sudo systemctl daemon-reload
sudo systemctl enable --now a-share-lab-qq-bot-health.timer
systemctl list-timers a-share-lab-qq-bot-health.timer
```

The launchd examples remain local templates and require local absolute paths.

## Intraday Evaluation And Feedback

Intraday V2 records sanitized poll metrics and alert IDs under `qq_bot/data/runtime/alert_evaluation/`. Stock and sector health are isolated, so a sector-source failure does not disable stock monitoring.

Internal commands:

```text
预警有用 <event_id>
预警无效 <event_id>
预警评测状态
预警阈值建议
应用预警阈值建议 <recommendation_id>
回滚预警阈值
```

Run a deterministic complete-session replay:

```bash
python scripts/replay_intraday_session.py --synthetic --date 2026-06-26 --output-dir qq_bot/data/runtime/alert_evaluation
```

The replay covers 242 minute points from 09:30-11:30 and 13:00-15:00. It validates session coverage and metric persistence, but real-session false-positive, latency, and source-switch observations must be collected before accepting any threshold recommendation. Threshold changes are never automatic and require an `internal` user command.

## Verified Cloud State

On 2026-07-03, the Tencent Cloud host completed a controlled 2026-07-02 run.
The verified daily cache covered 5,169/5,169 eligible symbols with zero
unexplained gaps. The canonical `qq-bot.service` ran build `0235df24` as the only
official Bot process with `NRestarts=0`; Research V2, DeepSeek, stock realtime,
and Intraday V2 were enabled. The 15:20 sync, 16:10 recheck, 16:20 research loop,
and 08:10 health timers were active. Health remained `degraded` only because the
trusted-snapshot store was empty and the realtime sector endpoint lagged; stock
realtime and daily data trust were healthy. No payment, broker connection,
automatic trading, or live order placement was added.

## Sector Move Reason Operations

The official Bot can answer evidence-bounded movement questions such as:

```text
今天医药为什么上涨
光伏板块为什么拉升
光伏为什么上涨
天赐材料为什么上涨
```

The first two use the sector realtime snapshot, cached sector topic, and local structured news tools. The third is intentionally ambiguous because `光伏` can refer to a stock alias or a sector; users must add `板块` or `股票`. The fourth keeps the existing stock analysis path.

An exact canonical sector name takes precedence over low-confidence fuzzy stock candidates. For a true alias collision, clarification is retained for the same group member; because the official QQ group Bot receives @mention events, the follow-up must @mention the Bot again, for example `@机器人 板块光伏` or `@机器人 300093`.

Generate the public structured news cache before relying on catalyst context:

```bash
cd /home/ubuntu/a-share-lab
/home/ubuntu/venv/qq_bot/bin/python scripts/fetch_market_news.py --date YYYY-MM-DD
/home/ubuntu/venv/qq_bot/bin/python -c 'import json; p=json.load(open("outputs/market_news_latest.json")); print(p["target_date"], len(p["items"]))'
```

`outputs/market_news_latest.json` contains only whitelisted public fields. A cache whose `target_date` is older than the current local date is historical context, not a current catalyst. Missing, malformed, stale, or unmatched news must not be promoted to a causal explanation.

Run deterministic QA and a no-send routing check after deployment:

```bash
/home/ubuntu/venv/qq_bot/bin/python scripts/evaluate_qq_bot_qa.py --mode deterministic --fail-on-regression
systemctl show qq-bot.service -p ActiveState -p UnitFileState -p User -p NRestarts -p MainPID
```

Verified on 2026-06-30:

- Local and cloud deterministic evaluation: 51/51 cases passed.
- Full local regression: 340 tests passed in 62.577 seconds.
- Live DeepSeek smoke: 206 total tokens and zero provider fallbacks; prompts and raw answers were not persisted.
- Official Bot: one `ubuntu` process, `active`, `enabled`, `NRestarts=0`.

Source limitations:

- Realtime sector structure currently depends on the configured `a-stock-data` adapter and its Eastmoney sector endpoint/fallback behavior.
- Public news is auxiliary evidence and may be delayed, incomplete, or unavailable. It supports cautious context, not proven causality.
- A stale or failed source lowers confidence or triggers a deterministic fallback; it must never be presented as fresh.

This feature does not connect payment or brokerage systems and does not automate trading or real order placement. Final actions are always manual.

## Troubleshooting

## QQ Realtime QA And Rocket V2 Rollout

Run the following sequence on the Tencent Cloud host after local tests pass. The
tracked example contains no credentials; edit the root-owned private environment
file manually and never copy it into the repository.

```bash
cd /home/ubuntu/a-share-lab
git fetch origin main
git pull --ff-only origin main

# qq-bot.service is canonical. Disable the historical unit before rollout.
sudo systemctl disable --now qq-official-bot.service 2>/dev/null || true
sudo systemctl stop qq-bot.service
sudoedit /etc/qq-official-bot.env
```

Review these non-secret settings in `/etc/qq-official-bot.env`:

```dotenv
QQ_BOT_BUILD_VERSION=<deployed-git-short-sha>
QQ_BOT_RESEARCH_AGENT_V2_ROLLOUT=on
QQ_BOT_REALTIME_SOURCE=a-stock-data
QQ_BOT_INTRADAY_V2_ENABLED=true
QQ_BOT_ROCKET_FULL_MARKET_INTERVAL_SECONDS=60
QQ_BOT_ROCKET_PRIORITY_INTERVAL_SECONDS=10
QQ_BOT_ROCKET_ACTIVE_TTL_SECONDS=900
QQ_BOT_ROCKET_COOLDOWN_SECONDS=600
QQ_BOT_ROCKET_FULL_MARKET_BATCH_SIZE=150
```

Start only the canonical unit and verify the sanitized build line:

```bash
sudo systemctl enable --now qq-bot.service
sudo systemctl status qq-bot.service --no-pager
sudo journalctl -u qq-bot.service -n 100 --no-pager
sudo systemctl start a-share-lab-qq-bot-health.service
sudo journalctl -u a-share-lab-qq-bot-health.service -n 50 --no-pager
python3 scripts/evaluate_qq_bot_qa.py --mode deterministic --fail-on-regression
```

Do not keep both service names enabled. Leave exactly one official Bot process
active under `qq-bot.service`.

In the QQ group, @mention the Bot and verify:

```text
版本状态
浪潮信息现在多少钱
分析浪潮信息
```

`版本状态` must show the deployed build and V2 switches. Name-based realtime
questions must route to `realtime_quote`, and stock analysis must retain verified
realtime facts while explicitly marking unavailable research domains. Rocket
acceptance is read-only: it observes short-window price and amount acceleration,
does not connect a broker, and does not submit orders（不提交订单）. Every final
market action remains manual.

- If daily push is missing, check data trust status and report file availability.
- If Q&A is denied, check tier config and feature gates.
- If V2 alerts are quiet, check `QQ_BOT_INTRADAY_V2_ENABLED`, realtime source, source health, and trading time.
- If LLM summaries do not appear, check `QQ_BOT_LLM_ENABLED`, provider config, and API-key availability in the private runtime environment.
- If official Bot scheduled pushes do not send, first @mention the bot in the target group and confirm `config/qq_bot_official_group_openids.json` contains a mapping for the local group.
- If audit log cannot be written, check parent directory permissions.

## Security Boundary

Do not commit:

- QQ tokens;
- app secrets;
- cookies;
- payment credentials;
- brokerage credentials;
- raw audit exports with private IDs if they should stay local.
